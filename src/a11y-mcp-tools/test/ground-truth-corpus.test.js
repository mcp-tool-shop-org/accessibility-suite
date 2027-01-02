"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const path = require("path");

const evidenceTool = require("../src/tools/evidence.js");
const diagnoseTool = require("../src/tools/diagnose.js");

const CORPUS_DIR = path.resolve(
  __dirname,
  "..",
  "..",
  "a11y-evidence-engine",
  "fixtures",
  "corpus"
);
const MANIFEST = JSON.parse(
  fs.readFileSync(path.join(CORPUS_DIR, "manifest.json"), "utf8")
);

function countByEngineRuleId(findings) {
  const counts = {};
  for (const finding of findings) {
    counts[finding.engine_rule_id] = (counts[finding.engine_rule_id] || 0) + 1;
  }
  return counts;
}

describe("ground-truth WCAG and cantTell corpus (a11y-mcp-tools)", () => {
  it("shares the full fail + cantTell corpus with a11y-evidence-engine", () => {
    assert.ok(MANIFEST.cases.length >= 10);
    assert.ok(MANIFEST.cases.some((c) => c.expected_verdict === "fail"));
    assert.ok(MANIFEST.cases.some((c) => c.expected_verdict === "cantTell"));
  });

  for (const entry of MANIFEST.cases) {
    it(`captures provenance-verified bundle and diagnoses ${entry.id} as ${entry.expected_verdict}`, async () => {
      const fixturePath = path.join(CORPUS_DIR, entry.file);

      const captured = await evidenceTool.execute(
        {
          targets: [{ kind: "file", path: fixturePath }],
          capture: {
            html: { canonicalize: true },
            dom: { snapshot: true, include_css_selectors: true },
          },
        },
        { workspaceRoot: CORPUS_DIR }
      );
      assert.strictEqual(captured.ok, true, `evidence capture failed on ${entry.id}: ${captured.error?.message}`);

      const diagnosed = await diagnoseTool.execute({
        bundle: captured.bundle,
        profile: "wcag-2.2-aa",
        output: { include_fix_guidance: true },
      });
      assert.strictEqual(diagnosed.ok, true, `diagnose failed on ${entry.id}: ${diagnosed.error?.message}`);

      const { diagnosis } = diagnosed;
      assert.strictEqual(diagnosis.provenance.verified, true);
      assert.strictEqual(diagnosis.summary.verdict, entry.expected_verdict);
      assert.notStrictEqual(
        diagnosis.summary.verdict,
        "pass",
        "static Level-A subset must never claim a full WCAG 2.2 AA pass"
      );

      // Exact parity between MCP diagnose engine_rule_id findings and a11y-evidence-engine manifest
      assert.deepStrictEqual(
        countByEngineRuleId(diagnosis.findings),
        entry.expected_engine_rules,
        `MCP vs engine rule parity mismatch on ${entry.id}`
      );

      assert.strictEqual(diagnosis.summary.coverage.scope, "static-dom-partial");
      assert.strictEqual(diagnosis.summary.coverage.complete, false);
      assert.ok(Array.isArray(diagnosis.summary.coverage.incomplete_criteria));

      if (entry.expected_verdict === "fail") {
        assert.ok(diagnosis.summary.findings_total > 0);
        for (const finding of diagnosis.findings) {
          assert.ok(finding.fix && finding.fix.safe === true);
        }
      } else {
        assert.strictEqual(diagnosis.summary.findings_total, 0);
        const joined = diagnosis.summary.coverage.incomplete_criteria.join(" | ");
        for (const needle of entry.required_incomplete_substrings || []) {
          assert.ok(
            joined.includes(needle),
            `cantTell case ${entry.id} omitted required incomplete criterion disclosure '${needle}'`
          );
        }
      }
    });
  }
});
