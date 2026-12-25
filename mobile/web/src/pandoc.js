// Pandoc in memory: what goes in and what comes out are files in a Map.
import { wasi } from "./wasi.js";

/** module: a WebAssembly.Module → convert(options as in Pandoc's defaults files, files) → { said, warnings } */
export async function pandoc(module) {
  const files = new Map();
  const system = wasi(["pandoc", "+RTS", "-H64m", "-RTS"], files, (t) => console.warn(t));
  const { exports: p } = await WebAssembly.instantiate(module, { wasi_snapshot_preview1: system.imports });
  system.use(p.memory);
  p.__wasm_call_ctors();
  const put = (data) => {
    const to = p.malloc(data.length || 1);
    new Uint8Array(p.memory.buffer, to, data.length).set(data);
    return to;
  };
  const words = ["pandoc", "+RTS", "-H64m", "-RTS"].map((w) => put(new TextEncoder().encode(w + "\0")));
  const pointers = (list) => put(new Uint8Array(Uint32Array.from(list).buffer));
  p.hs_init_with_rtsopts(pointers([words.length]), pointers([pointers([...words, 0])]));
  const read = (name) => new TextDecoder().decode(files.get(name) ?? new Uint8Array());

  function run(what, options, given = new Map()) {
    files.clear();
    for (const [path, data] of given) files.set(path, typeof data === "string" ? new TextEncoder().encode(data) : data);
    for (const f of ["stdin", "stdout", "stderr", "warnings"]) files.set(f, new Uint8Array());
    const text = new TextEncoder().encode(JSON.stringify(options));
    p[what](put(text), text.length);
  }
  return {
    ask(query) {
      run("query", query);
      return JSON.parse(read("stdout"));
    },
    convert(options, given) {
      run("convert", options, given);
      const out = options["output-file"]?.replace(/^\/+/, "");
      const data = out ? files.get(out)?.slice() : files.get("stdout").slice();
      return { data, files, said: read("stderr"), warnings: JSON.parse(read("warnings") || "[]") };
    },
    get memory() {
      return p.memory.buffer.byteLength;
    },
  };
}
