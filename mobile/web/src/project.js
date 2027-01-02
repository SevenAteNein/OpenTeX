// Projects as the desktop app keeps them: a folder of sources with .opentex/project.json in it.
import { files } from "./host.js";
import { allow, mayRun } from "./settings.js";
import { strToU8, unzipSync, zipSync } from "fflate";

const META = ".opentex/project.json";
const HIDDEN = /(^|\/)(\.opentex|\.tmp|\.git|__MACOSX|_minted)(\/|$)|(^|\/)\.DS_Store$/;
const TEXT = new Set("tex typ Rnw Rtex ltx latex sty cls bib bst bbx cbx dtx ins def cfg clo txt md csv tsv dat tikz pgf lua py json yaml yml toml xml svg gitignore latexmkrc lco fd ist gst asy R m sh bat".split(" ")); // the desktop app's TEXT_EXTENSIONS: both have to agree when co-working
export const isText = (path) => {
  const ext = path.split("/").pop().split(".").pop();
  return TEXT.has(ext) || TEXT.has(ext.toLowerCase());
};
/** Whether a document can begin in it */
export const isMain = (path) => /\.(tex|typ|Rnw|Rtex)$/i.test(path);
export const isTypst = (path) => /\.typ$/i.test(path);
export const PDF = ".tmp/main.pdf";
export const SYNCTEX = ".tmp/main.synctex.gz";

export function tidy(name) {
  return name.replace(/[/\\:*?"<>|\u0000-\u001f]/g, "").replace(/^[.\s]+/, "").replace(/\s+/g, " ").trim().slice(0, 80) || "Untitled";
}

/** Where a copy of a file goes, as the desktop app's copy_of(): without a space, which TeX does not like in names */
export function copyOf(path, names) {
  const [, folder, stem, suffix] = /^(.*\/)?(.[^/]*?)(\.[^./]*)?$/.exec(path);
  const taken = new Set(names.map((n) => n.toLowerCase()));
  const base = `${folder ?? ""}${stem.replace(/-copy(-\d+)?$/, "")}-copy`;
  let name = base + (suffix ?? "");
  for (let n = 2; taken.has(name.toLowerCase()); n++) name = `${base}-${n}${suffix ?? ""}`;
  return name;
}

export async function projects() {
  const found = new Map();
  for (const f of await files.list()) {
    const cut = f.path.indexOf("/");
    if (cut < 1) continue;
    const id = f.path.slice(0, cut);
    const p = found.get(id) ?? { id, time: 0, files: new Set() };
    p.files.add(f.path.slice(cut + 1));
    p.time = Math.max(p.time, f.time);
    found.set(id, p);
  }
  return [...found.values()].filter((p) => p.files.has(META) || [...p.files].some(isMain)).sort((a, b) => b.time - a.time);
}

export const contents = async (id) =>
  (await files.list())
    .filter((f) => f.path.startsWith(id + "/"))
    .map((f) => f.path.slice(id.length + 1))
    .filter((f) => !HIDDEN.test(f))
    .sort();

export async function about(id, names) {
  try {
    return { name: id, main: "main.tex", engine: "pdflatex", ...JSON.parse(await files.text(`${id}/${META}`)) };
  } catch {
    // Somebody else's folder: the document is the file that begins one, the outermost first.
    const texs = names.filter((n) => /\.(tex|Rnw|Rtex)$/.test(n)).sort((a, b) => a.split("/").length - b.split("/").length || (b === "main.tex") - (a === "main.tex") || a.localeCompare(b));
    let main = texs[0] ?? "main.tex";
    let engine = "pdflatex";
    for (const n of texs.slice(0, 50)) {
      const text = await files.text(`${id}/${n}`);
      if (!/^[^%\n]*\\documentclass/m.test(text)) continue;
      [main, engine] = [n, engineOf(text)];
      break;
    }
    if (!texs.length) {
      const typs = names.filter(isTypst).sort((a, b) => a.split("/").length - b.split("/").length || (b === "main.typ") - (a === "main.typ") || a.localeCompare(b));
      if (typs.length) return { name: id, main: typs[0], engine, format: "typst", created: Date.now() / 1000 };
    }
    return { name: id, main, engine, format: "latex", created: Date.now() / 1000 };
  }
}
export const remember = (id, meta) => files.write(`${id}/${META}`, JSON.stringify({ ...meta, updated: Date.now() / 1000 }, null, 2));

export async function free(name) {
  const taken = new Set((await files.list()).map((f) => f.path.split("/")[0].toLowerCase()));
  let id = tidy(name);
  for (let n = 2; taken.has(id.toLowerCase()); n++) id = `${tidy(name)} ${n}`;
  if (mayRun(id)) allow(id, false); // that was for another project of this name
  return id;
}

export async function fromTemplate(t, name) {
  const id = await free(name);
  for (const f of t.files) await files.write(`${id}/${f}`, new Uint8Array(await (await fetch(`templates/${t.id}/files/${f}`)).arrayBuffer()));
  await remember(id, { name, main: t.main, engine: t.engine, format: t.format ?? "latex", template: t.id, tags: t.tags?.slice(0, 3) ?? [], created: Date.now() / 1000 });
  return id;
}

/** The files of an archive, without a folder around all of them and without anything that points out of it. */
export function unpack(data) {
  let entries = Object.entries(unzipSync(data))
    .map(([p, d]) => [p.replaceAll("\\", "/"), d])
    .filter(([p]) => !p.endsWith("/") && !p.startsWith("/") && !p.split("/").includes("..") && !/(^|\/)(__MACOSX|\.git|\.DS_Store)(\/|$)/.test(p));
  const top = entries[0]?.[0].split("/")[0] + "/";
  if (entries.length && entries.every(([p]) => p.startsWith(top))) entries = entries.map(([p, d]) => [p.slice(top.length), d]);
  return entries;
}

export async function fromZip({ name, data }) {
  const entries = unpack(data);
  if (!entries.some(([p]) => isMain(p))) throw new Error("There is no .tex, .Rnw, or .typ file in this archive.");
  const id = await free(name.replace(/\.zip$/i, ""));
  for (const [p, d] of entries) await files.write(`${id}/${p}`, d);
  return id;
}

/** Put the % before lines such as `!TEX program = lualatex` that a document begins with: TeX would print them. No line moves. */
export function commentOutMagic(text) {
  const lines = text.slice(0, 4000).split("\n");
  let changed = false;
  for (const [i, l] of lines.entries()) {
    if (/^\s*!\s*(TEX|BIB)[ \t]+[^=]+=/i.test(l)) [lines[i], changed] = ["%" + l, true];
    else if (l.trim() && !l.trim().startsWith("%")) break;
  }
  return changed ? lines.join("\n") + text.slice(4000) : text;
}

/** The engine that the document itself asks for, which wins over the project's */
export function asksFor(text) {
  return /^[ \t]*%+\s*!\s*TEX\s+(?:TS-)?program\s*=\s*["']?((?:pdf|xe|lua)(?:la)?tex)/im.exec(commentOutMagic(text))?.[1].toLowerCase().replace(/^(pdf|xe|lua)tex$/, "$1latex");
}

/** As the desktop app's detect_engine() */
export function engineOf(text) {
  const asked = asksFor(text);
  if (asked) return asked;
  if (/\\usepackage(?:\[[^\]]*\])?\{[^}]*\b(?:fontspec|unicode-math|polyglossia|xeCJK)\b/.test(text)) return "xelatex";
  if (/\\usepackage(?:\[[^\]]{0,5000}\])?\{[^}]{0,2000}\bluacode|\\directlua/.test(text)) return "lualatex";
  return "pdflatex";
}

/** A project of its own for a single .tex or .typ file that somebody opens with OpenTeX. */
export async function fromTex({ name, data }) {
  const file = tidy(name);
  const title = file.replace(/\.\w+$/, "");
  const id = await free(title);
  await files.write(`${id}/${file}`, data);
  await remember(id, { name: title, main: file, engine: engineOf(new TextDecoder().decode(data)), format: isTypst(file) ? "typst" : "latex", created: Date.now() / 1000 });
  return id;
}

export async function toZip(id) {
  const all = {};
  for (const f of await contents(id)) all[f] = await files.read(`${id}/${f}`);
  return zipSync(Object.keys(all).length ? all : { "empty.txt": strToU8("") });
}
