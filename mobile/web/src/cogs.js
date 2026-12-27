// Three meshed cogs, for while there is no PDF to look at yet. The desktop app's gui/cogs.py draws the same ones.
import { el } from "./dom.js";

const TEETH = [18, 14, 11];
const SPOKES = [6, 5, 4];
const TURN = 0.55; // radians a second, of the first
const SIZE = 6; // the diameter per tooth
// Where the second is from the first, and the third from the second. The first and the third must not touch: three cogs in a ring lock each other.
const ANGLES = [-38, 52].map((d) => (d * Math.PI) / 180);

/** How far each cog is turned, so that a tooth always meets a gap */
export function phases(first) {
  const out = [first];
  ANGLES.forEach((at, i) => {
    const [a, b] = [TEETH[i], TEETH[i + 1]];
    out.push(at + Math.PI + Math.PI / b - ((out[i] - at) * a) / b);
  });
  return out;
}
/** Their middles, with the first at 0, 0 */
export function centres(size = SIZE) {
  const at = [[0, 0]];
  ANGLES.forEach((angle, i) => {
    const d = (size * (TEETH[i] + TEETH[i + 1])) / 2;
    at.push([at[i][0] + d * Math.cos(angle), at[i][1] + d * Math.sin(angle)]);
  });
  return at;
}
/** One around 0, 0, with a tooth to the right */
function cog(teeth, size, spokes) {
  const r = (size * teeth) / 2;
  const [tip, root, step] = [r + 0.88 * size, r - 1.05 * size, (2 * Math.PI) / teeth];
  const at = (radius, angle) => `${(radius * Math.cos(angle)).toFixed(2)} ${(radius * Math.sin(angle)).toFixed(2)}`;
  const edge = [];
  for (let i = 0; i < teeth; i++) for (const [radius, off] of [[root, -0.29], [tip, -0.125], [tip, 0.125], [root, 0.29]]) edge.push(at(radius, (i + off) * step));
  const hub = 0.2 * r;
  const [inner, outer] = [0.36 * r, root - 0.16 * r];
  const holes = Array.from({ length: spokes }, (_, i) => { // between the spokes
    const [a, b] = [i / spokes + 0.025, (i + 1) / spokes - 0.025].map((x) => x * 2 * Math.PI);
    return `M${at(outer, a)}A${outer} ${outer} 0 0 1 ${at(outer, b)}L${at(inner, b)}A${inner} ${inner} 0 0 0 ${at(inner, a)}Z`;
  });
  return `M${edge.join("L")}ZM${hub} 0A${hub} ${hub} 0 1 0 ${-hub} 0A${hub} ${hub} 0 1 0 ${hub} 0Z${holes.join("")}`;
}

/** They turn for as long as they are in the page. */
export function cogs() {
  const at = centres();
  const far = TEETH.map((t) => (SIZE * t) / 2 + SIZE);
  const [left, top] = [0, 1].map((k) => Math.min(...at.map((c, i) => c[k] - far[i])));
  const [right, bottom] = [0, 1].map((k) => Math.max(...at.map((c, i) => c[k] + far[i])));
  const box = el("div", { className: "cogs" });
  box.innerHTML = `<svg viewBox="${[left, top, right - left, bottom - top].map((x) => x.toFixed(1)).join(" ")}" aria-hidden="true">${TEETH.map((t, i) => `<path fill-rule="evenodd" d="${cog(t, SIZE, SPOKES[i])}"/>`).join("")}</svg>`;
  const parts = [...box.querySelectorAll("path")];
  const turn = (angle) => phases(angle).forEach((a, i) => parts[i].setAttribute("transform", `translate(${at[i].map((x) => x.toFixed(2)).join(" ")}) rotate(${((a * 180) / Math.PI).toFixed(2)})`));
  turn(0);
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return box;
  let [angle, last] = [0, null];
  const step = (now) => {
    if (last !== null && !box.isConnected) return;
    angle += (TURN * Math.min(100, now - (last ?? now))) / 1000;
    last = now;
    turn(angle);
    requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
  return box;
}
