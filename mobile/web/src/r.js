import { gunzipSync } from "fflate";
import { NotStarted } from "./trouble.js";
import { untar } from "./typst.js";

// R code in documents, run by knitr as on the desktop (core/compiler.py, _knit). R is closed again before TeX begins:
// a tablet may not have the memory for both. It has no access to the tablet's files, but it could use the internet, so it only runs in
// projects that somebody has allowed it in, and never while co-working.
const CHUNK = /^[ \t]*<<.*>>=/m;
const PATIENCE = 120_000; // ms to start; a chunk may take as long as it wants, until it is stopped
export const hasR = (path, text) => /\.(Rnw|Rtex)$/.test(path) || (/\.tex$/.test(path) && CHUNK.test(text));
export const asTex = (path) => path.replace(/\.(Rnw|Rtex)$/, ".tex");

let halt = null;
/** Ends code that runs for too long. */
export const stop = () => halt?.(new Error("The R code was stopped."));

async function start() {
  const { WebR, ChannelType } = await import(new URL("r/dist/webr.js", location.href).href);
  const r = new WebR({ baseUrl: new URL("r/dist/", location.href).href, channelType: ChannelType.PostMessage, interactive: false });
  let late;
  try {
    await Promise.race([r.init(), new Promise((_, failed) => (late = setTimeout(() => failed(new Error(`No answer after ${PATIENCE / 1000} seconds.`)), PATIENCE)))]);
  } catch (e) {
    r.close();
    throw new NotStarted(e.message, "R");
  } finally {
    clearTimeout(late);
  }
  return r;
}

/** Puts files into R's own file system, which is in memory. */
function writer(r) {
  const made = new Set([""]);
  const folder = async (path) => {
    if (made.has(path)) return;
    await folder(path.slice(0, path.lastIndexOf("/")));
    await r.FS.mkdir(path);
    made.add(path);
  };
  return async (path, contents) => {
    await folder(path.slice(0, path.lastIndexOf("/")));
    await r.FS.writeFile(path, typeof contents === "string" ? new TextEncoder().encode(contents) : contents);
  };
}

const quoted = (s) => `"${s.replace(/[\\"]/g, "\\$&")}"`;

/** → { sources: with the results in the place of the code, found: issues, knitted: the paths that had code } */
export async function knit(sources, main, say) {
  const all = sources.filter((f) => typeof f.contents === "string" && hasR(f.path, f.contents));
  if (!all.length) return { sources, found: [], knitted: [] };
  say("Starting R…");
  const halted = new Promise((_, failed) => (halt = failed));
  halted.catch(() => {}); // it may come when nobody waits any more
  let r;
  const work = async () => {
    r = await start();
    const put = writer(r);
    const base = new URL("r/packages/", location.href);
    const names = await (await fetch(new URL("index.json", base))).json();
    for (const name of names)
      for (const f of untar(gunzipSync(new Uint8Array(await (await fetch(new URL(name, base))).arrayBuffer())))) if (!f.path.endsWith("/")) await put(`/library/${f.path}`, f.contents);
    for (const f of sources) await put(`/project/${f.path}`, f.contents);
    await put("/knit/figure/.keep", "");
    await r.evalRVoid('.libPaths(c("/library", .libPaths())); knitr::opts_knit$set(base.dir = "/knit", root.dir = "/project"); knitr::opts_chunk$set(fig.path = "figure/")');
    say("Running the R code…");
    const found = [];
    const results = new Map();
    for (const { path } of all) {
      try {
        await r.evalRVoid(`setwd("/knit"); invisible(knitr::knit(${quoted(`/project/${path}`)}, "/knit/out.tex", quiet = TRUE, envir = new.env()))`);
        results.set(path, new TextDecoder().decode(await r.FS.readFile("/knit/out.tex")));
      } catch (e) {
        found.push({ kind: "error", text: `The R code failed: ${e.message}`, line: null, near: "", file: path });
      }
    }
    // TeX looks beside the main file.
    const beside = main.slice(0, main.lastIndexOf("/") + 1);
    const figures = [];
    const look = async (folder) => {
      for (const node of Object.values((await r.FS.lookupPath(folder)).contents ?? {})) {
        if (node.isFolder) await look(`${folder}/${node.name}`);
        else if (node.name !== ".keep") figures.push({ path: `${beside}${folder.slice("/knit/".length)}/${node.name}`, contents: await r.FS.readFile(`${folder}/${node.name}`) });
      }
    };
    await look("/knit/figure");
    return {
      sources: [...sources.filter((f) => !results.has(f.path)), ...[...results].map(([path, contents]) => ({ path: asTex(path), contents })), ...figures],
      found,
      knitted: [...results.keys()],
    };
  };
  try {
    return await Promise.race([work(), halted]);
  } finally {
    halt = null;
    r?.close();
  }
}
