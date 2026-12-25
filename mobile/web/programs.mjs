// The other programs that run in the app, into dist/: fetched once, checked against programs.json, and kept in cache/.
import { createHash } from "node:crypto";
import { existsSync } from "node:fs";
import { mkdir, readFile, rename, writeFile } from "node:fs/promises";
import { spawnSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { unzipSync } from "fflate";

const here = dirname(fileURLToPath(import.meta.url));
const cache = join(here, "cache/programs");
const all = JSON.parse(await readFile(join(here, "programs.json"), "utf8"));

async function get(url, sha256) {
  const kept = join(cache, `${sha256.slice(0, 12)}-${url.split("/").pop()}`);
  if (!existsSync(kept)) {
    console.log(`Fetching ${url}`);
    const answer = await fetch(url);
    if (!answer.ok) throw new Error(`${url}: ${answer.status}`);
    await mkdir(cache, { recursive: true });
    await writeFile(kept + ".part", Buffer.from(await answer.arrayBuffer()));
    await rename(kept + ".part", kept);
  }
  const data = await readFile(kept);
  if (createHash("sha256").update(data).digest("hex") !== sha256) throw new Error(`${kept} is not the file programs.json names; delete it and try again.`);
  return { kept, data };
}

for (const [name, p] of Object.entries(all)) {
  const into = join(here, "dist", p.into ?? name);
  await mkdir(p.fonts ? join(into, "fonts") : into, { recursive: true });
  if (p.fonts) {
    const got = await Promise.all(Object.entries(p.fonts).map(async ([f, sha]) => [f, (await get(p.url + (f === "NOTICE" ? f : `files/fonts/${f}`), sha)).data]));
    for (const [f, data] of got) await writeFile(join(into, "fonts", f), data);
    await writeFile(join(into, "fonts.json"), JSON.stringify(got.map(([f]) => f).filter((f) => f !== "NOTICE")));
    continue;
  }
  const { kept, data } = await get(p.url, p.sha256);
  const zip = p.url.endsWith(".zip") && unzipSync(data);
  for (const [from, to] of Object.entries(p.files)) {
    const out = zip ? zip[from] : spawnSync("tar", ["-xzOf", kept, from], { maxBuffer: 1e9 }).stdout;
    if (!out?.length) throw new Error(`There is no ${from} in ${p.url}`);
    await writeFile(join(into, to), out);
  }
}
console.log(`${Object.keys(all).join(", ")}: in ${join(here, "dist")}`);
