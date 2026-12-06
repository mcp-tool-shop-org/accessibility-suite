"use strict";

/**
 * MCP server tool-surface tests.
 *
 * Exercises the server's `tools/list` handler and asserts that EVERY declared
 * tool exposes all four MCP behavior hints (readOnlyHint, destructiveHint,
 * idempotentHint, openWorldHint) as booleans, and that the values are the
 * behavior-accurate ones for these read-only, closed-world analyzers.
 *
 * Importing bin/server.js does NOT start the stdio loop (guarded by
 * `require.main === module`), so these run fully in-process.
 */

const { describe, it } = require("node:test");
const assert = require("node:assert");

const server = require("../bin/server.js");

// The four hints that MUST be present and boolean on every tool.
const REQUIRED_HINTS = [
  "readOnlyHint",
  "destructiveHint",
  "idempotentHint",
  "openWorldHint",
];

// Behavior-accurate expected values. Both a11y.evidence and a11y.diagnose are
// pure analyzers: they never shell out (exec/spawn), never launch a browser,
// never write/modify files, and perform no network I/O. So each is read-only,
// non-destructive, idempotent, and operates in a closed world.
const EXPECTED_ANNOTATIONS = {
  "a11y.evidence": {
    readOnlyHint: true,
    destructiveHint: false,
    idempotentHint: true,
    openWorldHint: false,
  },
  "a11y.diagnose": {
    readOnlyHint: true,
    destructiveHint: false,
    idempotentHint: true,
    openWorldHint: false,
  },
};

async function toolsList() {
  return server.handleRequest({
    jsonrpc: "2.0",
    id: 1,
    method: "tools/list",
    params: {},
  });
}

describe("MCP server tools/list", () => {
  it("responds with a non-empty tools array", async () => {
    const res = await toolsList();
    assert.ok(res.result, "tools/list must return a result");
    assert.ok(Array.isArray(res.result.tools), "tools must be an array");
    assert.ok(res.result.tools.length > 0, "tools must be non-empty");
  });

  it("exposes all four boolean hints on EVERY declared tool", async () => {
    const res = await toolsList();

    for (const tool of res.result.tools) {
      assert.ok(tool.name, "each tool must have a name");
      assert.ok(
        tool.annotations && typeof tool.annotations === "object",
        `tool ${tool.name} must declare an annotations object`
      );

      for (const hint of REQUIRED_HINTS) {
        assert.ok(
          Object.prototype.hasOwnProperty.call(tool.annotations, hint),
          `tool ${tool.name} is missing hint '${hint}'`
        );
        assert.strictEqual(
          typeof tool.annotations[hint],
          "boolean",
          `tool ${tool.name} hint '${hint}' must be a boolean`
        );
      }
    }
  });

  it("surfaces behavior-accurate hint values for each known tool", async () => {
    const res = await toolsList();
    const byName = Object.fromEntries(res.result.tools.map((t) => [t.name, t]));

    for (const [name, expected] of Object.entries(EXPECTED_ANNOTATIONS)) {
      const tool = byName[name];
      assert.ok(tool, `expected tool '${name}' to be present in tools/list`);

      for (const hint of REQUIRED_HINTS) {
        assert.strictEqual(
          tool.annotations[hint],
          expected[hint],
          `tool '${name}' hint '${hint}' should be ${expected[hint]}`
        );
      }
    }
  });

  it("carries the same hints on the underlying tool definitions", async () => {
    // Guards against the server's tools/list mapping accidentally dropping
    // annotations from a definition in the future.
    for (const def of server.tools) {
      assert.ok(
        def.annotations,
        `tool definition '${def.name}' must carry annotations`
      );
      for (const hint of REQUIRED_HINTS) {
        assert.strictEqual(
          typeof def.annotations[hint],
          "boolean",
          `definition '${def.name}' hint '${hint}' must be a boolean`
        );
      }
    }
  });
});

describe("MCP server initialize", () => {
  it("responds to initialize advertising the tools capability", async () => {
    const res = await server.handleRequest({
      jsonrpc: "2.0",
      id: 1,
      method: "initialize",
      params: {},
    });
    assert.ok(res.result, "initialize must return a result");
    assert.ok(res.result.capabilities, "initialize must advertise capabilities");
    assert.ok(
      res.result.capabilities.tools,
      "initialize must advertise a tools capability"
    );
  });
});
