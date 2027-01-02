// The one bridge to the device: files in the app's own folder, its file picker, and its share sheet.
// iPadOS answers through a message handler, Android through a Java object. In a browser, the web version keeps files in
// a database (shelf.js).
import { shelf, table } from "./shelf.js";
import { declared, decode, encode } from "./textfile.js";

const ios = globalThis.webkit?.messageHandlers?.opentex;
const android = globalThis.opentexAndroid;

export const WEB = !ios && !android && typeof document !== "undefined";
/** Opened from the Home Screen: Safari then keeps what is in it for good, and else for seven days without a visit. */
const alone = WEB && (navigator.standalone || matchMedia("(display-mode: standalone)").matches);
const room = globalThis.indexedDB ? shelf() : table();
let awake = null;
const waiting = new Map();
let count = 0;
globalThis.opentexAnswer = (id, answer) => {
  waiting.get(id)?.(answer);
  waiting.delete(id);
};

function browser({ op, path, to, data }) {
  switch (op) {
    case "list":
      return room.list();
    case "read":
      return room.read(path).then(base64);
    case "write":
      return room.write(path, bytes(data));
    case "move":
      return room.move(path, to);
    case "remove":
      return room.move(path, null);
    case "share": {
      const file = new File([bytes(data)], path, { type: path.endsWith(".pdf") ? "application/pdf" : "application/octet-stream" });
      // A tablet's share sheet, with "Save to Files". Not all kinds of files may be shared: the others are downloaded.
      if (navigator.maxTouchPoints > 1 && navigator.canShare?.({ files: [file] })) {
        return navigator.share({ files: [file] }).catch((e) => {
          if (e.name !== "AbortError") return download(file);
        });
      }
      return download(file);
    }
    case "awake":
      if (!path) return void awake?.release().catch(() => {}).then(() => (awake = null));
      return navigator.wakeLock?.request("screen").then((lock) => void (awake = lock), () => {});
    case "tint":
    case "incoming":
      return null;
    case "visit":
      return void open(path, "_blank", "noopener");
    case "folder":
      return new Promise((done, failed) => {
        const f = Object.assign(document.createElement("input"), { type: "file", webkitdirectory: true });
        f.onchange = async () => {
          if (![...f.files].some((one) => /\.(tex|typ)$/i.test(one.name))) return failed(new Error("There is no .tex or .typ file in this folder."));
          for (const one of f.files) await room.write(one.webkitRelativePath, new Uint8Array(await one.arrayBuffer()));
          done(f.files[0]?.webkitRelativePath.split("/")[0] ?? null);
        };
        f.oncancel = () => done(null);
        f.click();
      });
    case "pick":
    case "picture":
      return new Promise((done) => {
        const f = Object.assign(document.createElement("input"), { type: "file", ...(op === "picture" ? { accept: "image/*,.pdf,.svg" } : {}) });
        f.onchange = async () => done({ name: f.files[0].name, data: base64(new Uint8Array(await f.files[0].arrayBuffer())) });
        f.oncancel = () => done(null);
        f.click();
      });
  }
}

function download(file) {
  const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(file), download: file.name });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 60_000);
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
const ways = new Map(); // path → how a file is written that is not in plain UTF-8
const usual = new Map(); // project → what its documents say that they are in
const projectOf = (path) => path.split("/")[0];

/** Paths are relative to the app's folder: "<project>/main.tex". */
export const files = {
  list: () => call("list"),
  read: async (path) => bytes(await call("read", { path })),
  text: async (path) => {
    const { text, way } = decode(await files.read(path), usual.get(projectOf(path)));
    if (/\.(tex|Rnw|Rtex)$/.test(path) && declared(text)) usual.set(projectOf(path), declared(text));
    if (way) ways.set(path, way);
    else ways.delete(path);
    return text;
  },
  /** A text from somebody else, in the encoding that the file has here, or that the project's documents say */
  put: (path, text) => {
    const says = /\.(tex|Rnw|Rtex|bib)$/.test(path) && (declared(text) || usual.get(projectOf(path)));
    if (says && declared(text)) usual.set(projectOf(path), says);
    if (says && says !== "utf-8" && !ways.has(path)) ways.set(path, { label: says, mark: [], crlf: false });
    return files.write(path, text);
  },
  /** How it is written; undefined for plain UTF-8 */
  way: (path) => ways.get(path),
  write: (path, content) => call("write", { path, data: base64(typeof content === "string" ? encode(content, ways.get(path)) : content) }),
  move: (path, to) => call("move", { path, to }),
  remove: (path) => call("remove", { path }),
};
export const share = (name, content) => call("share", { path: name, data: base64(content) });
export async function pick() {
  const f = await call("pick");
  return f && { name: f.name, data: bytes(f.data) };
}
export async function pickPicture() {
  const f = await call("picture");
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
export const WHERE = ios ? "On My iPad → OpenTeX, in the Files app" : android ? "inside the app, on this tablet" : alone ? "inside this app, on this device" : "in this browser. Add OpenTeX to the Home Screen to keep them for good.";

/** The web version: keep it on the device, and hear of newer ones. `told` gets the number of one that is ready. */
export async function stay(told) {
  if (!WEB || !navigator.serviceWorker) return; // only with https, or on the same computer
  navigator.storage?.persist?.().catch(() => {});
  navigator.serviceWorker.onmessage = ({ data }) => data?.newer && told(data.newer);
  try {
    await navigator.serviceWorker.register("sw.js", { updateViaCache: "none" });
  } catch {
    return; // served without it (npm run web)
  }
  // An app on the Home Screen stays open for days.
  document.addEventListener("visibilitychange", () => document.visibilityState === "visible" && navigator.serviceWorker.controller?.postMessage("look"));
}
