"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const { walkHtmlFiles, walkHtmlFilesAsync } = require("../src/fswalk.js");
const { parseHtml, getElementById } = require("../src/html_parse.js");
const { scan } = require("../src/scan.js");

function makeTempDir(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "a11y-engine-g10-"));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  return dir;
}

describe("Wave G10 a11y-evidence-engine async I/O and O(1) ID lookup", () => {
  it("walkHtmlFilesAsync matches sync walk deterministically and validates inputs", async (t) => {
    const root = makeTempDir(t);
    const subA = path.join(root, "b-dir");
    const subB = path.join(root, "a-dir", "nested");
    fs.mkdirSync(subA, { recursive: true });
    fs.mkdirSync(subB, { recursive: true });

    const f1 = path.join(subA, "page.html");
    const f2 = path.join(subB, "index.htm");
    const ignored = path.join(subA, "readme.txt");
    fs.writeFileSync(f1, "<html lang='en'><body>ok</body></html>");
    fs.writeFileSync(f2, "<html lang='en'><body>nested</body></html>");
    fs.writeFileSync(ignored, "ignore me");

    const asyncFiles = await walkHtmlFilesAsync(root);
    const syncFiles = walkHtmlFiles(root);
    assert.deepEqual(asyncFiles, syncFiles);
    assert.equal(asyncFiles.length, 2);

    assert.deepEqual(await walkHtmlFilesAsync(f1), [path.resolve(f1)]);
    await assert.rejects(() => walkHtmlFilesAsync(ignored), /Not an HTML file/);
    await assert.rejects(
      () => walkHtmlFilesAsync(path.join(root, "missing")),
      /Path does not exist/
    );
  });

  it("scans nested directories asynchronously and emits deterministic findings and provenance", async (t) => {
    const root = makeTempDir(t);
    const outDir = makeTempDir(t);
    fs.mkdirSync(path.join(root, "nested"), { recursive: true });
    fs.writeFileSync(path.join(root, "a.html"), "<html><body><img src='a.png'></body></html>");
    fs.writeFileSync(
      path.join(root, "nested", "b.html"),
      "<html lang='en'><body><button></button></body></html>"
    );

    const result = await scan(root, outDir);
    assert.equal(result.summary.files_scanned, 2);
    assert.ok(result.findings.length >= 2);
    for (const finding of result.findings) {
      assert.ok(fs.existsSync(path.join(outDir, finding.evidence_ref.record)));
      assert.ok(fs.existsSync(path.join(outDir, finding.evidence_ref.digest)));
      assert.ok(fs.existsSync(path.join(outDir, finding.evidence_ref.envelope)));
    }
  });

  it("getElementById uses WeakMap cache for parsed and manual node arrays", () => {
    const html =
      "<html lang='en'><body>" +
      Array.from({ length: 1000 }, (_, i) => `<span id="n-${i}">v${i}</span>`).join("") +
      "</body></html>";
    const { nodes } = parseHtml(html);

    assert.equal(getElementById(nodes, "n-0")?.attrs.id, "n-0");
    assert.equal(getElementById(nodes, "n-999")?.attrs.id, "n-999");
    assert.equal(getElementById(nodes, "missing"), null);
    assert.equal(getElementById(null, "n-0"), null);
    assert.equal(getElementById(nodes, ""), null);

    // Manually constructed array populates WeakMap lazily on first lookup
    const manual = [
      { type: "element", tagName: "div", attrs: { id: "dup" }, index: 0 },
      { type: "element", tagName: "span", attrs: { id: "dup" }, index: 1 },
      { type: "element", tagName: "p", attrs: { id: "second" }, index: 2 },
    ];
    assert.equal(getElementById(manual, "dup")?.tagName, "div");
    assert.equal(getElementById(manual, "second")?.tagName, "p");
    assert.equal(getElementById(manual, "none"), null);
  });
});
