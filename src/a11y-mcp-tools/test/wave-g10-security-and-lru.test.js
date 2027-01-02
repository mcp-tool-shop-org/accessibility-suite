"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const {
  execute: executeEvidence,
  captureEvidence,
  resolveContainedFile,
  MAX_EVIDENCE_FILE_BYTES,
} = require("../src/tools/evidence.js");
const {
  diagnose,
  verifyBundleProvenance,
} = require("../src/tools/diagnose.js");
const { EVIDENCE_METHODS } = require("../src/schemas/index.js");
const server = require("../bin/server.js");

function makeWorkspace(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "a11y-g10-ws-"));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  return dir;
}

describe("Wave G10 a11y-mcp-tools security confinement, provenance, and LRU", () => {
  it("confines resolveContainedFile to workspaceRoot and rejects traversal, bad types, and oversize", async (t) => {
    const ws = makeWorkspace(t);
    const outsideDir = makeWorkspace(t);
    const insideHtml = path.join(ws, "page.html");
    const outsideHtml = path.join(outsideDir, "secret.html");
    const badExt = path.join(ws, "secret.key");
    const subDir = path.join(ws, "subdir");
    const bigHtml = path.join(ws, "oversized.html");

    fs.writeFileSync(insideHtml, "<html lang='en'><body>ok</body></html>");
    fs.writeFileSync(outsideHtml, "<html><body>secret</body></html>");
    fs.writeFileSync(badExt, "private key");
    fs.mkdirSync(subDir);
    fs.writeFileSync(bigHtml, Buffer.alloc(MAX_EVIDENCE_FILE_BYTES + 1, 0x20));

    const resolved = await resolveContainedFile("page.html", { workspaceRoot: ws });
    assert.equal(resolved.ext, ".html");
    assert.equal(resolved.filePath, fs.realpathSync(insideHtml));

    await assert.rejects(
      () => resolveContainedFile("", { workspaceRoot: ws }),
      /Invalid file path/
    );
    await assert.rejects(
      () => resolveContainedFile("page\0.html", { workspaceRoot: ws }),
      /Invalid file path/
    );
    await assert.rejects(
      () => resolveContainedFile("page.html", { workspaceRoot: path.join(ws, "missing-root") }),
      /Workspace root is not accessible/
    );
    await assert.rejects(
      () => resolveContainedFile("../outside.html", { workspaceRoot: ws }),
      /escapes the allowed workspace root/
    );
    await assert.rejects(
      () => resolveContainedFile(outsideHtml, { workspaceRoot: ws }),
      /escapes the allowed workspace root/
    );
    await assert.rejects(
      () => resolveContainedFile("subdir", { workspaceRoot: ws }),
      /regular file/
    );
    await assert.rejects(
      () => resolveContainedFile("secret.key", { workspaceRoot: ws }),
      /Unsupported evidence file type/
    );
    await assert.rejects(
      () => resolveContainedFile("oversized.html", { workspaceRoot: ws }),
      /maximum size limit/
    );

    // Rejects symlink escaping workspaceRoot
    const linkPath = path.join(ws, "escape.html");
    let symlinkCreated = false;
    try {
      fs.symlinkSync(outsideHtml, linkPath);
      symlinkCreated = true;
    } catch {
      // Unprivileged Windows environments may disallow symlinks
    }
    if (symlinkCreated) {
      await assert.rejects(
        () => resolveContainedFile("escape.html", { workspaceRoot: ws }),
        /escapes the allowed workspace root/
      );
    }

    // Untrusted caller cannot override workspace_root via input object
    const prevRoot = process.env.A11Y_WORKSPACE_ROOT;
    process.env.A11Y_WORKSPACE_ROOT = ws;
    t.after(() => {
      if (prevRoot === undefined) delete process.env.A11Y_WORKSPACE_ROOT;
      else process.env.A11Y_WORKSPACE_ROOT = prevRoot;
    });
    const res = await executeEvidence({
      workspace_root: outsideDir,
      targets: [{ kind: "file", path: outsideHtml }],
    });
    assert.equal(res.ok, false);
    assert.match(res.error.message, /escapes the allowed workspace root/);
  });

  it("derives DOM snapshot from canonicalized HTML and catches forged DOM provenance", async (t) => {
    const ws = makeWorkspace(t);
    const htmlPath = path.join(ws, "sample.html");
    fs.writeFileSync(
      htmlPath,
      '<HTML data-reactid="99"><BODY><IMG src="a.png"><BUTTON></BUTTON></BODY></HTML>'
    );

    const bundle = await captureEvidence(
      {
        targets: [{ kind: "file", path: "sample.html" }],
        capture: {
          html: { canonicalize: true, strip_dynamic: true },
          dom: { snapshot: true, include_css_selectors: true },
        },
      },
      { workspaceRoot: ws }
    );

    assert.ok(bundle.provenance.methods.includes(EVIDENCE_METHODS.CAPTURE_HTML));
    assert.ok(bundle.provenance.methods.includes(EVIDENCE_METHODS.CAPTURE_DOM));
    assert.equal(verifyBundleProvenance(bundle), true);

    const diag = await diagnose({
      bundle,
      integrity: { verify_provenance: true },
    });
    assert.equal(diag.provenance.verified, true);
    assert.ok(diag.summary.findings_total >= 2);

    // Forge DOM snapshot to hide all nodes AND recompute its sha256 + size_bytes
    const forged = structuredClone(bundle);
    const domArt = forged.artifacts.find((a) => a.labels.includes("dom-snapshot"));
    const forgedContent = JSON.stringify({ nodes: [], root: null });
    domArt.content = forgedContent;
    domArt.size_bytes = Buffer.byteLength(forgedContent);
    domArt.digest.hex = crypto.createHash("sha256").update(forgedContent).digest("hex");
    assert.equal(verifyBundleProvenance(forged), false);

    // Forge malformed JSON DOM content with matching sha256
    const badJson = structuredClone(bundle);
    const badDom = badJson.artifacts.find((a) => a.labels.includes("dom-snapshot"));
    badDom.content = "{not-json";
    badDom.size_bytes = Buffer.byteLength(badDom.content);
    badDom.digest.hex = crypto.createHash("sha256").update(badDom.content).digest("hex");
    assert.equal(verifyBundleProvenance(badJson), false);
  });

  it("derives provenance methods strictly from execution, never spoofed user labels", async (t) => {
    const ws = makeWorkspace(t);
    const txtPath = path.join(ws, "notes.txt");
    fs.writeFileSync(txtPath, "Plain text note");

    const bundle = await captureEvidence(
      {
        targets: [{ kind: "file", path: "notes.txt" }],
        labels: ["html", "dom-snapshot"],
      },
      { workspaceRoot: ws }
    );

    assert.ok(bundle.provenance.methods.includes(EVIDENCE_METHODS.CAPTURE_FILE));
    assert.ok(!bundle.provenance.methods.includes(EVIDENCE_METHODS.CAPTURE_HTML));
    assert.ok(!bundle.provenance.methods.includes(EVIDENCE_METHODS.CAPTURE_DOM));
  });

  it("evicts least-recently-used bundles in bounded LRU bundleStore", () => {
    server.bundleStoreMap.clear();
    server.storeBundle("b1", { id: 1 }, 3);
    server.storeBundle("b2", { id: 2 }, 3);
    server.storeBundle("b3", { id: 3 }, 3);

    // Touch b1 via Proxy getter so b2 becomes least-recently-used
    assert.deepEqual(server.bundleStore.b1, { id: 1 });
    assert.equal("b1" in server.bundleStore, true);
    assert.ok(Object.keys(server.bundleStore).includes("b3"));

    server.storeBundle("b4", { id: 4 }, 3);
    assert.equal(server.bundleStoreMap.size, 3);
    assert.equal(server.bundleStoreMap.has("b2"), false);
    assert.equal(server.bundleStoreMap.has("b1"), true);
    assert.equal(server.bundleStoreMap.has("b3"), true);
    assert.equal(server.bundleStoreMap.has("b4"), true);

    // Proxy setter and deleteProperty
    server.bundleStore.b5 = { id: 5 };
    assert.equal(server.bundleStoreMap.has("b5"), true);
    delete server.bundleStore.b5;
    assert.equal(server.bundleStoreMap.has("b5"), false);
    server.bundleStoreMap.clear();
  });

  it("evaluates aria-labelledby in O(1) across 1,000 labeled controls", async () => {
    const nodes = [];
    for (let i = 0; i < 1000; i++) {
      nodes.push({
        type: "element",
        tagName: "span",
        attrs: { id: `lbl-${i}` },
        index: nodes.length,
        children: [{ type: "text", content: `Label ${i}`, index: nodes.length + 1 }],
      });
      nodes.push({
        type: "element",
        tagName: "button",
        attrs: { "aria-labelledby": `lbl-${i}` },
        index: nodes.length,
        children: [],
      });
    }
    // Add one button with a broken aria-labelledby reference
    nodes.push({
      type: "element",
      tagName: "button",
      attrs: { "aria-labelledby": "does-not-exist" },
      index: nodes.length,
      children: [],
    });

    const domContent = JSON.stringify({ nodes, root: 0 });
    const bundle = {
      bundle_id: "bundle:perf",
      artifacts: [
        {
          artifact_id: "artifact:dom:perf",
          media_type: "application/json",
          labels: ["dom-snapshot"],
          digest: {
            alg: "sha256",
            hex: crypto.createHash("sha256").update(domContent, "utf8").digest("hex"),
          },
          size_bytes: Buffer.byteLength(domContent),
          _content: domContent,
        },
      ],
      provenance: {
        record_id: "prov:perf",
        methods: ["engine.capture.dom_v0_1"],
        inputs: ["perf.html"],
        outputs: ["artifact:dom:perf"],
      },
    };

    const result = await diagnose({
      bundle,
      rules: { include: ["button-name"] },
    });
    assert.equal(result.findings.length, 1);
    assert.equal(result.findings[0].id, "a11y.button.missing_name");
  });
});
