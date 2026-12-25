// How a formula looks: MathML, which the tablets' web engines draw by themselves.
import * as F from "./formula.js";

const LETTERS = { // where Unicode has the alphabets of mathematics: capitals, small letters, digits
  "\\mathbf": [0x1d400, 0x1d41a, 0x1d7ce], "\\boldsymbol": [0x1d468, 0x1d482, 0x1d7ce], "\\bm": [0x1d468, 0x1d482, 0x1d7ce],
  "\\mathsf": [0x1d5a0, 0x1d5ba, 0x1d7e2], "\\mathtt": [0x1d670, 0x1d68a, 0x1d7f6], "\\mathbb": [0x1d538, 0x1d552, 0x1d7d8],
  "\\mathcal": [0x1d49c, 0x1d4b6], "\\mathscr": [0x1d49c, 0x1d4b6], "\\mathfrak": [0x1d504, 0x1d51e],
};
const OLDER = { // these were in Unicode before the others
  "\\mathbb": { C: "ℂ", H: "ℍ", N: "ℕ", P: "ℙ", Q: "ℚ", R: "ℝ", Z: "ℤ" },
  "\\mathcal": { B: "ℬ", E: "ℰ", F: "ℱ", H: "ℋ", I: "ℐ", L: "ℒ", M: "ℳ", R: "ℛ", e: "ℯ", g: "ℊ", o: "ℴ" },
  "\\mathfrak": { C: "ℭ", H: "ℌ", I: "ℑ", R: "ℜ", Z: "ℨ" },
};
OLDER["\\mathscr"] = OLDER["\\mathcal"];
export function styled(char, style) {
  const [big, small, digit] = LETTERS[style] ?? [];
  if (OLDER[style]?.[char]) return OLDER[style][char];
  const from = /^[A-Z]$/.test(char) ? [big, "A"] : /^[a-z]$/.test(char) ? [small, "a"] : /^\d$/.test(char) ? [digit, "0"] : [];
  return from[0] ? String.fromCodePoint(from[0] + char.charCodeAt(0) - from[1].charCodeAt(0)) : char;
}
const OVER = { line: "‾", brace: "⏞", under: "_", underbrace: "⏟", "→": "→", "←": "←" };
const NARROW = { stretchy: "false", lspace: "0", rspace: "0" };
const NS = "http://www.w3.org/1998/Math/MathML";
const inPage = (tag, set, ...children) => {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(set)) e.setAttribute(k, v);
  e.append(...children);
  return e;
};

/** → { math, where }: the element, and which element shows a piece or a row. `big`: as in a displayed formula */
export function draw(root, big, make = inPage) {
  const where = new Map();
  const rowOf = (r, style, big) => {
    const out = [];
    for (let i = 0; i < r.length; i++) {
      const n = r[i];
      let shown = n.kind === "script" ? make("mrow", {}) : piece(n, style, big);
      if (n.kind === "script") i--;
      else where.set(n, shown);
      for (; r[i + 1]?.kind === "script"; i++) where.set(r[i + 1], (shown = scripts(shown, r[i + 1], big && limits(n))));
      out.push(shown);
    }
    const e = make("mrow", {}, ...(r.length ? out : [make("mi", { class: "hole", mathvariant: "normal" }, "□")]));
    where.set(r, e);
    return e;
  };
  const limits = (n) => n.tex in F.SUMS || F.LIMITS.has(n.tex) || ["\\operatorname*", "\\underbrace", "\\overbrace"].includes(n.tex);
  const scripts = (base, n, above) => {
    const slots = n.slots.map((s) => rowOf(s, "", false));
    const [sub, sup, both] = above ? ["munder", "mover", "munderover"] : ["msub", "msup", "msubsup"];
    return make(n.tex === "_^" ? both : n.tex === "_" ? sub : sup, {}, base, ...slots);
  };
  const bracket = (char, side) => (char === "." ? make("mrow", {}) : make("mo", { fence: "true", stretchy: "true", symmetric: "true", form: side, lspace: "0", rspace: "0" }, char));
  const symbol = (tex, style, big) => {
    if (tex in F.SPACES) return make("mspace", { width: `${Math.max(0.05, F.SPACES[tex])}em` });
    const char = F.look(tex);
    if (F.isFunction(tex)) return make("mo", { form: "prefix", lspace: "0.08em", rspace: "0.17em", stretchy: "false", movablelimits: "false" }, char.replace(" ", " "));
    if (tex in F.SUMS || tex in F.INTEGRALS) return make("mo", { largeop: big ? "true" : "false", movablelimits: "false", stretchy: "false" }, char);
    if (char === "′") return make("msup", {}, make("mrow", {}), make("mo", NARROW, char));
    if (/^[\d.]$/.test(char)) return make("mn", {}, styled(char, style));
    if (/^\p{L}$/u.test(char)) {
      const upright = style ? style !== "\\mathit" : /[Α-Ω]/.test(char);
      return make("mi", upright ? { mathvariant: "normal" } : {}, styled(char, style));
    }
    if (F.isOperator(tex)) return make("mo", { stretchy: "false" }, char);
    if (/[,;:!/∗]/.test(char)) return make("mo", {}, char);
    return make("mo", NARROW, char);
  };
  const piece = (n, style, big) => {
    const slot = (k, how = style, large = big) => rowOf(n.slots[k], how, large);
    switch (n.kind) {
      case "sym": return symbol(n.tex, style, big);
      case "raw": {
        if (n.tex === "dif" || n.tex === "Dif") return make("mrow", {}, make("mspace", { width: "0.17em" }), make("mi", { mathvariant: "normal" }, n.tex[0])); // Typst's differential
        const words = n.tex.replace(/\s+/g, " ").trim();
        return make("mtext", { class: "raw" }, words.length < 42 ? words : `${words.slice(0, 40)}…`);
      }
      case "group": return make("mrow", {}, slot(0));
      case "style": return make("mrow", {}, slot(0, n.tex));
      case "text": {
        const letters = n.slots[0].map((x) => (where.set(x, make("mtext", { class: n.tex.slice(1) }, x.tex === " " ? "\u00a0" : x.tex)), where.get(x)));
        const e = make("mrow", {}, ...(letters.length ? letters : [make("mi", { class: "hole", mathvariant: "normal" }, "□")]));
        where.set(n.slots[0], e);
        return make("mrow", {}, e);
      }
      case "frac": {
        const binom = n.tex.includes("binom");
        const how = { ...(binom ? { linethickness: "0" } : {}), ...(/tfrac|tbinom/.test(n.tex) ? { displaystyle: "false" } : /dfrac|cfrac|dbinom/.test(n.tex) ? { displaystyle: "true" } : {}) };
        const e = make("mfrac", how, slot(0, "", false), slot(1, "", false));
        return binom ? make("mrow", {}, bracket("(", "prefix"), e, bracket(")", "postfix")) : e;
      }
      case "stack": return make(n.tex === "\\underset" ? "munder" : "mover", {}, ...[slot(0, "", false), slot(1)].reverse());
      case "sqrt": return make("msqrt", {}, slot(0));
      case "root": return make("mroot", {}, ...[slot(0, "", false), slot(1)].reverse());
      case "accent": {
        const what = F.ACCENTS[n.tex];
        const mark = make("mo", { stretchy: what in OVER || n.tex.startsWith("\\wide") ? "true" : "false" }, OVER[what] ?? what);
        return make(what.startsWith("under") ? "munder" : "mover", what.startsWith("under") ? { accentunder: "true" } : { accent: "true" }, slot(0), mark);
      }
      case "fence": {
        const [left, right] = n.tex.split(" ").map(F.look);
        return make("mrow", {}, bracket(left, "prefix"), slot(0), bracket(right, "postfix"));
      }
    }
    const [left, right] = F.MATRICES[n.tex] ?? ["", ""];
    const lined = ["", "aligned", "split"].includes(n.tex);
    const lines = [];
    for (let k = 0; k < n.slots.length; k += n.cols)
      lines.push(make("mtr", {}, ...n.slots.slice(k, k + n.cols).map((s, i) => {
        const side = n.tex === "cases" ? "left" : lined && n.cols > 1 ? (i % 2 ? "left" : "right") : "center";
        const close = lined && i % 2 ? ";padding-left:0" : lined && n.cols > 1 ? ";padding-right:0.1em" : "";
        return make("mtd", { columnalign: side, style: `text-align:${side}${close}` }, rowOf(s, "", lined || n.tex === "gathered"));
      })));
    const table = make("mtable", lined || n.tex === "gathered" ? { displaystyle: "true" } : {}, ...lines);
    return make("mrow", {}, ...(left ? [bracket(F.look(left), "prefix")] : []), table, ...(right ? [bracket(F.look(right), "postfix")] : []));
  };
  return { math: make("math", big ? { display: "block" } : {}, rowOf(root, "", big)), where };
}
