import assert from "node:assert/strict";
import { test } from "node:test";
import { changes, merge, union } from "../src/merge.js";

test("the changes of both", () => {
  const base = "One line.\nAnother line with words.\nThe end.\n";
  assert.equal(merge(base, base.replace("One", "1"), base.replace("end", "END")), "1 line.\nAnother line with words.\nThe END.\n");
  assert.equal(merge(base, base.replace("with words", "with many words"), base.replace("Another", "A second")), "One line.\nA second line with many words.\nThe end.\n");
  assert.equal(merge("a b c\n", "a new b c\n", "a new b c\nmore\n"), "a new b c\nmore\n");
  assert.equal(merge("Text. ", "Text. Sent and typed on", "Text. Sent"), "Text. Sent and typed on");
  const said = merge("the red house\n", "the green house\n", "the blue house\n");
  assert.ok(said.includes("green") && said.includes("blue") && !said.includes("red"));
  const three = "First. Second. Third.\n";
  assert.equal(merge(three, "First. New. Second. Third.\n", "Second. Third.\n"), "New. Second. Third.\n");
  assert.equal(merge(three, "Second. Third.\n", "First. New. Second. Third.\n"), "New. Second. Third.\n");
  assert.equal(union("One. Two. Three.\n", "One. Three.\n"), "One. Two. Three.\n");
});
test("nothing is lost", () => {
  let seed = 11;
  const rnd = (n) => (seed = (seed * 48271) % 2147483647) % n;
  const edit = (text, marks) => marks.reduce((t, m) => ((i) => t.slice(0, i) + m + t.slice(i + [0, 0, 0, 3][rnd(4)]))(rnd(t.length + 1)), text);
  for (let n = 0; n < 400; n++) {
    const base = Array.from({ length: rnd(60) }, () => ["word", " ", "\n", "ä", ".", "other"][rnd(6)]).join("");
    const [mine, theirs] = [edit(base, ["〈1〉", "〈2〉"]), edit(base, ["〈3〉", "〈4〉"])];
    const both = merge(base, mine, theirs);
    for (const [m, of] of [["〈1〉", mine], ["〈2〉", mine], ["〈3〉", theirs], ["〈4〉", theirs]]) if (of.includes(m)) assert.ok(both.includes(m), JSON.stringify([base, mine, theirs, both]));
    let text = base;
    for (const [i, j, said] of changes(base, mine).reverse()) text = text.slice(0, i) + said + text.slice(j);
    assert.equal(text, mine);
  }
  const long = Array.from({ length: 20000 }, (_, i) => `Line ${i} of a long document.\n`).join("");
  const began = performance.now();
  const both = merge(long, long.replace("Line 77 ", "My line 77 "), long.replace("Line 19000 ", "Their line 19000 "));
  assert.ok(both.includes("My line 77 ") && both.includes("Their line 19000 ") && performance.now() - began < 3000);
});
