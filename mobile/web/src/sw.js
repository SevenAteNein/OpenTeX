// Only for the web version (web.mjs): keeps OpenTeX itself on the device, so that it opens without a connection, and
// brings a newer version when the page is opened. web.json says what belongs to a version: { version, files: { path:
// [checksum, needed at the start?] } }. Files are kept under their checksum, so a new version only fetches what changed,
// and the 400 MB of TeX stay. It never touches projects: those are in src/shelf.js.
const CACHE = "opentex-app";
const HERE = new URL("./", self.location.href);
const NOW = new URL("@now", HERE).href; // the version in use
const PATIENCE = 4000; // ms: with a slow connection, the old version opens, and the new one the next time
const kept = (sum) => new URL(`@${sum}`, HERE).href;

let current = null;
let looking = null;

async function now() {
  return (current ??= await (await caches.open(CACHE)).match(NOW).then((r) => r?.json() ?? null));
}

async function fetched(path) {
  const r = await fetch(new URL(path, HERE), { cache: "no-cache" });
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r;
}

/** The newest version is here, whole: only then is it the one in use. → whether it is another one than before */
async function look() {
  const next = await (await fetched("web.json")).json();
  const before = await now();
  if (before?.sum === next.sum) return false;
  const cache = await caches.open(CACHE);
  const have = new Set((await cache.keys()).map((r) => r.url));
  // What was here goes on working without a connection, so it is needed now, too.
  const used = new Set(before ? Object.entries(before.files).filter(([, [sum]]) => have.has(kept(sum))).map(([path]) => path) : []);
  const missing = Object.entries(next.files).filter(([path, [sum, start]]) => (start || used.has(path)) && !have.has(kept(sum)));
  while (missing.length)
    await Promise.all(missing.splice(0, 8).map(async ([path, [sum]]) => cache.put(kept(sum), await fetched(path))));
  // The server may have changed meanwhile, and the files with it: then this version is a mixture.
  if ((await (await fetched("web.json")).json()).sum !== next.sum) return look();
  await cache.put(NOW, new Response(JSON.stringify(next)));
  current = next;
  const wanted = new Set([NOW, ...Object.values(next.files).map(([sum]) => kept(sum))]);
  await Promise.all([...have].filter((url) => !wanted.has(url)).map((url) => cache.delete(url)));
  return before !== null;
}
const update = () => (looking ??= look().finally(() => (looking = null)));

async function answer(request, path) {
  const entry = (await now())?.files[path];
  if (!entry) return fetch(request);
  const cache = await caches.open(CACHE);
  const have = await cache.match(kept(entry[0]));
  if (have) return have;
  const fresh = await fetched(path);
  // Keep it for the next time, but only if it is still the file that belongs to this version.
  const there = await fetched("web.json").then((r) => r.json()).catch(() => null);
  if (there?.files[path]?.[0] === entry[0]) {
    const copy = fresh.clone();
    return { fresh, keep: cache.put(kept(entry[0]), copy).catch(() => {}) }; // no space: then it is fetched again
  }
  return fresh;
}

self.addEventListener("install", (ev) => ev.waitUntil(update().then(() => self.skipWaiting())));
self.addEventListener("activate", (ev) => ev.waitUntil(self.clients.claim()));
self.addEventListener("message", (ev) => {
  if (ev.data !== "look") return;
  ev.waitUntil(update().then((is) => is && ev.source.postMessage({ newer: current.version }), () => {}));
});
self.addEventListener("fetch", (ev) => {
  const url = new URL(ev.request.url);
  if (ev.request.method !== "GET" || !url.href.startsWith(HERE.href)) return;
  if (ev.request.mode === "navigate") {
    const late = new Promise((r) => setTimeout(r, PATIENCE));
    const newest = update().catch(() => {});
    ev.waitUntil(newest);
    ev.respondWith(Promise.race([newest, late]).then(() => answer(ev.request, "index.html")).then((a) => a.fresh ?? a));
    return;
  }
  const path = decodeURIComponent(url.href.slice(HERE.href.length).split(/[?#]/)[0]);
  if (path === "web.json" || path === "sw.js") return;
  const a = answer(ev.request, path);
  ev.waitUntil(a.then((x) => x.keep).catch(() => {}));
  ev.respondWith(a.then((x) => x.fresh ?? x));
});
