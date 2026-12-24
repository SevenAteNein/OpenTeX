// What a TeX log says went wrong, in the order it says it.

/** Undo TeX's line breaks: it ends a line at 79 characters, in the middle of a word if need be. */
export const unwrap = (log) => log.replace(/\r/g, "").replace(/^(.{79})\n(?=.)/gm, "$1");

export function issues(log) {
  const found = [];
  const seen = new Set();
  const add = (kind, text, line = null, near = "") => {
    const key = `${kind} ${text} ${line}`;
    if (!seen.has(key)) found.push({ kind, text, line, near });
    seen.add(key);
  };
  const lines = unwrap(log).split("\n");
  lines.forEach((l, i) => {
    let m;
    if (l.startsWith("! ")) {
      if (/^! {2}==> Fatal|^! Emergency stop/.test(l) && found.some((f) => f.kind === "error")) return;
      const at = lines.slice(i + 1, i + 15).findIndex((x) => /^l\.\d+/.test(x));
      const where = at < 0 ? null : lines[i + 1 + at].match(/^l\.(\d+) ?(.*)/);
      const text = l.slice(2).replace(/^(?:LaTeX|Package (\S+)) Error: /, (_, p) => (p ? `${p}: ` : ""));
      add("error", text, where && +where[1], where ? where[2].trim() : "");
    } else if ((m = l.match(/^(?:LaTeX|Package (\S+)|Class (\S+))(?: Font)? Warning: (.*)/))) {
      if (/^(?:Label\(s\) may have changed|There were undefined references|Shell escape feature is not enabled)/.test(m[3])) return;
      const line = m[3].match(/ on input line (\d+)\.?$/);
      add("warning", (m[1] ?? m[2] ? `${m[1] ?? m[2]}: ` : "") + m[3].replace(/ on input line \d+\.?$/, ""), line && +line[1]);
    }
  });
  return found;
}

/** The file a problem is in: the one whose line of that number contains what TeX quotes. */
export function fileOf(issue, sources, main) {
  if (!issue.line) return null;
  const near = issue.near.replace(/^\.\.\./, "");
  const fits = (path) => near && (sources.get(path)?.split("\n")[issue.line - 1] ?? "").includes(near);
  if (fits(main)) return main;
  return [...sources.keys()].find(fits) ?? main;
}
