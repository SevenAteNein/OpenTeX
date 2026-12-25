import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { readFile, readdir } from "node:fs/promises";
import { test } from "node:test";
import { HEAD, SELECTOR, TAIL, mark, places, synctex } from "../src/places.js";
import { find, parse, source } from "../src/synctex.js";

const both = JSON.parse(await readFile(new URL("../../../tests/marks.json", import.meta.url), "utf8"));

test("the same marks and the same SyncTeX as in the desktop app", async () => {
  for (const { name, careful, text, marked, marks, found, synctex: written } of both) {
    if (found) {
      assert.equal(synctex(found, marks.map(([file, line, kind]) => ({ file, line, kind })), ["main.typ", "parts/a.typ"]), written);
      continue;
    }
    const made = [];
    assert.equal(mark(text, 0, made, careful), HEAD + marked, name);
    assert.deepEqual(made.map((m) => [m.line, m.kind]), marks, name);
  }
  const python = await readFile(new URL("../../../src/opentex/core/places.py", import.meta.url), "utf8");
  assert.ok(python.includes(`TAIL = """${TAIL}"""`), "Typst is asked the same");
});

test("Typst says where the lines are", { skip: !existsSync(new URL("../dist/typst/typst.wasm", import.meta.url)) && "npm run programs first" }, async () => {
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
  const sources = await Promise.all((await readdir(files)).map(async (path) => ({ path, contents: await readFile(new URL(path, files), "utf8") })));
  const main = sources.find((f) => f.path === "main.typ");
  main.contents += '\n#pagebreak()\nOn the second page.\n#include "part.typ"\n';
  sources.push({ path: "part.typ", contents: "\n== In a part\nIts text.\n" });
  let asked = 0;
  const written = places(sources, "main.typ", (marked) => {
    asked++;
    for (const { path, contents } of marked) c.map_shadow(`/${path}`, new TextEncoder().encode(contents));
    return JSON.parse(c.query("/main.typ", null, SELECTOR, "value"))[0];
  });
  assert.equal(asked, 1);
  const data = parse(new TextEncoder().encode(written));
  const line = main.contents.split("\n").indexOf("On the second page.") + 1;
  const [at] = find(data, "main.typ", line);
  assert.equal(at.page, 2);
  assert.ok(Math.abs(at.y - 70.9) < 5 && Math.abs(at.x - 70.9) < 1, JSON.stringify(at)); // the margin is 2.5 cm
  const names = sources.map((f) => f.path);
  assert.deepEqual(source(data, 2, at.x + 20, at.y + 4, names), { file: "main.typ", line });
  assert.equal(find(data, "part.typ", 3)[0].page, 2);
  const [part] = find(data, "part.typ", 3);
  assert.deepEqual(source(data, 2, part.x + 5, part.y + 4, names), { file: "part.typ", line: 3 });
});

test("a document that cannot be marked is asked for less, and then not at all", () => {
  const tried = [];
  const no = (marked) => (tried.push(marked[0].contents), null);
  assert.equal(places([{ path: "a.typ", contents: "= One\n#f[\nx\n]" }], "a.typ", no), null);
  assert.ok(tried.length === 2 && tried[0].includes("#opentex-head(0);") && !tried[1].includes("#opentex-head(0);"));
});
