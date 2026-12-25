// The formula editor: build a formula from pieces, and see its TeX, or its Typst, at the same time; or write
// that, and see the formula. As the desktop app's gui/formula.py.
import { $, el } from "./dom.js";
import * as F from "./formula.js";
import * as T from "./formula-typst.js";
import { Formula } from "./formula-edit.js";
import { draw } from "./mathml.js";

const m = (name, lines) => `\\begin{${name}}${lines}\\end{${name}}`;
export const PALETTES = {
  Fractions: ["\\frac{}{}", "\\tfrac{}{}", "\\sqrt{}", "\\sqrt[]{}", "\\binom{}{}", "^{}", "_{}", "_{}^{}", "\\overset{}{}", "\\underset{}{}"],
  Sums: ["\\sum_{}^{}", "\\sum_{}^{\\infty}", "\\sum_{}", "\\infty", "\\prod_{}^{}", "\\bigcup_{}^{}", "\\bigcap_{}^{}", "\\int", "\\int_{}^{}", "\\iint_{}", "\\iiint_{}", "\\oint_{}", "\\lim_{}", "\\max_{}"],
  Brackets: ["\\left(\\right)", "\\left[\\right]", "\\left\\{\\right\\}", "\\left|\\right|", "\\left\\|\\right\\|", "\\left\\langle\\right\\rangle", "\\left\\lfloor\\right\\rfloor", "\\left\\lceil\\right\\rceil", "\\left\\{\\right.", "\\left.\\right|", "\\overbrace{}^{}", "\\underbrace{}_{}"],
  Matrices: [m("matrix", "&\\\\&"), m("pmatrix", "&\\\\&"), m("bmatrix", "&\\\\&"), m("vmatrix", "&\\\\&"), m("pmatrix", "&&\\\\&&\\\\&&"), m("pmatrix", "\\\\{}"), m("cases", "&\\\\&"), m("aligned", "&\\\\&")],
  Accents: ["\\hat{}", "\\bar{}", "\\vec{}", "\\dot{}", "\\ddot{}", "\\tilde{}", "\\overline{}", "\\underline{}", "\\overrightarrow{}", "\\mathbf{A}", "\\mathrm{A}", "\\mathbb{R}", "\\mathcal{A}", "\\mathfrak{A}", "\\text{Aa}", "\\,", "\\quad"],
  Functions: [...F.FUNCTIONS].map((f) => "\\" + f),
  Greek: ["Greek (lowercase)", "Greek (variants)", "Greek (uppercase)"],
  Relations: ["Relations", "Negated relations"],
  Operators: ["Binary operators", "Sets & logic", "Dots"],
  Arrows: ["Arrows"],
  Other: ["Misc symbols", "Blackboard bold", "Calligraphic", "Fraktur"],
};
export const NAMES = { // for the search and for screen readers
  "\\frac{}{}": "fraction", "\\tfrac{}{}": "small fraction", "\\sqrt{}": "square root", "\\sqrt[]{}": "nth root", "\\binom{}{}": "binomial coefficient",
  "^{}": "superscript, power, or exponent", "_{}": "subscript or index", "_{}^{}": "subscript and superscript", "\\overset{}{}": "something above",
  "\\underset{}{}": "something below", "\\sum_{}^{}": "sum with limits", "\\sum_{}^{\\infty}": "sum to infinity, infinite series", "\\sum_{}": "sum over", "\\infty": "infinity",
  "\\prod_{}^{}": "product with limits", "\\bigcup_{}^{}": "union of many", "\\bigcap_{}^{}": "intersection of many", "\\int": "integral",
  "\\int_{}^{}": "integral with limits", "\\iint_{}": "double integral", "\\iiint_{}": "triple integral", "\\oint_{}": "contour integral", "\\lim_{}": "limit",
  "\\max_{}": "maximum", "\\left(\\right)": "parentheses", "\\left[\\right]": "square brackets", "\\left\\{\\right\\}": "braces",
  "\\left|\\right|": "absolute value or determinant", "\\left\\|\\right\\|": "norm", "\\left\\langle\\right\\rangle": "angle brackets",
  "\\left\\lfloor\\right\\rfloor": "floor, rounding down", "\\left\\lceil\\right\\rceil": "ceiling, rounding up", "\\left\\{\\right.": "brace on the left only",
  "\\left.\\right|": "bar on the right, evaluated at", "\\overbrace{}^{}": "brace above", "\\underbrace{}_{}": "brace below",
  "\\begin{matrix}&\\\\&\\end{matrix}": "matrix without brackets", "\\begin{pmatrix}&\\\\&\\end{pmatrix}": "matrix in parentheses",
  "\\begin{bmatrix}&\\\\&\\end{bmatrix}": "matrix in square brackets", "\\begin{vmatrix}&\\\\&\\end{vmatrix}": "determinant",
  "\\begin{pmatrix}&&\\\\&&\\\\&&\\end{pmatrix}": "matrix with three rows and columns", "\\begin{pmatrix}\\\\{}\\end{pmatrix}": "column vector",
  "\\begin{cases}&\\\\&\\end{cases}": "cases", "\\begin{aligned}&\\\\&\\end{aligned}": "aligned lines", "\\hat{}": "hat", "\\bar{}": "bar", "\\vec{}": "vector arrow",
  "\\dot{}": "dot above, derivative", "\\ddot{}": "two dots above, second derivative", "\\tilde{}": "tilde", "\\overline{}": "line above", "\\underline{}": "line below",
  "\\overrightarrow{}": "long arrow above", "\\mathbf{A}": "bold letters", "\\mathrm{A}": "upright letters", "\\mathbb{R}": "blackboard letters",
  "\\mathcal{A}": "calligraphic letters", "\\mathfrak{A}": "Fraktur letters", "\\text{Aa}": "text within a formula", "\\,": "thin space", "\\quad": "wide space",
};
const HOLLOW = { "\\mathbf{A}": "\\mathbf{}", "\\mathrm{A}": "\\mathrm{}", "\\text{Aa}": "\\text{}" }; // shown with a letter, inserted without
export const entries = (items) =>
  /^[\\^_]/.test(items[0]) ? items.map((tex) => ({ tex, name: NAMES[tex] ?? "" })) : F.GROUPS.filter((g) => items.includes(g.group)).flatMap((g) => g.symbols).filter((s) => /^(?:\\[A-Za-z]+(\{\w\})?|\\.)$/.test(s.cmd)).map((s) => ({ tex: s.cmd, name: s.name ?? "" }));
/** What a piece is called in Typst, with … for what goes into it */
export function inTypst(tex) {
  const fill = (r) => (r.forEach((n) => n.slots.forEach((s) => (s.length ? fill(s) : F.put(s, 0, [F.node("sym", "…")])))), r);
  return T.toTex(fill(F.parse(tex))).replaceAll('""', "");
}
/** What the words are about, from all palettes: by name or by TeX, or by Typst. The best first. */
export function search(words, typst = false) {
  const phrase = words.trim().toLowerCase().replace(/^\\/, "");
  const wanted = words.toLowerCase().split(/\s+/).filter(Boolean);
  const ranked = new Map();
  for (const [title, items] of Object.entries(PALETTES))
    for (const entry of entries(items)) {
      const { tex, name } = entry;
      const called = typst ? inTypst(tex) : "";
      const said = `${name} ${tex} ${called} ${name ? "" : title}`.toLowerCase();
      if (ranked.has(tex) || !wanted.every((w) => said.includes(w))) continue;
      const parts = said.match(/[\p{L}\p{N}_]+/gu) ?? [];
      const exactly = [tex.replace(/^\\/, "").toLowerCase(), name.toLowerCase(), called.toLowerCase()].includes(phrase);
      const far = (w) => (parts.includes(w) ? 0 : parts.some((p) => p.startsWith(w)) ? 1 : 2);
      ranked.set(tex, [exactly ? 0 : wanted.reduce((n, w) => n + far(w.replace(/^\\/, "")), 1), entry]);
    }
  return [...ranked.values()].sort((a, b) => a[0] - b[0]).map(([, e]) => e).slice(0, 120);
}
const KINDS = { inline: "At the cursor's position in-text", display: "On a line of its own", equation: "Numbered" };

let tabs = "Fractions";

/** `found`: from formulaAt, or null for a new formula; `text`: what it begins with; `typst`: in which language. → { tex, kind, packages } or null */
export function openFormula({ found, text, kind, typst }) {
  const L = typst ? T : F;
  const dialog = $("formula");
  const view = $("formula-view");
  const tex = $("formula-tex");
  const keys = $("formula-keys");
  const f = new Formula(() => changed(true), () => place(), typst);
  const lines = !!found?.lines;
  let where = new Map();
  let spots = null;
  let done;
  const kinds = $("formula-kind");
  kinds.replaceChildren(...[...new Set([...Object.keys(KINDS).filter((k) => !typst || k !== "equation"), kind])].map((k) => el("option", { value: k, textContent: KINDS[k] ?? k })));
  kinds.value = kind;
  kinds.disabled = lines;
  tex.ariaLabel = typst ? "The formula in Typst" : "The formula as TeX";
  tex.placeholder = typst ? "The same in Typst" : "The same as TeX";
  $("formula-ok").textContent = found ? "Update" : "Insert";

  // where things are, from the top left of what can be scrolled
  const rect = (e) => {
    const r = e.getBoundingClientRect();
    const o = view.getBoundingClientRect();
    const [left, top] = [r.left - o.left + view.scrollLeft, r.top - o.top + view.scrollTop];
    return { left, top, width: r.width, height: r.height, right: left + r.width, bottom: top + r.height };
  };
  f.places = () =>
    (spots ??= f.rows().map((row) => {
      const r = rect(where.get(row));
      return { row, rect: r, stops: row.length ? [rect(where.get(row[0])).left, ...row.map((n) => rect(where.get(n)).right)] : [r.left + r.width / 2] };
    }));
  function place() {
    const spot = f.places().find((p) => p.row === f.at[0]);
    const { rect: r, stops } = spot;
    const [a, b] = f.selection.map((i) => stops[Math.min(i, stops.length - 1)]);
    const x = stops[Math.min(f.at[1], stops.length - 1)];
    const tall = Math.max(r.height, 20);
    const top = r.top + (r.height - tall) / 2;
    $("formula-caret").style.cssText = `left:${x - 1}px;top:${top}px;height:${tall}px`;
    $("formula-chosen").style.cssText = `left:${a}px;top:${top}px;width:${b - a}px;height:${tall}px`;
    $("formula-row").style.cssText = f.at[0] === f.root ? "display:none" : `left:${r.left}px;top:${r.bottom + 1}px;width:${r.width}px`;
    $("formula-pending").textContent = f.pending;
    $("formula-pending").style.cssText = f.pending ? `left:${x + 3}px;top:${top}px` : "display:none";
    keys.style.cssText = `left:${view.scrollLeft}px;top:${top}px`;
    if (x < view.scrollLeft + 30) view.scrollLeft = x - 60;
    else if (x > view.scrollLeft + view.clientWidth - 30) view.scrollLeft = x - view.clientWidth + 60;
    if (top < view.scrollTop) view.scrollTop = top - 12;
    else if (top + tall > view.scrollTop + view.clientHeight) view.scrollTop = top + tall - view.clientHeight + 12;
    $("formula-grid").hidden = !f.matrix();
    $("formula-undo").disabled = !f.past.length;
    $("formula-redo").disabled = !f.future.length;
  }
  function lay() {
    const shown = draw(f.root, kinds.value !== "inline");
    where = shown.where;
    spots = null;
    $("formula-math").replaceChildren(shown.math);
    place();
  }
  function changed(write) {
    if (write) tex.value = L.toTex(f.root);
    lay();
    judge(true);
  }
  function judge(whole) {
    $("formula-ok").disabled = !whole || !tex.value.trim();
    const need = whole ? L.packages(f.root) : [];
    $("formula-note").textContent = !whole ? "This is not complete yet: a brace, a bracket, or an argument is missing." : need.length ? `Needs ${need.length > 2 ? `${need.slice(0, -1).join(", ")}, and ${need.at(-1)}` : need.join(" and ")}: added to the preamble if missing.` : "";
  }
  tex.oninput = () => {
    const root = L.tryParse(tex.value, lines);
    if (!root) return judge(false);
    f.set(root, true);
    changed(false);
  };

  // What a keyboard on the screen writes is found by comparing: some of them write words, and change them afterwards.
  let had = "";
  const forget = () => (keys.value = had = " "); // something to delete, or a tablet would not tell of it
  keys.oninput = (e) => {
    const now = keys.value;
    let same = 0;
    while (same < Math.min(had.length, now.length) && had[same] === now[same]) same++;
    for (let k = had.length; k > same; k--) f.rub();
    f.type(now.slice(same));
    had = now;
    if (!e.isComposing) forget();
  };
  keys.addEventListener("compositionend", forget, { signal: signal() });
  keys.onkeydown = (e) => {
    if (e.isComposing || e.keyCode === 229) return;
    const ctrl = (e.ctrlKey || e.metaKey) && !e.altKey;
    if (ctrl && e.key === "Enter") return e.preventDefault(), accept();
    if (ctrl && ["c", "x", "v"].includes(e.key.toLowerCase())) return; // these come as events of their own
    if (!f.key({ key: e.key, ctrl, shift: e.shiftKey })) return;
    e.preventDefault();
    e.stopPropagation();
  };
  keys.oncopy = keys.oncut = (e) => {
    e.preventDefault();
    const [a, b] = f.selection;
    if (a === b) return;
    e.clipboardData.setData("text/plain", f.copy());
    if (e.type === "cut") f.backspace();
  };
  keys.onpaste = (e) => {
    e.preventDefault();
    f.commit();
    f.paste(e.clipboardData.getData("text/plain"));
  };
  keys.onfocus = () => view.classList.add("on");
  keys.onblur = () => view.classList.remove("on");
  const focus = () => keys.focus({ preventScroll: true });

  let down = null;
  let tapped = 0;
  const at = (e) => {
    const o = view.getBoundingClientRect();
    return [e.clientX - o.left + view.scrollLeft, e.clientY - o.top + view.scrollTop];
  };
  view.onpointerdown = (e) => {
    if (!e.isPrimary) return;
    f.commit();
    down = [e.clientX, e.clientY];
    if (e.timeStamp - tapped < 350) f.selectAll();
    else f.go(f.nearest(...at(e)));
    tapped = e.timeStamp;
    view.setPointerCapture(e.pointerId);
  };
  view.onpointermove = (e) => {
    if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) {
      tapped = 0;
      f.drag(at(e)[0]);
    }
  };
  view.onpointerup = view.onpointercancel = () => (down = null);
  view.onmousedown = (e) => e.preventDefault(); // the keyboard stays
  view.onclick = focus;

  const press = (id, do_) => {
    $(id).onpointerdown = (e) => e.preventDefault();
    $(id).onclick = () => (f.commit(), do_(), focus());
  };
  press("formula-left", () => f.step(-1));
  press("formula-right", () => f.step(1));
  press("formula-next", () => f.nextEmpty());
  press("formula-undo", () => f.undo());
  press("formula-redo", () => f.redo());
  for (const b of $("formula-grid").children) {
    b.onpointerdown = (e) => e.preventDefault();
    b.onclick = () => (f.grid(b.dataset.do), focus());
  }

  const field = $("formula-search");
  field.value = "";
  const take = (tex) => (f.commit(), f.insertTex(HOLLOW[tex] ?? tex), focus());
  field.oninput = () => (field.value.trim() ? show(search(field.value, typst)) : palette(tabs));
  field.onkeydown = (e) => {
    if (e.key === "Escape" && field.value) return e.preventDefault(), palette(tabs);
    if (e.key !== "Enter" || !field.value.trim()) return;
    e.preventDefault();
    const [first] = search(field.value, typst);
    if (first) (palette(tabs), take(first.tex));
  };
  function palette(name) {
    tabs = name;
    field.value = "";
    $("formula-tabs").replaceChildren(...Object.keys(PALETTES).map((t) => el("button", { type: "button", role: "tab", textContent: t, className: t === name ? "on" : "", ariaSelected: String(t === name), onpointerdown: (e) => e.preventDefault(), onclick: () => palette(t) })));
    $("formula-tabs").querySelector(".on").scrollIntoView({ block: "nearest", inline: "nearest" });
    show(entries(PALETTES[name]));
  }
  function show(some) {
    const piece = ({ tex }) => (tex in NAMES && tex !== "\\infty") || F.isFunction(tex);
    $("formula-palette").dataset.of = !some.some(piece) ? "symbols" : some.every(({ tex }) => F.isFunction(tex)) ? "words" : "pieces";
    $("formula-palette").replaceChildren(
      ...some.map(({ tex, name }) => {
        const shown = tex === "\\," || tex === "\\quad" ? "\\text{␣}" : /^[\^_]/.test(tex) ? "x" + tex : tex;
        const called = typst ? inTypst(tex) : tex;
        const b = el("button", { type: "button", ariaLabel: name || called, title: name ? `${name} · ${called}` : called }, draw(F.parse(shown), true).math);
        b.onpointerdown = (e) => e.preventDefault();
        b.onclick = () => take(tex);
        return b;
      }),
      ...(some.length ? [] : [el("p", { className: "muted", textContent: typst ? "Nothing here has that name. Typst’s names can be typed into the formula itself, with a space after them." : "Nothing here has that name. TeX commands can be typed into the formula itself." })]),
    );
    $("formula-palette").scrollTop = 0;
  }
  const accept = () => {
    f.commit();
    if (!$("formula-ok").disabled) finish({ tex: tex.value.trim(), kind: kinds.value, packages: L.packages(f.root) });
  };
  const finish = (answer) => {
    done(answer);
    dialog.close();
  };
  $("formula-ok").onclick = accept;
  $("formula-close").onclick = () => finish(null);
  let moving = false;
  dialog.onclose = () => {
    if (moving) return void (moving = false);
    stop.abort();
    dialog.classList.remove("free");
    done(null);
  };
  $("formula-detach").onclick = () => {
    const { left, top } = dialog.getBoundingClientRect();
    moving = true;
    dialog.close();
    dialog.classList.add("free");
    dialog.show();
    move(left + 24, top + 24);
    lay();
    focus();
  };
  // the header moves the floating window
  const move = (x, y) => {
    const most = [innerWidth - dialog.offsetWidth, innerHeight - 70];
    dialog.style.left = `${Math.max(0, Math.min(most[0], x))}px`;
    dialog.style.top = `${Math.max(0, Math.min(most[1], y))}px`;
  };
  const header = dialog.querySelector("header");
  let held = null;
  header.onpointerdown = (e) => {
    if (!dialog.classList.contains("free") || e.target.closest("button, select, label")) return;
    const r = dialog.getBoundingClientRect();
    held = [e.clientX - r.left, e.clientY - r.top];
    header.setPointerCapture(e.pointerId);
    e.preventDefault();
  };
  header.onpointermove = (e) => held && move(e.clientX - held[0], e.clientY - held[1]);
  header.onpointerup = header.onpointercancel = () => (held = null);
  kinds.onchange = lay;
  const fit = () => { // into what a keyboard on the screen leaves
    dialog.style.setProperty("--tall", `${visualViewport.height}px`);
    dialog.classList.toggle("low", visualViewport.height < 600);
  };
  visualViewport?.addEventListener("resize", () => (fit(), place()), { signal: signal() });
  fit();
  addEventListener("resize", () => ((spots = null), place(), dialog.classList.contains("free") && move(dialog.offsetLeft, dialog.offsetTop)), { signal: signal() });

  tex.value = text;
  const root = L.tryParse(text, lines);
  if (root) f.set(root);
  dialog.showModal();
  palette(tabs);
  forget();
  lay();
  judge(!!root);
  document.fonts?.load("30px OpenTeXMath").then(() => dialog.open && lay(), () => {});
  focus();
  return new Promise((go) => (done = go));
}

let stop = new AbortController();
/** The listeners of one opening end with it. */
function signal() {
  if (stop.signal.aborted) stop = new AbortController();
  return stop.signal;
}
