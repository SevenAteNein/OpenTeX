// What each file and folder is to the document. As the desktop app's core/roles.py, which explains it; both have to say
// the same about tests/roles.json.
const PACKAGES = [".sty", ".cls", ".dtx", ".ins", ".bbx", ".cbx", ".lbx", ".bst"];
const SOURCES = [".tex", ".rnw", ".rtex", ".mkiv", ".mkxl", ".typ"];
const EMBEDS = /\.(png|jpe?g|pdf|e?ps|svg|gif|bmp|tiff?|webp|otf|tt[fc]|woff2?|pf[bm]|afm|tfm|vf|fd)$/i;
const PROSE = 100;

const PACKAGE = /\\(?:usepackage|RequirePackage|usemodule)(?![A-Za-z])/;
const DEFINES = /^\\(?:(?:re|provide|declare)?newcommand|renewcommand|providecommand|(?:New|Renew|Provide|Declare)(?:Document|Expandable\w*)?(?:Command|Environment)|DeclareRobustCommand|DeclareMathOperator|DeclarePairedDelimiter\w*|(?:re)?newenvironment|newtheorem|newif|newcounter|newlength|[egx]?def|let|define|definestartstop|long|protected|global|cs_(?:g?set|new)\w*)(?![A-Za-z])/;
const BESIDE = /^\\(?:makeat(?:letter|other)|Provides(?:File|ExplFile)|endinput|ExplSyntax(?:On|Off))\b/;
const TWO = /\\(?:sub)?(?:import|includefrom|inputfrom)\*?\s*\{([^{}]*)\}\s*\{([^{}]+)\}/g;
const READS = /\\(?:input|include|subfile|subfileinclude|InputIfFileExists|component|product)(?![A-Za-z@])\s*(?:\{([^{}]+)\}|([^\s\\{}[\]%$,]+))/g;
const OTHER = /\\[A-Za-z@]+\*?\s*(?:\[[^\]]{0,1000}\]\s*)?\{([^{}\s]*(?:\/[^{}\s]+|\.(?:tex|typ)))\}/g;
const UNKNOWN = /\\[A-Za-z@]+\s*|(?<!#)#+\d/;

const dir = (path) => path.slice(0, Math.max(0, path.lastIndexOf("/")));
const base = (path) => path.slice(path.lastIndexOf("/") + 1);
const ending = (name) => /.(\.[^.]*)$/.exec(name)?.[1] ?? "";
function joined(folder, name) {
  const out = [];
  for (const part of (name.startsWith("/") ? name : `${folder}/${name}`).split("/")) {
    if (part === ".." && out.length && out.at(-1) !== "..") out.pop();
    else if (part && part !== ".") out.push(part);
  }
  return out.join("/");
}

function mostlyDefinitions(text) {
  let [depth, lines, defines] = [0, 0, 0];
  for (const line of text.split("\n").map((l) => l.trim())) {
    if (line && depth === 0 && !BESIDE.test(line)) {
      lines++;
      defines += DEFINES.test(line);
    }
    const plain = line.replace(/\\./g, "");
    depth = Math.max(0, depth + plain.split("{").length - plain.split("}").length);
  }
  return defines > 0 && 2 * defines > lines;
}
/** How many words a source has of its own, without comments, commands, and what files they name */
export const prose = (said) => said.replace(/(?<!\\)%.*|\\[A-Za-z@]+\*?(?:\s*\[[^\]]{0,1000}\])*(?:\s*\{[^{}\s]*\})*/g, " ").match(/\p{L}{2,}/gu)?.length ?? 0;
/** What a source's text tells, whoever reads it: { reads, kind: "macros", "format", or "", words } */
export function facts(name, said, words = 0) {
  if (/\.typ$/i.test(name)) {
    const text = said.replace(/(?<!:)\/\/.*|\/\*[^]*?(?:\*\/|(?![^]))/g, "");
    return { reads: [...text.matchAll(/\binclude\s*\(?\s*"([^"]+)"/g)].map((m) => m[1]), kind: "", words };
  }
  const text = said.replace(/(?<!\\)%.*/g, "");
  const own = !text.includes("\\begin{document}") && !text.includes("\\starttext");
  const reads = [
    ...[...text.matchAll(TWO)].map((m) => `${m[1].trim()}/${m[2].trim()}`),
    ...[...text.matchAll(READS)].map((m) => (m[1] ?? m[2]).trim()),
    ...[...text.matchAll(OTHER)].map((m) => m[1]),
  ];
  return { reads: [...new Set(reads)], kind: !own ? "" : PACKAGE.test(text) ? "format" : mostlyDefinitions(text) ? "macros" : "", words };
}
function byName(path, main) {
  const name = base(path).toLowerCase();
  const suffix = ending(name);
  const stem = name.slice(0, name.length - suffix.length);
  if (path === main) return "root";
  if (suffix === ".bib") return "bib";
  if (PACKAGES.includes(suffix)) {
    const root = base(main).toLowerCase();
    return [".sty", ".cls"].includes(suffix) && stem === root.slice(0, root.length - ending(root).length) ? "format" : "package";
  }
  if (["makefile", "gnumakefile"].includes(name) || suffix === ".mk") return "makefile";
  if (name.startsWith("mt-") && suffix === ".cfg") return "pidgin";
  if (![...SOURCES, ".ts"].includes(suffix)) return "";
  if (["formatting", "preamble"].includes(stem)) return "format";
  return ["aliases", "macros", "commands", "definitions", "shortcuts"].includes(stem) ? "macros" : "";
}
function targets(said, reader, main, sources) {
  for (const place of new Set([dir(main), dir(reader)])) {
    const path = joined(place, said).toLowerCase();
    let found;
    if (UNKNOWN.test(said)) {
      const pieces = path.split(UNKNOWN);
      if (pieces.join("").replace(/[^\p{L}\p{N}]/gu, "").length < 3) return [];
      const fits = new RegExp(`^${pieces.map((p) => p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("[^/]*")}(?:\\.\\w+)?$`);
      found = [...sources].filter(([low]) => fits.test(low)).map(([, name]) => name);
    } else found = [path, ...SOURCES.map((s) => path + s)].filter((p) => sources.has(p)).slice(0, 1).map((p) => sources.get(p));
    if (found.length) return found;
  }
  return [];
}
/** The role of every file and folder that has one, as a Map to the keys of filelist.js's ROLES. `known`: a Map of facts */
export function find(names, main, known = new Map()) {
  const roles = new Map();
  for (const name of names) {
    const role = byName(name, main) || known.get(name)?.kind;
    if (role) roles.set(name, role);
  }
  const sources = new Map(names.filter((n) => SOURCES.includes(ending(base(n)).toLowerCase())).map((n) => [n.toLowerCase(), n]));
  const seen = new Set([main]);
  for (const waiting = [main]; waiting.length; ) {
    const name = waiting.pop();
    const told = known.get(name);
    const read = (told?.reads ?? []).flatMap((said) => targets(said, name, main, sources)).filter((t) => t !== name);
    const parts = [...new Set(read)].filter((t) => !["root", "format", "macros"].includes(roles.get(t)));
    if (name !== main) roles.set(name, parts.length && told.words <= PROSE ? "config" : "leaf");
    for (const t of parts) {
      if (seen.has(t)) continue;
      seen.add(t);
      waiting.push(t);
    }
  }
  const within = new Map();
  for (const name of names) for (let folder = dir(name); folder; folder = dir(folder)) within.set(folder, [...(within.get(folder) ?? []), name]);
  for (const [folder, inside] of within) {
    if (inside.some((f) => ["leaf", "config"].includes(roles.get(f)))) roles.set(folder, "branch");
    else if (2 * inside.filter((f) => EMBEDS.test(f)).length > inside.length) roles.set(folder, "embeds");
  }
  return roles;
}
