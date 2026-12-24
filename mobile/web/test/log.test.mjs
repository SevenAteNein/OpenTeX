import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import { strToU8, zipSync } from "fflate";
import { fileOf, issues, unwrap } from "../src/log.js";
import { tidy, unpack } from "../src/project.js";

const LOG = `This is pdfTeX
! Undefined control sequence.
<recently read> \\fooo
l.3 Hello \\fooo
               world
! LaTeX Error: File \`none.sty' not found.

Type X to quit
l.5 ^^M

LaTeX Warning: Reference \`a' on page 1 undefined on input line 4.
Package babel Warning: Nothing here on input line 2.
LaTeX Warning: There were undefined references.
! Emergency stop.
`;

test("what the log says", () => {
  const found = issues(LOG);
  assert.deepEqual(found.map((i) => [i.kind, i.text, i.line]), [
    ["error", "Undefined control sequence.", 3],
    ["error", "File `none.sty' not found.", 5],
    ["warning", "Reference `a' on page 1 undefined", 4],
    ["warning", "babel: Nothing here", 2],
  ]);
  const sources = new Map([["main.tex", "a\nb\nc"], ["part.tex", "\n\nHello \\fooo world"]]);
  assert.equal(fileOf(found[0], sources, "main.tex"), "part.tex");
  assert.equal(unwrap("x".repeat(79) + "\ny"), "x".repeat(79) + "y");
});

test("archives", () => {
  const zip = zipSync({ "paper/main.tex": strToU8("x"), "paper/img/a.png": strToU8("y"), "paper/.DS_Store": strToU8("") });
  assert.deepEqual(unpack(zip).map((e) => e[0]).sort(), ["img/a.png", "main.tex"]);
  assert.deepEqual(unpack(zipSync({ "../evil.tex": strToU8("x"), "ok.tex": strToU8("x") })).map((e) => e[0]), ["ok.tex"]);
  assert.equal(tidy("../a/b: c"), "ab c");
});

test("a bibliography that biber encoded twice", async () => {
  const self = {};
  const source = (await readFile(new URL("../src/worker.js", import.meta.url), "utf8")).replace(/^importScripts.*$/m, "");
  runInNewContext(source, { self, Object, TextDecoder, Uint8Array, BusytexBiber: class { run() {} } });
  const twice = (s) => String.fromCharCode(...new TextEncoder().encode(s));
  assert.equal(self.once(`Erd${twice("o\u030b")}s ${twice("ß – ł ø")} Größe «É» Erdős`), "Erdős ß – ł ø Größe «É» Erdős");
});

test("a part of TeX that cannot be loaded is reported", async () => {
  const self = {};
  const said = [];
  const source = (await readFile(new URL("../src/worker.js", import.meta.url), "utf8")).replace(/^importScripts.*$/m, "");
  runInNewContext(source, { self, Object, String, BusytexBiber: class { run() {} }, postMessage: (m) => said.push(m.exception) });
  self.onunhandledrejection({ reason: new Error("404: busytex.wasm") });
  self.onunhandledrejection({ reason: "no memory" });
  assert.deepEqual(said, ["404: busytex.wasm", "no memory"]);
});
