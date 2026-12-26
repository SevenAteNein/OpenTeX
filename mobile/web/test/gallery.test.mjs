import assert from "node:assert/strict";
import { test } from "node:test";
import { chosen, engineOf, kinds, others } from "../src/gallery.js";

const known = {
  categories: [{ id: "basic", label: "Basic" }, { id: "academic", label: "Academic" }, { id: "journal", label: "Journals", parent: "academic" }, { id: "empty", label: "Empty" }],
  templates: [
    { id: "blank", category: "basic", name: "Blank document", description: "To start from", engine: "pdflatex", tags: ["minimal"] },
    { id: "typst", category: "basic", name: "Blank Typst document", description: "", engine: "pdflatex", format: "typst" },
    { id: "ams", category: "journal", name: "AMS journals", description: "For mathematics", engine: "pdflatex", tags: ["paper"] },
  ],
};

test("the kinds of templates, and what is in them", () => {
  const all = kinds(known);
  assert.deepEqual(all.map((k) => k.id), ["basic", "academic", "journal"]); // academic: for the journals within it
  const ids = (kind, words) => chosen(known.templates, kind, words).map((t) => t.id);
  assert.deepEqual(ids(null, ""), ["blank", "typst", "ams"]);
  assert.deepEqual(ids(all[1], ""), ["ams"]);
  assert.deepEqual(ids(null, "blank document"), ["blank", "typst"]);
  assert.deepEqual(ids(null, "Paper math"), ["ams"]);
  assert.deepEqual(ids(all[0], "paper"), []);
  assert.deepEqual(known.templates.map(engineOf), ["pdflatex", "Typst", "pdflatex"]);
});

test("a template is only offered in the other format", () => {
  assert.deepEqual(others({ format: "typst" }), [["latex", "LaTeX"]]);
  assert.deepEqual(others({ format: "latex" }), [["typst", "Typst"]]);
  assert.deepEqual(others({}), [["typst", "Typst"]]);
});
