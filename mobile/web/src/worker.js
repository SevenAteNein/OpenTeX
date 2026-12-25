// Runs in dist/tex/, beside TeX. Without IndexedDB it doesn't store its 370 MB of packages a second time.
Object.defineProperty(self, "indexedDB", { value: undefined });
importScripts("busytex_worker.js");
// A part of TeX that cannot be loaded would otherwise leave the app waiting for ever.
self.onunhandledrejection = ({ reason }) => postMessage({ exception: String(reason?.message ?? reason) });

// This biber encodes what it made of \"o, \ss, and the like in UTF-8 twice. No text has these pairs by itself.
const TWICE = /[\u00cc\u00cd][\u0080-\u00bf]|[\u00c3\u00c5][\u0080-\u00bf]|\u00c4[\u0080-\u009f\u00b1]|[\u00e1-\u00ef][\u0080-\u009f][\u0080-\u00bf]/g;
self.once = (text) => text.replace(TWICE, (s) => new TextDecoder().decode(Uint8Array.from(s, (c) => c.charCodeAt(0)))).normalize("NFC");
const run = BusytexBiber.prototype.run;
BusytexBiber.prototype.run = async function (...a) {
  const bbl = await run.apply(this, a);
  return bbl === null ? null : self.once(bbl);
};
