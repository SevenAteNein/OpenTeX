import assert from "node:assert/strict";
import { test } from "node:test";
import { place, shape } from "../src/tour.js";

const area = { x: 14, y: 14, w: 1152, h: 792 };
const card = [340, 160];
const apart = (a, b) => a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y;

test("the popover is in view, and not upon what it is about", () => {
  let seed = 5;
  const rnd = (n) => (seed = (seed * 48271) % 2147483647) % n;
  let beside = 0;
  for (let n = 0; n < 3000; n++) {
    const hole = { x: rnd(1000), y: rnd(700), w: 20 + rnd(500), h: 20 + rnd(500) };
    hole.w = Math.min(hole.w, 1180 - hole.x);
    hole.h = Math.min(hole.h, 820 - hole.y);
    const at = place(hole, card, area, ["below", "above", "left", "right"][rnd(4)]);
    const own = { x: at.x, y: at.y, w: card[0], h: card[1] };
    assert.ok(own.x >= area.x && own.y >= area.y && own.x + own.w <= area.x + area.w && own.y + own.h <= area.y + area.h);
    if (!at.side) continue;
    beside++;
    assert.ok(apart(own, hole), JSON.stringify([hole, at]));
    assert.ok(!/NaN|undefined/.test(shape(at, card)) && shape(at, card).includes(`${at.tip[0]} ${at.tip[1]}`));
  }
  assert.ok(beside > 2500);
});
test("the side that is asked for, a long point, and the middle", () => {
  const hole = { x: 500, y: 300, w: 100, h: 40 };
  assert.deepEqual(place(hole, card, area, "right"), { x: 664, y: 240, side: "right", tip: [604, 320] });
  assert.equal(place(hole, card, area).y, 300 + 40 + 64);
  assert.equal(place(hole, card, { ...area, h: 420 }, "below").side, "above"); // half of the screen is a keyboard: there is no room below
  assert.equal(place(null, card, area).side, "");
  assert.equal(shape(place(null, card, area), card).match(/Q/g).length, 4);
});
