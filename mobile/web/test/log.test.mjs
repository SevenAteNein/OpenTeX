import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import { strToU8, unzipSync, zipSync } from "fflate";
import { fileOf, issues, unwrap } from "../src/log.js";
import { asksFor, commentOutMagic, engineOf, tidy, unpack } from "../src/project.js";
import { find, parse } from "../src/synctex.js";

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

test("where a line is in the PDF", () => {
  const sync = `SyncTeX Version:1
Input:1:/home/web_user/project_dir/./main.tex
Input:2:/home/web_user/project_dir/./parts/one.tex
Output:pdf
Magnification:1000
Unit:1
X Offset:0
Y Offset:0
Content:
!100
{1
[1,30:0,50000000:30000000,50000000,0
(1,10:6578176,13156352:19734528,657817,0
x1,10:7000000,13156352
(2,3:6578176,13156352:657817,657817,0
)
)
(2,7:6578176,26312704:19734528,657817,0
)
]
}1
{2
(1,20:6578176,6578176:19734528,657817,0
)
}2
Postamble:
`;
  const data = parse(strToU8(sync));
  const round = (found) => found.map((p) => [p.page, ...[p.x, p.y, p.width, p.height].map(Math.round)]);
  assert.deepEqual(round(find(data, "main.tex", 10)), [[1, 100, 190, 300, 10]]);
  assert.deepEqual(round(find(data, "main.tex", 18)), [[2, 100, 90, 300, 10]]); // the nearest
  assert.deepEqual(round(find(data, "parts/one.tex", 3)), [[1, 100, 190, 300, 10]]); // the whole line it is in
  assert.deepEqual(round(find(data, "parts/one.tex", 7)), [[1, 100, 390, 300, 10]]);
  assert.deepEqual(find(data, "other.tex", 1), []);
});

test("versions carry their label as the desktop app writes it", async () => {
  const { comment, stamp, withComment } = await import("../src/versions.js");
  const zip = withComment(zipSync({ "main.tex": strToU8("x") }), '{"label": "Größe"}');
  assert.equal(comment(zip), '{"label": "Größe"}');
  assert.equal(comment(withComment(zip, "")), "");
  assert.deepEqual(Object.keys(unzipSync(zip)), ["main.tex"]);
  assert.equal(stamp(new Date(2026, 0, 2, 3, 4, 5, 6)), "20260102-030405-006");
});

test("updates", async () => {
  const { isNewer, newer } = await import("../src/updates.js");
  assert.ok(isNewer("0.10.2", "0.9.9") && isNewer("v1.0", "0.99") && !isNewer("0.10.2", "0.10.2") && !isNewer("0.10", "0.10.0"));
  const says = (ok, tag_name) => async () => ({ ok, json: async () => ({ tag_name }) });
  assert.equal(await newer(says(true, "v9.1.0")), "9.1.0");
  assert.equal(await newer(says(true, "<b>9</b>")), null);
  assert.equal(await newer(says(false)), null);
  assert.equal(await newer(async () => { throw new Error("offline"); }), null);
});

test("the engine a file asks for", () => {
  assert.equal(engineOf("% !TEX program = lualatex\n\\documentclass{article}"), "lualatex");
  assert.equal(engineOf("\\usepackage[x]{amsmath, fontspec}"), "xelatex");
  assert.equal(engineOf("\\documentclass{article}"), "pdflatex");
});

test("the outline", async () => {
  const { outline } = await import("../src/outline.js");
  const text = "\\chapter[Short]{A \\emph{fine} start\\label{x}}\n% \\section{no}\n5\\% \\section*{Cost: 5\\% \\& more}\n\\begin{frame}[t]{Slide}\n\\end{frame}\n\\begin{frame}\n\\frametitle{Two}\n\\end{frame}\n\\subsection{Tie~{B}}";
  assert.deepEqual(outline(text).map((i) => [i.level, i.title, i.line]), [[1, "A fine start", 1], [2, "Cost: 5% & more", 3], [7, "Slide", 4], [7, "Two", 6], [3, "Tie B", 9]]);
});

test("words, as the desktop app counts them", async () => {
  const { count, amount } = await import("../src/count.js");
  assert.deepEqual(count("a.tex", "\\usepackage{x}\n% no\n\\begin{document}\nTwo words. $x+y$ \\verb|not this| 50\\% \\cite{key}\n\\begin{lstlisting}\nint a;\nint b;\n\\end{lstlisting}\ndon't\n\\end{document}\nno"), [11, 4]);
  assert.deepEqual([amount(9), amount(9000), amount(2e6)], ["9B", "9KiB", "1.9MiB"]);
});

test("a folder's main document", async () => {
  const { files } = await import("../src/host.js");
  const P = await import("../src/project.js");
  await files.write("Thesis/a.tex", "% \\documentclass{x}\nnot this");
  await files.write("Thesis/thesis.tex", "\\documentclass{book}\n\\usepackage{fontspec}");
  await files.write("Thesis/parts/old.tex", "\\documentclass{article}");
  const about = await P.about("Thesis", await P.contents("Thesis"));
  assert.equal(about.main, "thesis.tex");
  assert.notEqual(about.engine, "pdflatex");
});

test("all that a line of the source has printed", () => {
  // A paragraph of three lines in the source, printed as two: spaces after the words, and the number of the last line for both
  const sync = `SyncTeX Version:1
Input:1:/x/./main.tex
Unit:1
Magnification:1000
X Offset:0
Y Offset:0
Content:
{1
[1,30:0,50000000:30000000,50000000,0
(1,6:6578176,3000000:19734528,657817,0
g1,6:6578176,3000000
)
[1,30:6578176,40000000:19734528,36000000,0
(1,6:6578176,13156352:19734528,657817,0
g1,4:6578176,13156352
g1,4:9867264,13156352
g1,5:13156352,13156352
g1,5:19734528,13156352
)
(1,6:6578176,14472000:19734528,657817,0
g1,5:9867264,14472000
g1,6:13156352,14472000
g1,6:19734528,14472000
)
]
]
}1
Postamble:
`;
  const data = parse(strToU8(sync));
  const spans = (line) => find(data, "main.tex", line).map((p) => [p.x, p.x + p.width].map(Math.round));
  assert.deepEqual(spans(4), [[100, 150]]);
  assert.deepEqual(spans(5), [[150, 400], [100, 150]]);
  assert.deepEqual(spans(6), [[150, 400]]); // and not the head of the page, nor the whole paragraph
});

test("what a document asks for at its beginning, with a % and without", () => {
  for (const line of ["% !TEX program = lualatex", "!TEX program = lualatex", "%!TeX TS-program = LuaLaTeX", "% hi\n\n!TEX TS-program = lualatexmk"]) assert.equal(engineOf(line + "\n\\documentclass{article}"), "lualatex");
  assert.equal(commentOutMagic("!TEX program = xelatex\nA"), "%!TEX program = xelatex\nA");
  assert.equal(commentOutMagic("A\n!TEX program = xelatex"), "A\n!TEX program = xelatex");
  assert.equal(asksFor("\\documentclass{article}\n\\usepackage{fontspec}"), undefined);
  assert.equal(engineOf("% !TEX program = pdftex"), "pdflatex");
});
