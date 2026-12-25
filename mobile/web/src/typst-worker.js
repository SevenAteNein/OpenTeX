// Typst in a worker, beside dist/typst/typst.js. It sees nothing but the files it is given.
import { places, SELECTOR } from "./places.js";
import init, { TypstCompilerBuilder, TypstFontResolverBuilder } from "./typst.js";

const files = new Map(); // absolute path → Uint8Array: the project under /, packages under /@packages
const there = (path) => files.has(path) || [...files.keys()].some((f) => f.startsWith(path + "/"));
let compiler;

async function start() {
  await init({ module_or_path: new URL("typst.wasm", import.meta.url) });
  const fonts = new TypstFontResolverBuilder();
  const names = await (await fetch(new URL("fonts.json", import.meta.url))).json();
  for (const data of await Promise.all(names.map(async (f) => new Uint8Array(await (await fetch(new URL(`fonts/${f}`, import.meta.url))).arrayBuffer())))) fonts.add_raw_font(data);
  const b = new TypstCompilerBuilder();
  await b.set_access_model(null, () => new Date(0), (p) => files.has(p), (p) => p, (p) => files.get(p));
  await b.set_package_registry(null, ({ namespace, name, version }) => {
    const folder = `/@packages/${namespace}/${name}/${version}`;
    return there(folder) ? folder : undefined;
  });
  compiler = await b.build();
  compiler.set_fonts(await fonts.build());
}
const started = start();

/** Asked after the PDF is on its way: nobody waits for it. */
function asked(marked, main) {
  const text = new TextEncoder();
  compiler.reset();
  for (const { path, contents } of marked) {
    files.set(`/${path}`, text.encode(contents));
    compiler.map_shadow(`/${path}`, files.get(`/${path}`));
  }
  const said = JSON.parse(compiler.query(`/${main}`, null, SELECTOR, "value"));
  return said[0] ?? null;
}

onmessage = async ({ data: { sources, main } }) => {
  try {
    await started;
    files.clear();
    const text = new TextEncoder();
    for (const { path, contents } of sources) files.set(`/${path}`, typeof contents === "string" ? text.encode(contents) : contents);
    compiler.reset();
    compiler.reset_shadow();
    for (const [path, contents] of files) if (!path.startsWith("/@packages/")) compiler.map_shadow(path, contents);
    const { result, diagnostics } = compiler.compile(`/${main}`, null, "pdf", 3);
    postMessage({ pdf: result ?? null, diagnostics: diagnostics ?? [] });
    postMessage({ places: result ? places(sources, main, (marked) => asked(marked, main)) : null });
  } catch (e) {
    postMessage({ exception: String(e?.message ?? e) });
  }
};
started.then(() => postMessage({ started: true }), (e) => postMessage({ failed: String(e?.message ?? e) }));
