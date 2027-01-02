// What the source offers while somebody types: the desktop app's completion (gui/editor.py, core/latex.py).
import { snippet } from "@codemirror/autocomplete";
import data from "../../../src/opentex/data/latex_data.json" with { type: "json" };

const RULES = [
  ["environment", /\\(?:begin|end)\s*\{([^}]*)$/],
  ["label", /\\(?:[a-zA-Z]*ref|labelcref|nameref)\*?\{(?:[^}]*,)?([^},]*)$/],
  ["citation", /\\[a-zA-Z]*cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{(?:[^}]*,)?\s*([^},]*)$/],
  ["image", /\\(?:includegraphics|includepdf)\*?(?:\[[^\]]*\])?\{([^}]*)$/],
  ["texfile", /\\(?:input|include|subfile|includeonly)\{([^}]*)$/],
  ["bibfile", /\\(?:addbibresource|bibliography)\{([^}]*)$/],
  ["package", /\\(?:usepackage|RequirePackage)(?:\[[^\]]*\])?\{(?:[^}]*,)?\s*([^},]*)$/],
  ["command", /\\([A-Za-z@]*)$/],
];
/** What is being typed at the end of a line: [kind, the part that is there], or null */
export function context(line) {
  line = line.slice(-2000);
  for (const [kind, rule] of RULES) {
    const m = rule.exec(line);
    if (m) return [kind, m[1]];
  }
  return null;
}

const VERBATIM = "verbatim\\*?|[BL]?Verbatim\\*?|lstlisting|minted|comment|filecontents\\*?|luacode\\*?|markdown";
const hidden = new RegExp(String.raw`(?<!\\)(?:\\\\)*%[^\n]*|\\begin\{(${VERBATIM})\}[^]*?\\end\{\1\}|\\verb\*?([^A-Za-z\s*])[^\n]*?\2`, "g");
/** What a TeX file defines: { label: [[name, line]], command: [name], environment: [name] } */
export function defined(source) {
  const text = source.replace(hidden, (m) => m.replace(/[^\n]/g, " "));
  const label = [];
  let [line, at] = [1, 0];
  for (const m of text.matchAll(/\\label\s*\{([^{}]*)\}/g)) {
    for (; at < m.index; at++) line += text[at] === "\n";
    label.push([m[1].trim(), line]);
  }
  const names = (rule) => [...text.matchAll(rule)].map((m) => m[1]);
  return {
    label,
    command: names(/\\(?:newcommand|renewcommand|providecommand|DeclareMathOperator|NewDocumentCommand|DeclareRobustCommand)\*?\s*\{?\s*\\([A-Za-z@]+)/g),
    environment: names(/\\(?:newenvironment|renewenvironment|newtheorem|NewDocumentEnvironment)\*?\s*\{([^{}]*)\}/g),
  };
}
/** The entries of a .bib file: [key, title or kind] */
export function entries(source) {
  const starts = [...source.matchAll(/@\s*([A-Za-z]+)\s*[{(]\s*([^,\s{}()]+)\s*,/g)].filter((m) => !/^(comment|preamble|string)$/i.test(m[1]));
  return starts.map((m, i) => {
    const body = source.slice(m.index + m[0].length, starts[i + 1]?.index);
    const title = /(?<![\w-])title\s*=\s*(?:\{((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\}|"([^"]*)")/i.exec(body);
    return [m[2], ((title?.[1] ?? title?.[2] ?? "").replace(/\s+/g, " ").trim() || m[1].toLowerCase()).slice(0, 80)];
  });
}

/** All that the project has to offer. `texts`: path → text of its .tex and .bib files */
export function index(names, texts) {
  const found = { label: [], citation: [], command: [], environment: [] };
  for (const [path, text] of texts) {
    if (/\.bib$/i.test(path)) found.citation = found.citation.concat(entries(text)) /* push(...) takes only so many */;
    else if (/\.(tex|sty|cls)$/i.test(path)) {
      const own = defined(text);
      found.label = found.label.concat(own.label.map(([name, line]) => [name, `${path}:${line}`]));
      for (const kind of ["command", "environment"]) found[kind] = found[kind].concat(own[kind].map((name) => [name, `defined in ${path}`]));
    }
  }
  const files = (rule) => names.filter((n) => rule.test(n));
  return { ...found, texfile: files(/\.tex$/i).map((n) => [n.replace(/\.tex$/i, ""), ""]), image: files(/\.(png|jpe?g|pdf|eps|svg)$/i).map((n) => [n, ""]), bibfile: files(/\.bib$/i).map((n) => [n, ""]) };
}

const template = (text) => text.replace(/\\(?=[{}])/g, "\\\\"); // CodeMirror takes a backslash before a brace away
const swallow = (view, to) => (view.state.sliceDoc(to, to + 1) === "}" ? to + 1 : to);
function environment(name, about, begins) {
  return (view, choice, from, to) => {
    const body = begins ? `${name}}${about?.args ?? ""}\n\t${(about?.snippet ?? "${1}").replaceAll("\n", "\n\t")}\n\\end{${name}}` : `${name}}`;
    snippet(template(body))(view, choice, from, swallow(view, to));
  };
}
/** The choices for a kind, each once: what LaTeX knows, and what the project has */
export function choices(kind, project, begins = true) {
  const own = (project[kind] ?? []).map(([label, detail]) => ({ label, detail }));
  const known =
    kind === "command" ? data.commands.map((c) => ({ label: c.name, detail: [c.symbol, c.detail].filter(Boolean).join("  "), apply: c.snippet && snippet(template(c.snippet)) }))
    : kind === "environment" ? data.environments.map((e) => ({ label: e.name, detail: e.detail, about: e }))
    : kind === "package" ? data.packages.map((p) => ({ label: p.name, detail: p.detail }))
    : [];
  const all = [...new Map([...known, ...own].reverse().map((c) => [c.label, c])).values()].reverse();
  return kind === "environment" ? all.map(({ about, ...c }) => ({ ...c, apply: environment(c.label, about, begins) })) : all;
}

/** For CodeMirror. `project`: () → a promise of its index */
export const completion = (project) => async (at) => {
  const line = at.state.doc.lineAt(at.pos);
  const before = at.state.sliceDoc(Math.max(line.from, at.pos - 2000), at.pos);
  const [kind, prefix] = context(before) ?? [];
  if (!kind || (kind === "command" && !prefix && !at.explicit)) return null;
  const options = choices(kind, await project(), /\\begin\s*\{[^}]*$/.test(before));
  const start = prefix.toLowerCase();
  const fitting = options.filter((o) => o.label.toLowerCase().startsWith(start)); // as in the desktop app: no guessing
  if (!fitting.length || (fitting.length === 1 && fitting[0].label === prefix && !fitting[0].apply && !at.explicit)) return null;
  return { from: at.pos - prefix.length, options: fitting, filter: false };
};

/** Return after \begin{…}: a line within it, and its end if that is missing */
export function closeEnvironment(view) {
  const { from, empty } = view.state.selection.main;
  const line = view.state.doc.lineAt(from);
  const m = /\\begin\{([^}]+)\}(?:\[[^\]]*\]|\{[^}]*\})*\s*$/.exec(line.text.slice(Math.max(0, from - line.from - 2000), from - line.from));
  if (!m || !empty) return false;
  const indent = /^\s*/.exec(line.text)[0];
  const rest = view.state.sliceDoc(from);
  const count = (what) => rest.split(`\\${what}{${m[1]}}`).length - 1;
  const inside = `\n${indent}  `;
  const end = count("end") <= count("begin") ? `\n${indent}\\end{${m[1]}}` : "";
  view.dispatch({ changes: { from, insert: inside + end }, selection: { anchor: from + inside.length }, scrollIntoView: true, userEvent: "input" });
  return true;
}
