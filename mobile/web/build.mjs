// The app's pages into dist/, with the desktop app's templates and symbols. TeX itself comes from tex.mjs.
import { build } from "esbuild";
import { cp, mkdir, readFile, readdir, writeFile } from "node:fs/promises";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { zipSync } from "fflate";

const here = dirname(fileURLToPath(import.meta.url));
const dist = join(here, "dist");
const data = join(here, "../../src/opentex/data");
const ICONS = ["back", "doc", "play", "plus", "export", "import", "sidebar-left", "layout-source", "layout-split", "layout-pdf", "warning", "close", "folder", "undo", "redo", "follow", "clock", "sliders", "sparkles", "command", "tools", "files", "outline", "people", "bubble", "info", "sigma", "assets", "trash", "chevron-left", "chevron-right"];

await mkdir(dist, { recursive: true });
await build({
  entryPoints: { app: join(here, "src/app.js"), "pdf.worker": join(here, "node_modules/pdfjs-dist/legacy/build/pdf.worker.mjs") },
  outdir: dist,
  bundle: true,
  format: "esm",
  minify: true,
  target: ["safari17", "chrome111"],
  legalComments: "linked",
  define: { "globalThis.OPENTEX_VERSION": JSON.stringify(JSON.parse(await readFile(join(here, "package.json"), "utf8")).version), "globalThis.OPENTEX_COMMIT": JSON.stringify((await readFile(join(data, "../__init__.py"), "utf8")).match(/^__commit__ = (\d+)/m)[1]) },
});
await build({
  entryPoints: { worker: join(here, "src/typst-worker.js") },
  outdir: join(dist, "typst"),
  bundle: true,
  format: "esm",
  external: ["./typst.js"], // from programs.mjs
  target: ["safari17", "chrome111"],
});
await build({
  entryPoints: { worker: join(here, "src/python-worker.js"), assets: join(here, "src/assets-worker.js") },
  outdir: join(dist, "python"),
  bundle: true,
  format: "esm",
  external: ["./pyodide.js", "./pyodide.asm.js"], // from programs.mjs
  target: ["safari17", "chrome111"],
});
await cp(join(here, "src/inside.py"), join(dist, "python/inside.py"));
await writeFile(join(dist, "python/opentex.zip"), await desktopCode());
for (const f of ["index.html", "style.css", "splash.js", "splash.svg", "sheet.png"]) await cp(join(here, "src", f), join(dist, f));
await mkdir(join(dist, "tour"), { recursive: true });
await cp(join(data, "tour/practice.tex"), join(dist, "tour/practice.tex"));
await cp(join(data, "fonts"), join(dist, "fonts"), { recursive: true });
await mkdir(join(dist, "tex"), { recursive: true });
await cp(join(here, "src/worker.js"), join(dist, "tex/worker.js"));
await cp(join(data, "ornaments.json"), join(dist, "ornaments.json")); // the pictures in the Asset wizard
await cp(join(data, "text_logo.svg"), join(dist, "logo.svg"));
await mkdir(join(dist, "icons"), { recursive: true });
for (const i of ICONS) await cp(join(data, "icons", `${i}.svg`), join(dist, "icons", `${i}.svg`));
await cp(join(here, "src/icons"), join(dist, "icons"), { recursive: true });
await cp(join(here, "net"), join(dist, "net"), { recursive: true }).catch(() => console.log("Without co-working: run ../net/build.sh first."));
await cp(join(here, "node_modules/pdfjs-dist/standard_fonts"), join(dist, "standard_fonts"), { recursive: true });
await cp(join(here, "node_modules/pdfjs-dist/cmaps"), join(dist, "cmaps"), { recursive: true });

async function all(dir, base = dir) {
  const found = [];
  for (const e of await readdir(dir, { withFileTypes: true }))
    if (e.isDirectory()) found.push(...(await all(join(dir, e.name), base)));
    else found.push(relative(base, join(dir, e.name)).replaceAll("\\", "/"));
  return found.sort();
}

/** What translations and exports need of the desktop app: its core, and the data that it reads for them. */
async function desktopCode() {
  const top = join(here, "../../src");
  const wanted = (f) => f === "__init__.py" || /^core\/[^/]+\.py$/.test(f) || /^data\/(__init__\.py|[^/]+\.(tex|typ|json|txt))$/.test(f);
  const files = (await all(join(top, "opentex"))).filter(wanted);
  return zipSync(Object.fromEntries(await Promise.all(files.map(async (f) => [`opentex/${f}`, [await readFile(join(top, "opentex", f)), { mtime: new Date(1980, 1, 1) }]]))));
}

const from = join(data, "templates");
const index = JSON.parse(await readFile(join(from, "index.json"), "utf8"));
const templates = [];
const JOURNALS = ["journal-ieee", "journal-ams"]; // the tablets' TeX has no other journal's class
for (const id of index.order) {
  const about = JSON.parse(await readFile(join(from, id, "template.json"), "utf8"));
  if (!["latex", "amslatex", "revtex"].includes(about.format ?? "latex")) continue; // only LaTeX on tablets so far
  if (about.category === "journal" && !JOURNALS.includes(id)) continue;
  await cp(join(from, id, "files"), join(dist, "templates", id, "files"), { recursive: true });
  await cp(join(from, id, "preview.png"), join(dist, "templates", id, "preview.png"));
  const { name, description, category, engine, main, tags } = about;
  templates.push({ id, name, description, category, engine, main, tags, files: await all(join(from, id, "files")) });
}
const own = join(here, "templates"); // what the desktop app makes with Pandoc
for (const id of (await readdir(own)).sort()) {
  await cp(join(own, id), join(dist, "templates", id), { recursive: true });
  const about = JSON.parse(await readFile(join(own, id, "template.json"), "utf8"));
  const after = templates.findLastIndex((t) => t.category === about.category);
  templates.splice(after + 1, 0, { ...about, id, files: await all(join(own, id, "files")) });
}
await writeFile(join(dist, "templates/index.json"), JSON.stringify({ categories: index.categories, templates }));
console.log(`${templates.length} templates; the app is in ${dist}`);
