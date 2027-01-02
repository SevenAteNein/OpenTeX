import assert from "node:assert/strict";
import { test } from "node:test";
import { address, errors, kinds, note, scrub } from "../src/report.js";

test("a report says nothing about who somebody is", () => {
  const said = scrub("Grace opened Secret plan/diary.tex from opentex://k@r.example/code at 192.168.1.20, mail g@navy.mil, https://box.tail1.ts.net/x", ["Grace", "Secret plan", "diary", "ab"]);
  for (const x of ["Grace", "Secret", "diary", "code", "192", "navy", "tail1"]) assert.ok(!said.includes(x), said);
  assert.ok(said.includes(".tex"));
  assert.equal(kinds(["a.tex", "b.TEX", "c.png", "Makefile"]), "2 × .tex, 1 × .png, 1 × without an ending");
  const [page, whole] = address("x", "😀".repeat(3000));
  assert.ok(!whole && page.length <= 7000 && new URL(page).searchParams.get("body").endsWith("paste it here.)"));
  note(new Error("one"));
  note(new Error("two"));
  assert.ok(errors().includes("one") && errors().includes("two"));
});
