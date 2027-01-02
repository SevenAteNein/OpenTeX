// So that no text, however strange, takes for ever: as the desktop app's core/calm.py, which explains it.
const MANY = 30; // fewer do no harm
const SIGNS = [["\\[", "\\]"], ["\\(", "\\)"], ["/*", "*/"]];
const HIDES = 0xee00; // a character from here on stands for one that is hidden
const HIDDEN = /[\uee00-\uee7f]/g;

/** The same text, as long as it was, but with everything hidden that is opened many times and never closed */
export function calm(text) {
  if (text.search(HIDDEN) >= 0) return text;
  const names = new Set([...text.matchAll(/\\begin\{([^{}\n]{1,60})\}/g)].map((m) => m[1]));
  for (const [opens, closes] of [...SIGNS, ...[...names].map((n) => [`\\begin{${n}}`, `\\end{${n}}`])]) {
    const last = text.lastIndexOf(closes);
    const rest = last < 0 ? 0 : last + closes.length;
    const pieces = text.slice(rest).split(opens);
    if (pieces.length - 1 <= MANY) continue;
    const at = opens[1] === "b" ? 5 : 1;
    text = text.slice(0, rest) + pieces.join(opens.slice(0, at) + String.fromCharCode(HIDES + opens.charCodeAt(at)) + opens.slice(at + 1));
  }
  return text;
}
/** What was hidden is there again. */
export const back = (text) => text.replace(HIDDEN, (c) => String.fromCharCode(c.charCodeAt(0) - HIDES));
