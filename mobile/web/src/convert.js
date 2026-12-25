import { NotStarted } from "./trouble.js";

// Exports and translations, made by the desktop app's own code in a worker (python-worker.js). It is closed when it has
// not been needed for a while: TeX and R want the memory, too.
const PATIENCE = 90_000; // ms to start
const LONGEST = 180_000; // ms for one pass, as on the desktop
const IDLE = 60_000;
const PASSES = 12; // each does all that is known to be needed; more than a few would be a mistake
let ready = null;
let idle;

/** What the app can make of a document: its ending, its name, and a word about it */
export const EXPORTS = [
  { format: "docx", ending: "docx", name: "Word" },
  { format: "odt", ending: "odt", name: "OpenDocument" },
  { format: "pptx", ending: "pptx", name: "PowerPoint" },
  { format: "epub", ending: "epub", name: "EPUB" },
  { format: "html", ending: "html", name: "HTML" },
  { format: "xhtml", ending: "xhtml", name: "XHTML" },
  { format: "opendocument", ending: "fodt", name: "OpenDocument, flat (XML)" },
  { format: "xml", ending: "xml", name: "XML (JATS)" },
  { format: "docbook", ending: "dbk", name: "DocBook" },
  { format: "tei", ending: "tei", name: "TEI" },
  { format: "yaml", ending: "yaml", name: "YAML outline" },
  { format: "mathml", ending: "mml", name: "Formulas in MathML" },
  { format: "asciimath", ending: "asciimath", name: "Formulas in ASCIIMath" },
];

function start() {
  return new Promise((done, failed) => {
    const worker = new Worker(new URL("python/worker.js", location.href), { type: "module" });
    const fail = (why) => {
      clearTimeout(late);
      worker.terminate();
      failed(new NotStarted(why, "Pandoc"));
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

function close(worker) {
  clearTimeout(idle);
  worker?.terminate();
  ready = null;
}

function pass(worker, asked) {
  return new Promise((done, failed) => {
    const stop = (why) => {
      clearTimeout(late);
      close(worker); // it may be in any state
      failed(new Error(why));
    };
    const late = setTimeout(() => stop("The translation took too long and was stopped."), LONGEST);
    worker.onerror = (e) => stop(e.message);
    worker.onmessage = ({ data }) => {
      if (data.exception) return stop(data.exception);
      clearTimeout(late);
      done(data.done);
    };
    worker.postMessage(asked);
  });
}

/** asked: { files, kind, format, name }; tools: { tex(files, main, engine), png(pdf, page, dpi) }, which do what Python can't
    → { path, files, lost } of an export, or { main, translated, files, lost } of a translation */
export async function convert(asked, tools, say, through = null) {
  clearTimeout(idle);
  let worker = null;
  let go = through;
  if (!go) {
    if (!ready) say("Starting Pandoc…");
    ready ??= start();
    try {
      worker = await ready;
    } catch (e) {
      ready = null;
      throw e;
    }
    go = (a) => pass(worker, a);
  }
  const answers = [];
  try {
    for (let n = 0; n < PASSES; n++) {
      say(asked.kind === "export" ? "Exporting…" : "Translating…");
      const said = await go({ ...asked, answers });
      if (said.failed) throw new Error(said.failed);
      if (!said.wanted) return said;
      for (const [i, w] of said.wanted.entries()) {
        say(w.kind === "tex" ? `Drawing ${i + 1} of ${said.wanted.length}…` : "Preparing the pictures…");
        answers.push({ key: w.key, ...(await answer(w, tools)) });
      }
    }
    throw new Error("The translation did not come to an end.");
  } finally {
    if (worker && ready) idle = setTimeout(() => close(worker), IDLE);
  }
}

/** What a program would have left behind. A failure is an answer, too: the desktop's code knows what to do then. */
async function answer(w, tools) {
  try {
    if (w.kind === "tex") {
      const { pdf, log } = await tools.tex(Object.entries(w.files).map(([path, contents]) => ({ path, contents })), w.main, w.engine);
      return { code: pdf ? 0 : 1, said: log ?? "", files: pdf ? { [w.main.replace(/\.tex$/, ".pdf")]: pdf } : {} };
    }
    if (w.kind === "png") return { code: 0, said: "", files: { "page.png": await tools.png(w.files["it.pdf"], w.page || 1, w.dpi) } };
    return { code: 1, said: `There is no ${w.kind} here`, files: {} };
  } catch (e) {
    return { code: 1, said: String(e?.message ?? e), files: {} };
  }
}
