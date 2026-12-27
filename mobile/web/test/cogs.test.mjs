import assert from "node:assert/strict";
import test from "node:test";
import { centres, phases } from "../src/cogs.js";
import { copyOf } from "../src/project.js";

test("a tooth of one cog always meets a gap of the next", () => {
  const teeth = [18, 14, 11];
  const at = centres();
  for (const first of [0, 0.1, 1, 7.3]) {
    const turned = phases(first);
    for (const i of [0, 1]) {
      const way = Math.atan2(at[i + 1][1] - at[i][1], at[i + 1][0] - at[i][0]);
      // how far the place where they meet is from the tooth before it: together, that is half a tooth
      const share = (k, angle) => (((angle - turned[k]) * teeth[k]) / (2 * Math.PI)) % 1;
      const sum = share(i, way) + share(i + 1, way + Math.PI);
      assert.ok(Math.abs(Math.abs(sum - Math.round(sum)) - 0.5) < 1e-9, `${first}: ${sum}`);
    }
  }
});

test("the name of a copy", () => {
  assert.equal(copyOf("main.tex", ["main.tex"]), "main-copy.tex");
  assert.equal(copyOf("a/main.tex", ["a/main.tex", "a/main-copy.tex"]), "a/main-copy-2.tex");
  assert.equal(copyOf("main-copy.tex", ["main.tex", "main-copy.tex"]), "main-copy-2.tex");
  assert.equal(copyOf("a.b/Makefile", ["a.b/Makefile"]), "a.b/Makefile-copy");
  assert.equal(copyOf(".latexmkrc", []), ".latexmkrc-copy");
  assert.equal(copyOf("Main.tex", ["Main.tex", "MAIN-copy.tex"]), "Main-copy-2.tex"); // iPadOS takes them for the same
});
