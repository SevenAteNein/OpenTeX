// From a line of the source to its place in the PDF. The desktop app's core/synctex.py explains the format.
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
    else if (line[0] === ">") form--;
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
