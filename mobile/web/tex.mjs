// TeX into dist/tex/: 520 MB to fetch once, checked against tex.json. `node tex.mjs [an archive you have already]`
import { createHash } from "node:crypto";
import { createReadStream, createWriteStream, existsSync } from "node:fs";
import { mkdir, readFile, readdir, rename, stat, writeFile } from "node:fs/promises";
import { spawnSync } from "node:child_process";
import { basename, dirname, join } from "node:path";
import { Readable } from "node:stream";
import { pipeline } from "node:stream/promises";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const tex = JSON.parse(await readFile(join(here, "tex.json"), "utf8"));
const into = join(here, "dist/tex");
const cached = process.argv[2] ?? join(here, "cache", `${tex.sha256.slice(0, 12)}.tar.gz`);

if (!existsSync(cached)) {
  await mkdir(dirname(cached), { recursive: true });
  console.log(`Fetching ${tex.url}`);
  const answer = await fetch(tex.url);
  if (!answer.ok) throw new Error(`${tex.url}: ${answer.status}`);
  await pipeline(Readable.fromWeb(answer.body), createWriteStream(cached + ".part"));
  await rename(cached + ".part", cached);
}
const hash = createHash("sha256");
await pipeline(createReadStream(cached), hash);
if (hash.digest("hex") !== tex.sha256) throw new Error(`${cached} is not the archive tex.json names; delete it and try again.`);
await mkdir(into, { recursive: true });
const done = spawnSync("tar", ["-xzf", cached, "-C", into, "--strip-components=1", ...tex.files.map((f) => `busytex/${f}`)], { stdio: "inherit" });
if (done.status !== 0) throw new Error("tar could not unpack it");
for (const f of tex.files) await stat(join(into, f));

const extra = {};
const work = join(here, "cache/more");
for (const [name, sha256] of Object.entries(tex.more.packages)) {
  const here = join(work, `${name}.tar.xz`);
  const get = async () => {
    const answer = await fetch(`${tex.more.url}/${name}.tar.xz`);
    if (!answer.ok) throw new Error(`${name}: ${answer.status}`);
    return Buffer.from(await answer.arrayBuffer());
  };
  const data = existsSync(here) ? await readFile(here) : await get();
  if (createHash("sha256").update(data).digest("hex") !== sha256) throw new Error(`${name} is not the one tex.json names.`);
  await mkdir(join(work, name), { recursive: true });
  if (!existsSync(here)) await writeFile(here, data);
  if (spawnSync("tar", ["-xf", join(work, `${name}.tar.xz`), "-C", join(work, name)], { stdio: "inherit" }).status !== 0) throw new Error(`tar could not unpack ${name}`);
  for (const f of await readdir(join(work, name), { recursive: true }))
    if (/^(tex|bibtex)[/\\].*\.(ldf|def|sty|cls|bst)$/.test(f)) extra[basename(f)] = (await readFile(join(work, name, f))).toString("base64");
}
await writeFile(join(into, "more.json"), JSON.stringify(extra));
console.log(`TeX is in ${into}, with ${Object.keys(extra).length} more files`);
