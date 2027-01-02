// Text styles and people's own macros: the desktop app's Macros menu (core/dialects.py, gui/macros.py).
export const AROUND = {
  latex: { Bold: ["\\textbf{", "}"], Italic: ["\\emph{", "}"], Underline: ["\\underline{", "}"], Strikethrough: ["\\sout{", "}"] },
  typst: { Bold: ["*", "*"], Italic: ["_", "_"], Underline: ["#underline[", "]"], Strikethrough: ["#strike[", "]"] },
};

/** Put something around what is selected, or around the cursor. */
export function surround(view, before, after) {
  const { from, to, empty } = view.state.selection.main;
  const at = to + before.length + (empty ? 0 : after.length);
  // what is between them stays in the document, and with it the comments on it
  view.dispatch({ changes: empty ? { from, insert: before + after } : [{ from, insert: before }, { from: to, insert: after }], selection: { anchor: at }, scrollIntoView: true, userEvent: "input" });
  view.focus();
}

const LOADED = /^[^%\n]*?\\(?:usepackage|RequirePackage)\s*(?:\[[^\]]{0,5000}\])?\s*\{([^}]{0,2000})\}/gm;
const CLASS = /^[^%\n]*\\documentclass\s*(?:\[([^\]]*)\])?\s*\{\s*([\w-]+)\s*\}/m;
const WITHIN = {
  amsmath: ["mathtools", "amsart", "amsbook", "amsproc", "unicode-math", "empheq", "beamer", "acmart"],
  amssymb: ["unicode-math", "newtxmath", "newpxmath", "beamer", "acmart"],
  ulem: ["changes"],
};
/** Whether none of the texts loads a package, or something that brings it along */
export function lacks(texts, name) {
  if (name === "form") return !texts.some((t) => /\\begin\s*\{Form\}/.test(t)); // no package, but what stands around hyperref's fields
  const there = new Set();
  for (const t of texts) {
    for (const m of t.matchAll(LOADED)) for (const p of m[1].split(",")) there.add(p.trim());
    const c = CLASS.exec(t);
    if (c) for (const x of [c[2], ...(c[1] ?? "").split(",")]) there.add(x.trim());
  }
  if (name === "ulem" && texts.some((t) => /\\(?:new|renew|provide)command\*?\s*\{?\\sout\b/.test(t))) return false;
  return ![name, ...(WITHIN[name] ?? [])].some((n) => there.has(n));
}
const FORM = "\\AtBeginDocument{\\begin{Form}}\\AtEndDocument{\\end{Form}}  % around all fields of the form";
export const load = (name) => (name === "form" ? FORM : name === "ulem" ? "\\usepackage[normalem]{ulem}" : `\\usepackage{${name}}`);
/** Where a \usepackage can still go; -1 if this is not the file */
export function preambleEnd(text) {
  const m = /^[^%\n]*?(?=\\begin\s*\{document\})/m.exec(text);
  return m ? m.index + m[0].length : -1;
}
