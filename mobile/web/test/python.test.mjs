import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { unzipSync } from "fflate";
import { convert, EXPORTS } from "../src/convert.js";
import { prepare } from "../src/python.js";

const dist = new URL("../dist/", import.meta.url);
const missing = !(existsSync(new URL("python/pyodide.js", dist)) && existsSync(new URL("pandoc/pandoc.wasm", dist)) && existsSync(new URL("python/opentex.zip", dist)));
const bytes = async (name) => new Uint8Array(await readFile(new URL(name, dist)));
const text = (s) => new TextEncoder().encode(s);

const TEX = `\\documentclass{article}\\usepackage{tikz}\\title{On $x$}\\author{Ada Example}
\\begin{document}\\maketitle\\section{First}\\label{sec:a} Words, \\emph{more} in \\ref{sec:a}.
\\begin{equation}\\label{eq:a} y = x^2 \\end{equation}

\\begin{tikzpicture}\\draw (0,0) -- (1,1);\\end{tikzpicture}

\\input{two}\\end{document}`;

test("the desktop's exports and translations, by Python and Pandoc", { skip: missing && "npm run programs and npm run build first" }, async (t) => {
  const { loadPyodide } = await import(new URL("python/pyodide.js", dist).href);
  const { default: createPyodideModule } = await import(new URL("python/pyodide.asm.js", dist).href);
  const go = await prepare(await loadPyodide({ createPyodideModule, indexURL: new URL("python/", dist).pathname }), {
    code: await bytes("python/opentex.zip"),
    adapter: await readFile(new URL("../src/inside.py", import.meta.url)),
    module: await WebAssembly.compile(await bytes("pandoc/pandoc.wasm")),
  });
  const project = (main, format, more) => [{ path: ".opentex/project.json", contents: text(JSON.stringify({ name: "Demo", main, format, engine: "pdflatex" })) }, ...Object.entries(more).map(([path, s]) => ({ path, contents: text(s) }))];
  const files = project("main.tex", "latex", { "main.tex": TEX, "two.tex": "The second file." });
  const asked = [];
  const png = Uint8Array.from(atob("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="), (c) => c.charCodeAt(0));
  const tools = {
    tex: async (sources, main, engine) => (asked.push([main, engine]), { pdf: text("%PDF-1.5\n/MediaBox [0 0 40 40]\n"), log: "fine" }),
    png: async (pdf, page, dpi) => (asked.push([page, dpi]), png),
  };
  const ask = (more, given = files, does = tools) => convert({ files: given, ...more }, does, () => {}, go);

  await t.test("each format on offer", async () => {
    for (const [format, ending] of Object.values(EXPORTS).flat()) {
      const { files: made, lost, path } = await ask({ kind: "export", format, name: `Demo.${ending}` });
      assert.ok(made[path]?.length > 10 || Object.keys(made).length > 1, format);
      if (!["mathml", "asciimath"].includes(format)) assert.deepEqual(lost, [], format);
      if (format === "docx") {
        const parts = unzipSync(made[path]);
        const said = new TextDecoder().decode(parts["word/document.xml"]);
        assert.ok(["First", "Ada Example", "The second file."].every((w) => said.includes(w)) && !said.includes("/project") && !said.includes("/tmp"));
        assert.ok(Object.keys(parts).some((p) => p.endsWith(".png")), "the drawing");
      }
      if (format === "asciimath") assert.equal(new TextDecoder().decode(made[path]), "`x`\n`y = x^2`\n");
    }
    assert.ok(asked.some(([a, b]) => a === "drawing.tex" && b === "pdflatex") && asked.some(([a, b]) => a === 1 && b === 200));
  });

  await t.test("to Typst and back", async () => {
    const there = await ask({ kind: "translate", format: "typst" });
    const typ = new TextDecoder().decode(there.files["main.typ"]);
    assert.ok(there.translated && there.main === "main.typ" && /= First/.test(typ) && typ.includes("Ada Example") && typ.includes("The second file."), typ);
    assert.ok(Object.keys(there.files).some((f) => /^drawings\/.*\.pdf$/.test(f)));
    const now = [...files.slice(1), ...Object.entries(there.files).map(([path, contents]) => ({ path, contents }))];
    const meta = (more) => ({ path: ".opentex/project.json", contents: text(JSON.stringify({ name: "Demo", main: "main.typ", format: "typst", translations: there.translations, ...more })) });
    const back = await ask({ kind: "translate", format: "latex" }, [meta(), ...now]);
    assert.ok(!back.translated && back.main === "main.tex", "untouched, so the original is taken up again");
    const edited = now.map((f) => (f.path === "main.typ" ? { ...f, contents: text(typ + "\nAdded.\n") } : f));
    const anew = await ask({ kind: "translate", format: "latex" }, [meta(), ...edited]);
    const tex = new TextDecoder().decode(anew.files[anew.main]);
    assert.ok(anew.translated && ["Added.", "\\section{First}", "Ada Example", "tikzpicture"].every((w) => tex.includes(w)), tex);
  });

  await t.test("the blank Typst template", async () => {
    const from = new URL("../templates/typst-blank/files/", import.meta.url);
    const given = project("main.typ", "typst", { "main.typ": await readFile(new URL("main.typ", from), "utf8"), "formatting.typ": await readFile(new URL("formatting.typ", from), "utf8") });
    const made = await ask({ kind: "translate", format: "latex" }, given);
    assert.match(new TextDecoder().decode(made.files[made.main]), /\\section\{Introduction\}/);
    assert.ok((await ask({ kind: "export", format: "docx", name: "a.docx" }, given)).files["a.docx"]);
  });

  await t.test("a drawing that TeX cannot make is named, and a mistake is explained", async () => {
    const { lost } = await ask({ kind: "export", format: "docx", name: "a.docx" }, files, { tex: async () => ({ pdf: null, log: "! no" }), png: tools.png });
    assert.deepEqual(lost, ["1 drawing"]);
    await assert.rejects(ask({ kind: "export", format: "docx", name: "a.docx" }, project("main.tex", "latex", {})), /does not exist/);
  });
});
