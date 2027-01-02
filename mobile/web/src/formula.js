// Formulas as something to edit piece by piece, read from TeX and written back as TeX: the desktop app's
// core/formula.py, for LaTeX. A row is an array of the pieces that stand beside each other; its `owner` is the piece
// that it is a slot of. A piece is { kind, tex, slots: rows, cols, row }. What is not known here stays as it was
// written ("raw"), so that no formula loses anything by being opened.
import data from "../../../src/opentex/data/latex_data.json" with { type: "json" };
import { back, calm } from "./calm.js";

export const GROUPS = data.symbols;
export class FormulaError extends Error {}
class Unsure extends Error {} // TeX that would change if it were taken apart

export function row(items = []) {
  const r = [];
  r.owner = null;
  put(r, 0, items);
  return r;
}
/** Insert pieces; returns where they end. */
export function put(r, at, items) {
  for (const n of items) n.row = r;
  r.splice(at, 0, ...items);
  return at + items.length;
}
export function node(kind, tex = "", slots = [], cols = 1) {
  const n = { kind, tex, cols, row: null, slots: slots.map((s) => ("owner" in s ? s : row(s))) };
  for (const s of n.slots) s.owner = n;
  return n;
}

const words = (s) => s.split(" ");
export const FRACTIONS = new Set(words("\\frac \\dfrac \\tfrac \\cfrac \\binom \\dbinom \\tbinom"));
export const STACKS = new Set(words("\\overset \\underset \\stackrel"));
export const ACCENTS = {
  "\\hat": "ˆ", "\\widehat": "ˆ", "\\bar": "¯", "\\overline": "line", "\\vec": "→", "\\overrightarrow": "→", "\\overleftarrow": "←",
  "\\dot": "˙", "\\ddot": "¨", "\\dddot": "…", "\\tilde": "˜", "\\widetilde": "˜", "\\check": "ˇ", "\\breve": "˘", "\\acute": "´",
  "\\grave": "`", "\\mathring": "˚", "\\overbrace": "brace", "\\underline": "under", "\\underbrace": "underbrace",
};
export const STYLES = new Set(words("\\mathbf \\boldsymbol \\mathrm \\mathit \\mathsf \\mathtt \\mathbb \\mathcal \\mathfrak \\mathscr \\operatorname \\operatorname* \\bm"));
export const TEXTS = new Set(words("\\text \\textrm \\mbox \\hbox \\textbf \\textit"));
export const MATRICES = {
  matrix: ["", ""], pmatrix: ["(", ")"], bmatrix: ["[", "]"], Bmatrix: ["\\{", "\\}"], vmatrix: ["|", "|"], Vmatrix: ["\\|", "\\|"],
  smallmatrix: ["", ""], cases: ["\\{", ""], aligned: ["", ""], gathered: ["", ""], split: ["", ""],
};
export const FUNCTIONS = new Set(words("arccos arcsin arctan arg cos cosh cot coth csc deg det dim exp gcd hom inf ker lg lim liminf limsup ln log max min Pr sec sin sinh sup tan tanh"));
export const LIMITS = new Set(words("\\lim \\liminf \\limsup \\max \\min \\sup \\inf \\det \\gcd \\Pr"));
export const SUMS = {
  "\\sum": "∑", "\\prod": "∏", "\\coprod": "∐", "\\bigcup": "⋃", "\\bigcap": "⋂", "\\bigoplus": "⨁", "\\bigotimes": "⨂", "\\bigodot": "⨀",
  "\\biguplus": "⨄", "\\bigsqcup": "⨆", "\\bigvee": "⋁", "\\bigwedge": "⋀",
};
export const INTEGRALS = { "\\int": "∫", "\\iint": "∬", "\\iiint": "∭", "\\oint": "∮" };
export const SPACES = { "\\,": 0.17, "\\:": 0.22, "\\;": 0.28, "\\!": -0.1, "\\ ": 0.3, "~": 0.3, "\\quad": 1.0, "\\qquad": 2.0, "\\enspace": 0.5, "\\thinspace": 0.17 };
const CHARS = {
  "\\{": "{", "\\}": "}", "\\|": "‖", "\\$": "$", "\\%": "%", "\\&": "&", "\\#": "#", "\\_": "_", "-": "−", "*": "∗", "'": "′",
  "\\lbrace": "{", "\\rbrace": "}", "\\langle": "⟨", "\\rangle": "⟩", "\\lfloor": "⌊", "\\rfloor": "⌋", "\\lceil": "⌈", "\\rceil": "⌉",
  "\\vert": "|", "\\Vert": "‖", "\\lvert": "|", "\\rvert": "|", "\\lVert": "‖", "\\rVert": "‖", "\\lbrack": "[", "\\rbrack": "]",
  "\\colon": ":", "\\ldots": "…", "\\dots": "…", "\\cdots": "⋯", "\\vdots": "⋮", "\\ddots": "⋱", "\\prime": "′", "\\backslash": "\\",
  "\\le": "≤", "\\ge": "≥", "\\ne": "≠", "\\to": "→", "\\gets": "←", "\\land": "∧", "\\lor": "∨", "\\lnot": "¬", "\\iff": "⟺", "\\implies": "⟹",
};
const AMSMATH = new Set(words("\\dfrac \\tfrac \\cfrac \\binom \\dbinom \\tbinom \\overset \\underset \\text \\boldsymbol \\operatorname \\operatorname* \\iint \\iiint \\dddot \\overleftarrow \\implies \\lvert \\rvert \\lVert \\rVert"));

const symbols = GROUPS.flatMap((g) => g.symbols.map((s) => ({ ...s, group: g.group })));
/** How a symbol looks, by its command */
export const CHARACTERS = new Map([
  ...symbols.filter((s) => s.char && /^\\(?:[A-Za-z]+|.)$/u.test(s.cmd)).map((s) => [s.cmd, s.char]),
  ...[SUMS, INTEGRALS, CHARS].flatMap(Object.entries),
]);
export const isSymbol = (tex) => CHARACTERS.has(tex);
const PACKAGES = new Map(symbols.filter((s) => s.package).map((s) => [s.cmd, s.package]));
export const isFunction = (tex) => tex[0] === "\\" && FUNCTIONS.has(tex.slice(1));
export const look = (tex) => (isFunction(tex) ? ({ liminf: "lim inf", limsup: "lim sup" }[tex.slice(1)] ?? tex.slice(1)) : (CHARACTERS.get(tex) ?? tex));

/** What LaTeX has to load for this */
export function packages(r) {
  const need = new Set();
  const walk = (some) => {
    for (const n of some) {
      if (AMSMATH.has(n.tex) || (n.kind === "matrix" && n.tex)) need.add("amsmath");
      if (n.tex === "\\mathbb" || n.tex === "\\mathfrak") need.add("amssymb");
      if (n.tex === "\\mathscr") need.add("mathrsfs");
      if (n.tex === "\\bm") need.add("bm");
      if (n.kind === "sym" && PACKAGES.has(n.tex)) need.add(PACKAGES.get(n.tex));
      n.slots.forEach(walk);
    }
  };
  walk(r);
  return [...need].sort();
}

// ── reading ──
const TOKEN = /\\[A-Za-z]+\*?|\\.|%[^\n]*(?:\n|$)|\s+|./gsu;
const blank = (word) => /^\s+$/.test(word);
class Reader {
  constructor(tex) {
    this.tex = tex;
    this.at = 0;
    this.tokens = [...tex.matchAll(TOKEN)].flatMap(({ 0: word, index: a }) =>
      word.length > 2 && word.endsWith("*") && word[0] === "\\" && word !== "\\operatorname*" // a star belongs to few commands
        ? [[word.slice(0, -1), a], ["*", a + word.length - 1]]
        : [[word, a]],
    );
  }
  peek() {
    return this.tokens[this.at]?.[0] ?? "";
  }
  next() {
    const word = this.peek();
    if (!word) throw new FormulaError("end");
    this.at++;
    return word;
  }
  skip() {
    while (blank(this.peek())) this.at++;
  }
  where() {
    return this.tokens[this.at]?.[1] ?? this.tex.length;
  }
  /** The text of the {…} that comes now, braces included */
  group() {
    const start = this.where();
    let deep = 0;
    for (;;) {
      const word = this.next();
      deep += (word === "{") - (word === "}");
      if (deep === 0) return this.tex.slice(start, this.where());
    }
  }
  /** Up to one of the words in `stop`, which is left to be read */
  row(stop = []) {
    let out = row();
    let over = null;
    for (;;) {
      const word = this.peek();
      if (!word) {
        if (stop.length && !stop.includes("")) throw new FormulaError(stop[0]);
        break;
      }
      if (stop.includes(word)) break;
      if (["}", "\\right", "\\end"].includes(word)) throw new FormulaError(word);
      if (word === "\\over" || word === "\\choose") {
        this.next();
        over = [word, out];
        out = row();
        continue;
      }
      const n = this.piece(out);
      if (n) put(out, out.length, [n]);
    }
    return over ? row([node("frac", over[0] === "\\over" ? "\\frac" : "\\binom", [over[1], out])]) : out;
  }
  argument() {
    this.skip();
    if (this.peek() === "{") {
      this.next();
      const inside = this.row(["}"]);
      this.next();
      return inside;
    }
    if (["", "}", "&", "^", "_", "\\\\", "\\right", "\\end"].includes(this.peek())) throw new FormulaError("argument");
    const out = row();
    const n = this.piece(out);
    put(out, 0, n ? [n] : []);
    return out;
  }
  text() {
    this.skip();
    if (this.peek() !== "{") throw new FormulaError("{");
    const inside = this.group().slice(1, -1);
    if (/[\\$%{}]/.test(inside)) throw new Unsure();
    return row([...inside.replace(/\s+/g, " ")].map((c) => node("sym", c)));
  }
  delimiter() {
    this.skip();
    return this.next();
  }
  cells(stop) {
    const rows = [[]];
    for (;;) {
      rows.at(-1).push(this.row(["&", "\\\\", stop]));
      const word = this.peek();
      if (word === stop || !word) break;
      this.next();
      if (word === "\\\\") {
        if (["*", "["].includes(this.peek()) || (blank(this.peek()) && this.tokens[this.at + 1]?.[0] === "[")) throw new Unsure();
        rows.push([]);
      }
    }
    if (rows.length > 1 && rows.at(-1).length === 1 && !rows.at(-1)[0].length) rows.pop();
    const cols = Math.max(...rows.map((r) => r.length));
    return [rows.flatMap((r) => [...r, ...Array.from({ length: cols - r.length }, () => row())]), cols];
  }
  rawEnvironment(start, name) {
    for (let deep = 1; deep; ) {
      const word = this.next();
      if ((word === "\\begin" || word === "\\end") && this.peek() === "{" && this.group().slice(1, -1) === name) deep += word === "\\begin" ? 1 : -1;
    }
    return node("raw", this.tex.slice(start, this.where()));
  }
  piece(before) {
    const [start, back] = [this.where(), this.at];
    const word = this.next();
    if (blank(word)) return null;
    try {
      return this.known(word, before, start);
    } catch (e) {
      if (!(e instanceof Unsure)) throw e;
      this.at = back + 1;
      return word === "\\begin" ? this.rawEnvironment(start, this.group().slice(1, -1)) : this.raw(start);
    }
  }
  /** A command that is not known here, with its arguments */
  raw(start) {
    while (["{", "["].includes(this.peek())) {
      if (this.peek() === "{") this.group();
      else if (this.tex.slice(this.where()).includes("]")) while (this.next() !== "]");
      else break;
    }
    return node("raw", this.tex.slice(start, this.where()));
  }
  known(word, before, start) {
    if (word === "{") {
      const inside = this.row(["}"]);
      this.next();
      return inside.length === 1 && inside[0].kind === "frac" ? inside[0] : node("group", "", [inside]);
    }
    if (word === "^" || word === "_") {
      const slot = this.argument();
      const last = before.at(-1);
      if (last?.kind === "script" && last.slots.length === 1 && last.tex !== word) return addScript(last, word, slot), null;
      return node("script", word, [slot]);
    }
    if (FRACTIONS.has(word) || STACKS.has(word)) {
      if (this.peek() === "[") throw new Unsure();
      return node(FRACTIONS.has(word) ? "frac" : "stack", word, [this.argument(), this.argument()]);
    }
    if (word === "\\sqrt") {
      this.skip();
      if (this.peek() !== "[") return node("sqrt", word, [this.argument()]);
      this.next();
      const index = this.row(["]"]);
      this.next();
      return node("root", word, [index, this.argument()]);
    }
    if (word in ACCENTS) return node("accent", word, [this.argument()]);
    if (STYLES.has(word)) return node("style", word, [this.argument()]);
    if (TEXTS.has(word)) return node("text", word, [this.text()]);
    if (word === "\\left") {
      const left = this.delimiter();
      const inside = this.row(["\\right"]);
      this.next();
      return node("fence", `${left} ${this.delimiter()}`, [inside]);
    }
    if (word === "\\begin") {
      const name = this.group().slice(1, -1);
      if (!Object.hasOwn(MATRICES, name)) throw new Unsure();
      const [cells, cols] = this.cells("\\end");
      this.next();
      if (this.group().slice(1, -1) !== name) throw new FormulaError("\\end");
      return node("matrix", name, cells, cols);
    }
    if (word[0] === "%") return node("raw", word);
    if (word[0] !== "\\" || CHARACTERS.has(word) || word in SPACES || FUNCTIONS.has(word.slice(1))) return node("sym", word);
    return this.raw(start);
  }
}

/** Give a subscript a superscript too, or the reverse. */
export function addScript(n, which, slot) {
  slot.owner = n;
  n.slots.splice(which === "_" ? 0 : 1, 0, slot);
  n.tex = "_^";
}

/** `lines`: the inside of align and the like, with & and \\ of its own */
export function parse(tex, lines = false) {
  const reader = new Reader(tex.trim());
  if (!lines) return reader.row();
  try {
    return row([node("matrix", "", ...reader.cells(""))]);
  } catch (e) {
    if (!(e instanceof Unsure)) throw e;
    return row([node("raw", tex.trim())]);
  }
}
/** The same, or null if it is not finished */
export function tryParse(tex, lines = false) {
  try {
    return parse(tex, lines);
  } catch (e) {
    if (e instanceof FormulaError || e instanceof RangeError) return null;
    throw e;
  }
}

// ── writing ──
const RELATIONS = new Set([...symbols.filter((s) => /relation|arrow/i.test(s.group)).map((s) => s.cmd), ...words("\\le \\ge \\ne \\to \\approx \\equiv \\in \\cdot \\times \\pm")]);
const BINARY = new Set(symbols.filter((s) => s.group === "Binary operators").map((s) => s.cmd));
const SPACED = new Set("=+-<>");
/** Whether a symbol is an operator, with room around it */
export const isOperator = (tex) => SPACED.has(tex) || RELATIONS.has(tex) || BINARY.has(tex);

const join = (parts) => parts.reduce((out, p) => out + (p && /\\[A-Za-z]+$/.test(out) && /^\p{L}/u.test(p) ? " " : "") + p, "");
const script = (r) => (r.length === 1 && r[0].kind === "sym" && [...r[0].tex].length === 1 ? r[0].tex : `{${toTex(r)}}`);
function write(n) {
  if (n.kind === "sym" || n.kind === "raw") return n.tex;
  if (n.kind === "script") return n.slots.map((s, i) => n.tex[i] + script(s)).join("");
  const s = n.slots.map((x) => toTex(x));
  switch (n.kind) {
    case "group": return `{${s[0]}}`;
    case "frac":
    case "stack": return `${n.tex}{${s[0]}}{${s[1]}}`;
    case "root": return `\\sqrt[${s[0]}]{${s[1]}}`;
    case "text": return `${n.tex}{${n.slots[0].map((x) => x.tex).join("")}}`;
    case "sqrt":
    case "accent":
    case "style": return `${n.tex}{${s[0]}}`;
    case "fence": {
      const [left, right] = n.tex.split(" ");
      return join([`\\left${left}`, ...(/[A-Za-z]$/.test(left) ? [" "] : []), s[0], `\\right${right}`]);
    }
  }
  const lines = [];
  for (let i = 0; i < s.length; i += n.cols) lines.push(s.slice(i, i + n.cols).join(" & "));
  return n.tex ? `\\begin{${n.tex}} ${lines.join(" \\\\ ")} \\end{${n.tex}}` : lines.join(" \\\\\n");
}
export function toTex(r) {
  const all = join(r.map((n, i) => {
    const wide = n.kind === "sym" && (SPACED.has(n.tex) || RELATIONS.has(n.tex)) && i > 0 && i < r.length - 1 && r[i - 1].tex !== "=";
    return wide ? ` ${write(n)} ` : write(n);
  }));
  return r.some((n) => n.kind === "raw") ? all : all.replace(/(?<!\\) {2,}/g, " ").replace(/^ +| +$/g, "");
}

// ── formulas within a document ──
const LINED = words("align align* gather gather* multline multline* eqnarray eqnarray* alignat alignat* flalign flalign*");
const ENVS = ["equation", "equation*", "displaymath", "math", ...LINED.filter((x) => !x.startsWith("alignat"))].map((e) => e.replace("*", "\\*")).join("|");
const FORMULAS = new RegExp(
  String.raw`(?<skip>(?<!\\)(?:\\\\)*%[^\n]*|\\begin\{(?<verb>verbatim\*?|lstlisting|minted|comment)\}.*?\\end\{\k<verb>\}|\\verb\*?(?<bar>[^A-Za-z\s*]).*?\k<bar>|\\\$)` +
    String.raw`|\$\$(?<display>.+?)\$\$|\$(?<inline>(?:\\.|(?!\n[ \t]*\n)[^$\\])+)\$|(?<!\\)\\\[(?<bracket>.+?)\\\]|(?<!\\)\\\((?<paren>.+?)\\\)` +
    String.raw`|\\begin\{(?<env>${ENVS})\}(?<body>.*?)\\end\{\k<env>\}`,
  "gsd",
);
/** The formula that the cursor is in, or at an edge of: { start, end, inner: [from, to], kind, body, lines } */
export const LONGEST = 20000; // characters. Two signs that are further apart do not belong together, or nobody would edit what is between them
export function formulaAt(text, at) {
  for (const m of calm(text).matchAll(FORMULAS)) {
    const [start, end] = m.indices[0];
    if (start > at) break;
    const g = m.groups;
    if (end < at || g.skip !== undefined) continue;
    const name = ["inline", "paren", "display", "bracket", "body"].find((k) => g[k] !== undefined);
    const kind = { inline: "inline", paren: "inline", display: "display", bracket: "display" }[name] ?? { displaymath: "display", math: "inline" }[g.env] ?? g.env;
    if (end - start > LONGEST) return null;
    return { start, end, inner: m.indices.groups[name], kind, body: back(g[name]), lines: LINED.includes(kind) };
  }
  return null;
}
/** With the end of its last line, if that is a comment: what follows would belong to it */
export const whole = (tex) => (/(?<!\\)(?:\\\\)*%[^\n]*$/.test(tex) ? `${tex}\n` : tex);
/** A formula as it goes into the document */
export function wrap(tex, kind) {
  if (kind === "inline") return `$${whole(tex)}$`;
  const inside = tex.split("\n").map((line) => `  ${line}`).join("\n");
  return kind === "display" ? `\\[\n${inside}\n\\]` : `\\begin{${kind}}\n${inside}\n\\end{${kind}}`;
}
