// Lines, words, and size of a project: what the desktop app shows at the bottom right (core/latex.py, count_words).
import { calm } from "./calm.js";
import { commentOutTodos } from "./todos.js";

const VERBATIM = "verbatim|Verbatim|BVerbatim|LVerbatim|SaveVerbatim|VerbatimOut|spverbatim|lstlisting|minted|comment|filecontents|luacode|pycode|pyblock|pyverbatim|pyconsole|sageblock|sagesilent|sageverbatim|sagecommandline|asy|asydef|gnuplot|tcblisting|markdown|codeblock|dot2tex|verbatimtab|listingcont|boxedverbatim|framedverbatim";
export const MASKED = new RegExp(`\\\\begin\\s*\\{((?:${VERBATIM})\\*?)\\}[^]*?(?:\\\\end\\{\\1\\}|(?![^]))|\\\\(?:spverb|[vV]erb)\\*?([^\\sA-Za-z*]).*?(?:\\2|$)|\\\\(?:url|nolinkurl|path|href)\\s*\\{[^{}]*\\}|\\\\[^]|%.*`, "gm");
const MATH = "(?:equation|align|gather|multline|flalign|eqnarray|displaymath|math)\\*?";
const DISPLAY = new RegExp(`\\\\\\[[^]*?\\\\\\]|\\$\\$[^]*?\\$\\$|\\\\begin\\{(${MATH})\\}[^]*?\\\\end\\{\\1\\}`, "g");

export function words(source) {
  let s = calm(commentOutTodos(source)).replace(MASKED, (m, env) => (m[0] === "%" || env || /^\\(?:sp)?[vV]erb|^\\(?:url|nolinkurl|path|href)\s*\{/.test(m) ? " " : m));
  const begin = s.indexOf("\\begin{document}");
  if (begin >= 0) s = s.slice(begin + 16);
  const end = s.indexOf("\\end{document}");
  if (end >= 0) s = s.slice(0, end);
  s = s
    .replace(DISPLAY, " ")
    .replace(/\$[^$]+\$|\\\([^]*?\\\)/g, " ")
    .replace(/\\(?:label|ref|eqref|cite\w*|includegraphics|input|include|usepackage|begin|end|vspace|hspace|bibliography\w*)\*?\s*(?:\[[^\]]{0,1000}\])?\s*\{[^{}]*\}/g, " ")
    .replace(/\\[A-Za-z@]+\*?/g, " ")
    .replace(/\\./g, " ")
    .replace(/[{}[\]&~^_]/g, " ");
  return s.match(/\p{L}[\p{L}\p{N}_'’-]*|\p{N}+(?:[.,]\p{N}+)*/gu)?.length ?? 0;
}
/** As the desktop app counts another format than LaTeX: without comments, formulas, and code. */
export function typstWords(source) {
  const s = calm(source).replace(/```[^]*?```|`[^`]*`|(?<!:)\/\/.*|\/\*[^]*?\*\/|\$(?:\\.|[^$\\])*\$/g, " ").replace(/^[^\S\n]*#(?:set|show|let|import|include)\b[^\n{]*/gm, " ");
  const code = /\{[^{}]*\}|#[A-Za-z_][\w.-]*(?:\((?:[^()]|\([^()]*\))*\)(?:\.\w+)?)*/g; // calls with what is in their brackets, and blocks
  return s.replace(code, " ").replace(/"(?:\\.|[^"\\\n])*"|<[\w:.-]+>|@[\w:.-]+/g, " ").match(/\p{L}[\p{L}\p{N}_'’-]*|\p{N}+(?:[.,]\p{N}+)*/gu)?.length ?? 0;
}
const SILENT = new RegExp(`^(?:TeXmacs|style|initial|references|auxiliary|attachments|project|hide-preamble|preamble|associate|assign|provide|macro|drd-props|use-(?:package|module)|label|reference|pageref|eqref|smart-ref|image|graphics|[vh]space\\*?|space|[ct]with|bibliography\\*?|bib-list|table-of-contents|the-(?:index|glossary)|list-of-(?:figures|tables)|(?:sub){0,2}index|glossary|tag|value|date|include|slink|verbatim|code|program|session|script-(?:in|out)put|nocite|write|set-binding|new-counter|math|math-display|(?:equation|eqnarray|align|gather|multline|flalign|alignat)\\*?|cite.*|.*-(?:code|comment))$`);
const LAST = /^(?:with|style-with|color|minipage|font-magnify)$/, FIRST = /^(?:hlink|href|action|resize|move|clipped)$/, WITHIN = /^(?:with|em|strong|underline|strike-through|hlink|rsup|rsub)$/;
const TOKEN = /\\<([^<>\\]*)\\>|\\([^\n])|<#[0-9A-Fa-f\s]*>|(<\/[^<>]*>)|<(\\|\|)?((?:[^<>|\\]|\\.)*)(?=[|>])|(\|)|(>)|([^<>|\\]+)/g;
/** The words of a TeXmacs document, as the desktop app counts them (core/texmacs_words.py). */
export function texmacsWords(source) {
  const open = [{ name: "", parts: [""], block: false }], heads = [];
  let head = false;
  const close = () => {
    const { name, parts } = open.pop(), around = WITHIN.test(name) ? "" : " ";
    head = heads.pop();
    const said = !parts.length || SILENT.test(name) ? " " : LAST.test(name) ? parts.at(-1) : FIRST.test(name) ? parts[0] : parts.join(" ");
    const to = open.at(-1).parts;
    if (to.length) to[to.length - 1] += around + said + around;
  };
  for (const [, symbol, escaped, end, block, name, bar, shut, text] of source.matchAll(TOKEN)) {
    const { parts, block: long } = open.at(-1);
    const add = (s) => parts.length && (parts[parts.length - 1] += s);
    if (name !== undefined) {
      if (block === "|" && open.length > 1) parts.push("");
      else (heads.push(head), open.push({ name: name.replaceAll("\\", ""), parts: [], block: !!block }));
      head = true;
    } else if (bar) head && parts.push("");
    else if (shut && head && long) (parts.push(""), (head = false));
    else if (shut || end) open.length > 1 && close();
    else if (symbol !== undefined) add(/^#[0-9A-Fa-f]{1,5}$/.test(symbol) ? String.fromCodePoint(parseInt(symbol.slice(1), 16)) : " ");
    else if (escaped) add(escaped === ";" ? "" : escaped);
    else if (text) add(text.replaceAll("\ufffd", "x")); // a letter in TeXmacs' own encoding
  }
  while (open.length > 1) close();
  return open[0].parts[0].match(/\p{L}[\p{L}\p{N}_'’-]*|\p{N}+(?:[.,]\p{N}+)*/gu)?.length ?? 0;
}
export const lines = (text) => text.split("\n").length - (text.endsWith("\n") || !text ? 1 : 0);

/** [lines, words] of a file; a preamble of its own has no words. */
export function count(rel, text) {
  if (rel.endsWith(".typ")) return [lines(text), typstWords(text)];
  if (rel.endsWith(".tm")) return [lines(text), texmacsWords(text)];
  const preamble = !text.includes("\\begin{document}") && /\\(usepackage|RequirePackage)\b/.test(text);
  return [lines(text), /\.(tex|Rnw|Rtex)$/.test(rel) && !preamble ? words(text) : 0];
}
export const amount = (n) => (n < 1024 ? `${n}B` : n < 1024 ** 2 ? `${Math.round(n / 1024)}KiB` : `${(n / 1024 ** 2).toFixed(1)}MiB`);
