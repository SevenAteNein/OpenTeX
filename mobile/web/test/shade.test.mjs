import assert from "node:assert/strict";
import test from "node:test";
import { much } from "../src/shade.js";

test("shadows are where a text goes on", () => {
  const at = (scrollTop, scrollHeight = 1000) => much({ scrollTop, scrollHeight, clientHeight: 400 });
  assert.deepEqual(at(0), [0, 1]); // the top
  assert.deepEqual(at(300), [1, 1]);
  assert.deepEqual(at(600), [1, 0]); // the end
  assert.deepEqual(at(599.6), [1, 0]);
  assert.deepEqual(at(20), [0.5, 1]);
  assert.deepEqual(at(0, 400), [0, 0]); // all of it is in sight
  assert.deepEqual(at(-80), [0, 1]); // pulled beyond the ends
  assert.deepEqual(at(680), [1, 0]);
});
