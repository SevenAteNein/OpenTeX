import { gunzipSync } from "fflate";
import { NotStarted } from "./trouble.js";

// Typst documents: compiled in a worker that is loaded on the first compilation and kept.
const PACKAGES = "https://packages.typst.org";
const PATIENCE = 60_000;
const PLACES = 20_000; // for where the lines are in the PDF
const LARGEST = 60e6; // bytes of one package, unpacked
let ready = null;
let busy = null; // with what comes after the PDF
let give = null; // up the compilation that is under way
export const stop = (why) => give?.(why);

function start() {
  return new Promise((done, failed) => {
    const worker = new Worker(new URL("typst/worker.js", location.href), { type: "module" });
    const fail = (why) => {
      clearTimeout(late);
      worker.terminate();
      failed(new NotStarted(why, "Typst"));
    };
    const late = setTimeout(() => fail(`No answer after ${PATIENCE / 1000} seconds.`), PATIENCE);
    worker.onerror = (e) => fail(e.message || "The file worker.js could not be loaded.");
    worker.onmessage = ({ data }) => {
      if (data.failed) return fail(data.failed);
      clearTimeout(late);
      done(worker);
    };
  });
}

/** The files of a .tar */
export function untar(data) {
  const text = (at, n) => new TextDecoder().decode(data.subarray(at, at + n)).replace(/\0[^]*$/, "");
  const found = [];
  for (let at = 0; at + 512 <= data.length && data[at]; ) {
    const size = parseInt(text(at + 124, 12).trim() || "0", 8);
    if (!(size >= 0)) throw new Error("A damaged archive");
    const kind = text(at + 156, 1);
    const before = text(at + 257, 5) === "ustar" ? text(at + 345, 155) : "";
    const path = `${before && before + "/"}${text(at, 100)}`.replace(/^(?:\.?\/)+/, "");
    if ((kind === "0" || kind === "") && path && !path.split("/").includes("..")) found.push({ path, contents: data.slice(at + 512, at + 512 + size) });
    at += 512 + 512 * Math.ceil(size / 512);
  }
  return found;
}

/** The packages of Typst Universe that a text imports */
export const imports = (text) => [...text.matchAll(/^[^\n]*?"@preview\/([a-z0-9][\w-]*):(\d+\.\d+\.\d+)"/gm)].filter(([line]) => !/^\s*\/\//.test(line)).map(([, name, version]) => `${name}-${version}`);

const fetched = new Map(); // name-version → its files, or null: not there
/** The packages that the document needs, and those that they need */
async function packages(sources, say, get = fetch) {
  const all = [];
  const seen = new Set();
  let texts = sources;
  while (texts.length) {
    const wanted = [...new Set(texts.filter((f) => f.path.endsWith(".typ")).flatMap((f) => imports(typeof f.contents === "string" ? f.contents : new TextDecoder().decode(f.contents))))].filter((p) => !seen.has(p));
    texts = [];
    for (const p of wanted) {
      seen.add(p);
      if (!fetched.has(p)) {
        say(`Fetching the package ${p.replace(/-(?=\d+\.\d+\.\d+$)/, " ")}…`);
        try {
          const answer = await get(`${PACKAGES}/preview/${p}.tar.gz`, { credentials: "omit", referrerPolicy: "no-referrer" });
          if (!answer.ok) throw new Error(String(answer.status));
          const packed = new Uint8Array(await answer.arrayBuffer());
          if (new DataView(packed.buffer).getUint32(packed.length - 4, true) > LARGEST) throw new Error("too large");
          fetched.set(p, untar(gunzipSync(packed)));
        } catch (e) {
          console.warn(p, e); // Typst says that it is missing; the next compilation asks again
          continue;
        }
      }
      const [, name, version] = /^(.*)-([\d.]+)$/.exec(p);
      const its = fetched.get(p).map((f) => ({ path: `@packages/preview/${name}/${version}/${f.path}`, contents: f.contents }));
      all.push(...its);
      texts.push(...its);
    }
  }
  return all;
}

/** Typst's messages as the issues list has them; its lines begin at 0. */
export const said = (diagnostics) =>
  diagnostics.map((d) => ({
    kind: d.severity === "error" ? "error" : "warning",
    text: d.message.startsWith("package not found") ? `${d.message}. Packages are fetched from the internet, so the tablet has to be online.` : d.message,
    line: d.package ? null : +d.range.split(":")[0] + 1,
    file: d.package ? null : d.path.replace(/^\//, ""),
    near: "",
  }));

/** → { pdf: Uint8Array | null, found: issues, later: a promise of the SyncTeX, or of null: not known } */
export async function compile(sources, main, say) {
  await busy; // with the places of the last PDF
  if (!ready) say("Starting Typst…");
  ready ??= start();
  let worker;
  try {
    worker = await ready;
  } catch (e) {
    ready = null;
    throw e;
  }
  const more = await packages(sources, say);
  say("Compiling…");
  return new Promise((done, failed) => {
    const stop = (give = (why) => {
      worker.terminate();
      ready = give = null;
      failed(new Error(why));
    });
    worker.onerror = (e) => stop(e.message);
    worker.onmessage = ({ data }) => {
      if (data.exception) return stop(data.exception);
      give = null;
      const later = (busy = new Promise((got) => {
        const lost = () => {
          worker.terminate();
          ready = null;
          got(null);
        };
        const late = setTimeout(lost, PLACES);
        worker.onerror = () => (clearTimeout(late), lost());
        worker.onmessage = ({ data }) => (clearTimeout(late), got(data.places ?? null));
      }));
      done({ pdf: data.pdf, found: said(data.diagnostics), later });
    };
    worker.postMessage({ sources: [...sources, ...more], main });
  });
}
