// The one bridge to the device: files in the app's own folder, its file picker, and its share sheet.
// iPadOS answers through a message handler, Android through a Java object. A plain browser gets files that
// last until the page is closed, enough to work on the app.
const ios = globalThis.webkit?.messageHandlers?.opentex;
const android = globalThis.opentexAndroid;

const memory = new Map();
const waiting = new Map();
let count = 0;
globalThis.opentexAnswer = (id, answer) => {
  waiting.get(id)?.(answer);
  waiting.delete(id);
};

function browser({ op, path, to, data }) {
  switch (op) {
    case "list":
      return [...memory].map(([path, f]) => ({ path, size: f.data.length, time: f.time }));
    case "read":
      return memory.get(path).data;
    case "write":
      return void memory.set(path, { data, time: Date.now() / 1000 });
    case "move":
    case "remove":
      for (const [k, v] of [...memory])
        if (k === path || k.startsWith(path + "/")) {
          memory.delete(k);
          if (op === "move") memory.set(to + k.slice(path.length), v);
        }
      return;
    case "share": {
      const a = Object.assign(document.createElement("a"), { href: "data:application/octet-stream;base64," + data, download: path });
      return a.click();
    }
    case "tint":
    case "awake":
    case "incoming":
      return null;
    case "visit":
      return void open(path, "_blank", "noopener");
    case "folder":
      return new Promise((done, failed) => {
        const f = Object.assign(document.createElement("input"), { type: "file", webkitdirectory: true });
        f.onchange = async () => {
          if (![...f.files].some((one) => /\.(tex|typ)$/i.test(one.name))) return failed(new Error("There is no .tex or .typ file in this folder."));
          for (const one of f.files) browser({ op: "write", path: one.webkitRelativePath, data: base64(new Uint8Array(await one.arrayBuffer())) });
          done(f.files[0]?.webkitRelativePath.split("/")[0] ?? null);
        };
        f.oncancel = () => done(null);
        f.click();
      });
    case "pick":
      return new Promise((done) => {
        const f = Object.assign(document.createElement("input"), { type: "file" });
        f.onchange = async () => done({ name: f.files[0].name, data: base64(new Uint8Array(await f.files[0].arrayBuffer())) });
        f.oncancel = () => done(null);
        f.click();
      });
  }
}

async function call(op, more = {}) {
  const what = { op, ...more };
  if (ios) return ios.postMessage(what);
  if (!android) return browser(what);
  const answer = await new Promise((done) => {
    const id = ++count;
    waiting.set(id, done);
    android.call(id, JSON.stringify(what));
  });
  if (answer.error) throw new Error(answer.error);
  return answer.value;
}

export function base64(bytes) {
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(s);
}
export const bytes = (text) => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));
const utf8 = new TextDecoder();

/** Paths are relative to the app's folder: "<project>/main.tex". */
export const files = {
  list: () => call("list"),
  read: async (path) => bytes(await call("read", { path })),
  text: async (path) => utf8.decode(await files.read(path)),
  write: (path, content) => call("write", { path, data: base64(typeof content === "string" ? new TextEncoder().encode(content) : content) }),
  move: (path, to) => call("move", { path, to }),
  remove: (path) => call("remove", { path }),
};
export const share = (name, content) => call("share", { path: name, data: base64(content) });
export async function pick() {
  const f = await call("pick");
  return f && { name: f.name, data: bytes(f.data) };
}
/** Lets somebody choose a folder, copies it among the projects, and returns the project's id. */
export const pickFolder = () => call("folder");
/** What the app was opened with: { path } of a file that is in a project already, { name, data } of another, or null. */
export async function incoming() {
  const f = await call("incoming");
  return f?.data ? { name: f.name, data: bytes(f.data) } : f;
}
/** Whether the screen stays on: a tablet that sleeps drops out of co-working. */
export const stayAwake = (on) => call("awake", { path: on ? "yes" : "" });
/** The nine factors that recolour the first picture (oklch.js), or null for the original */
export const tinted = (by) => call("tint", { path: by?.join(",") ?? "" });
/** Shows a project's folder in the Files app. Android keeps the files of an app to itself, and so does a browser. */
export const reveal = ios && ((path) => call("reveal", { path }));
export const visit = (address) => call("visit", { path: address });
export const WHERE = ios ? "On My iPad → OpenTeX, in the Files app" : android ? "inside the app, on this tablet" : "in this page, until it is closed";
