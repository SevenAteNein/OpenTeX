// The sections of a file: what the desktop app's outline shows (core/latex.py).
const LEVELS = { part: 0, chapter: 1, section: 2, subsection: 3, subsubsection: 4, paragraph: 5, subparagraph: 6 };

/** Without commands and braces, as it would be read */
function plain(title) {
  let t = title.replace(/\\(?:texorpdfstring)\{[^{}]*\}\{([^{}]*)\}/g, "$1").replace(/\\(?:label|footnote|thanks|cite\w*)(?:\[[^\]]*\])?\{[^{}]*\}/g, "");
  t = t.replace(/\\([&%$#_{}])/g, "$1\u0000").replace(/\\\\|~/g, " ").replace(/\\[A-Za-z@]+\*?\s*/g, "").replace(/[{}$](?!\u0000)/g, "");
  return t.replaceAll("\u0000", "").replace(/---/g, "—").replace(/--/g, "–").replace(/\s+/g, " ").trim();
}

/** What is inside the braces that open at `i` */
function group(text, i) {
  let deep = 0;
  for (let k = i; k < text.length; k++) {
    if (text[k] === "\\") k++;
    else if (text[k] === "{") deep++;
    else if (text[k] === "}" && !--deep) return text.slice(i + 1, k);
  }
  return null;
}
/** Where each section's title ends. After a title without an end, only a short one is looked for. */
function titles(text) {
  let lost = false;
  return (i) => {
    const title = group(lost ? text.slice(0, i + 2000) : text, i);
    lost ||= title === null;
    return title;
  };
}

function typstOutline(source) {
  let raw = false;
  return source.split("\n").flatMap((text, i) => {
    raw = raw !== (text.split("```").length % 2 === 0);
    const m = raw ? null : /^\s*(=+)\s+(.+?)(?:\s*<[\w:.-]+>)?\s*$/.exec(text);
    return m ? [{ level: m[1].length, title: m[2], line: i + 1 }] : [];
  });
}

export function outline(source, name = "") {
  if (name.endsWith(".typ")) return typstOutline(source);
  const text = source.replace(/(^|[^\\])((?:\\\\)*)%.*/gm, (all, a, b) => a + b + " ".repeat(all.length - a.length - b.length));
  const found = [];
  const titled = titles(text);
  const re = /\\(part|chapter|section|subsection|subsubsection|paragraph|subparagraph)\*?\s*(?:\[[^\]]{0,1000}\]\s*)?(?=\{)|\\begin\{frame\}(?:<[^>]{0,1000}>)?(?:\[[^\]]{0,1000}\])?/g;
  let line = 1;
  let at = 0;
  for (const m of text.matchAll(re)) {
    for (; at < m.index; at++) if (text[at] === "\n") line++;
    if (m[1]) {
      const title = titled(m.index + m[0].length);
      if (title !== null) found.push({ level: LEVELS[m[1]], title: plain(title) || "(untitled)", line });
      continue;
    }
    const rest = text.slice(m.index + m[0].length, m.index + 2000);
    const title = /^\s*\{([^{}]*)\}/.exec(rest) ?? /^(?:(?!\\end\{frame\})[^])*?\\frametitle\s*\{([^{}]*)\}/.exec(rest);
    found.push({ level: 7, title: plain(title?.[1] ?? "") || "(frame)", line });
  }
  return found;
}
