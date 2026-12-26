// A formula that is being written, without its looks: the cursor, the selection, and what the keys do. As the desktop
// app's Canvas in gui/formula.py. Where something is on the screen is told by `places`: () => [{ row, rect, stops }].
import * as F from "./formula.js";
import * as T from "./formula-typst.js";

const TEMPLATES = { n: "\\sqrt[]{}", s: "\\sum_{}^{}", p: "\\prod_{}^{}", m: "\\begin{pmatrix}&\\\\&\\end{pmatrix}", i: "\\int_{}^{}" };
const SHORT = { f: "\\frac{}{}", r: "\\sqrt{}", 9: "\\left(\\right)", "(": "\\left(\\right)", "[": "\\left[\\right]", "{": "\\left\\{\\right\\}", i: "\\int", "/": "\\tfrac{}{}" };
const NAMES = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi pi rho sigma tau upsilon phi chi psi omega".split(" ");
const GREEK = Object.fromEntries([..."abgdezhqiklmnxprstufcyw"].map((c, i) => [c, NAMES[i]]));
const nearestStop = (r, stops, x) => {
  let best = 0;
  for (let k = 1; k <= r.length; k++) if (Math.abs(stops[k] - x) < Math.abs(stops[best] - x)) best = k;
  return best;
};

/** The first empty slot, also of what is within a piece */
function firstEmpty(nodes) {
  for (const s of nodes.flatMap((n) => n.slots)) {
    const found = s.length ? firstEmpty(s) : s;
    if (found) return found;
  }
  return null;
}
export class Formula {
  constructor(changed = () => {}, moved = () => {}, typst = false) {
    Object.assign(this, { changed, moved, typst, places: () => [], anchor: null, pending: "", prefix: "", past: [], future: [] });
    this.root = F.row();
    this.at = [this.root, 0];
  }
  set(root, keep = false) {
    if (keep) this.remember();
    Object.assign(this, { root, at: [root, root.length], anchor: null, pending: "" });
  }
  remember() {
    this.past.push(this.snapshot());
    if (this.past.length > 200) this.past.shift();
    this.future = [];
  }
  snapshot() {
    return structuredClone({ root: this.root, at: this.at });
  }
  undo() {
    this.swap(this.past, this.future);
  }
  redo() {
    this.swap(this.future, this.past);
  }
  swap(from, to) {
    if (!from.length) return;
    to.push(this.snapshot());
    Object.assign(this, from.pop(), { anchor: null, pending: "" });
    this.changed();
  }

  // moving
  go(at, anchor = null) {
    this.at = at;
    this.anchor = anchor;
    this.moved();
  }
  /** The innermost row at a point, else the closest one */
  nearest(x, y) {
    let best = [this.root, this.root.length];
    let far = null;
    for (const { row, rect, stops } of this.places()) {
      const away = Math.max(rect.left - x, 0, x - rect.right) + Math.max(rect.top - y, 0, y - rect.bottom);
      const area = rect.width * rect.height;
      if (far && (away > far[0] || (away === far[0] && area >= far[1]))) continue;
      far = [away, area];
      best = [row, nearestStop(row, stops, x)];
    }
    return best;
  }
  /** A finger or the mouse goes along the row that it began in. */
  drag(x) {
    const [row, i] = this.at;
    const place = this.places().find((p) => p.row === row);
    if (place && row.length) this.go([row, nearestStop(row, place.stops, x)], this.anchor ?? i);
  }
  step(way) {
    const [row, i] = this.at;
    const beside = row[way > 0 ? i : i - 1];
    if (this.anchor !== null && this.anchor !== i) return this.go([row, way > 0 ? Math.max(i, this.anchor) : Math.min(i, this.anchor)]);
    if (beside) {
      if (!beside.slots.length) return this.go([row, i + way]);
      const slot = beside.slots.at(way > 0 ? 0 : -1);
      return this.go([slot, way > 0 ? 0 : slot.length]);
    }
    const node = row.owner;
    if (!node) return this.go(this.at);
    const next = node.slots[node.slots.indexOf(row) + way];
    this.go(next ? [next, way > 0 ? 0 : next.length] : [node.row, node.row.indexOf(node) + (way > 0 ? 1 : 0)]);
  }
  select(way) {
    const [row, i] = this.at;
    this.go([row, Math.max(0, Math.min(row.length, i + way))], this.anchor ?? i);
  }
  selectAll() {
    this.go([this.at[0], this.at[0].length], 0);
  }
  /** Up or down: to the row there whose place is the nearest */
  rise(way) {
    const all = this.places();
    const [row, i] = this.at;
    const here = all.find((p) => p.row === row);
    if (!here) return;
    const around = new Set();
    for (let r = row; r.owner; ) around.add((r = r.owner.row));
    const middle = (p) => p.rect.top + p.rect.height / 2;
    const x = here.stops[i];
    const far = (p) => Math.abs(middle(p) - middle(here)) + 2 * Math.max(p.rect.left - x, 0, x - p.rect.right);
    const beyond = all.filter((p) => p.row !== row && !around.has(p.row) && (middle(p) - middle(here)) * way > 2).sort((a, b) => far(a) - far(b));
    if (beyond.length) this.go([beyond[0].row, nearestStop(beyond[0].row, beyond[0].stops, x)]);
  }
  rows() {
    const all = [];
    const walk = (r) => (all.push(r), r.forEach((n) => n.slots.forEach(walk)));
    walk(this.root);
    return all;
  }
  /** Tab: to the next place that is still empty, else out of this one */
  nextEmpty(way = 1) {
    const all = this.rows();
    const i = all.indexOf(this.at[0]);
    const order = way > 0 ? [...all.slice(i + 1), ...all.slice(0, i)] : [...all.slice(0, i).reverse(), ...all.slice(i + 1).reverse()];
    const empty = order.find((r) => !r.length && r !== this.root);
    if (empty) this.go([empty, 0]);
    else this.leave();
  }
  leave() {
    const node = this.at[0].owner;
    if (node) this.go([node.row, node.row.indexOf(node) + 1]);
  }

  // editing
  get selection() {
    const i = this.at[1];
    return this.anchor === null ? [i, i] : [Math.min(i, this.anchor), Math.max(i, this.anchor)];
  }
  cutOut() {
    const [a, b] = this.selection;
    const taken = this.at[0].splice(a, b - a);
    this.at = [this.at[0], a];
    this.anchor = null;
    return taken;
  }
  /** Put pieces at the cursor. What is selected goes into the first empty slot of a structure. */
  insert(nodes) {
    this.remember();
    const taken = this.cutOut();
    const [row, i] = this.at;
    const hollow = () => firstEmpty(nodes);
    if (taken.length && hollow()) F.put(hollow(), 0, taken);
    const end = F.put(row, i, nodes);
    this.at = hollow() ? [hollow(), 0] : [row, end];
    this.changed();
  }
  insertTex(tex) {
    if (tex === "^{}" || tex === "_{}") return this.script(tex[0]), true;
    const some = F.tryParse(tex);
    if (some) this.insert([...some]);
    return !!some;
  }
  /** A subscript or superscript of what is before the cursor. An existing one is opened. */
  script(which) {
    const [a, b] = this.selection;
    if (a !== b) {
      this.remember();
      const taken = this.cutOut();
      this.at = [this.at[0], F.put(...this.at, taken.length === 1 ? taken : [F.node("group", "", [taken])])];
    }
    const [row, i] = this.at;
    const last = [row[i], row[i - 1]].find((n) => n?.kind === "script");
    if (!last) return this.insert([F.node("script", which, [[]])]);
    if (!last.tex.includes(which)) {
      this.remember();
      F.addScript(last, which, F.row());
    }
    const slot = last.slots[last.tex.indexOf(which)];
    this.at = [slot, slot.length];
    this.changed();
  }
  backspace() {
    const [row, i] = this.at;
    const [a, b] = this.selection;
    const node = row.owner;
    const full = (n) => n.slots.some((s) => s.length);
    if (a !== b) {
      this.remember();
      this.cutOut();
    } else if (i > 0) {
      if (full(row[i - 1])) return this.go(this.at, i - 1); // first show what would go
      this.remember();
      row.splice(i - 1, 1);
      this.at = [row, i - 1];
    } else if (!node) return;
    else if (full(node)) {
      if (node.slots.length > 1 || !["group", "accent", "style", "sqrt", "fence", "script"].includes(node.kind)) return this.step(-1);
      this.remember(); // only the outside goes
      const k = node.row.indexOf(node);
      node.row.splice(k, 1);
      F.put(node.row, k, [...row]);
      this.at = [node.row, k];
    } else {
      this.remember();
      const k = node.row.indexOf(node);
      node.row.splice(k, 1);
      this.at = [node.row, k];
    }
    this.changed();
  }
  delete() {
    const [a, b] = this.selection;
    const [row, i] = this.at;
    if (a === b) {
      if (i >= row.length) return;
      this.anchor = i;
      this.at = [row, i + 1];
      if (row[i].slots.some((s) => s.length)) return this.moved();
    }
    this.backspace();
  }
  /** The matrix that the cursor is in, and which of its cells */
  matrix() {
    for (let r = this.at[0]; r.owner; r = r.owner.row) if (r.owner.kind === "matrix") return [r.owner, r.owner.slots.indexOf(r)];
    return null;
  }
  /** Add or remove a line or a column of the matrix that the cursor is in. */
  grid(what) {
    const [node, k] = this.matrix() ?? [];
    if (!node) return;
    const cells = [];
    for (let i = 0; i < node.slots.length; i += node.cols) cells.push(node.slots.slice(i, i + node.cols));
    let [line, col] = [Math.floor(k / node.cols), k % node.cols];
    if ((what === "-row" && cells.length < 2) || (what === "-col" && node.cols < 2)) return;
    this.remember();
    if (what === "+row") cells.splice(++line, 0, Array.from({ length: node.cols }, () => F.row()));
    else if (what === "+col") {
      col++;
      for (const r of cells) r.splice(col, 0, F.row());
      node.cols++;
    } else if (what === "-row") {
      cells.splice(line, 1);
      line = Math.min(line, cells.length - 1);
    } else {
      for (const r of cells) r.splice(col, 1);
      col = Math.min(col, --node.cols - 1);
    }
    node.slots = cells.flat();
    for (const s of node.slots) s.owner = node;
    this.at = [cells[line][col], 0];
    this.anchor = null;
    this.changed();
  }

  // typing
  /** End the command that is being typed. */
  commit() {
    const word = this.pending;
    this.pending = "";
    if (word === "\\") return this.insert([F.node("sym", "\\backslash")]);
    if (!word) return;
    const holes = F.FRACTIONS.has(word) || F.STACKS.has(word) ? 2 : word === "\\sqrt" || word in F.ACCENTS || F.STYLES.has(word) ? 1 : 0;
    if (F.TEXTS.has(word)) this.insert([F.node("text", word, [[]])]);
    else if (Object.hasOwn(F.MATRICES, word.slice(1))) this.insert([F.node("matrix", word.slice(1), [[], [], [], []], 2)]);
    else this.insertTex(word + "{}".repeat(holes));
  }
  type(text) {
    for (const c of text) this.typeOne(c);
  }
  typeOne(c) {
    if (this.pending) {
      if (/[A-Za-z]/.test(c)) {
        this.pending += c;
        return this.moved();
      }
      if (this.pending === "\\" && ",:;!{}|%&#_$ ".includes(c)) {
        this.pending = "";
        return void this.insertTex("\\" + c);
      }
      this.commit();
      if (c === " ") return;
    }
    if (this.at[0].owner?.kind === "text") {
      if (!"\\{}$%&#_^~".includes(c)) this.insert([F.node("sym", c)]);
    } else if (c === "\\") {
      this.pending = "\\";
      this.moved();
    } else if (c === "^" || c === "_") this.script(c);
    else if (c === " ") this.named() || this.leave();
    else if ("{}%#&$".includes(c)) this.insert([F.node("sym", "\\" + c)]);
    else if (c === "~") this.insert([F.node("sym", "\\sim")]);
    else if (!/\s/.test(c)) {
      this.insert([F.node("sym", { "‘": "'", "’": "'", "−": "-", "–": "-" }[c] ?? c)]); // a tablet's keyboard is fond of these
      if (/\p{L}/u.test(c)) this.functions();
    }
  }
  /** “sin” is typed as three letters and meant as one word. */
  functions() {
    const [row, i] = this.at;
    if (row.owner?.kind === "style") return;
    const letters = (n) => n.kind === "sym" && (/^\p{L}+$/u.test(n.tex) || F.FUNCTIONS.has(n.tex.slice(1)));
    let start = i;
    while (start > 0 && i - start < 7 && letters(row[start - 1])) start--;
    for (let a = start; a < i - 1; a++) {
      const word = row.slice(a, i).map((n) => n.tex.replace(/^\\/, "")).join("");
      if (!F.FUNCTIONS.has(word)) continue;
      row.splice(a, i - a);
      this.at = [row, F.put(row, a, [F.node("sym", "\\" + word)])];
      return this.changed();
    }
  }
  /** In Typst, “alpha” and a space are the letter. */
  named() {
    const [row, i] = this.at;
    if (!this.typst || row.owner?.kind === "style") return false;
    let start = i;
    while (start > 0 && row[start - 1].kind === "sym" && /^[A-Za-z.]$/.test(row[start - 1].tex)) start--;
    for (let a = start; a < i - 1; a++) {
      const tex = T.toSymbol(row.slice(a, i).map((n) => n.tex).join(""));
      if (!tex) continue;
      row.splice(a, i - a);
      this.at = [row, F.put(row, a, [F.node("sym", tex)])];
      this.changed();
      return true;
    }
    return false;
  }
  /** Backspace on a keyboard: a command that is being typed goes letter by letter. */
  rub() {
    if (!this.pending) return this.backspace();
    this.pending = this.pending.slice(0, -1);
    this.moved();
  }
  /** A key of a real keyboard. Returns whether it meant something: letters are left to `type`. */
  key({ key, ctrl, shift }) {
    if (["Shift", "Control", "Meta", "Alt", "AltGraph", "CapsLock"].includes(key)) return false;
    const prefix = this.prefix;
    this.prefix = "";
    const low = key.toLowerCase();
    if (prefix === "g" && GREEK[low]) {
      const big = `\\${GREEK[low][0].toUpperCase()}${GREEK[low].slice(1)}`;
      return this.insertTex(shift && F.isSymbol(big) ? big : `\\${GREEK[low]}`);
    }
    if (prefix === "t" && TEMPLATES[low]) return this.insertTex(TEMPLATES[low]);
    if (ctrl) {
      const does = {
        z: () => (shift ? this.redo() : this.undo()), y: () => this.redo(), a: () => this.selectAll(),
        g: () => (this.prefix = "g"), t: () => (this.prefix = "t"),
        h: () => this.script("^"), l: () => this.script("_"), j: () => this.insert([F.node("script", "_^", [[], []])]),
      }[low];
      if (!does && !SHORT[low]) return false;
      this.commit();
      if (does) does();
      else this.insertTex(SHORT[low]);
      return true;
    }
    if (key === "Enter") {
      if (this.pending) this.commit();
      else this.grid("+row");
      return true;
    }
    if (key === "Escape" && this.pending) {
      this.pending = "";
      this.moved();
      return true;
    }
    if (key === "Backspace") return this.rub(), true;
    const move = {
      ArrowLeft: () => (shift ? this.select(-1) : this.step(-1)), ArrowRight: () => (shift ? this.select(1) : this.step(1)),
      ArrowUp: () => this.rise(-1), ArrowDown: () => this.rise(1), Tab: () => this.nextEmpty(shift ? -1 : 1), Delete: () => this.delete(),
      Home: () => this.go([this.at[0], 0]), End: () => this.go([this.at[0], this.at[0].length]),
    }[key];
    if (!move) return false;
    this.commit();
    move();
    return true;
  }
  /** The source of what is selected */
  copy() {
    const [a, b] = this.selection;
    return (this.typst ? T : F).toTex(this.at[0].slice(a, b));
  }
  paste(text) {
    text = text.trim();
    const typst = this.typst && !/\\[A-Za-z]{2}|\\[([]/.test(text); // TeX is understood in a Typst file too
    const found = (typst ? T : F).formulaAt(text, 0);
    if (found?.start === 0 && found.end === text.length) text = found.body.trim();
    const some = typst && text && T.tryParse(text);
    if (some) this.insert([...some]);
    else if (text && !this.insertTex(text)) this.type(text);
  }
}
