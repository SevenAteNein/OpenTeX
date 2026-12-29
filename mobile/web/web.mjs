// Makes dist/ a web version, after everything else is in it: what it consists of (web.json), and what keeps it on the
// device (sw.js). The apps for tablets carry dist/ themselves and need neither.
import { createHash } from "node:crypto";
import { createReadStream } from "node:fs";
import { cp, readFile, readdir, writeFile } from "node:fs/promises";
import { dirname, join, relative } from "node:path";
import { pipeline } from "node:stream/promises";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const dist = join(here, "dist");
// Fetched when it is first needed, and kept from then on
const LATER = /^(tex|python|pandoc|typst|r|cmaps|standard_fonts)\//;
const NOT = new Set(["web.json", "sw.js"]);

await cp(join(here, "../ios/OpenTeX/Assets.xcassets/AppIcon.appiconset/icon.png"), join(dist, "app-icon.png"));
await cp(join(here, "src/app.webmanifest"), join(dist, "app.webmanifest"));
await cp(join(here, "src/sw.js"), join(dist, "sw.js"));

const files = {};
for (const e of (await readdir(dist, { recursive: true, withFileTypes: true })).filter((e) => e.isFile())) {
  const f = join(e.parentPath, e.name);
  const path = relative(dist, f).replaceAll("\\", "/");
  if (NOT.has(path)) continue;
  const sum = createHash("sha256");
  await pipeline(createReadStream(f), sum);
  files[path] = [sum.digest("hex").slice(0, 32), LATER.test(path) ? 0 : 1];
}
const sorted = Object.fromEntries(Object.entries(files).sort(([a], [b]) => (a < b ? -1 : 1)));
const { version } = JSON.parse(await readFile(join(here, "package.json"), "utf8"));
const sum = createHash("sha256").update(JSON.stringify(sorted)).digest("hex").slice(0, 32);
await writeFile(join(dist, "web.json"), JSON.stringify({ version, sum, files: sorted }));
for (const [what, path] of [["TeX", "tex/busytex.wasm"], ["Typst", "typst/typst.wasm"], ["Pandoc", "pandoc"], ["Python", "python/pyodide.js"], ["R", "r"], ["co-working", "net/opentex_net_bg.wasm"]])
  if (!Object.keys(sorted).some((f) => f === path || f.startsWith(path + "/"))) console.log(`Without ${what}: see mobile/README.md.`);
console.log(`The web version ${version} is in ${dist}, with ${Object.keys(sorted).length} files`);
