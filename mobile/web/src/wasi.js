// What a program made for WASI asks of its system, answered from memory: files in a Map of paths, a clock, and chance.
const OK = 0, BADF = 8, EXIST = 20, INVAL = 28, ISDIR = 31, NOENT = 44, NOSYS = 52, NOTDIR = 54;
const DIR = 3, FILE = 4;
const CREATE = 1, DIRECTORY = 2, EXCLUSIVE = 4, TRUNCATE = 8, APPEND = 1;

export class Exit extends Error {
  constructor(code) {
    super(`The program ended with ${code}.`);
    this.code = code;
  }
}

/** files: Map of path → Uint8Array, as the program leaves it; say: what gets its lines on stdout and stderr */
export function wasi(args, files, say = () => {}) {
  let memory;
  const view = () => new DataView(memory.buffer);
  const at = (p, n) => new Uint8Array(memory.buffer, p, n);
  const text = (p, n) => new TextDecoder().decode(at(p, n));
  const bytes = args.map((a) => new TextEncoder().encode(a + "\0"));
  const open = new Map([[0, { path: null, pos: 0 }], [1, { out: true }], [2, { out: true }], [3, { path: "", dir: true }]]);
  let next = 4;

  const clean = (path) => {
    const parts = [];
    for (const p of path.split("/")) if (p === "..") parts.pop();
    else if (p && p !== ".") parts.push(p);
    return parts.join("/");
  };
  const place = (fd, p, n) => {
    const base = open.get(fd)?.path ?? "";
    return clean(`${base}/${text(p, n)}`);
  };
  const isFolder = (path) => path === "" || [...files.keys()].some((f) => f.startsWith(path + "/"));
  function stat(to, path, folder) {
    const v = view();
    at(to, 64).fill(0);
    v.setUint8(to + 16, folder ? DIR : FILE);
    v.setBigUint64(to + 24, 1n, true);
    v.setBigUint64(to + 32, BigInt(folder ? 0 : files.get(path).length), true);
    return OK;
  }
  function resize(path, size) {
    const grown = new Uint8Array(size);
    grown.set(files.get(path).subarray(0, size));
    files.set(path, grown);
  }
  function each(iovs, n, work) {
    let all = 0;
    for (let i = 0; i < n; i++) {
      const done = work(view().getUint32(iovs + 8 * i, true), view().getUint32(iovs + 8 * i + 4, true));
      all += done;
    }
    return all;
  }
  const sizes = (list) => (count, size) => {
    view().setUint32(count, list.length, true);
    view().setUint32(size, list.reduce((n, b) => n + b.length, 0), true);
    return OK;
  };
  const strings = (list) => (pointers, into) => {
    list.forEach((b, i) => {
      view().setUint32(pointers + 4 * i, into, true);
      at(into, b.length).set(b);
      into += b.length;
    });
    return OK;
  };

  const calls = {
    args_get: strings(bytes),
    args_sizes_get: sizes(bytes),
    environ_get: strings([]),
    environ_sizes_get: sizes([]),
    clock_res_get: (_, to) => (view().setBigUint64(to, 1000000n, true), OK),
    clock_time_get: (id, _, to) => (view().setBigUint64(to, BigInt(Math.round((id ? performance.now() : Date.now()) * 1e6)), true), OK),
    random_get: (p, n) => {
      for (let i = 0; i < n; i += 65536) crypto.getRandomValues(at(p + i, Math.min(65536, n - i)));
      return OK;
    },
    proc_exit: (code) => {
      throw new Exit(code);
    },
    fd_close: (fd) => (open.delete(fd) ? OK : BADF),
    fd_fdstat_get: (fd, to) => {
      const f = open.get(fd);
      if (!f) return BADF;
      at(to, 24).fill(0);
      view().setUint8(to, f.dir ? DIR : f.out ? 2 : FILE);
      view().setUint16(to + 2, f.append ? APPEND : 0, true);
      view().setBigUint64(to + 8, 0x1fffffffn, true);
      view().setBigUint64(to + 16, 0x1fffffffn, true);
      return OK;
    },
    fd_fdstat_set_flags: () => OK,
    fd_filestat_get: (fd, to) => {
      const f = open.get(fd);
      if (!f) return BADF;
      if (f.path == null) return at(to, 64).fill(0), view().setUint8(to + 16, 2), OK;
      return stat(to, f.path, f.dir);
    },
    fd_filestat_set_size: (fd, size) => {
      const f = open.get(fd);
      if (!f?.path) return BADF;
      resize(f.path, Number(size));
      return OK;
    },
    fd_prestat_get: (fd, to) => {
      if (fd !== 3) return BADF;
      view().setUint32(to, 0, true);
      view().setUint32(to + 4, 1, true);
      return OK;
    },
    fd_prestat_dir_name: (fd, p) => (fd === 3 ? (at(p, 1).set([47]), OK) : BADF),
    fd_read: (fd, iovs, n, to) => {
      const f = open.get(fd);
      if (!f || f.dir || f.out) return BADF;
      const data = f.path === null ? new Uint8Array() : files.get(f.path);
      const all = each(iovs, n, (p, size) => {
        const part = data.subarray(f.pos, f.pos + size);
        at(p, part.length).set(part);
        f.pos += part.length;
        return part.length;
      });
      view().setUint32(to, all, true);
      return OK;
    },
    fd_write: (fd, iovs, n, to) => {
      const f = open.get(fd);
      if (!f || f.dir || f.path === null) return BADF;
      const all = each(iovs, n, (p, size) => {
        const part = at(p, size).slice();
        if (f.out) say(new TextDecoder().decode(part));
        else {
          // Twice the room as soon as it is too small, or a long document would be copied for each line of it
          if (f.append) f.pos = files.get(f.path).length;
          const now = files.get(f.path);
          if (f.pos + size > now.length) {
            if (f.pos + size > now.buffer.byteLength) {
              const larger = new Uint8Array(Math.max(4096, 2 * (f.pos + size)));
              larger.set(now);
              files.set(f.path, larger.subarray(0, f.pos + size));
            } else files.set(f.path, new Uint8Array(now.buffer, 0, f.pos + size));
          }
          files.get(f.path).set(part, f.pos);
          f.pos += size;
        }
        return size;
      });
      view().setUint32(to, all, true);
      return OK;
    },
    fd_seek: (fd, by, from, to) => {
      const f = open.get(fd);
      if (!f || f.dir || f.path == null) return BADF;
      const pos = [0, f.pos, files.get(f.path).length][from] + Number(by);
      if (!(pos >= 0)) return INVAL;
      f.pos = pos;
      view().setBigUint64(to, BigInt(pos), true);
      return OK;
    },
    fd_readdir: (fd, p, n, cookie, to) => {
      const f = open.get(fd);
      if (!f?.dir) return NOTDIR;
      const inside = f.path ? f.path + "/" : "";
      const names = [...new Set([...files.keys()].filter((k) => k.startsWith(inside)).map((k) => k.slice(inside.length).split("/")[0]))].sort();
      let used = 0;
      for (let i = Number(cookie); i < names.length && used < n; i++) {
        const name = new TextEncoder().encode(names[i]);
        const entry = new Uint8Array(24 + name.length);
        const v = new DataView(entry.buffer);
        v.setBigUint64(0, BigInt(i + 1), true);
        v.setBigUint64(8, 1n, true);
        v.setUint32(16, name.length, true);
        v.setUint8(20, files.has(inside + names[i]) ? FILE : DIR);
        entry.set(name, 24);
        const part = entry.subarray(0, n - used);
        at(p + used, part.length).set(part);
        used += part.length;
      }
      view().setUint32(to, used, true);
      return OK;
    },
    path_filestat_get: (fd, _, p, n, to) => {
      const path = place(fd, p, n);
      if (files.has(path)) return stat(to, path, false);
      return isFolder(path) ? stat(to, path, true) : NOENT;
    },
    path_open: (fd, _, p, n, how, _r, _i, flags, to) => {
      const path = place(fd, p, n);
      const there = files.has(path);
      if (!there && isFolder(path)) {
        if (how & (CREATE | TRUNCATE)) return ISDIR;
        open.set(next, { path, dir: true });
      } else {
        if (how & DIRECTORY) return there ? NOTDIR : NOENT;
        if (!there && !(how & CREATE)) return NOENT;
        if (there && how & EXCLUSIVE) return EXIST;
        if (!there || how & TRUNCATE) files.set(path, new Uint8Array());
        open.set(next, { path, pos: 0, append: !!(flags & APPEND) });
      }
      view().setUint32(to, next++, true);
      return OK;
    },
    path_unlink_file: (fd, p, n) => (files.delete(place(fd, p, n)) ? OK : NOENT),
    path_create_directory: () => OK, // a folder is there as soon as a file is in it
    path_rename: (fd, p, n, to, q, m) => {
      const [old, fresh] = [place(fd, p, n), place(to, q, m)];
      if (!files.has(old)) return NOENT;
      files.set(fresh, files.get(old));
      files.delete(old);
      return OK;
    },
  };
  return {
    // Whatever else it asks for is not there, and it is told so.
    imports: new Proxy(calls, { get: (all, name) => all[name] ?? (() => NOSYS), has: () => true }),
    use: (m) => (memory = m),
  };
}
