// To-dos in a source: `#TODO` or `#TO-DO`, usually in a comment, with what is to be done after it on the same line.
// As the desktop app's core/todos.py; both have to say the same about tests/todos.json, but here positions are JavaScript's.
import { MASKED } from "./count.js";

const HERE = "(?<![\\\\\\p{L}\\p{N}_&#])#TO-?DO(?![\\p{L}\\p{N}_-])";
const TODO = new RegExp(`${HERE}[ \\t]*[:.–—-]*[ \\t]*((?:(?!${HERE})[^\\n])*)`, "gu");

export function findTodos(source) {
  let [line, at] = [1, 0];
  return [...source.matchAll(TODO)].map((m) => {
    for (; at < m.index; at++) if (source[at] === "\n") line++;
    const text = m[1].split(/\*\/|-->/)[0].trimEnd(); // the end of a comment
    const head = m[0].slice(0, m[0].length - m[1].length);
    return { line, start: m.index, end: m.index + (text ? head.length + text.length : head.trimEnd().length), text };
  });
}

/** Put a % before lines that begin with a to-do: TeX would stop at the #. What is verbatim stays, and no line moves. */
export function commentOutTodos(source) {
  const bare = /^[ \t]*(?=#TO-?DO(?![\p{L}\p{N}_-]))/gmu;
  if (!source.includes("#TO") || !bare.test(source)) return source;
  const shown = source.replace(MASKED, (m) => m.replace(/[^\n]/g, " "));
  return source.replace(bare, (m, at) => (shown[at + m.length] === "#" ? "%" + m : m));
}
