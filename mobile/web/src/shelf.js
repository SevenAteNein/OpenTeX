// Where a browser keeps the projects: a database of its own (IndexedDB), as a page has no folder. What the files are
// (size and time) stands apart from what is in them, so that the list of projects does not have to read all of them.
const NAMES = ["about", "content"];

const done = (request) =>
  new Promise((yes, no) => {
    request.onsuccess = () => yes(request.result);
    request.onerror = () => no(request.error);
  });

function finished(change) {
  return new Promise((yes, no) => {
    change.oncomplete = () => yes();
    change.onerror = change.onabort = () => no(full(change.error));
  });
}
const full = (e) => (e?.name === "QuotaExceededError" ? new Error("There is no space left for OpenTeX on this device.") : (e ?? new Error("The file could not be saved.")));

/** `path` itself, and all that is in the folder of that name */
const inside = (path) => [IDBKeyRange.only(path), IDBKeyRange.bound(path + "/", path + "0", false, true)]; // "0" comes right after "/"

/** Where there is no database, as in the tests: only until the page is closed */
export function table() {
  const all = new Map();
  return {
    list: async () => [...all].map(([path, f]) => ({ path, size: f.data.length, time: f.time })),
    read: async (path) => all.get(path).data,
    write: async (path, data) => void all.set(path, { data, time: Date.now() / 1000 }),
    move: async (path, to) => {
      for (const [k, v] of [...all])
        if (k === path || k.startsWith(path + "/")) {
          all.delete(k);
          if (to !== null) all.set(to + k.slice(path.length), v);
        }
    },
  };
}

export function shelf(name = "opentex", factory = indexedDB) {
  let opened = null;
  const db = () =>
    (opened ??= new Promise((yes, no) => {
      const r = factory.open(name, 1);
      r.onupgradeneeded = () => NAMES.forEach((n) => r.result.createObjectStore(n));
      r.onsuccess = () => {
        r.result.onclose = () => (opened = null); // Safari closes it now and then while the app is in the background
        yes(r.result);
      };
      r.onerror = () => ((opened = null), no(r.error));
    }));
  async function change(how, work) {
    for (let again = true; ; again = false) {
      const d = await db();
      try {
        const t = d.transaction(NAMES, how, { durability: "strict" });
        const over = finished(t);
        over.catch(() => {});
        const answer = await work(t.objectStore("about"), t.objectStore("content"));
        await over;
        return answer;
      } catch (e) {
        if (!again || e?.name !== "InvalidStateError") throw full(e);
        opened = null; // it was closed: once more with a new one
      }
    }
  }
  return {
    list: () =>
      change("readonly", async (about) => {
        const [keys, all] = await Promise.all([done(about.getAllKeys()), done(about.getAll())]);
        return keys.map((path, i) => ({ path, ...all[i] }));
      }),
    read: async (path) => {
      const data = await change("readonly", (_a, content) => done(content.get(path)));
      if (data === undefined) throw new Error(`There is no file called ${path}.`);
      return data;
    },
    write: (path, data) =>
      change("readwrite", (about, content) => {
        about.put({ size: data.length, time: Date.now() / 1000 }, path);
        content.put(data, path);
      }),
    /** `to` null: remove */
    move: (path, to) =>
      change("readwrite", async (about, content) => {
        for (const store of [about, content])
          for (const range of inside(path)) {
            const [keys, all] = to === null ? [[], []] : await Promise.all([done(store.getAllKeys(range)), done(store.getAll(range))]);
            store.delete(range);
            keys.forEach((k, i) => store.put(all[i], to + k.slice(path.length)));
          }
      }),
  };
}
