import { bytes } from "./host.js";
import { NotStarted } from "./trouble.js";

// LaTeX in a worker. It is large: it is loaded on the first compilation and kept.
const DRIVERS = { pdflatex: "pdftex_bibtex8", xelatex: "xetex_bibtex8_dvipdfmx", lualatex: "luahbtex_bibtex8" };
const url = (name) => new URL(`tex/${name}`, location.href).href;
const PATIENCE = 180_000; // ms; a slow tablet takes a while to read 370 MB
let ready = null;
let more = null;

/** What the package set lacks, beside the main file, where TeX looks first; the project's own files win. */
async function supplement(sources, main) {
  more ??= await (await fetch(url("more.json"))).json();
  const folder = main.slice(0, main.lastIndexOf("/") + 1);
  const own = new Set(sources.map((f) => f.path.split("/").pop()));
  return Object.entries(more)
    .filter(([name]) => !own.has(name))
    .map(([name, data]) => ({ path: folder + name, contents: bytes(data) }));
}

function start(say) {
  say("Starting TeX…");
  return new Promise((done, failed) => {
    const worker = new Worker(url("worker.js"));
    const fail = (why) => {
      clearTimeout(late);
      worker.terminate(); // or it would keep its memory
      failed(new NotStarted(why));
    };
    const late = setTimeout(() => fail(`No answer after ${PATIENCE / 1000} seconds.`), PATIENCE);
    worker.onerror = (e) => fail(e.message || "The file worker.js could not be loaded.");
    worker.onmessage = ({ data }) => {
      if (data.exception) fail(data.exception);
      else if (data.initialized) {
        clearTimeout(late);
        done(worker);
      }
    };
    worker.postMessage({
      busytex_js: url("busytex.js"),
      busytex_wasm: url("busytex.wasm"),
      biber_js: url("biber.js"),
      biber_wasm: url("biber.wasm"),
      biber_data: url("biber.data"),
      preload_data_packages_js: [url("texlive-extra.js")],
      data_packages_js: [],
      texmf_local: [],
      preload: true,
    });
  });
}

/** sources: [{ path, contents }]; → { pdf: Uint8Array | null, synctex: Uint8Array | null, log } */
export async function compile(sources, main, engine, say) {
  ready ??= start(say);
  let worker;
  try {
    worker = await ready;
  } catch (e) {
    ready = null;
    throw e;
  }
  say("Compiling…");
  const all = [...sources, ...(await supplement(sources, main))];
  const biblatex = sources.some((f) => typeof f.contents === "string" && /^[^%\n]*\{biblatex\}/m.test(f.contents));
  const bibtex = biblatex || sources.some((f) => typeof f.contents === "string" && /^[^%\n]*\\bibliography\{/m.test(f.contents));
  return new Promise((done, failed) => {
    worker.onerror = (e) => stop(new Error(e.message));
    const stop = (e) => {
      worker.terminate(); // it may be in any state; the next compilation starts anew
      ready = null;
      failed(e);
    };
    worker.onmessage = ({ data }) => {
      if (data.exception) stop(new Error(data.exception));
      else if ("exit_code" in data) {
        const run = [...data.logs].reverse().find((l) => l.log);
        done({ pdf: data.pdf?.length ? data.pdf : null, synctex: data.synctex?.length ? data.synctex : null, log: run?.log ?? data.log });
      }
    };
    worker.postMessage({ files: all, main_tex_path: main, bibtex, biber: biblatex, makeindex: null, rerun: true, verbose: "silent", driver: DRIVERS[engine] ?? DRIVERS.pdflatex });
  });
}
