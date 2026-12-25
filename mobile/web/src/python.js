// The desktop app's translations and exports (src/opentex/core), run by Python in WebAssembly, with Pandoc beside it.
// See inside.py for how they reach each other.
import { pandoc } from "./pandoc.js";

const STREAMS = new Set(["stdin", "stdout", "stderr", "warnings"]);
const FOLDERS = ["/project", "/tmp", "/made"];

/** python: what loadPyodide() gave; code: a zip of the opentex package; adapter: inside.py; module: Pandoc's
    → work({ files, kind: "export" | "translate", format, name, answers }) → what inside.py's work() returns */
export async function prepare(python, { code, adapter, module }) {
  const { FS } = python;
  const home = "/home/pyodide";
  python.unpackArchive(code, "zip", { extractDir: home });
  FS.writeFile(`${home}/inside.py`, adapter);
  const translator = await pandoc(module);

  const gather = (folder, into) => {
    for (const name of FS.readdir(folder)) {
      if (name === "." || name === "..") continue;
      const path = `${folder}/${name}`;
      if (FS.isDir(FS.stat(path).mode)) gather(path, into);
      else into.set(path.slice(1), FS.readFile(path));
    }
    return into;
  };
  const put = (path, data) => {
    FS.mkdirTree(path.slice(0, path.lastIndexOf("/")) || "/");
    FS.writeFile(path, data);
  };

  function run(text) {
    const { "log-file": log, ...options } = JSON.parse(text);
    const given = new Map();
    for (const f of FOLDERS) if (FS.analyzePath(f).exists) gather(f, given);
    const before = new Map(given);
    const { data, files, said, warnings } = translator.convert(options, given);
    for (const [path, now] of files) if (!STREAMS.has(path) && before.get(path) !== now) put(`/${path}`, now);
    if (log) put(log, JSON.stringify(warnings));
    // As it says them on a command line
    const aloud = warnings.filter((w) => w.verbosity !== "INFO" && w.pretty).map((w) => `[${w.verbosity}] ${w.pretty}\n`);
    return [data?.length ? 0 : 1, aloud.join("") + said];
  }
  const inside = python.pyimport("inside");
  inside.begin(run);

  return ({ files, kind, format, name = "", answers = [] }) => {
    python.runPython("import shutil; shutil.rmtree('/project', ignore_errors=True)");
    FS.mkdirTree("/project");
    for (const { path, contents } of files) put(`/project/${path}`, contents);
    inside.forget();
    for (const a of answers) inside.answer(a.key, a.code, a.said, python.toPy(a.files));
    const said = inside.work(kind, format, name);
    try {
      return said.toJs({ dict_converter: Object.fromEntries });
    } finally {
      said.destroy();
    }
  };
}
