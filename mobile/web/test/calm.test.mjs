import assert from "node:assert/strict";
import { test } from "node:test";
import { back, calm } from "../src/calm.js";
import { index } from "../src/complete.js";
import { typstWords, words } from "../src/count.js";
import { formulaAt } from "../src/formula.js";
import { outline } from "../src/outline.js";
import { facts, prose } from "../src/roles.js";

const STRANGE = ["\\section{", "\\label[", "\\documentclass[", "\\usepackage[a", "\\begin{verbatim}", "\\begin{equation}", "\\begin{frame}\n", "\\[", "\\(", "$", "{", "[", "/*", "\n", "x", "%"];
const READERS = { words, typstWords, prose, outline, facts: (t) => facts("a.tex", t), formulaAt: (t) => formulaAt(t, t.length / 2) };

for (const [name, read] of Object.entries(READERS))
  test(`no text takes ${name} for ever`, () => {
    for (const what of STRANGE) {
      const time = (n) => {
        const text = what.repeat(n / what.length + 1).slice(0, n);
        return Math.min(...[0, 1].map(() => {
          const began = performance.now();
          read(text);
          return performance.now() - began;
        }));
      };
      const [short, long] = [time(4000), time(128_000)];
      assert.ok(long < 250 || long < 100 * short, `${JSON.stringify(what)}: ${short} → ${long} ms`);
    }
  });

test("what is never closed is hidden, and comes back", () => {
  const text = `\\[ x \\]\n${"\\[ y\n".repeat(40)}`;
  assert.equal(calm(text).length, text.length);
  assert.ok(calm(text).startsWith("\\[ x \\]\n") && !calm(text).slice(8).includes("\\["));
  assert.equal(back(calm(text)), text);
  assert.equal(calm("\\[ y".repeat(5)), "\\[ y".repeat(5));
});

test("a file that defines more than fits into one call", () => {
  const found = index(["a.tex"], [["a.tex", Array.from({ length: 200_000 }, (_, i) => `\\label{l${i}}`).join("\n")]]);
  assert.equal(found.label.length, 200_000);
});
