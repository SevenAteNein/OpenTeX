// From a line of the source to its place in the PDF, and back. The desktop app's core/synctex.py explains the format.
import { gunzipSync, strFromU8 } from "fflate";

const SP_PER_BP = 65781.76;
const KINDS = { "[": "vbox", "(": "hbox", v: "vbox", h: "hbox", r: "rule", k: "point", g: "point", $: "point", x: "point" };
const TO_SP = { sp: 1, pt: 65536, bp: SP_PER_BP, in: 72.27 * 65536, cm: (72.27 * 65536) / 2.54, mm: (72.27 * 65536) / 25.4 };
const dimension = (text) => {
  const [, n, unit] = /^\s*([+-]?[\d.]+)\s*([a-z]{2})?/i.exec(text) ?? [, 0, "sp"];
  return Number(n) * (TO_SP[(unit ?? "sp").toLowerCase()] ?? 1);
};
const plain = (path) => path.replace(/\\/g, "/").replace(/\/(\.\/)+/g, "/").replace(/^\.\//, "").replace(/\.tex$/i, "");

export function parse(data) {
  const text = strFromU8(data[0] === 0x1f && data[1] === 0x8b ? gunzipSync(data) : data);
  const inputs = new Map();
  const about = { Magnification: 1000, Unit: 1, "X Offset": 0, "Y Offset": 0 };
  const lines = [];
  let content = false;
  let page = 0;
  let form = 0; // inside a form, positions are its own
  let open = [];
  for (const line of text.split("\n")) {
    if (line.startsWith("Input:")) {
      const [, tag, path] = /^Input:(\d+):(.*)$/.exec(line) ?? [];
      if (tag) inputs.set(Number(tag), plain(path));
    } else if (!content) {
      const [key, value] = line.split(/:(.*)/s);
      if (key === "Content") content = true;
      else if (key in about) about[key] = key.endsWith("Offset") ? dimension(value) : Number(value) || about[key];
    } else if (line[0] === "{") [page, open, form] = [Number(line.slice(1)), [], 0];
    else if (line[0] === "}") page = 0;
    else if (line[0] === "<") form++;
    else if (line[0] === ">") form = Math.max(0, form - 1);
    else if (line[0] === "]" || line[0] === ")") open.pop();
    else if (line[0] in KINDS) {
      const m = /^.(\d+),(\d+)(?:,-?\d+)?:(-?\d+),(-?\d+)(?::(-?\d+)(?:,(-?\d+),(-?\d+))?)?/.exec(line);
      const kind = KINDS[line[0]];
      const inside = open.findLast((b) => b);
      const box = m && page && !form ? { kind, page, tag: Number(m[1]), line: Number(m[2]), x: Number(m[3]), y: Number(m[4]), w: Number(m[5] ?? 0), h: Number(m[6] ?? 0), d: Number(m[7] ?? 0), inside } : null;
      if (box) lines.push(box);
      if (line[0] === "[" || line[0] === "(") open.push(box);
    }
  }
  return { inputs, lines, factor: (about.Unit / SP_PER_BP) * (about.Magnification / 1000), x: about["X Offset"] / SP_PER_BP, y: about["Y Offset"] / SP_PER_BP };
}

/** Where `line` of `file` is: { page, x, y, width, height } in points from the page's top left; the nearest line if it has no place. */
export function find(data, file, line) {
  const name = plain(file);
  const tags = new Set([...data.inputs].filter(([, p]) => p === name || p.endsWith("/" + name)).map(([t]) => t));
  let best = null;
  for (const b of data.lines) {
    if (!tags.has(b.tag) || b.kind === "vbox") continue;
    const box = b.kind === "point" ? b.inside : b;
    if (!box || box.kind === "vbox" || !(box.w || box.h)) continue;
    const far = Math.abs(b.line - line) + (b.line < line ? 0.5 : 0);
    if (!best || far < best.far || (far === best.far && (box.page < best.box.page || (box.page === best.box.page && box.y - box.h < best.box.y - best.box.h)))) best = { far, box };
  }
  if (!best) return null;
  let { box } = best;
  while (box.inside?.kind === "hbox") box = box.inside; // the whole line, not a word of it
  const f = data.factor;
  return { page: box.page, x: box.x * f + data.x, y: (box.y - box.h) * f + data.y, width: Math.abs(box.w) * f, height: (box.h + box.d) * f };
}

/** The source of a place on a page, in points from its top left: { file, line } or null. `names`: the project's files */
export function source(data, page, x, y, names) {
  const f = data.factor;
  const placed = (b) => { // in the desktop app's order: rounding decides between boxes of one size
    const [x, y] = [b.x * f + data.x, b.y * f + data.y];
    if (b.kind === "point") return { ...b, of: b, x, y, w: 0, h: 0 };
    const [w, h] = [b.w * f, b.h * f];
    return { ...b, of: b, x: w < 0 ? x + w : x, y: y - h, w: Math.abs(w), h: Math.max(0, h + b.d * f) };
  };
  const here = data.lines.filter((b) => b.page === page).map(placed);
  const boxes = here.filter((b) => b.kind !== "point");
  const points = here.filter((b) => b.kind === "point");
  const near = 0.5;
  let hit = null;
  for (const b of boxes) if (b.kind === "hbox" && x >= b.x - near && x <= b.x + b.w + near && y >= b.y - near && y <= b.y + b.h + near && (!hit || b.w * b.h < hit.w * hit.h)) hit = b;
  let best = null;
  if (hit) {
    // Within a line: what begins last before that place, else what comes first
    const inside = [...points, ...boxes].filter((b) => b.inside === hit.of);
    for (const b of inside) if (b.x <= x + near && (!best || b.x > best.x)) best = b;
    if (!best) for (const b of inside) if (!best || b.x < best.x) best = b;
    best ??= hit;
  } else {
    const apart = (b) => Math.max(b.x - x, 0, x - b.x - b.w) ** 2 + Math.max(b.y - y, 0, y - b.y - b.h) ** 2;
    const closest = (some) => some.reduce((a, b) => (!a || apart(b) < apart(a) ? b : a), null);
    best = closest([...boxes.filter((b) => b.kind !== "vbox"), ...points]) ?? closest(boxes);
  }
  const path = best && data.inputs.get(best.tag);
  if (!path) return null;
  const file = names.filter((n) => path === plain(n) || path.endsWith("/" + plain(n))).sort((a, b) => b.length - a.length)[0];
  return file ? { file, line: best.line } : null;
}
