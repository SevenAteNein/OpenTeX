// The Asset wizard's desk (src/opentex/core/asset_desk.py) in a worker: Python alone, without Pandoc.
import { loadPyodide } from "./pyodide.js";
import createPyodideModule from "./pyodide.asm.js";

const here = (name) => new URL(name, import.meta.url).href;
async function start() {
  const [python, code] = await Promise.all([
    loadPyodide({ indexURL: here("./"), createPyodideModule }),
    fetch(here("opentex.zip")).then((r) => (r.ok ? r.arrayBuffer() : Promise.reject(new Error(`opentex.zip: ${r.status}`)))),
  ]);
  python.unpackArchive(new Uint8Array(code), "zip", { extractDir: "/home/pyodide" });
  python.runPython("import json\nfrom opentex.core import asset_desk\ndef ask(name, given):\n    return json.dumps(getattr(asset_desk, name)(*json.loads(given)))");
  return python.globals.get("ask");
}
const started = start();
onmessage = async ({ data: { id, name, given } }) => {
  try {
    postMessage({ id, done: JSON.parse((await started)(name, JSON.stringify(given))) });
  } catch (e) {
    postMessage({ id, failed: String(e?.message ?? e).trim().split("\n").pop() });
  }
};
