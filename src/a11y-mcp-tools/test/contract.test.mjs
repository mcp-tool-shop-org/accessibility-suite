import test from "node:test";
import os from "node:os";
import { spawnSync } from "node:child_process";
import { handleRequest, handleToolCall } from "../bin/server.js";
import { createDomSnapshot } from "../src/tools/evidence.js";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import Ajv2020 from "ajv/dist/2020.js";
import addFormats from "ajv-formats";

import { fileURLToPath } from "node:url";
const ROOT = fileURLToPath(new URL("../", import.meta.url));

function readJson(relPath) {
  const p = path.join(ROOT, relPath);
  return JSON.parse(fs.readFileSync(p, "utf8"));
}

/**
 * Loads a schema and removes $schema to avoid meta-schema issues.
 */
function loadSchema(relPath) {
  const schema = readJson(relPath);
  delete schema.$schema;
  return schema;
}

/**
 * Creates an AJV instance with all schemas loaded.
 * Uses split request/response schemas for stricter validation.
 */
function makeAjv() {
  const ajv = new Ajv2020({ allErrors: true, strict: false, verbose: true });
  addFormats(ajv);

  // Core schemas - register with their $id URLs for proper $ref resolution
  const evidenceBundle = loadSchema("src/schemas/evidence.bundle.schema.v0.1.json");
  const diagnosis = loadSchema("src/schemas/diagnosis.schema.v0.1.json");

  ajv.addSchema(evidenceBundle, "https://mcp-tool-shop.github.io/schemas/evidence.bundle.v0.1.json");
  ajv.addSchema(diagnosis, "https://mcp-tool-shop.github.io/schemas/diagnosis.v0.1.json");

  // Split request schemas
  const reqEvidence = loadSchema("src/schemas/tools/a11y.evidence.request.schema.v0.1.json");
  const reqDiagnose = loadSchema("src/schemas/tools/a11y.diagnose.request.schema.v0.1.json");

  ajv.addSchema(reqEvidence, "tools/a11y.evidence.request.schema.v0.1.json");
  ajv.addSchema(reqDiagnose, "tools/a11y.diagnose.request.schema.v0.1.json");

  // Split response schemas
  const respEvidence = loadSchema("src/schemas/tools/a11y.evidence.response.schema.v0.1.json");
  const respDiagnose = loadSchema("src/schemas/tools/a11y.diagnose.response.schema.v0.1.json");

  ajv.addSchema(respEvidence, "tools/a11y.evidence.response.schema.v0.1.json");
  ajv.addSchema(respDiagnose, "tools/a11y.diagnose.response.schema.v0.1.json");

  return ajv;
}

function validateOrThrow(ajv, schemaKey, data, label) {
  const validate = ajv.getSchema(schemaKey);
  assert.ok(validate, `Missing schema: ${schemaKey}`);
  const ok = validate(data);
  if (!ok) {
    const msg = JSON.stringify(validate.errors, null, 2);
    throw new Error(`${label} failed schema validation:\n${msg}`);
  }
}

// Request fixture tests (use request schemas)
test("a11y.evidence request fixture validates against request schema", () => {
  const ajv = makeAjv();
  const req = readJson("fixtures/requests/a11y.evidence.ok.json");
  validateOrThrow(ajv, "tools/a11y.evidence.request.schema.v0.1.json", req, "a11y.evidence request");
});

test("a11y.diagnose request fixture validates against request schema", () => {
  const ajv = makeAjv();
  const req = readJson("fixtures/requests/a11y.diagnose.ok.json");
  validateOrThrow(ajv, "tools/a11y.diagnose.request.schema.v0.1.json", req, "a11y.diagnose request");
});

// Response fixture tests (use response schemas)
test("a11y.evidence response fixture validates against response schema", () => {
  const ajv = makeAjv();
  const res = readJson("fixtures/responses/a11y.evidence.ok.json");
  validateOrThrow(ajv, "tools/a11y.evidence.response.schema.v0.1.json", res, "a11y.evidence response");
});

test("a11y.diagnose response fixture validates against response schema", () => {
  const ajv = makeAjv();
  const res = readJson("fixtures/responses/a11y.diagnose.ok.json");
  validateOrThrow(ajv, "tools/a11y.diagnose.response.schema.v0.1.json", res, "a11y.diagnose response");
});

// Error envelope tests
test("a11y.diagnose provenance-fail error envelope validates against response schema", () => {
  const ajv = makeAjv();
  const err = readJson("fixtures/responses/a11y.diagnose.provenance_fail.json");

  // Validate envelope structure
  assert.equal(err.mcp.envelope, "mcp.envelope_v0_1");
  assert.equal(err.mcp.tool, "a11y.diagnose");
  assert.equal(err.mcp.ok, false);

  // Validate error shape
  assert.ok(err.error?.code, "Error must have code");
  assert.ok(err.error?.message, "Error must have message");
  assert.ok(err.error?.fix, "Error must have fix guidance");

  // Validate against response schema (should match ok=false branch)
  validateOrThrow(ajv, "tools/a11y.diagnose.response.schema.v0.1.json", err, "a11y.diagnose error response");
});

// Negative tests: request should NOT validate against response schema (and vice versa)
test("a11y.evidence request should NOT validate against response schema", () => {
  const ajv = makeAjv();
  const req = readJson("fixtures/requests/a11y.evidence.ok.json");
  const validate = ajv.getSchema("tools/a11y.evidence.response.schema.v0.1.json");
  assert.ok(validate, "Missing schema");
  const ok = validate(req);
  assert.equal(ok, false, "Request should NOT validate against response schema");
});

test("a11y.evidence response should NOT validate against request schema", () => {
  const ajv = makeAjv();
  const res = readJson("fixtures/responses/a11y.evidence.ok.json");
  const validate = ajv.getSchema("tools/a11y.evidence.request.schema.v0.1.json");
  assert.ok(validate, "Missing schema");
  const ok = validate(res);
  assert.equal(ok, false, "Response should NOT validate against request schema");
});

// Cross-fixture consistency tests
test("Request and response fixtures have matching request_ids", () => {
  const evidenceReq = readJson("fixtures/requests/a11y.evidence.ok.json");
  const evidenceRes = readJson("fixtures/responses/a11y.evidence.ok.json");
  const diagnoseReq = readJson("fixtures/requests/a11y.diagnose.ok.json");
  const diagnoseRes = readJson("fixtures/responses/a11y.diagnose.ok.json");

  assert.equal(evidenceReq.mcp.request_id, evidenceRes.mcp.request_id, "Evidence request_id mismatch");
  assert.equal(diagnoseReq.mcp.request_id, diagnoseRes.mcp.request_id, "Diagnose request_id mismatch");
});

test("All fixtures use consistent envelope version", () => {
  const fixtures = [
    "fixtures/requests/a11y.evidence.ok.json",
    "fixtures/requests/a11y.diagnose.ok.json",
    "fixtures/responses/a11y.evidence.ok.json",
    "fixtures/responses/a11y.diagnose.ok.json",
    "fixtures/responses/a11y.diagnose.provenance_fail.json",
  ];

  for (const f of fixtures) {
    const data = readJson(f);
    assert.equal(data.mcp.envelope, "mcp.envelope_v0_1", `${f} has wrong envelope version`);
  }
});

test("live capture and diagnosis return schema-valid evidence and verify content", async t => {
  const ajv = makeAjv();
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "capture-"));
  const prevRoot = process.env.A11Y_WORKSPACE_ROOT;
  process.env.A11Y_WORKSPACE_ROOT = dir;
  t.after(() => {
    if (prevRoot === undefined) delete process.env.A11Y_WORKSPACE_ROOT;
    else process.env.A11Y_WORKSPACE_ROOT = prevRoot;
    fs.rmSync(dir, { recursive: true, force: true });
  });
  const file = path.join(dir, "résumé.html");
  fs.writeFileSync(file, '<html><body><img src="x"><button><span>Café</span></button></body></html>');
  async function call(name, args, failed = false) {
    const { result } = await handleToolCall(1, { name, arguments: args });
    assert.equal(result.isError, failed, result.content[0].text.slice(0, 400));
    const value = JSON.parse(result.content[0].text);
    validateOrThrow(ajv, "tools/" + name + ".response.schema.v0.1.json", value, name);
    return value;
  }
  const { bundle } = (await call("a11y.evidence", { targets: [{ kind: "file", path: file }] })).result;
  await call("a11y.evidence", { targets: [file, file].map(path => ({ kind: "file", path })) }, true);
  const selection = { artifacts: [bundle.artifacts.find(a => a.labels.includes("dom-snapshot")).artifact_id],
    profile: "wcag-2.2-aa" };
  const noDom = await call("a11y.evidence", { targets: [{ kind: "file", path: file }], capture: { dom: { snapshot: false } } });
  await call("a11y.diagnose", { ...selection, bundle_id: noDom.result.bundle.bundle_id }, true);
  const integrity = { verify_provenance: true };
  const { diagnosis } = (await call("a11y.diagnose", { ...selection, bundle_id: bundle.bundle_id, integrity })).result;
  assert.equal(diagnosis.provenance.verified, true);
  assert.equal(diagnosis.summary.findings_total, 2);
  for (const artifact of bundle.artifacts) {
    const original = artifact.content;
    artifact.content = original.replace("Café", "Théxx");
    const failed = await call("a11y.diagnose", { ...selection, bundle, integrity }, true);
    assert.equal(failed.error.code, "PROVENANCE_VERIFICATION_FAILED");
    artifact.content = original;
  }
  for (const args of [{}, { targets: [] }, { targets: [{ kind: "file" }] }, { targets: [{ kind: "url" }] }]) {
    assert.equal((await call("a11y.evidence", args, true)).error.code, "INVALID_INPUT");
  }
  await call("a11y.diagnose", { ...selection, bundle, rules: { include: ["typo"] } }, true);
  await call("a11y.diagnose", { ...selection, bundle_id: "missing" }, true);
  await call("a11y.diagnose", {}, true);
  await call("a11y.evidence", { targets: [{ kind: "file", path: file + ".missing" }] }, true);
});

test("stdio emits no notification frame and returns the following response", async () => {
  const notification = { jsonrpc: "2.0", method: "notifications/initialized" };
  assert.equal(await handleRequest(notification), null);
  const frames = [{ ...notification, id: 0, method: "initialize" }, notification,
    { ...notification, id: 1, method: "tools/list" }];
  const run = spawnSync(process.execPath, [path.join(ROOT, "bin/server.js")], {
    input: frames.map(f => JSON.stringify(f)).join("\n") + "\n", encoding: "utf8", timeout: 10000,
  });
  assert.equal(run.status, 0, run.stderr);
  assert.deepEqual(run.stdout.trim().split("\n").map(line => JSON.parse(line).id), [0, 1]);
});

test("nested snapshots store a single node table", () => {
  const snapshot = createDomSnapshot("<div>".repeat(300) + "é" + "</div>".repeat(300));
  assert.equal(snapshot.nodes.length, 301);
  assert.deepEqual(snapshot.nodes[0].children, [1]);
  assert.ok(Buffer.byteLength(JSON.stringify(snapshot)) < 60000);
});
