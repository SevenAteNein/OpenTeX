// Where each line of a Typst document is in its PDF: src/opentex/core/places.py in JavaScript, which explains it all.
// tests/marks.json is there for both: what one of them changes, the other has to follow.
const SP_PER_BP = 65781.76;
const APART = 24;
const [TEXT, START, BLOCK, HEADING, END] = [0, 1, 2, 3, 4];
const NAMES = ["at", "start", "at", "head", "end"];

export const HEAD =
  "#let opentex-at(n) = context [#metadata((n, text.size.pt()))<opentex-at>];" +
  "#let opentex-start(n) = [#h(0pt)#opentex-at(n)];" +
  "#let opentex-end(n) = [#opentex-at(n)#h(0pt)];" +
  '#let opentex-head(n) = metadata("opentex:" + str(n));\n';
export const TAIL = `
#let opentex-in(c) = if c.func() == metadata { if type(c.value) == str and c.value.starts-with("opentex:") { int(c.value.slice(8)) } } else if c.has("children") { c.children.map(opentex-in).find(v => v != none) }
#let opentex-place(e) = { let p = e.location().position(); (p.page, p.x.pt(), p.y.pt()) }
#context [#metadata((if type(page.width) == length { page.width.pt() } else { 0 }, page.columns, query(<opentex-at>).map(m => (..m.value, ..opentex-place(m))), query(heading).map(h => (opentex-in(h.body), 0, ..opentex-place(h))).filter(h => h.at(0) != none)))<opentex-map>]
`;
export const SELECTOR = "<opentex-map>";

const STATEMENT = /(let|set|show|import|include)(?![\p{L}\p{N}_-])/uy;
const CONTROL = /(if|for|while|context|return)(?![\p{L}\p{N}_-])/uy;
const SILENT = /^#(let|set|show|import|include|return|break|continue|pagebreak|colbreak|v|counter|state|metadata)(?![\p{L}\p{N}_-])/u;
const NAME = /[\p{L}_][\p{L}\p{N}_-]*/uy;
const ITEM = /^(?:[-+]|\d+\.)[ \t]+(?=\S)/;
const TITLE = /^=+[ \t]+(?=\S)/;
const TERM = /^\/[ \t]+(?=[^\s:])/;
const LINK = /https?:\/\/[^\s\][]*/y;
const STRING = /"(?:\\[^]|[^"\\])*"?/y;
const GOES_ON = /\s*(else(?![\p{L}\p{N}_])|[[{])/uy;
const from = (rx, text, at) => ((rx.lastIndex = at), rx.test(text) ? rx.lastIndex : 0); // where it ends

/** `dollars` gets the places where formulas begin and end, in turn. */
export function mark(text, file, marks, careful = false, dollars = []) {
  const out = [];
  const stack = [];
  const since = [];
  let blank = true;
  let writing = -1;
  let done = 0;
  let last = -APART;
  let line = 1;
  let i = 0;
  const n = text.length;
  const top = () => stack.at(-1);
  const put = (at, kind) => {
    out.push(`${text.slice(done, at)}#opentex-${NAMES[kind]}(${marks.length});`);
    marks.push({ file, line, kind });
    done = last = at;
  };
  const skip = (to) => {
    for (let k = i; k < to; k++) if (text[k] === "\n") line++;
    i = to;
  };
  const until = (sign, start) => ((k) => (k < 0 ? n : k + sign.length))(text.indexOf(sign, start));
  const enter = (bracket) => {
    stack.push(bracket);
    if (bracket === "[") {
      since.push(line);
      blank = true;
    }
    i++;
  };
  const leave = () => {
    if (stack.pop() === "[") blank = since.pop() !== line;
    i++;
  };
  const begin = () => {
    while (i < n && (text[i] === " " || text[i] === "\t")) i++;
    last = i;
    let rest = text.slice(i, i + 200).split("\n", 1)[0].trimEnd();
    if (!rest || rest.startsWith("//") || rest.startsWith("/*")) {
      blank ||= !rest;
      return;
    }
    if (rest[0] === "]" || rest[0] === "<") return;
    const allowed = !careful || !stack.length;
    let m = TITLE.exec(rest);
    if (m) {
      i += m[0].length;
      if (allowed && !careful) put(i, HEADING);
      blank = true;
      return;
    }
    while ((m = ITEM.exec(rest))) {
      i += m[0].length;
      blank = true;
      rest = rest.slice(m[0].length);
    }
    if ((m = TERM.exec(rest))) {
      i += m[0].length;
      if (allowed) {
        put(i, TEXT);
        writing = stack.length;
      }
      blank = false;
    } else if (rest[0] === "#" || rest[0] === "$" || rest.startsWith("```")) {
      if (allowed && !SILENT.test(rest)) put(i, blank ? BLOCK : TEXT);
      blank = true;
    } else {
      if (allowed) {
        put(i, blank ? START : TEXT);
        writing = stack.length;
      }
      blank = false;
    }
  };
  const finish = () => {
    while (stack.length && "#!?".includes(top())) stack.pop();
    if (writing === stack.length && (!stack.length || top() === "[") && i > last && /[\p{L}\p{N}.,;:!?)\]*_`$”“’]$/u.test(text.slice(Math.max(0, i - 2), i))) put(i, END);
    writing = -1;
  };

  begin();
  while (i < n) {
    const c = text[i];
    const two = text.slice(i, i + 2);
    const inside = top() ?? "[";
    let to;
    if (two === "//") {
      const k = text.indexOf("\n", i);
      i = k < 0 ? n : k;
    } else if (two === "/*") {
      let [depth, k] = [1, i + 2];
      while (k < n && depth) {
        const pair = text.slice(k, k + 2);
        depth += (pair === "/*") - (pair === "*/");
        k += pair === "/*" || pair === "*/" ? 2 : 1;
      }
      skip(k);
    } else if (c === "`" && inside !== "$") {
      let k = i;
      while (k < n && text[k] === "`") k++;
      skip(k - i === 2 ? k : until("`".repeat(k - i), k));
    } else if ((inside === "[" || inside === "$") && c === "\\") {
      skip(text[i + 1] === "\n" ? i + 1 : Math.min(n, i + 2));
    } else if (c === "\n") {
      finish();
      skip(i + 1);
      last = i - APART;
      if (!stack.length || top() === "[") begin();
    } else if (inside === "[") {
      if (c === "h" && (to = from(LINK, text, i))) {
        i = to;
        if (text[i] === "\n") writing = -1;
      }
      else if (c === "[") enter("[");
      else if (c === "]") leave();
      else if (c === "$") {
        stack.push("$");
        dollars.push(i++);
      } else if (c === "#") {
        i++;
        if (i < n && "({[".includes(text[i])) {
          stack.push("#");
          enter(text[i]);
        } else if (text[i] === '"') stack.push("#");
        else if ((to = from(STATEMENT, text, i))) {
          stack.push("!");
          i = to;
        } else if ((to = from(CONTROL, text, i))) {
          stack.push("?");
          i = to;
        } else if ((to = from(NAME, text, i))) {
          stack.push("#");
          i = to;
        }
      } else if (c === " " && i - last >= APART && !careful && /[\p{L}\p{N}]$/u.test(text.slice(Math.max(0, i - 2), i)) && /^\p{L}/u.test(text.slice(i + 1, i + 3))) {
        i++;
        put(i, TEXT);
      } else i++;
    } else if (inside === "$") {
      if (c === "$") {
        stack.pop();
        dollars.push(i++);
      } else if (c === '"') skip(from(STRING, text, i));
      else i++;
    } else if (inside === "#") {
      if (c === "." && (to = from(NAME, text, i + 1))) i = to;
      else if (c === "(" || c === "[") enter(c);
      else if (c === '"') {
        skip(from(STRING, text, i));
        stack.pop();
      } else {
        stack.pop();
        if (c === ";") i++;
      }
    } else if (c === '"') skip(from(STRING, text, i));
    else if (c === "(" || c === "[" || c === "{") {
      const compared = /(==|!=| in)$/.test(text.slice(Math.max(0, i - 4), i).trimEnd());
      enter(c);
      if (c === "[" && i - last >= APART && !careful && !compared) begin();
    } else if (c === "$") {
      stack.push("$");
      dollars.push(i++);
    } else if (c === ")" || c === "]" || c === "}") {
      while (stack.length && "!?".includes(top())) stack.pop();
      leave();
      if (c !== ")" && top() === "?" && !from(GOES_ON, text, i)) stack.pop();
    } else {
      if (c === ";" && (inside === "!" || inside === "?")) stack.pop();
      i++;
    }
  }
  finish();
  return HEAD + out.join("") + text.slice(done);
}

function inOrder(at, marks) {
  const pages = new Map();
  const first = new Map();
  const key = (row) => `${row[0]} ${Math.floor(row[4])}`;
  at.forEach((row, k) => {
    if (!pages.has(key(row))) pages.set(key(row), new Set());
    pages.get(key(row)).add(row[2]);
    if (!first.has(row[0])) first.set(row[0], k);
  });
  const kept = [];
  const later = new Set();
  const begins = new Map();
  for (let k = at.length - 1; k >= 0; k--) {
    const number = at[k][0];
    const file = marks[number].file;
    const listed = later.has(number) && (begins.get(file) ?? number) < number;
    if (!listed && pages.get(key(at[k])).size < 3) kept.push(at[k]);
    later.add(number);
    if (first.get(number) === k) begins.set(file, Math.min(begins.get(file) ?? number, number));
  }
  return kept.reverse();
}

export function synctex([width, columns, at, heads], marks, files) {
  const rows = [];
  for (const [number, size, page, x, y] of inOrder(at, marks)) {
    const m = marks[number];
    const before = rows.at(-1);
    const within = before && before.page === page && Math.abs(before.y - y) < 1;
    rows.push({ m, page, x, y: m.kind === BLOCK && !within ? y + 0.7 * size : y, size });
  }
  const boxes = new Map();
  const box = (page, m, x, to, y, size) => {
    if (to - x <= 0.5) return;
    if (!boxes.has(page)) boxes.set(page, []);
    const here = boxes.get(page);
    const b = here.at(-1);
    if (b && b[0] === m.file + 1 && b[1] === m.line && Math.abs(b[3] - y) < 1 && Math.abs(b[2] + b[4] - x) < 1) b[4] = to - b[2];
    else here.push([m.file + 1, m.line, x, y, to - x, 0.8 * size, 0.25 * size]);
  };
  const left = rows.reduce((a, r) => Math.min(a, r.x), rows[0]?.x ?? 0);
  const whole = Math.max(width - 2 * left, 100);
  const gap = columns > 1 ? 0.04 * whole : 0;
  const each = (whole - gap * (columns - 1)) / columns;
  const others = new Map();
  rows.forEach((a, k) => {
    const b = rows[k + 1];
    if (b && a.page === b.page && b.m.kind !== TEXT && b.y < a.y - 2 * a.size && b.x > left + 50) others.set(a.page, [...(others.get(a.page) ?? []), b.x]);
  });
  const pitch = new Map();
  rows.forEach((a, k) => {
    const b = rows[k + 1];
    if (b && a.page === b.page && a.m.line === b.m.line && (b.m.kind === TEXT || b.m.kind === END) && b.y - a.y > 0.9 * a.size) pitch.set(a.page, Math.min(pitch.get(a.page) ?? Infinity, b.y - a.y));
  });
  const column = (page, x) => {
    const k = Math.max(0, Math.min(columns - 1, Math.floor((x - left + gap / 2) / (each + gap))));
    let begin = left + k * (each + gap);
    let end = Math.max(begin + each, x + 2);
    for (const other of others.get(page) ?? [])
      if (x + 20 < other) end = Math.min(end, other - 5);
      else begin = Math.max(begin, other);
    return [Math.min(begin, x), end];
  };
  rows.forEach(({ m, page, x, y, size }, k) => {
    const after = rows[k + 1];
    if (m.kind === END || (after && after.page === page && Math.abs(after.x - x) < 0.5 && Math.abs(after.y - y) < 1)) return;
    if (after && after.page === page && Math.abs(after.y - y) < 1 && after.x > x) return box(page, m, x, after.x, y, size);
    box(page, m, x, column(page, x)[1], y, size);
    if (!after || (after.m.kind !== TEXT && after.m.kind !== END) || after.m.file !== m.file) return;
    const down = after.y - y;
    const lines = after.page === page && after.m.line === m.line && column(page, x)[0] === column(page, after.x)[0] ? Math.round(down / (pitch.get(page) ?? (down || 1))) : 0;
    for (let n = 1; lines < 5 && n < lines; n++) box(page, m, ...column(page, x), y + (down * n) / lines, size);
    box(after.page, m, column(after.page, after.x)[0], after.x, after.y, after.size);
  });
  const seen = new Set();
  for (const [number, , page, x, y] of heads)
    if (!seen.has(number)) {
      seen.add(number);
      box(page, marks[number], x, column(page, x)[1], y + 10, 14);
    }
  const sp = (points) => Math.round(points * SP_PER_BP);
  const out = ["SyncTeX Version:1", ...files.map((f, k) => `Input:${k + 1}:${f}`), "Magnification:1000", "Unit:1", "X Offset:0", "Y Offset:0", "Content:"];
  for (const page of [...boxes.keys()].sort((a, b) => a - b)) {
    out.push(`{${page}`);
    for (const [tag, number, x, y, w, h, d] of boxes.get(page)) out.push(`(${tag},${number}:${sp(x)},${sp(y)}:${sp(w)},${sp(h)},${sp(d)}`, ")");
    out.push(`}${page}`);
  }
  return [...out, "Postamble:", ""].join("\n");
}

/** `ask`: gives the marked files to Typst and returns what SELECTOR has → SyncTeX, or null: not known. */
export function places(sources, main, ask) {
  const typ = sources.filter((f) => f.path.endsWith(".typ") && !f.path.startsWith("@packages/"));
  for (const careful of [false, true]) {
    const marks = [];
    try {
      const marked = typ.map((f, k) => ({ path: f.path, contents: mark((typeof f.contents === "string" ? f.contents : new TextDecoder().decode(f.contents)).replace(/^\uFEFF/, ""), k, marks, careful) + (f.path === main ? TAIL : "") }));
      const found = ask(marked);
      if (found) return synctex(found, marks, typ.map((f) => f.path));
    } catch (e) {
      console.warn("Typst places", String(e?.message ?? e)); // a link less, not a document less
    }
  }
  return null;
}
