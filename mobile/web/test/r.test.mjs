import assert from "node:assert/strict";
import { test } from "node:test";
import { StringStream } from "@codemirror/language";
import { latex } from "../src/knitr-mode.js";
import { asTex, hasR } from "../src/r.js";
import { free } from "../src/project.js";
import { allow, mayRun } from "../src/settings.js";

test("which files have R code", () => {
  assert.ok(hasR("a/main.Rnw", ""));
  assert.ok(hasR("main.tex", "x\n  <<plot, fig.height=3>>=\nplot(1)\n@"));
  assert.ok(!hasR("main.tex", "\\verb|<<a>>| and a <<b>>"));
  assert.ok(!hasR("notes.md", "<<a>>="));
  assert.equal(asTex("a/main.Rnw"), "a/main.tex");
});

test("permission to run code does not pass on to another project of the same name", async () => {
  globalThis.document ??= { documentElement: { dataset: {}, style: { setProperty() {}, removeProperty() {} } }, body: { style: { setProperty() {} } } };
  allow("Paper", true);
  assert.ok(mayRun("Paper"));
  assert.equal(await free("Paper"), "Paper"); // the old one was deleted
  assert.ok(!mayRun("Paper"));
});

test("a $ in R code does not begin a formula", () => {
  const look = (lines) => {
    const state = latex.startState();
    return lines.map((line) => {
      const s = new StringStream(line, 4, 2);
      const kinds = [];
      while (!s.eol()) {
        s.start = s.pos;
        kinds.push(latex.token(s, state));
        assert.ok(s.pos > s.start);
      }
      return kinds.join(" ");
    });
  };
  const text = ["The \\emph{mean} is one."];
  assert.deepEqual(look(["<<a>>=", 'fit$r # it is "x"', "@", ...text]).at(-1), look(text)[0]);
});
