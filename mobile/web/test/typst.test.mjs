import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { readFile, readdir } from "node:fs/promises";
import { test } from "node:test";
import { StringStream } from "@codemirror/language";
import { count } from "../src/count.js";
import { outline } from "../src/outline.js";
import { isMain } from "../src/project.js";
import { typst } from "../src/typst-mode.js";
import { imports, said, untar } from "../src/typst.js";

test("the outline and the words of a Typst file", () => {
  const text = '= One <a>\n```\n= not this\n```\n== Two *words*\n#set page(paper: "a4")\nHello $x^2$ `code` world // no\n';
  assert.deepEqual(outline(text, "a.typ"), [{ level: 1, title: "One", line: 1 }, { level: 2, title: "Two *words*", line: 5 }]);
  assert.deepEqual(count("a.typ", text), [7, 5]);
  assert.ok(isMain("a/B.TYP") && isMain("x.tex") && !isMain("x.bib"));
});

test("the words of a TeXmacs document", () => {
  const tm = String.raw`<TeXmacs|2.1.5>

<style|<tuple|article|std-latex>>

<\body>
  <\hide-preamble>
    <assign|foo|<macro|x|not this>>
  </hide-preamble>

  <doc-data|<doc-title|Two words>>

  <section|Three><label|sec:no>

  Paul Erd�s met <with|font-series|bold|A>da <math|a+b> at <hlink|home|http://no.example>
  \<less\>\; and <cite|no1984>.<footnote|Yes, 3.5 times.>

  <\equation>
    x=y<label|eq:no>
  </equation>

  <big-figure|<image|<tuple|<#89504E47>|no.png>|1par|||>|A caption>

  <\with|par-mode|center>
    In the middle
  </with>
</body>

<\initial>
  <\collection>
    <associate|language|german>
  </collection>
</initial>
`;
  assert.deepEqual(count("a.tm", tm), [tm.split("\n").length - 1, 18]);
  for (const broken of ["", ">", "<", "</x>|", "<a|b", "<|x>c", "<<x>", tm.slice(0, 300), tm.slice(200)]) count("a.tm", broken);
});

test("Typst's messages, with lines as people count them", () => {
  const found = said([
    { package: "", path: "/parts/a.typ", range: "2:1-2:4", severity: "error", message: "unknown variable: foo" },
    { package: "@preview/x:1.0.0", path: "/lib.typ", range: "9:0-9:1", severity: "error", message: "inside" },
  ]);
  assert.deepEqual(found.map((f) => [f.kind, f.file, f.line]), [["error", "parts/a.typ", 3], ["error", null, null]]);
});

test("which packages are imported", () => {
  assert.deepEqual(imports('#import "@preview/cetz:0.3.4": canvas\n// #import "@preview/no:1.0.0"\n#import "@local/x:1.0.0"\n  #import "@preview/a-b:1.2.3"'), ["cetz-0.3.4", "a-b-1.2.3"]);
});

test("a package's archive cannot point out of its folder", () => {
  const file = (name, body, kind = "0") => {
    const block = Buffer.alloc(1024);
    block.write(name, 0);
    block.write(body.length.toString(8).padStart(11, "0"), 124);
    block.write(kind, 156);
    block.write("ustar", 257);
    block.write(body, 512);
    return block;
  };
  const found = untar(new Uint8Array(Buffer.concat([file("lib.typ", "#let a = 1"), file("../../x", "bad"), file("link", "", "2").subarray(0, 512), file("/etc/y", "y"), Buffer.alloc(1024)])));
  assert.deepEqual(found.map((f) => f.path), ["lib.typ", "etc/y"]);
  assert.equal(new TextDecoder().decode(found[0].contents), "#let a = 1");
});

test("colours", () => {
  const state = typst.startState();
  const look = (line) => {
    const s = new StringStream(line, 4, 2);
    const kinds = [];
    while (!s.eol()) {
      s.start = s.pos;
      const kind = typst.token(s, state);
      assert.ok(s.pos > s.start, "it has to go on");
      if (kind) kinds.push(kind);
    }
    return kinds;
  };
  assert.deepEqual(look("= A heading"), ["heading"]);
  assert.deepEqual(look('#set text(11pt) // why'), ["tagName", "number", "comment"]);
  assert.deepEqual(look("see https://a.b/c /* on"), ["comment", "comment"]);
  assert.deepEqual(look("still */ $x$ @key"), ["comment", "keyword", "atom"]);
});

test("the template compiles", { skip: !existsSync(new URL("../dist/typst/typst.wasm", import.meta.url)) && "npm run programs first" }, async () => {
  const T = new URL("../dist/typst/", import.meta.url);
  const { default: init, TypstCompilerBuilder, TypstFontResolverBuilder } = await import(new URL("typst.js", T));
  await init({ module_or_path: await readFile(new URL("typst.wasm", T)) });
  const fonts = new TypstFontResolverBuilder();
  for (const f of JSON.parse(await readFile(new URL("fonts.json", T), "utf8"))) fonts.add_raw_font(new Uint8Array(await readFile(new URL(`fonts/${f}`, T))));
  const b = new TypstCompilerBuilder();
  b.set_dummy_access_model();
  const c = await b.build();
  c.set_fonts(await fonts.build());
  const files = new URL("../templates/typst-blank/files/", import.meta.url);
  for (const f of await readdir(files)) c.map_shadow(`/${f}`, new Uint8Array(await readFile(new URL(f, files))));
  const { result, diagnostics } = c.compile("/main.typ", null, "pdf", 3);
  assert.equal(diagnostics, undefined);
  assert.equal(new TextDecoder().decode(result.subarray(0, 5)), "%PDF-");
  if (process.env.SAVE) await (await import("node:fs/promises")).writeFile(process.env.SAVE, result);
});
