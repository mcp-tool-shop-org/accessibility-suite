"use strict";

/**
 * a11y.evidence MCP tool
 *
 * Captures tamper-evident evidence bundles from inputs (HTML, CLI logs, files).
 * Produces canonical artifacts + digests + provenance.
 *
 * SAFE-only: never edits user files.
 */

const fs = require("fs");
const fsp = fs.promises;
const path = require("path");
const crypto = require("crypto");

const MAX_EVIDENCE_FILE_BYTES = 10 * 1024 * 1024; // 10 MiB hard cap
const ALLOWED_FILE_EXTENSIONS = new Set([
  ".html",
  ".htm",
  ".xhtml",
  ".svg",
  ".css",
  ".js",
  ".mjs",
  ".cjs",
  ".ts",
  ".tsx",
  ".jsx",
  ".json",
  ".txt",
  ".log",
  ".md",
  ".xml",
  ".yaml",
  ".yml",
]);

function isPathWithinRoot(rootPath, candidatePath) {
  const rel = path.relative(rootPath, candidatePath);
  return rel !== "" && !rel.startsWith("..") && !path.isAbsolute(rel);
}

async function resolveContainedFile(rawPath, { workspaceRoot, allowAnyExtension = false } = {}) {
  if (typeof rawPath !== "string" || !rawPath.trim() || rawPath.includes("\0")) {
    throw new Error("Invalid file path.");
  }
  const rootDir = path.resolve(workspaceRoot || process.env.A11Y_WORKSPACE_ROOT || process.cwd());
  let realRoot;
  try {
    realRoot = await fsp.realpath(rootDir);
  } catch {
    throw new Error("Workspace root is not accessible.");
  }

  const candidate = path.isAbsolute(rawPath)
    ? path.resolve(rawPath)
    : path.resolve(realRoot, rawPath);

  if (!isPathWithinRoot(realRoot, candidate)) {
    throw new Error("Path escapes the allowed workspace root.");
  }

  let realTarget;
  try {
    realTarget = await fsp.realpath(candidate);
  } catch {
    throw new Error("File is not accessible within the workspace root.");
  }

  if (!isPathWithinRoot(realRoot, realTarget)) {
    throw new Error("Path escapes the allowed workspace root.");
  }

  let stat;
  try {
    stat = await fsp.stat(realTarget);
  } catch {
    throw new Error("File is not accessible within the workspace root.");
  }

  if (!stat.isFile()) {
    throw new Error("Target must be a regular file.");
  }

  if (stat.size > MAX_EVIDENCE_FILE_BYTES) {
    throw new Error(`File exceeds maximum size limit (${MAX_EVIDENCE_FILE_BYTES} bytes).`);
  }

  const ext = path.extname(realTarget).toLowerCase();
  if (!allowAnyExtension && !ALLOWED_FILE_EXTENSIONS.has(ext)) {
    throw new Error(`Unsupported evidence file type: ${ext || "(no extension)"}`);
  }

  return { filePath: realTarget, ext };
}
// NOTE: htmlparser2 is required lazily (inside canonicalizeHtml / createDomSnapshot)
// so the MCP server can start and answer initialize/tools/list even when optional
// runtime dependencies are not installed. It is only needed when HTML is actually
// canonicalized or a DOM snapshot is requested.

const {
  createArtifact,
  artifactId,
  createProvenanceRecord,
  EVIDENCE_METHODS,
} = require("../schemas/index.js");

/**
 * Execute the a11y.evidence tool.
 *
 * @param {Object} input - Tool input
 * @returns {Object} Tool response
 */
async function execute(input, options = {}) {
  try {
    const result = await captureEvidence(input, options);
    return { ok: true, bundle: result };
  } catch (err) {
    return {
      ok: false,
      error: {
        code: "EVIDENCE_CAPTURE_FAILED",
        message: err.message,
      },
    };
  }
}

/**
 * Capture evidence from targets.
 *
 * @param {Object} input
 * @param {Object} [options] - Trusted host-side options (never populated from untrusted MCP args)
 * @returns {Object} Evidence bundle
 */
async function captureEvidence(input, options = {}) {
  const { targets = [], capture = {}, labels = [] } = input;
  const workspaceRoot = options?.workspaceRoot;

  const uuid = crypto.randomUUID();
  const bundleId = `bundle:${uuid.slice(0, -8)}:${uuid.slice(-8)}`;
  const artifacts = [];
  const usedMethods = new Set();
  const inputPaths = [];

  // Process each target asynchronously
  for (const target of targets) {
    inputPaths.push(target.path || target.url || "unknown");

    if (target.kind === "file") {
      const { artifacts: fileArtifacts, methods: fileMethods } = await captureFile(
        target,
        capture,
        labels,
        workspaceRoot
      );
      artifacts.push(...fileArtifacts);
      for (const m of fileMethods) usedMethods.add(m);
    } else if (target.kind === "cli_log") {
      const logArtifact = await captureCliLog(target, labels, workspaceRoot);
      artifacts.push(logArtifact);
      usedMethods.add(EVIDENCE_METHODS.CAPTURE_FILE);
    } else {
      throw new Error("Expected a local file or CLI log.");
    }
  }

  if (new Set(artifacts.map((a) => a.artifact_id)).size !== artifacts.length) {
    throw new Error("Duplicate artifact IDs. Use distinct target basenames.");
  }

  usedMethods.add(EVIDENCE_METHODS.INTEGRITY_SHA256);
  usedMethods.add(EVIDENCE_METHODS.PROVENANCE_RECORD);

  // Build provenance record strictly from actual executed methods (never user labels)
  const provenance = createProvenanceRecord({
    methods: Array.from(usedMethods),
    inputs: inputPaths,
    outputs: artifacts.map((a) => a.artifact_id),
  });

  // Add environment info if requested
  let environment = null;
  if (capture.environment?.include) {
    environment = captureEnvironment(capture.environment.include);
  }

  return {
    bundle_id: bundleId,
    artifacts,
    provenance,
    ...(environment && { environment }),
    labels,
    created_at: new Date().toISOString(),
  };
}

/**
 * Capture a file target.
 */
async function captureFile(target, capture, globalLabels, workspaceRoot) {
  const { filePath, ext } = await resolveContainedFile(target.path, { workspaceRoot });
  const content = await fsp.readFile(filePath, "utf8");
  const baseName = path.basename(filePath, path.extname(filePath));

  const artifacts = [];
  const methods = [];

  // Determine if HTML
  const isHtml = ext === ".html" || ext === ".htm";

  if (isHtml) {
    let htmlContent = content;
    const didCanonicalize = Boolean(capture.html?.canonicalize);
    if (didCanonicalize) {
      htmlContent = canonicalizeHtml(content, capture.html);
      methods.push(EVIDENCE_METHODS.CAPTURE_HTML);
    } else {
      methods.push(EVIDENCE_METHODS.CAPTURE_FILE);
    }

    const htmlArtifact = createArtifact({
      id: artifactId("html", baseName),
      mediaType: "text/html",
      locator: { kind: "file", path: target.path },
      content: htmlContent,
      labels: ["source", "html", ...globalLabels],
    });
    artifacts.push(htmlArtifact);

    // Derive DOM snapshot from the exact stored htmlContent so provenance digests agree
    if (capture.dom?.snapshot !== false) {
      const domSnapshot = createDomSnapshot(htmlContent, capture.dom);
      const domArtifact = createArtifact({
        id: artifactId("dom", baseName),
        mediaType: "application/json",
        locator: { kind: "derived", from: htmlArtifact.artifact_id },
        content: JSON.stringify(domSnapshot),
        labels: ["derived", "dom-snapshot", ...globalLabels],
      });
      artifacts.push(domArtifact);
      methods.push(EVIDENCE_METHODS.CAPTURE_DOM);
    }
  } else {
    methods.push(EVIDENCE_METHODS.CAPTURE_FILE);
    const fileArtifact = createArtifact({
      id: artifactId("file", baseName),
      mediaType: getMimeType(ext),
      locator: { kind: "file", path: target.path },
      content,
      labels: ["source", "file", ...globalLabels],
    });
    artifacts.push(fileArtifact);
  }

  return { artifacts, methods };
}

/**
 * Capture a CLI log.
 */
async function captureCliLog(target, globalLabels, workspaceRoot) {
  const { filePath } = await resolveContainedFile(target.path, {
    workspaceRoot,
    allowAnyExtension: false,
  });
  const content = await fsp.readFile(filePath, "utf8");
  const baseName = path.basename(filePath, path.extname(filePath));

  return createArtifact({
    id: artifactId("log", baseName),
    mediaType: "text/plain",
    locator: { kind: "file", path: target.path },
    content,
    labels: ["source", "cli-log", ...globalLabels],
  });
}

/**
 * Canonicalize HTML content.
 * - Normalize whitespace (collapse runs)
 * - Sort attributes alphabetically
 * - Strip dynamic attributes if configured
 */
function canonicalizeHtml(html, options = {}) {
  const { Parser } = require("htmlparser2");
  const { strip_dynamic = false } = options;

  // Dynamic attributes to strip
  const dynamicAttrs = new Set([
    "data-reactid",
    "data-reactroot",
    "data-v-",
    "ng-",
    "_ngcontent",
    "_nghost",
  ]);

  let result = "";

  const parser = new Parser(
    {
      onopentag(name, attributes) {
        // Sort attributes
        const sortedAttrs = Object.entries(attributes)
          .filter(([key]) => {
            if (!strip_dynamic) return true;
            // Filter out dynamic attributes
            return !Array.from(dynamicAttrs).some(
              (d) => key.startsWith(d) || key.includes(d)
            );
          })
          .sort(([a], [b]) => a.localeCompare(b));

        const attrStr = sortedAttrs
          .map(([key, val]) => (val === "" ? key : `${key}="${escapeAttr(val)}"`))
          .join(" ");

        result += attrStr ? `<${name} ${attrStr}>` : `<${name}>`;
      },
      ontext(text) {
        // Normalize whitespace
        const normalized = text.replace(/\s+/g, " ");
        result += normalized;
      },
      onclosetag(name) {
        result += `</${name}>`;
      },
      oncomment(data) {
        result += `<!--${data}-->`;
      },
    },
    {
      lowerCaseTags: true,
      lowerCaseAttributeNames: true,
      decodeEntities: true,
    }
  );

  parser.write(html);
  parser.end();

  return result.trim();
}

/**
 * Create a DOM snapshot.
 */
function createDomSnapshot(html, options = {}) {
  const { Parser } = require("htmlparser2");
  const { include_css_selectors = true } = options;

  const nodes = [];
  const stack = [];

  const parser = new Parser(
    {
      onopentag(name, attrs) {
        const node = {
          type: "element",
          tagName: name.toLowerCase(),
          attrs: { ...attrs },
          children: [],
          index: nodes.length,
        };

        // Add CSS selector if requested
        if (include_css_selectors) {
          node.selector = buildSelector(node, stack);
        }

        nodes.push(node);

        if (stack.length > 0) {
          stack[stack.length - 1].children.push(node.index);
        }

        stack.push(node);
      },
      ontext(text) {
        const trimmed = text.trim();
        if (trimmed && stack.length > 0) {
          const textNode = {
            type: "text",
            content: text,
            index: nodes.length,
          };
          nodes.push(textNode);
          stack[stack.length - 1].children.push(textNode.index);
        }
      },
      onclosetag() {
        stack.pop();
      },
    },
    {
      lowerCaseTags: true,
      lowerCaseAttributeNames: true,
      decodeEntities: true,
    }
  );

  parser.write(html);
  parser.end();

  return {
    nodes,
    root: nodes.find((n) => n.tagName === "html")?.index ?? nodes[0]?.index ?? null,
  };
}

/**
 * Build a CSS selector for a node.
 */
function buildSelector(node, stack) {
  let selector = node.tagName;

  if (node.attrs.id) {
    selector += `#${node.attrs.id}`;
  } else if (node.attrs.class) {
    const classes = node.attrs.class.split(/\s+/).filter(Boolean);
    if (classes.length > 0) {
      selector += "." + classes.slice(0, 2).join(".");
    }
  }

  return selector;
}

/**
 * Capture environment info.
 */
function captureEnvironment(include) {
  const env = {};

  if (include.includes("os")) {
    env.os = {
      platform: process.platform,
      arch: process.arch,
    };
  }

  if (include.includes("node")) {
    env.node = process.version;
  }

  if (include.includes("tool_versions")) {
    env.tool_versions = {
      "a11y-mcp-tools": require("../../package.json").version,
    };
  }

  return env;
}

/**
 * Escape attribute value.
 */
function escapeAttr(str) {
  return str
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

/**
 * Get MIME type from extension.
 */
function getMimeType(ext) {
  const mimeTypes = {
    ".html": "text/html",
    ".htm": "text/html",
    ".css": "text/css",
    ".js": "text/javascript",
    ".json": "application/json",
    ".txt": "text/plain",
    ".log": "text/plain",
    ".xml": "application/xml",
  };
  return mimeTypes[ext] || "application/octet-stream";
}

/**
 * Tool definition for MCP registration.
 */
const toolDefinition = {
  name: "a11y.evidence",
  description:
    "Capture tamper-evident evidence bundles from HTML files, CLI logs, or other inputs. Produces canonical artifacts + digests + provenance.",
  // Behavior-accurate MCP hints. The handler (execute -> captureEvidence) only
  // READS local files provided by the caller and parses HTML in-process; it never
  // writes/modifies files, never shells out (exec/spawn), never launches a browser,
  // and performs no network I/O (URL capture is unimplemented and throws).
  annotations: {
    readOnlyHint: true, // only reads caller-provided files; no mutation of any kind
    destructiveHint: false, // performs no updates, so nothing destructive
    idempotentHint: true, // no environmental side effects across repeated calls
    openWorldHint: false, // closed domain: local files only, no external/network access
  },
  inputSchema: require("../schemas/tools/a11y.evidence.request.schema.v0.1.json").properties.input,
};

module.exports = {
  execute,
  toolDefinition,
  // Export internals for testing
  captureEvidence,
  canonicalizeHtml,
  createDomSnapshot,
  resolveContainedFile,
  MAX_EVIDENCE_FILE_BYTES,
  ALLOWED_FILE_EXTENSIONS,
};
