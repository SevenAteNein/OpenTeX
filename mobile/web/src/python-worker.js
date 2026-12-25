// Python and Pandoc in a worker, beside dist/python/pyodide.js. They see nothing but the files they are given.
import { loadPyodide } from "./pyodide.js";
import createPyodideModule from "./pyodide.asm.js";
import { prepare } from "./python.js";

const here = (name) => new URL(name, import.meta.url).href;
const bytes = async (name) => {
  const answer = await fetch(here(name));
  if (!answer.ok) throw new Error(`${name}: ${answer.status}`);
  return new Uint8Array(await answer.arrayBuffer());
};

async function start() {
  const [python, code, adapter, module] = await Promise.all([
    loadPyodide({ indexURL: here("./"), createPyodideModule }),
    bytes("opentex.zip"),
    bytes("inside.py"),
    bytes("../pandoc/pandoc.wasm").then((b) => WebAssembly.compile(b)),
  ]);
  return prepare(python, { code, adapter, module });
}
const started = start();

onmessage = async ({ data }) => {
  try {
    postMessage({ done: (await started)(data) });
  } catch (e) {
    postMessage({ exception: String(e?.message ?? e) });
  }
};
started.then(() => postMessage({ started: true }), (e) => postMessage({ failed: String(e?.message ?? e) }));
