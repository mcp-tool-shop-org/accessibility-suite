"use strict";

const { describe, it, before, after } = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const path = require("path");
const { scan } = require("../src/scan.js");
const { verifyDigest } = require("../src/evidence/prov_emit.js");

const CORPUS_DIR = path.join(__dirname, "..", "fixtures", "corpus");
const MANIFEST = JSON.parse(
  fs.readFileSync(path.join(CORPUS_DIR, "manifest.json"), "utf8")
);
const TEST_OUT_DIR = path.join(__dirname, "..", "test-output-corpus");

function countByRuleId(findings) {
  const counts = {};
  for (const finding of findings) {
    counts[finding.rule_id] = (counts[finding.rule_id] || 0) + 1;
  }
  return counts;
}

describe("ground-truth WCAG evaluation corpus (a11y-evidence-engine)", () => {
  before(() => {
    if (fs.existsSync(TEST_OUT_DIR)) {
      fs.rmSync(TEST_OUT_DIR, { recursive: true, force: true });
    }
  });

  after(() => {
    if (fs.existsSync(TEST_OUT_DIR)) {
      fs.rmSync(TEST_OUT_DIR, { recursive: true, force: true });
    }
  });

  it("includes both failing cases and WCAG cantTell cases in the committed corpus", () => {
    const failCases = MANIFEST.cases.filter((c) => c.expected_verdict === "fail");
    const cantTellCases = MANIFEST.cases.filter((c) => c.expected_verdict === "cantTell");
    assert.ok(failCases.length >= 6, "expected >= 6 fail ground-truth cases");
    assert.ok(cantTellCases.length >= 4, "expected >= 4 WCAG cantTell ground-truth cases");
  });

  for (const entry of MANIFEST.cases) {
    it(`gates corpus case ${entry.id} (${entry.expected_verdict})`, async () => {
      const fixturePath = path.join(CORPUS_DIR, entry.file);
      assert.ok(fs.existsSync(fixturePath), `missing corpus fixture ${entry.file}`);

      const outA = path.join(TEST_OUT_DIR, `${entry.id}-a`);
      const outB = path.join(TEST_OUT_DIR, `${entry.id}-b`);

      const first = await scan(fixturePath, outA);
      const second = await scan(fixturePath, outB);

      assert.deepStrictEqual(
        countByRuleId(first.findings),
        entry.expected_engine_rules,
        `rule count mismatch on ${entry.id}`
      );
      assert.deepStrictEqual(
        first.findings.map((f) => ({ id: f.finding_id, rule: f.rule_id, ptr: f.location.json_pointer })),
        second.findings.map((f) => ({ id: f.finding_id, rule: f.rule_id, ptr: f.location.json_pointer })),
        `non-deterministic scan findings on ${entry.id}`
      );

      // Verify every emitted finding's provenance digest matches its canonical evidence payload
      for (const finding of first.findings) {
        const digestPath = path.join(outA, finding.evidence_ref.digest);
        const digestDoc = JSON.parse(fs.readFileSync(digestPath, "utf8"));
        const prov = digestDoc["prov.record.v0.1"];
        const evidence = prov.inputs[0]["artifact.v0.1"].content;
        const expectedHex = prov.outputs[0]["artifact.v0.1"].digest.value;
        assert.strictEqual(verifyDigest(evidence, expectedHex), true);
      }
    });
  }
});
