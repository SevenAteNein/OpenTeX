// Formulas in Typst's own notation: read into the pieces of formula.js, and written from them. The desktop app's
// core/typst_math.py, function by function; tests/formulas.json holds both to the same answers.
import names from "../../../src/opentex/data/typst_math.json" with { type: "json" };
import { mark } from "./places.js";
import { CHARACTERS, FUNCTIONS, FormulaError, LONGEST, addScript, isSymbol, look, node, put, row } from "./formula.js";

class Unsure extends Error {} // this would change if it were taken apart
class Open {} // a bracket that nothing closes. No Error: to write down where it happened takes longer than all else

const OPEN = "([{⟨⌊⌈⟦⟮⌜⌞";
const CLOSE = ")]}⟩⌋⌉⟧⟯⌝⌟";
const AROUND = { "| |": "abs", "‖ ‖": "norm", "⌊ ⌋": "floor", "⌈ ⌉": "ceil" };
const DELIMITERS = { pmatrix: "", bmatrix: '"["', Bmatrix: '"{"', vmatrix: '"|"', Vmatrix: '"‖"' };
const ALIGNED = ["aligned", "split", "gathered"];
const BARS = "|‖"; // with quoted text and code, what Typst keeps the spaces around
const last = (r) => r.at(-1);
const within = (c, some) => !!c && some.includes(c);
const alnum = (c) => /^[\p{L}\p{N}]$/u.test(c);
const first = (s) => (s ? String.fromCodePoint(s.codePointAt(0)) : "");
const end = (s) => [...s.slice(-2)].at(-1) ?? "";
const sym = (tex) => node("sym", tex);
const match = (rx, text, at = 0) => ((rx.lastIndex = at), rx.exec(text)); // rx is sticky
const lines = (all, cols) => Array.from({ length: Math.ceil(all.length / cols) }, (_, i) => all.slice(i * cols, (i + 1) * cols));

// ── writing ──
const [NUMBER, WORD, LETTER, SIGN, OPENING, CLOSING, POINT, SCRIPT, FENCE, PRIME] = Array(10).keys();

/** The brackets of a row that belong together: Typst wants the others marked as signs. */
function closed(r) {
  const [found, waiting] = [new Set(), []];
  r.forEach((n, i) => {
    const char = n.kind === "sym" ? look(n.tex) : "";
    if (within(char, OPEN)) waiting.push(i);
    else if (within(char, CLOSE) && waiting.length) found.add(waiting.pop()).add(i);
  });
  return found;
}
function symbol(tex, paired) {
  if (Object.hasOwn(names.spaces, tex)) return [names.spaces[tex], WORD];
  if (tex[0] === "\\" && FUNCTIONS.has(tex.slice(1))) return [tex.slice(1), WORD];
  if (Object.hasOwn(names.symbols, tex)) return [names.symbols[tex], WORD];
  const char = look(tex);
  if (tex === "'") return ["'", PRIME];
  if ([...char].length > 1 || ([...tex].length > 1 && !isSymbol(tex))) return [tex.replace(/^\\+/, ""), WORD]; // a command without a character: a name of one's own
  if (OPEN.includes(char) || CLOSE.includes(char)) return paired ? [char, OPEN.includes(char) ? OPENING : CLOSING] : ["\\" + char, WORD];
  if (/^[0-9]$/.test(char)) return [char, NUMBER];
  if (char === ".") return [".", SIGN];
  if (",;!".includes(char)) return [char, POINT];
  if ('#$"&_^/\\`@√∛∜'.includes(char)) return ["\\" + char, WORD];
  if (tex === "-" || tex === "*") return [tex, SIGN];
  return [char, /^\p{L}$/u.test(char) ? LETTER : SIGN];
}
const quoted = (r) => `"${r.map((n) => n.tex).join("").replaceAll("\\", "\\\\").replaceAll('"', '\\"')}"`;

/** Text for between the brackets of a function, where a comma or a semicolon would begin the next argument */
function argument(text) {
  let [out, deep, i] = ["", 0, 0];
  while (i < text.length) {
    const c = text[i];
    if (c === "\\") {
      const two = c + first(text.slice(i + 1));
      out += two;
      i += two.length;
    } else if (c === '"' || c === "#") {
      const to = c === '"' ? string(text, i) : code(text, i);
      out += text.slice(i, to);
      i = to;
    } else {
      deep += OPEN.includes(c) - CLOSE.includes(c);
      out += (deep === 0 && (c === "," || c === ";") ? "\\" : "") + c;
      i++;
    }
  }
  out = out.trim().replace(/^([\p{L}_][\p{L}\p{N}_-]*)(?=:)/u, "$1 ");
  return out.startsWith("..") && !out.startsWith("...") ? `\\.${out.slice(1)}` : out || '""';
}
const slot = (r) => argument(write(r));

/** What stands after ^ or _, or beside a slash: something that is one already, or brackets, which do not get printed */
function operand(r, slash = false) {
  const text = write(r);
  if (!text) return slash ? "()" : '""';
  if (r.every((n) => n.kind === "sym") && /^(?:\d+(\.\d+)?|\p{L}|[a-zA-Z]+(\.[a-z]+)*|[*+-])$/u.test(text)) return text;
  const base = [...r];
  while (slash && base.length > 1 && last(base).kind === "script") base.pop();
  const [n] = base;
  const kind = n.kind === "sym" ? symbol(n.tex, false)[1] : null;
  const called = base.length === 2 && n.kind === "sym" && (kind === LETTER || FUNCTIONS.has(n.tex.slice(1))) && base[1].tex === "( )";
  const alone = base.length === 1 && (["sqrt", "root", "accent", "style", "text"].includes(n.kind) || (n.kind === "sym" && r.length > 1 && (kind === LETTER || kind === WORD)));
  return (called && slash) || (alone && r.length - base.length < 2) ? text : `(${text})`;
}
function aligned(cells) {
  const texts = cells.map(write);
  while (texts.length > 1 && !last(texts)) texts.pop();
  return texts.reduce((out, t) => `${out} &${t && (alnum(first(t)) || '"([{|&'.includes(t[0])) ? " " : ""}${t}`).trim();
}
function matrix(n) {
  const cells = lines(n.slots, n.cols);
  if (n.tex === "cases") return `cases(${cells.map((l) => argument(aligned(l))).join(", ")})`;
  if (ALIGNED.includes(n.tex)) return `mat(delim: #none, ${cells.map((l) => argument(aligned(l))).join("; ")})`;
  const delim = DELIMITERS[n.tex] ?? "#none";
  const set = delim && `delim: ${delim}, `;
  if (n.cols === 1 && cells.length > 1) return `vec(${set}${cells.map((l) => slot(l[0])).join(", ")})`;
  return `mat(${set}${cells.map((l) => l.map(slot).join(", ")).join("; ")})`;
}
function fence(n) {
  const [left, right] = n.tex.split(" ").map((d) => (d === "." ? "" : look(d)));
  if (`${left} ${right}` in AROUND) return [`${AROUND[`${left} ${right}`]}(${slot(n.slots[0])})`, WORD];
  let inside = write(n.slots[0]);
  if (within(left, OPEN) && within(right, CLOSE)) {
    if (inside.startsWith("|") && left === "[") inside = ` ${inside}`;
    return [left + inside + (inside.endsWith("|") && right === "]" ? " " : "") + right, FENCE];
  }
  const [a, b] = [left, right].map((d) => (within(d, `${OPEN}${CLOSE}/\\`) ? `\\${d}` : d));
  return [`lr(${[a, inside && argument(inside), b].filter(Boolean).join(" ")})`, WORD];
}
function piece(n) {
  const s = n.slots;
  switch (n.kind) {
    case "raw": {
      const tex = n.tex.trim();
      return tex[0] === "%" ? ["", WORD] : [(/^\\[A-Za-z]{2}/.test(tex) ? tex.slice(1) : tex) + (tex.includes("//") ? "\n" : ""), WORD];
    }
    case "group": return [write(s[0]), WORD];
    case "frac": {
      const inside = `${n.tex.includes("binom") ? "binom" : "frac"}(${slot(s[0])}, ${slot(s[1])})`;
      const size = { "\\d": "display", "\\c": "display", "\\t": "inline" }[n.tex.slice(0, 2)];
      return [size ? `${size}(${inside})` : inside, WORD];
    }
    case "stack": return [`limits(${slot(s[1])})${n.tex === "\\underset" ? "_" : "^"}${operand(s[0])}`, WORD];
    case "sqrt": return [`sqrt(${slot(s[0])})`, WORD];
    case "root": return [`root(${slot(s[0])}, ${slot(s[1])})`, WORD];
    case "text": {
      const style = { "\\textbf": "bold", "\\textit": "italic" }[n.tex];
      return [style ? `${style}(${quoted(s[0])})` : quoted(s[0]), WORD];
    }
    case "accent": return [`${names.accents[n.tex]}(${slot(s[0])})`, WORD];
    case "fence": return fence(n);
    case "matrix": return [matrix(n), WORD];
  }
  if (n.tex.startsWith("\\operatorname")) {
    const name = s[0].every((x) => x.kind === "sym" && /^[\p{L}\p{N}_ -]$/u.test(x.tex)) ? quoted(s[0]) : `upright(${slot(s[0])})`;
    return [`op(${name}${n.tex.endsWith("*") ? ", limits: #true" : ""})`, WORD];
  }
  if (n.tex === "\\mathbb" && s[0].length === 1 && /^[A-Z]$/.test(s[0][0].tex)) return [s[0][0].tex.repeat(2), WORD];
  if (n.tex === "\\mathbf") return [`bold(upright(${slot(s[0])}))`, WORD];
  return [`${names.styles[n.tex]}(${slot(s[0])})`, WORD];
}
/** Which vertical bars open (0) and which close (1), if there is one for each */
function bars(r) {
  const found = {};
  for (const bar of BARS) {
    const at = r.flatMap((n, i) => (n.kind === "sym" && look(n.tex) === bar ? [i] : []));
    if (at.length % 2 === 0) at.forEach((i, k) => (found[i] = k % 2));
  }
  return found;
}
const keeps = (n) => n.kind === "text" || n.kind === "raw" || (n.kind === "sym" && BARS.includes(look(n.tex)));
/** Whether two things would be read as something else without a space between them */
function merge(before, text) {
  const [a, b] = [end(before), first(text)];
  return ((alnum(a) || a === ".") && (alnum(b) || within(b, ".("))) || (within(a, "-<>=~|*:.!/[&") && within(b, "-<>=~|*:.!/]&")) || a === "#";
}
/** x_1' would lower the prime: it goes before what is raised or lowered. */
function primesFirst(r) {
  const out = [...r];
  for (let i = 1; i < out.length; i++) for (let k = i; k > 0 && out[k].tex === "'" && out[k - 1].kind === "script"; k--) [out[k - 1], out[k]] = [out[k], out[k - 1]];
  return out;
}
/** The pieces in Typst's notation, without the dollars */
export function write(all) {
  if (all.length === 1 && all[0].kind === "matrix" && ["", "aligned", "gathered"].includes(all[0].tex)) return lines(all[0].slots, all[0].cols).map(aligned).join(" \\\n");
  const r = primesFirst(all);
  const [paired, around] = [closed(r), bars(r)];
  let [out, before, i] = ["", null, 0]; // `before`: the kind of what was written last
  while (i < r.length) {
    const n = r[i];
    const after = r[i + 1];
    const script = after?.kind === "script" ? after : null;
    i++;
    let text;
    let kind = WORD;
    if (n.kind === "script") {
      if (before === null || before === OPENING || before === SCRIPT) out += (before === SCRIPT ? " " : "") + '""';
      [text, kind] = [n.slots.map((s, k) => n.tex[k] + operand(s)).join(""), SCRIPT];
    } else if (n.kind === "group" && script && n.slots[0].length) {
      text = `attach(${slot(n.slots[0])}, ${script.slots.map((s, k) => `${script.tex[k] === "^" ? "t" : "b"}: ${slot(s)}`).join(", ")})`;
      i++;
    } else if (n.kind === "group" && script) text = '""';
    else if ((n.tex === "\\overbrace" || n.tex === "\\underbrace") && script?.tex === (n.tex === "\\overbrace" ? "^" : "_")) {
      text = `${n.tex.slice(1)}(${slot(n.slots[0])}, ${slot(script.slots[0])})`;
      i++;
    } else if (n.kind === "frac" && n.tex === "\\frac" && !script && !["'", "!"].includes(after?.tex)) text = `${operand(n.slots[0], true)}/${operand(n.slots[1], true)}`;
    else [text, kind] = n.kind === "sym" ? symbol(n.tex, paired.has(i - 1)) : piece(n);
    if (!text) continue;
    const called = r[i - 2];
    let close =
      before === null || [SCRIPT, PRIME, CLOSING].includes(kind) || before === OPENING ||
      (kind === POINT && (text !== "!" || [NUMBER, LETTER, CLOSING, FENCE].includes(before))) ||
      (kind === NUMBER && (before === NUMBER || (out.endsWith(".") && (out.length === 1 || !/\d/.test(out.at(-2)) || before === NUMBER)))) ||
      (text === "." && before === NUMBER) ||
      (kind === FENCE && text[0] === "(" && text.endsWith(")") && called?.kind === "sym" && (before === LETTER || before === PRIME || FUNCTIONS.has(called.tex.slice(1))));
    if (called && (keeps(called) || keeps(n))) {
      const said = called.room ? called.room[1] : n.room ? n.room[0] : !(around[i - 2] === 0 || around[i - 1] === 1);
      close = !said && !merge(out, text);
    } else if (called?.kind === "sym" && (called.tex === "+" || called.tex === "-") && (i < 3 || (r[i - 3].kind === "sym" && [OPENING, SIGN].includes(symbol(r[i - 3].tex, true)[1])))) close = !merge(out, text); // the sign of a number
    else if (n.tex === ":" && n.room) close = !n.room[0] && !merge(out, text);
    out += close ? text : ` ${text}`;
    before = out.endsWith("\n") ? null : text === "." && close && before === NUMBER ? NUMBER : kind;
  }
  return out.trim();
}

// ── reading ──
const NAME = /\p{L}[\p{L}\p{N}]+(?:\.\p{L}[\p{L}\p{N}]*)*/uy;
const NUMERAL = /[0-9]+(?:\.[0-9]+)?/y;
const NAMED = /^([\p{L}_][\p{L}\p{N}_-]*):(?!=)\s*/u;
const CODE_NAME = /[\p{L}_][\p{L}\p{N}_-]*(?:\.[\p{L}_][\p{L}\p{N}_-]*)*/uy;
const METHOD = /\.[\p{L}_][\p{L}\p{N}_-]*/uy;
const LENGTH = /-?[\d.]+(?:[a-z]+|%)?/y;
const STATEMENT = /(?:let|set|show|import|include|if|for|while|context|return)(?![\p{L}\p{N}_-])/uy;
const STRING = /"(?:\\[^]|[^"\\])*"/y;
const SPACE = /\s+/y;
const NEW_LINE = /\\(?:\s|$)/y;
const ESCAPED = /\\u\{([0-9a-fA-F]+)\}/y;
const SCRIPTED = /\s*[\^_]/y;
const SHORTHAND = new RegExp(Object.keys(names.shorthands).sort((a, b) => b.length - a.length).map((x) => x.replace(/[^\p{L}]/gu, "\\$&")).join("|"), "y");
const ACCENTED = new Set("arrow harpoon harpoons dot tilde circle hat macron caron breve acute grave dash quote dots".split(" "));

/** Where the string that begins here ends */
function string(text, at) {
  const m = match(STRING, text, at);
  if (!m) throw new FormulaError('"');
  return at + m[0].length;
}
/** Where the code bracket that opens here ends */
function bracket(text, at) {
  for (let [deep, i] = [0, at]; i < text.length; ) {
    const c = text[i];
    if (c === '"') {
      i = string(text, i);
      continue;
    }
    i += c === "\\" ? 2 : 1;
    deep += "([{".includes(c) - ")]}".includes(c);
    if (deep === 0) return i;
  }
  throw new FormulaError(text[at]);
}
/** Where the code after a hash ends */
function code(text, at) {
  let i = at + 1;
  if (match(STATEMENT, text, i)) throw new Unsure();
  if (text[i] === '"') return string(text, i);
  let m = match(CODE_NAME, text, i) ?? match(LENGTH, text, i);
  if (m) i += m[0].length;
  else if (!within(text[i], "([{")) throw new Unsure();
  while (within(text[i], i === at + 1 ? "([{" : "([")) {
    i = bracket(text, i);
    if ((m = match(METHOD, text, i))) i += m[0].length;
  }
  return i + (text[i] === ";");
}
function comment(text, at) {
  const [sign, k] = text.startsWith("//", at) ? ["\n", text.indexOf("\n", at)] : ["*/", text.indexOf("*/", at)];
  return k < 0 ? text.length : k + sign.length;
}

const byName = new Map();
for (const table of [names.symbols, names.spaces]) for (const [tex, name] of Object.entries(table)) if (!byName.has(name)) byName.set(name, tex);
const byCharacter = new Map();
for (const [tex, char] of CHARACTERS) if (!/^[\x00-\x7f]*$/.test(char) && !byCharacter.has(char)) byCharacter.set(char, tex);
byCharacter.set("−", "-").set("∗", "*").set("′", "'");
/** What a name means, as a symbol's command */
export const toSymbol = (name) => (FUNCTIONS.has(name) ? `\\${name}` : (byName.get(name) ?? (Object.hasOwn(names.also, name) ? names.also[name] : null)));
const delimiter = (char) => ({ "{": "\\{", "}": "\\}", "‖": "\\|" })[char] ?? byCharacter.get(char) ?? char;
const sign = (char) => sym(within(char, "{}#$%&_") ? `\\${char}` : char === "\\" ? "\\backslash" : (byCharacter.get(char) ?? char));
/** Brackets around all of it only hold it together. */
const bare = (nodes) => (nodes.length === 1 && nodes[0].kind === "fence" && nodes[0].tex === "( )" ? [...nodes[0].slots[0]] : nodes);
const keyOf = (table, value) => Object.keys(table).find((k) => table[k] === value);

class Reader {
  constructor(text) {
    Object.assign(this, { text, at: 0, open: new Set() }); // `open`: where brackets open that nothing closes
  }
  rest(s) {
    return this.text.startsWith(s, this.at);
  }
  skip() {
    const m = match(SPACE, this.text, this.at);
    if (m) this.at += m[0].length;
  }
  /** Up to a closing bracket, with `stop`, which is left to be read; else to the end, or to & or a new line */
  row(stop = false) {
    const out = row();
    for (;;) {
      this.skip();
      if (this.at >= this.text.length) {
        if (stop) throw new Open();
        return out;
      }
      const c = this.text[this.at];
      if (c === "&" || (c === "\\" && match(NEW_LINE, this.text, this.at))) {
        if (stop) throw new Unsure();
        return out;
      }
      if (stop && (CLOSE.includes(c) || this.rest("|]"))) return out;
      put(out, out.length, this.fraction());
    }
  }
  lines() {
    const rows = [[]];
    for (;;) {
      last(rows).push(this.row());
      if (this.at >= this.text.length) break;
      if (this.text[this.at++] === "\\") rows.push([]);
    }
    if (rows.length > 1 && last(rows).length === 1 && !last(rows)[0].length) rows.pop();
    return even(rows);
  }
  fraction() {
    let nodes = this.attached();
    for (;;) {
      const back = this.at;
      this.skip();
      if (!this.rest("/") || this.rest("//") || this.rest("/*")) {
        this.at = back;
        return nodes;
      }
      this.at++;
      nodes = [node("frac", "\\frac", [bare(nodes), bare(this.operand())])];
    }
  }
  some() {
    this.skip();
    const c = this.text[this.at];
    if (!c || c === "&" || CLOSE.includes(c)) throw new FormulaError("argument");
  }
  operand() {
    this.some();
    return this.attached();
  }
  attached(inner = false) {
    const start = this.at;
    const nodes = this.atom();
    const blank = (c) => !!c && /\s/.test(c);
    if (nodes.length === 1) nodes[0].room = [blank(this.text[start - 1]), blank(this.text[this.at])];
    for (;;) {
      if ((this.rest("!") && !this.rest("!=")) || this.rest("'")) {
        nodes.push(sym(this.text[this.at++]));
        continue;
      }
      const back = this.at;
      this.skip();
      const which = this.text[this.at];
      if (inner || !within(which, "^_")) { // x^a_b: both belong to x, unless what is raised has its own
        this.at = back;
        return nodes;
      }
      this.at++;
      const s = bare(this.script(which));
      const n = last(nodes);
      if (n?.kind === "script") {
        if (n.slots.length > 1 || n.tex === which) throw new Unsure();
        addScript(n, which, row(s));
      } else if (n?.kind === "limits") nodes[nodes.length - 1] = node("stack", which === "^" ? "\\overset" : "\\underset", [s, n.slots[0]]);
      else nodes.push(node("script", which, [s]));
    }
  }
  /** What is raised or lowered: the other sign after it belongs to the base, the same sign to this. */
  script(which) {
    this.some();
    const nodes = this.attached(true);
    const back = this.at;
    this.skip();
    if (this.rest(which)) {
      this.at++;
      return [...nodes, node("script", which, [bare(this.script(which))])];
    }
    this.at = back;
    return nodes;
  }
  raw(start, to) {
    this.at = to;
    return [node("raw", this.text.slice(start, to))];
  }
  atom() {
    const { text, at: start } = this;
    const c = first(text.slice(start, start + 2));
    let m;
    if (this.rest("//") || this.rest("/*")) return this.raw(start, comment(text, start));
    if (c === '"') {
      this.at = string(text, start);
      const said = text.slice(start + 1, this.at - 1);
      if (/\\[^"\\]/.test(said)) return this.raw(start, this.at);
      return said ? [node("text", "\\text", [[...said.replace(/\\(.)/g, "$1")].map(sym)])] : [];
    }
    if (c === "#") {
      const to = code(text, start);
      const known = byName.get(text.slice(start, to));
      this.at = to;
      return known ? [sym(known)] : this.raw(start, to);
    }
    if (c === "\\") {
      if ((m = match(ESCAPED, text, start))) {
        this.at += m[0].length;
        return [sign(String.fromCodePoint(parseInt(m[1], 16)))];
      }
      const next = first(text.slice(start + 1, start + 3));
      this.at += 1 + next.length;
      return [sign(next)];
    }
    if ((m = match(SHORTHAND, text, start))) {
      if (m[0] === "[|") return this.brackets("[|");
      this.at += m[0].length;
      return [sym(names.shorthands[m[0]])];
    }
    if ((m = match(NUMERAL, text, start))) {
      this.at += m[0].length;
      return [...m[0]].map(sym);
    }
    if ((m = match(NAME, text, start))) {
      this.at += m[0].length;
      return this.word(m[0], start);
    }
    if (OPEN.includes(c)) return this.brackets(c);
    if ("√∛∜".includes(c)) {
      this.at++;
      const index = { "∛": "3", "∜": "4" }[c];
      const inside = bare(this.operand());
      return [index ? node("root", "\\sqrt", [[sym(index)], inside]) : node("sqrt", "\\sqrt", [inside])];
    }
    if ("^_/".includes(c)) throw new FormulaError("argument");
    this.at += c.length;
    return /\p{L}/u.test(c) ? this.applied([sign(c)]) : [sign(c)];
  }
  /** f(x) is one thing: f(x)/2 has all of it above the line. */
  applied(nodes) {
    const c = this.text[this.at];
    return within(c, OPEN) ? [...nodes, ...this.brackets(c)] : nodes;
  }
  brackets(opening) {
    const back = this.at;
    this.at += opening.length;
    let inside;
    try {
      if (this.open.has(back)) throw new Open();
      inside = this.row(true);
    } catch (e) {
      if (!(e instanceof Open)) throw e;
      this.open.add(back);
      this.at = back + opening.length;
      return [sign(opening === "[|" ? "⟦" : opening)];
    }
    const closing = this.rest("|]") ? "|]" : this.text[this.at];
    this.at += closing.length;
    const [left, right] = [opening, closing].map((x) => delimiter({ "[|": "⟦", "|]": "⟧" }[x] ?? x));
    return [node("fence", `${left} ${right}`, [inside])];
  }
  word(name, start) {
    const symbol = toSymbol(name);
    if (this.text[this.at] === "(") {
      const to = this.closing();
      const made = to ? this.call(name, to) : null;
      if (made) {
        this.at = to;
        return made;
      }
      if (to && !(FUNCTIONS.has(name) || (symbol && !ACCENTED.has(name.split(".")[0])))) return this.raw(start, to);
    }
    if (/^([A-Z])\1$/.test(name)) return this.applied([node("style", "\\mathbb", [[sym(name[0])]])]);
    return this.applied([symbol ? sym(symbol) : node("raw", name)]);
  }
  /** Where the arguments that open here end; 0 if they do not */
  closing() {
    const { text } = this;
    for (let [deep, i] = [0, this.at]; i < text.length; ) {
      const c = text[i];
      if (c === '"') i = string(text, i);
      else if (c === "\\") i += 2;
      else if (c === "#") i = code(text, i);
      else if (text.startsWith("//", i) || text.startsWith("/*", i)) i = comment(text, i);
      else {
        deep += OPEN.includes(c) - CLOSE.includes(c);
        i++;
        if (deep === 0) return c === ")" ? i : 0;
      }
    }
    throw new FormulaError(")");
  }
  /** The lines of arguments between the brackets, and those that have names */
  arguments(to) {
    const { text } = this;
    const [rows, named] = [[[]], new Map()];
    let [deep, i, begin] = [0, this.at + 1, this.at + 1];
    const take = (k) => {
      const word = text.slice(begin, k).trim();
      const m = NAMED.exec(word);
      if (m) named.set(m[1], word.slice(m[0].length).trim());
      else if (word.startsWith("..") && !word.startsWith("...")) throw new Unsure();
      else last(rows).push(word);
    };
    while (i < to - 1) {
      const c = text[i];
      if (c === '"') i = string(text, i);
      else if (c === "\\") i += 2;
      else if (c === "#") i = code(text, i);
      else {
        if (text.startsWith("//", i) || text.startsWith("/*", i)) throw new Unsure();
        deep += OPEN.includes(c) - CLOSE.includes(c);
        if (deep === 0 && (c === "," || c === ";")) {
          take(i);
          begin = i + 1;
          if (c === ";") rows.push([]);
        }
        i++;
      }
    }
    if (text.slice(begin, to - 1).trim()) take(to - 1);
    if (rows.length > 1 && !last(rows).length) rows.pop();
    return [rows, named];
  }
  /** A function that has a piece of its own, or null */
  call(name, to) {
    try {
      return this.known(name, ...this.arguments(to));
    } catch (e) {
      if (e instanceof Unsure) return null;
      throw e;
    }
  }
  known(name, rows, named) {
    if (["mat", "vec", "cases"].includes(name)) return this.matrix(name, rows, named);
    if (rows.length > 1) return null;
    const [args] = rows;
    const only = (...keys) => [...named.keys()].every((k) => keys.includes(k));
    if (name === "op" && args.length === 1 && args[0][0] === '"' && string(args[0], 0) === args[0].length && only("limits")) {
      const limits = named.get("limits") ?? "#false";
      if (args[0].includes("\\") || !["#true", "#false"].includes(limits)) return null;
      return [node("style", limits === "#true" ? "\\operatorname*" : "\\operatorname", [[...args[0].slice(1, -1)].map(sym)])];
    }
    if (name === "attach" && args.length === 1 && named.size && only("t", "b")) {
      const out = [node("group", "", [parse(args[0])])];
      for (const [which, key] of [["_", "b"], ["^", "t"]]) {
        if (!named.has(key)) continue;
        if (last(out).kind === "script") addScript(last(out), which, parse(named.get(key)));
        else out.push(node("script", which, [parse(named.get(key))]));
      }
      return out;
    }
    if (named.size) return null;
    if (args.length === 2) {
      const [kind, tex] = { frac: ["frac", "\\frac"], binom: ["frac", "\\binom"], root: ["root", "\\sqrt"] }[name] ?? [];
      if (kind) return [node(kind, tex, args.map(parse))];
      if (name === "underbrace" || name === "overbrace") return [node("accent", `\\${name}`, [parse(args[0])]), node("script", name === "overbrace" ? "^" : "_", [parse(args[1])])];
    }
    if (args.length !== 1) return null;
    if (name === "sqrt") return [node("sqrt", "\\sqrt", [parse(args[0])])];
    if (name === "display" || name === "inline") {
      const inside = parse(args[0]);
      if (inside.length !== 1 || !["\\frac", "\\binom"].includes(inside[0].tex)) return null;
      return [node("frac", `\\${name === "display" ? "d" : "t"}${inside[0].tex.slice(1)}`, inside[0].slots)];
    }
    const around = keyOf(AROUND, name);
    if (around) return [node("fence", around.split(" ").map(delimiter).join(" "), [parse(args[0])])];
    if (name === "lr") return lr(args[0]);
    if (name === "limits") return match(SCRIPTED, this.text, this.closing()) ? [node("limits", "", [parse(args[0])])] : null;
    const accent = keyOf(names.accents, name);
    if (accent) {
      const inside = parse(args[0]);
      const wide = { "\\hat": "\\widehat", "\\tilde": "\\widetilde", "\\vec": "\\overrightarrow" }[accent];
      return [node("accent", wide && inside.length > 1 ? wide : accent, [inside])];
    }
    const style = keyOf(names.styles, name);
    if (!style) return null;
    const inside = parse(args[0]);
    const n = inside.length === 1 ? inside[0] : null;
    if (n?.kind === "text" && n.tex === "\\text" && (name === "bold" || name === "italic")) return [node("text", name === "bold" ? "\\textbf" : "\\textit", n.slots)];
    if ((name === "bold" && n?.tex === "\\mathrm") || (name === "upright" && n?.tex === "\\boldsymbol")) return [node("style", "\\mathbf", n.slots)];
    return [node("style", style, [inside])];
  }
  matrix(name, rows, named) {
    if ([...named.keys()].some((k) => k !== "delim")) return null;
    if (name === "cases") return named.size || rows.length > 1 ? null : [node("matrix", "cases", ...each(rows[0]))];
    const wanted = named.get("delim") ?? "";
    const delim = { '"("': "pmatrix", '"||"': "Vmatrix", "#none": "matrix" }[wanted] ?? keyOf(DELIMITERS, wanted);
    if (!delim) return null;
    if (name === "vec") {
      if (rows.length > 1) return null;
      rows = rows[0].map((x) => [x]);
    }
    if (rows.length && delim === "matrix" && rows.every((l) => l.length === 1 && l[0].includes("&"))) return [node("matrix", "split", ...each(rows.map((l) => l[0])))];
    const cols = Math.max(0, ...rows.map((l) => l.length));
    return cols ? [node("matrix", delim, rows.flatMap((l) => [...l, ...Array(cols - l.length).fill("")]).map(parse), cols)] : null;
  }
}
function lr(inside) {
  const r = parse(inside);
  if (r.length === 1 && r[0].kind === "fence") return [...r];
  const ends = r.length ? [r[0], last(r)].map((n) => n.kind === "sym" && `${OPEN}${CLOSE}|‖/\\`.includes(look(n.tex))) : [false, false];
  if (!ends[0] && !ends[1]) return null;
  const [a, b] = [ends[0] ? delimiter(look(r[0].tex)) : ".", ends[1] && r.length > 1 ? delimiter(look(last(r).tex)) : "."];
  return [node("fence", `${a} ${b}`, [r.slice(a !== "." ? 1 : 0, r.length - (b !== "." ? 1 : 0))])];
}
/** Rows of cells, each as long as the longest */
function even(rows) {
  const cols = Math.max(1, ...rows.map((r) => r.length));
  return [rows.flatMap((r) => [...r, ...Array.from({ length: cols - r.length }, () => row())]), cols];
}
function parseLines(text) {
  const [cells, cols] = new Reader(text.trim()).lines();
  if (cells.some((c) => c.some((n) => n.kind === "limits"))) throw new Unsure(); // nothing went above or below
  return [cells, cols];
}
/** Lines that are arguments of their own */
function each(texts) {
  return even(texts.map((text) => {
    const [cells, cols] = parseLines(text);
    if (cells.length !== cols) throw new Unsure();
    return cells;
  }));
}
/** The pieces of a formula in Typst's notation. Several lines, or places that are aligned, become a matrix without a name. */
export function parse(text) {
  text = text.trim();
  try {
    const [cells, cols] = parseLines(text);
    return cells.length === 1 ? cells[0] : row([node("matrix", "", cells, cols)]);
  } catch (e) {
    if (e instanceof Unsure) return row([node("raw", text)]);
    throw e;
  }
}
/** The same, or null if it is not finished */
export function tryParse(text) {
  try {
    return parse(text);
  } catch (e) {
    if (e instanceof FormulaError || e instanceof RangeError) return null;
    throw e;
  }
}
export { write as toTex }; // so that one can stand for the other
export const packages = () => [];

// ── formulas within a document ──
/** The formula that the cursor is in, or at an edge of: as formula.js has it */
export function formulaAt(text, at) {
  const dollars = [];
  mark(text, 0, [], false, dollars);
  for (let i = 0; i + 1 < dollars.length; i += 2) {
    const [a, b] = [dollars[i], dollars[i + 1]];
    if (a > at || at > b + 1) continue;
    if (b - a > LONGEST) return null;
    const body = text.slice(a + 1, b);
    return { start: a, end: b + 1, inner: [a + 1, b], kind: /^\s/.test(body) && /\s$/.test(body) ? "display" : "inline", body, lines: false };
  }
  return null;
}
/** With the end of its last line, if that has a comment: the dollar would belong to it */
export const whole = (text) => (/\/\/[^\n]*$/.test(text) ? `${text}\n` : text);
/** A formula as it goes into the document */
export function wrap(text, kind) {
  if (kind === "inline") return `$${whole(text)}$`;
  if (!text.includes("\n") && whole(text) === text) return `$ ${text} $`;
  return `$\n${text.split("\n").map((line) => `  ${line}`).join("\n")}\n$`;
}
