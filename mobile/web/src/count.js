// Lines, words, and size of a project: what the desktop app shows at the bottom right (core/latex.py, count_words).
const VERBATIM = "verbatim|Verbatim|BVerbatim|LVerbatim|SaveVerbatim|VerbatimOut|spverbatim|lstlisting|minted|comment|filecontents|luacode|pycode|pyblock|pyverbatim|pyconsole|sageblock|sagesilent|sageverbatim|sagecommandline|asy|asydef|gnuplot|tcblisting|markdown|codeblock|dot2tex|verbatimtab|listingcont|boxedverbatim|framedverbatim";
const MASKED = new RegExp(`\\\\begin\\s*\\{((?:${VERBATIM})\\*?)\\}[^]*?(?:\\\\end\\{\\1\\}|(?![^]))|\\\\(?:spverb|[vV]erb)\\*?([^\\sA-Za-z*]).*?(?:\\2|$)|\\\\(?:url|nolinkurl|path|href)\\s*\\{[^{}]*\\}|\\\\[^]|%.*`, "gm");
const MATH = "(?:equation|align|gather|multline|flalign|eqnarray|displaymath|math)\\*?";
const DISPLAY = new RegExp(`\\\\\\[[^]*?\\\\\\]|\\$\\$[^]*?\\$\\$|\\\\begin\\{(${MATH})\\}[^]*?\\\\end\\{\\1\\}`, "g");

export function words(source) {
  let s = source.replace(MASKED, (m, env) => (m[0] === "%" || env || /^\\(?:sp)?[vV]erb|^\\(?:url|nolinkurl|path|href)\s*\{/.test(m) ? " " : m));
  const begin = s.indexOf("\\begin{document}");
  if (begin >= 0) s = s.slice(begin + 16);
  const end = s.indexOf("\\end{document}");
  if (end >= 0) s = s.slice(0, end);
  s = s
    .replace(DISPLAY, " ")
    .replace(/\$[^$]+\$|\\\([^]*?\\\)/g, " ")
    .replace(/\\(?:label|ref|eqref|cite\w*|includegraphics|input|include|usepackage|begin|end|vspace|hspace|bibliography\w*)\*?\s*(?:\[[^\]]*\])?\s*\{[^{}]*\}/g, " ")
    .replace(/\\[A-Za-z@]+\*?/g, " ")
    .replace(/\\./g, " ")
    .replace(/[{}[\]&~^_]/g, " ");
  return s.match(/\p{L}[\p{L}\p{N}_'’-]*|\p{N}+(?:[.,]\p{N}+)*/gu)?.length ?? 0;
}
/** As the desktop app counts another format than LaTeX: without comments, formulas, and code. */
export function typstWords(source) {
  const s = source.replace(/```[^]*?```|`[^`]*`|(?<!:)\/\/.*|\/\*[^]*?\*\/|\$(?:\\.|[^$\\])*\$/g, " ").replace(/^\s*#(?:set|show|let|import|include)\b[^\n{]*/gm, " ");
  const code = /\{[^{}]*\}|#[A-Za-z_][\w.-]*(?:\((?:[^()]|\([^()]*\))*\)(?:\.\w+)?)*/g; // calls with what is in their brackets, and blocks
  return s.replace(code, " ").replace(/"(?:\\.|[^"\\\n])*"|<[\w:.-]+>|@[\w:.-]+/g, " ").match(/\p{L}[\p{L}\p{N}_'’-]*|\p{N}+(?:[.,]\p{N}+)*/gu)?.length ?? 0;
}
export const lines = (text) => text.split("\n").length - (text.endsWith("\n") || !text ? 1 : 0);

/** [lines, words] of a file; a preamble of its own has no words. */
export function count(rel, text) {
  if (rel.endsWith(".typ")) return [lines(text), typstWords(text)];
  const preamble = !text.includes("\\begin{document}") && /\\(usepackage|RequirePackage)\b/.test(text);
  return [lines(text), /\.(tex|Rnw|Rtex)$/.test(rel) && !preamble ? words(text) : 0];
}
export const amount = (n) => (n < 1024 ? `${n}B` : n < 1024 ** 2 ? `${Math.round(n / 1024)}KiB` : `${(n / 1024 ** 2).toFixed(1)}MiB`);
