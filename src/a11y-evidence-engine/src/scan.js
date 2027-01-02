"use strict";

const fsp = require("fs").promises;
const path = require("path");
const { walkHtmlFilesAsync } = require("./fswalk.js");
const { parseHtml } = require("./html_parse.js");
const { runRules } = require("./rules/index.js");
const { assignFindingIds } = require("./ids.js");
const { emitProvenance } = require("./evidence/prov_emit.js");

const ENGINE_NAME = "a11y-evidence-engine";
const ENGINE_VERSION = "0.1.0";
const IO_CONCURRENCY = 16;

async function mapWithConcurrency(items, limit, fn) {
  const results = new Array(items.length);
  let nextIdx = 0;
  async function worker() {
    while (nextIdx < items.length) {
      const idx = nextIdx++;
      results[idx] = await fn(items[idx], idx);
    }
  }
  const workers = Array.from({ length: Math.min(limit, items.length) }, () => worker());
  await Promise.all(workers);
  return results;
}

/**
 * Scan HTML files asynchronously and produce findings with provenance.
 *
 * @param {string} targetPath - File or directory to scan
 * @param {string} outDir - Output directory
 * @returns {Promise<Object>} Scan result with summary
 */
async function scan(targetPath, outDir) {
  const resolvedTarget = path.resolve(targetPath);
  const resolvedOut = path.resolve(outDir);

  // Gather HTML files asynchronously (sorted for deterministic ordering)
  const files = await walkHtmlFilesAsync(resolvedTarget);

  if (files.length === 0) {
    throw new Error(`No HTML files found in: ${resolvedTarget}`);
  }

  const targetStat = await fsp.stat(resolvedTarget);
  const baseDir = targetStat.isDirectory()
    ? resolvedTarget
    : path.dirname(resolvedTarget);

  // Read and parse files with bounded async concurrency while preserving deterministic order
  const perFileFindings = await mapWithConcurrency(files, IO_CONCURRENCY, async (filePath) => {
    const html = await fsp.readFile(filePath, "utf8");
    const { nodes } = parseHtml(html);
    const relativePath = path.relative(baseDir, filePath).replace(/\\/g, "/");
    return runRules(nodes, { filePath, relativePath });
  });

  const allFindings = perFileFindings.flat();

  // Assign deterministic IDs
  const numberedFindings = assignFindingIds(allFindings);

  // Create output directory
  await fsp.mkdir(resolvedOut, { recursive: true });

  // Generate timestamp for all provenance records (deterministic within scan)
  const timestamp = new Date().toISOString();

  // Emit provenance concurrently with bounded I/O fanout while preserving findings order
  const findingsWithRefs = await mapWithConcurrency(
    numberedFindings,
    IO_CONCURRENCY,
    async (finding) => {
      const provDir = path.join(resolvedOut, "provenance", finding.finding_id);
      await fsp.mkdir(provDir, { recursive: true });

      const { record, digest, envelope } = emitProvenance(finding, {
        engineVersion: ENGINE_VERSION,
        timestamp,
      });

      await Promise.all([
        fsp.writeFile(path.join(provDir, "record.json"), JSON.stringify(record, null, 2)),
        fsp.writeFile(path.join(provDir, "digest.json"), JSON.stringify(digest, null, 2)),
        fsp.writeFile(path.join(provDir, "envelope.json"), JSON.stringify(envelope, null, 2)),
      ]);

      const { evidence, ...findingWithoutEvidence } = finding;
      return {
        ...findingWithoutEvidence,
        evidence_ref: {
          record: `provenance/${finding.finding_id}/record.json`,
          digest: `provenance/${finding.finding_id}/digest.json`,
          envelope: `provenance/${finding.finding_id}/envelope.json`,
        },
      };
    }
  );

  // Build summary
  const summary = {
    files_scanned: files.length,
    errors: findingsWithRefs.filter((f) => f.severity === "error").length,
    warnings: findingsWithRefs.filter((f) => f.severity === "warning").length,
    info: findingsWithRefs.filter((f) => f.severity === "info").length,
  };

  // Build output
  const output = {
    engine: ENGINE_NAME,
    version: ENGINE_VERSION,
    target: {
      path: path.relative(process.cwd(), resolvedTarget).replace(/\\/g, "/") || ".",
    },
    summary,
    findings: findingsWithRefs,
  };

  // Write findings.json
  await fsp.writeFile(
    path.join(resolvedOut, "findings.json"),
    JSON.stringify(output, null, 2)
  );

  return output;
}

module.exports = { scan };
