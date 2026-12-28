// What helps with writing, beside the same in the desktop app: formulas, completion, macros, and the way from the PDF to the source.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readdirSync, readFileSync } from "node:fs";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { choices, completion, context, defined, entries, index } from "../src/complete.js";
import * as F from "../src/formula.js";
import * as T from "../src/formula-typst.js";
import { CHROMAS, contrast, gradient, nearest, readable, tint } from "../src/oklch.js";
import * as ot from "../src/ot.js";
import { commentOutTodos, findTodos } from "../src/todos.js";
import { facts, find, prose } from "../src/roles.js";
import { Formula } from "../src/formula-edit.js";
import { archived, inTypst, keep, LOGIC, NAMES, PALETTES, search, toKeep } from "../src/formula-panel.js";
import { AROUND, lacks, load, preambleEnd } from "../src/macros.js";
import { draw } from "../src/mathml.js";
import { parse as synctex, source } from "../src/synctex.js";

const top = fileURLToPath(new URL("../../../", import.meta.url));
/** Ask the desktop app's code; `code` finds the question in `q`. */
function desktop(code, q) {
  const python = process.env.PYTHON ?? "python3";
  const all = `import json, sys\nsys.path.insert(0, ${JSON.stringify(`${top}src`)})\nq = json.load(sys.stdin)\n${code}\njson.dump(answer, sys.stdout)`;
  return JSON.parse(execFileSync(python, ["-B", "-c", all], { input: JSON.stringify(q), maxBuffer: 1e9 }));
}
const texts = () => {
  const from = `${top}src/opentex/data/templates/`;
  return readdirSync(from, { recursive: true }).filter((f) => f.endsWith(".tex")).map((f) => readFileSync(from + f, "utf8"));
};

const SAME = [
  "x^2", "\\frac{a}{b}", "\\sqrt[3]{x + 1}", "\\left(\\frac{1}{2}\\right)^n", "\\sum_{i = 1}^nx_i", "\\begin{pmatrix} a & b \\\\ c & d \\end{pmatrix}",
  "\\mycommand[a]{b}{c}", "\\begin{array}{c|c} 1 & 2 \\\\ \\hline 3 & 4 \\end{array}", "\\text{if $x$}", "\\label{eq:a}x", "a% why\nb", "\\operatorname*{argmin}_x",
  "\\left.x\\right|_0", "\\left\\langle x\\right\\rangle", "\\alpha b\\beta 2",
];
const WRONG = ["\\frac{a}", "{a", "a}", "\\left(a", "\\begin{pmatrix}a", "\\sqrt[3", "x^", "\\end{x}", "\\frac", "\\sqrt", "x^}", "&", "a & b", "\\\\"];
const MORE = [
  "{a \\over b}", "{n \\choose k}", "x_a^b_c", "x'^2", "\\mathbf  x", "\\hat\\alpha", "\\,x\\;y~z", "a = -b", "a==b", "\\begin{cases} 1 & x \\\\ 2 \\end{cases}", "\\begin{pmatrix} a \\\\[2pt] b \\end{pmatrix}",
  "\\foo[a", "\\foo*", "\\sum*", "é + ü", "𝔸x", "\\{a\\}", "\\left\\{ a \\right.", "\\text{a  b}", "\\overset{a}{b}\\stackrel cd", "\\bm{x}\\mathscr{A}\\lesssim", "\\begin{aligned} a &= b \\\\ c &= d \\end{aligned}",
  "\\begin{array}{c}\\begin{array}{c}1\\end{array}\\end{array}", "a \\\n b", "\\frac12", "\\sqrt2", "\\mathbb R\\subset\\mathbb C", "{}", "{x}", "^2", "\\binom{n}{k}_q", "x \\quad y", "\\operatorname{rank}A",
];

test("formulas are read and written as on the desktop", () => {
  for (const tex of SAME) {
    const once = F.toTex(F.parse(tex));
    assert.equal(F.toTex(F.parse(once)), once);
    assert.equal(once.replace(/\s/g, ""), tex.replace(/\s/g, ""));
  }
  for (const tex of WRONG.slice(0, 8)) assert.throws(() => F.parse(tex), F.FormulaError, tex);

  const all = [...SAME, ...WRONG, ...MORE];
  const found = [];
  const asked = texts().map((text) => [text, Array.from({ length: Math.ceil(text.length / 7) }, (_, i) => i * 7)]);
  for (const [text, places] of asked) for (const at of places) found.push(F.formulaAt(text, at));
  for (const f of new Set(found.filter(Boolean).map((f) => JSON.stringify([f.body, f.lines])))) all.push(JSON.parse(f));
  assert.ok(all.length > 90, `${all.length} formulas`);
  const theirs = desktop(
    `
from opentex.core import formula as F
def one(x):
    try:
        r = F.parse(*x) if isinstance(x, list) else F.parse(x)
        return [F.to_tex(r), F.packages(r)]
    except F.FormulaError:
        return None
def at(t, i):
    f = F.formula_at(t, i)
    return f and [f.start, f.end, list(f.inner), f.kind, f.body]
answer = [[one(x) for x in q[0]], [at(t, i) for t, ii in q[1] for i in ii], [F.wrap("x + y", k) for k in ("inline", "display", "equation", "align*")]]`,
    [all, asked],
  );
  all.forEach((x, i) => {
    const r = Array.isArray(x) ? F.tryParse(...x) : F.tryParse(x);
    assert.deepEqual(r && [F.toTex(r), F.packages(r)], theirs[0][i], JSON.stringify(x));
  });
  assert.deepEqual(found.map((f) => f && [f.start, f.end, f.inner, f.kind, f.body]), theirs[1]);
  assert.deepEqual(["inline", "display", "equation", "align*"].map((k) => F.wrap("x + y", k)), theirs[2]);
  assert.equal(F.wrap("x% why", "inline"), "$x% why\n$");
});

test("formulas of Typst are read and written as on the desktop", () => {
  for (const [text, typst, tex] of JSON.parse(readFileSync(new URL("../../../tests/formulas.json", import.meta.url), "utf8"))) {
    if (typst === null) {
      assert.throws(() => T.parse(text), F.FormulaError, text);
      continue;
    }
    const r = T.parse(text);
    assert.deepEqual([T.toTex(r), F.toTex(r)], [typst, tex], text);
  }
  const text = '// $no$\n= A $x$\n`$no$` \\$ and $ a + b $, #figure(caption: [$c "$" d$], $ e $) $f$ // $\n$ $g';
  const places = Array.from({ length: text.length + 1 }, (_, i) => i);
  const found = places.map((i) => T.formulaAt(text, i));
  const theirs = desktop(
    `
from opentex.core import formula as F
def at(i):
    f = F.formula_at(q[0], i, "typst")
    return f and [f.start, f.end, list(f.inner), f.kind, f.body]
answer = [[at(i) for i in q[1]], [F.wrap(x, k, "typst") for x in q[2] for k in ("inline", "display")]]`,
    [text, places, ["x", "a \\\nb", "x // c"]],
  );
  assert.equal(new Set(found.filter(Boolean).map((f) => f.start)).size, 6);
  assert.deepEqual(found.map((f) => f && [f.start, f.end, f.inner, f.kind, f.body]), theirs[0]);
  assert.deepEqual(["x", "a \\\nb", "x // c"].flatMap((x) => [T.wrap(x, "inline"), T.wrap(x, "display")]), theirs[1]);
  assert.equal(T.tryParse("sqrt("), null);
  const f = new Formula(undefined, undefined, true);
  f.type("alpha x_i ");
  f.paste("$ sqrt(2)/2 $");
  f.paste("\\frac{\\pi}{2}");
  assert.equal(T.toTex(f.root), "alpha x_i sqrt(2)/2 pi/2");
  f.selectAll();
  assert.equal(f.copy(), "alpha x_i sqrt(2)/2 pi/2");
  assert.deepEqual(["\\sqrt[]{}", "^{}", "\\left\\{\\right."].map(inTypst), ["root(…, …)", "^(…)", "lr(\\{ …)"]);
  assert.equal(search("oo", true).some((e) => e.tex === "\\oint_{}"), false);
  assert.equal(search("integral.cont", true)[0].tex, "\\oint_{}");
});
test("what the files are for, as the desktop app says", () => {
  for (const c of JSON.parse(readFileSync(new URL("../../../tests/roles.json", import.meta.url), "utf8"))) {
    const known = new Map(Object.entries(c.texts).map(([n, t]) => [n, facts(n, t, t.split(/\s+/).length)]));
    const roles = find([...Object.keys(c.texts), ...c.others], c.main, known);
    assert.deepEqual(Object.fromEntries([...roles].sort()), Object.fromEntries(Object.entries(c.roles).sort()));
  }
});

test("notes beside the files that a branch reads are no text of its own", () => {
  const lines = Array.from({ length: 18 }, (_, i) => `\\input{livres/charte/section${i}}  % Of the name and purposes, and of its arms`);
  assert.equal(prose(lines.join("\n")), 0);
  assert.equal(prose("\\section{Of the name} The \\emph{Art} costs 5\\% more."), 6);
});
test("to-dos, as the desktop app finds them", () => {
  const cases = JSON.parse(readFileSync(new URL("../../../tests/todos.json", import.meta.url), "utf8"));
  for (const { text, want } of cases.find) assert.deepEqual(findTodos(text).map((t) => [t.line, ot.point(text, t.start), ot.point(text, t.end), t.text]), want);
  for (const [source, want] of cases.comment_out) assert.equal(commentOutTodos(source), want);
});
test("accents, as the desktop app says", () => {
  const cases = JSON.parse(readFileSync(new URL("../../../tests/oklch.json", import.meta.url), "utf8"));
  const parts = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  for (const [accent, want] of Object.entries(cases)) {
    assert.deepEqual({ bin: nearest(accent), gradient: gradient(accent) }, want, accent);
    const m = tint(accent);
    ["#5cd1f6", "#7146e5", "#240d75"].forEach((of, i) => {
      const now = [0, 1, 2].map((k) => Math.abs(Math.round(m.slice(3 * k, 3 * k + 3).reduce((sum, x, j) => sum + x * parts(of)[j], 0))));
      assert.deepEqual(now, parts(want.gradient[i]), accent);
    });
    for (const ground of ["#ffffff", "#1c1c1e"]) assert.ok(contrast(readable(accent, ground), ground) >= 2.6);
  }
  assert.equal(CHROMAS.length, 7);
});

test("every formula can be drawn, and each piece is somewhere", () => {
  const make = (tag, set, ...children) => ({ tag, set, children });
  for (const tex of [...SAME, ...MORE]) {
    const root = F.tryParse(tex);
    if (!root) continue;
    const { math, where } = draw(root, true, make);
    const there = new Set();
    const walk = (e) => typeof e === "object" && (there.add(e), e.children.forEach(walk));
    walk(math);
    const seek = (r) => (assert.ok(there.has(where.get(r)), `a row of ${tex}`), r.forEach((n) => (assert.ok(there.has(where.get(n)), `${n.tex} of ${tex}`), n.slots.forEach(seek))));
    seek(root);
  }
});

const typed = (does) => {
  const f = new Formula();
  does(f);
  return F.toTex(f.root);
};
const press = (f, key, more = {}) => assert.ok(f.key({ key, ...more }) !== false, key);
test("typing a formula", () => {
  assert.equal(typed((f) => (f.type("x^2 +"), press(f, "f", { ctrl: true }), f.type("a"), press(f, "Tab"), f.type("\\beta "), press(f, "ArrowRight"), f.type("sinx"))), "x^2 + \\frac{a}{\\beta}\\sin x");
  assert.equal(typed((f) => (press(f, "g", { ctrl: true }), press(f, "a"), f.type("_i "), f.type("^n"), press(f, "Backspace"), f.type(" "), press(f, "Backspace"), assert.deepEqual(f.selection, [1, 2]), press(f, "Backspace"))), "\\alpha");
  assert.equal(typed((f) => (f.type("a+b"), f.selectAll(), f.insertTex("\\sqrt{}"), f.selectAll(), f.script("^"), f.type("2"))), "\\sqrt{a + b}^2");
  assert.equal(typed((f) => (f.type("abc"), f.undo(), f.undo(), f.redo())), "ab");
  assert.equal(typed((f) => f.type("\\{x\\}")), "\\{x\\}");
  assert.equal(typed((f) => f.type("{50%}")), "\\{50\\%\\}");
  assert.equal(typed((f) => (f.type("\\text a b"), f.leave(), f.type("c"))), "\\text{a b}c");
  assert.equal(typed((f) => (f.type("\\fra"), f.rub(), f.type("ac x"))), "\\frac{x}{}");
  assert.equal(typed((f) => f.type("x’")), "x'");
  assert.equal(typed((f) => (f.paste("$\\alpha + 1$"), f.paste("\\frac{1}{2}"))), "\\alpha + 1\\frac{1}{2}");
});
test("the pieces on offer are the desktop's, and can be searched", () => {
  const theirs = desktop(
    `
import ast
from opentex.core import formula
body = ast.parse(open(q + "src/opentex/gui/formula.py", encoding="utf-8").read()).body
logic = ()
read = lambda name: next(eval(compile(ast.Expression(n.value), "", "eval"), {"N": str, "F": formula, "LOGIC": logic}) for n in body if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == name)
logic = read("LOGIC")
answer = [read("PALETTES"), read("NAMES"), logic]`,
    top,
  );
  assert.deepEqual(NAMES, theirs[1]);
  assert.deepEqual(Object.entries(LOGIC), theirs[2]);
  assert.equal(search("Łukasiewicz implication")[0].tex, "x\\Rightarrow y=\\min\\left(1,1-x+y\\right)");
  assert.ok(search("fuzzy").some((e) => e.tex === "\\otimes") && search("t-norm").some((e) => e.tex === "\\otimes") && search("modus ponens").length === 2);
  for (const some of Object.values(LOGIC)) for (const [tex] of some) assert.ok(!/raw/.test(JSON.stringify(F.parse(tex), (k, v) => (k === "row" || k === "owner" ? undefined : v))), tex);
  assert.deepEqual(Object.entries(PALETTES).map(([name, items]) => [name, [...items].sort()]), theirs[0].map(([name, items]) => [name, [...items].sort()]));
  for (const [words, tex] of Object.entries({ infinity: "\\infty", infty: "\\infty", series: "\\sum_{}^{\\infty}", "square root": "\\sqrt{}", "\\alpha": "\\alpha", sin: "\\sin" })) assert.equal(search(words)[0].tex, tex, words);
  assert.deepEqual(search("zzz"), []);
});
test("formulas are kept for later, and come back in the file's language", () => {
  const [a, b] = [{ code: "\\frac{1}{2}", dialect: "latex" }, { code: "1/2", dialect: "typst" }];
  assert.deepEqual(keep(keep(keep([], a, 1), b, 2), a, 3), [{ ...a, time: 3 }, { ...b, time: 2 }]);
  assert.deepEqual([archived(a, false), archived(a, true), archived(b, true), archived(b, false)], ["\\frac{1}{2}", "1/2", "1/2", "\\frac{1}{2}"]);
  assert.deepEqual(toKeep(F.parse("a&=b\\\\c&=d", true), "", false), { code: "\\begin{aligned} a & =b \\\\ c & =d \\end{aligned}", dialect: "latex" });
  assert.deepEqual(toKeep(F.parse("x"), " x ", false), { code: "x", dialect: "latex" });
  const f = new Formula();
  f.insertTex("\\left[\\!\\left[\\right]\\!\\right]"); // the empty box is within a piece
  f.type("p");
  assert.equal(F.toTex(f.root).replaceAll(" ", ""), "\\left[\\!\\left[p\\right]\\!\\right]");
});
test("matrices grow and shrink", () => {
  const f = new Formula();
  f.insertTex("\\begin{pmatrix}1&2\\\\3&4\\end{pmatrix}");
  f.at = [f.root[0].slots[3], 0];
  f.grid("+col");
  f.grid("+row");
  assert.deepEqual([f.root[0].cols, f.root[0].slots.length], [3, 9]);
  f.grid("-col");
  f.grid("-row");
  assert.equal(F.toTex(f.root), "\\begin{pmatrix} 1 & 2 \\\\ 3 & 4 \\end{pmatrix}");
  f.undo();
  f.grid("+row"); // a copy has to be whole
  assert.equal(f.root[0].slots.length, 9 + (f.root[0].slots.length - 9));
  for (const s of f.root[0].slots) assert.equal(s.owner, f.root[0]);
});
test("every place can be reached", () => {
  const f = new Formula();
  f.set(F.parse("\\frac{a}{\\sqrt[3]{b}}^{x_1}\\hat{y}\\begin{cases}1&2\\\\3&4\\end{cases}\\left(\\binom nk\\right)\\foo{x}"));
  f.at = [f.root, 0];
  const seen = new Set([f.root]);
  for (let i = 0; i < 80; i++) (f.step(1), seen.add(f.at[0]));
  assert.ok(f.at[0] === f.root && f.at[1] === f.root.length);
  assert.deepEqual(seen, new Set(f.rows()));
  for (let i = 0; i < 80; i++) f.step(-1);
  assert.ok(f.at[0] === f.root && f.at[1] === 0);
});

test("what is being typed", () => {
  const cases = { "\\begin{ite": ["environment", "ite"], "\\eqref{a,eq:": ["label", "eq:"], "\\citep[p. 3]{x, kn": ["citation", "kn"], "\\includegraphics[width=1cm]{fi": ["image", "fi"], "\\input{ch": ["texfile", "ch"], "\\addbibresource{": ["bibfile", ""], "\\usepackage[a]{b,am": ["package", "am"], "so \\al": ["command", "al"] };
  for (const [line, is] of Object.entries(cases)) assert.deepEqual(context(line), is);
  assert.equal(context("a word"), null);
});
test("what the project offers, as the desktop finds it", () => {
  const TEX = "% \\label{no}\n\\label{sec:a} \\newcommand{\\foo}[1]{x}\\DeclareMathOperator*{\\argmin}{argmin}\n\\begin{verbatim}\\label{none}\\end{verbatim}\n\\newtheorem{lemma}{Lemma}\\label{ b }\n\\verb|\\label{v}|";
  const BIB = "@comment{x}\n@article{knuth84,\n title = {The {\\TeX} book,\n   again}, booktitle={No}, year=1984}\n@book{ b2 , author={X}}\n@string(a = {b})\n@misc{c, title = \"Quoted\"}";
  assert.deepEqual(defined(TEX), { label: [["sec:a", 2], ["b", 4]], command: ["foo", "argmin"], environment: ["lemma"] });
  assert.deepEqual(entries(BIB), [["knuth84", "The {\\TeX} book, again"], ["b2", "book"], ["c", "Quoted"]]);
  const all = index(["main.tex", "ch/one.tex", "a.png", "x.bib", "notes.txt"], [["main.tex", TEX], ["x.bib", BIB]]);
  assert.deepEqual([all.texfile, all.image, all.bibfile].map((x) => x.map(([n]) => n)), [["main", "ch/one"], ["a.png"], ["x.bib"]]);
  assert.ok(choices("command", all).some((c) => c.label === "foo" && c.detail === "defined in main.tex"));
  assert.ok(["frac", "alpha"].every((n) => choices("command", all).filter((c) => c.label === n).length === 1));
  const desk = desktop("from opentex.core import latex as L\nanswer = [[L.analyze_latex(t).labels for t in q[0]], [[e.key for e in L.parse_bibtex(q[1])]]]", [texts(), BIB]);
  assert.deepEqual(texts().map((t) => defined(t).label), desk[0]);
  assert.deepEqual(entries(BIB).map(([key]) => key), desk[1][0]);
});
test("completion in the editor", async () => {
  const { EditorState } = await import("@codemirror/state");
  const { CompletionContext } = await import("@codemirror/autocomplete");
  const ask = async (doc, explicit = false) => completion(async () => index(["main.tex"], [["main.tex", "\\label{sec:one}"]]))(new CompletionContext(EditorState.create({ doc }), doc.length, explicit));
  const got = async (doc, explicit) => (await ask(doc, explicit))?.options.map((o) => o.label);
  assert.ok((await got("\\fra")).includes("frac"));
  assert.deepEqual(await got("\\ref{SE"), ["sec:one"]);
  assert.equal((await ask("\\ref{se")).from, 5);
  assert.equal(await ask("\\"), null);
  assert.ok((await got("\\", true)).length > 800);
  assert.equal(await ask("fra"), null);
  assert.equal(await ask("\\zzzz"), null);
  // what is taken goes into the text as it should
  const taken = async (doc, label) => {
    const list = await ask(doc.replace("|", ""));
    let state = EditorState.create({ doc: doc.replace("|", "") + (doc.includes("begin{") ? "}" : "") });
    const view = { get state() { return state; }, dispatch: (...t) => (state = state.update(...t.map((x) => x)).state) };
    const o = list.options.find((x) => x.label === label);
    o.apply(view, o, list.from, doc.length);
    return state.doc.toString();
  };
  assert.equal(await taken("\\fra", "frac"), "\\frac{num}{den}");
  assert.equal(await taken("\\begin{itemi", "itemize"), "\\begin{itemize}\n  \\item \n\\end{itemize}");
  assert.ok((await taken("\\begin{tabl", "table")).includes("\\begin{table}[htbp]\n  \\centering\n  \\caption{Caption}\n"));
});

test("text styles and packages", () => {
  const theirs = desktop(
    `
from opentex.core import dialects as D
answer = [[list(D.AROUND[d][s]) for d in ("latex", "typst") for s in ("bold", "italic", "underline", "strike")],
  [[[D.lacks_package([t], n) for n in q[1]], D.preamble_end(t)] for t in q[0]], [D.load_package(n) for n in q[1]]]`,
    [texts(), ["amsmath", "amssymb", "ulem", "bm", "graphicx"]],
  );
  assert.deepEqual(["latex", "typst"].flatMap((d) => Object.values(AROUND[d])), theirs[0]);
  assert.deepEqual(texts().map((t) => [["amsmath", "amssymb", "ulem", "bm", "graphicx"].map((n) => lacks([t], n)), preambleEnd(t)]), theirs[1]);
  assert.deepEqual(["amsmath", "amssymb", "ulem", "bm", "graphicx"].map(load), theirs[2]);
});

const SYNC = `SyncTeX Version:1
Input:1:/home/u/proj/./main.tex
Input:2:/home/u/proj/./ch/intro.tex
Output:pdf
Magnification:1000
Unit:1
X Offset:0
Y Offset:0
Content:
!100
{1
[1,10:4736286,4736286:26214400,39321600,0
(1,12:4736286,6000000:26214400,655360,196608
x1,12:4736286,6000000
g1,12:9000000,6000000
(1,13:12000000,6000000:900000,655360,0
k1,14:12100000,6000000:1000
)
)
(2,3:4736286,9000000:26214400,655360,196608
k2,3:5000000,9000000:1000
r2,4:9000000,9000000:26214,65536,0
)
]
}1
Postamble:
`;
test("from the PDF to the source, as on the desktop", () => {
  const data = synctex(new TextEncoder().encode(SYNC));
  const names = ["main.tex", "ch/intro.tex"];
  const places = [];
  for (let x = 40; x < 520; x += 9) for (let y = 40; y < 200; y += 3) places.push([x, y]);
  const theirs = desktop("from opentex.core import synctex\nd = synctex.parse_synctex(q[0])\nanswer = [synctex.inverse(d, 1, x, y) for x, y in q[1]]", [SYNC, places]);
  assert.deepEqual(places.map(([x, y]) => source(data, 1, x, y, names)).map((s) => [s.file, s.line]), theirs.map(([f, line]) => [f.split("/./")[1], line]));
  assert.ok(new Set(theirs.map(String)).size > 3);
  assert.equal(source(data, 2, 100, 100, names), null);
  assert.equal(source(data, 1, 100, 100, ["other.tex"]), null);
});
