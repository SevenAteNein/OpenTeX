// Comments on passages, in the files the desktop app keeps them in (core/comments.py): positions count code points.
import { cleanText } from "./cowork.js";
import { files } from "./host.js";
import * as ot from "./ot.js";

const [SHARED, PRIVATE] = ["comments.json", "comments-private.json"];
const [MAX_TEXT, MAX_QUOTE, MAX_COMMENTS, MAX_REPLIES] = [10000, 2000, 2000, 200];
const now = () => Date.now() / 1000;
const newId = () => [...crypto.getRandomValues(new Uint8Array(8))].map((b) => b.toString(16).padStart(2, "0")).join("");

function id(v) {
  if (typeof v !== "string" || !/^[0-9a-f]{8,32}$/.test(v)) throw new Error("not an id");
  return v;
}
const when = (v) => (typeof v === "number" && v >= 0 && v <= now() + 86400 ? v : now());
const reply = (d) => ({ id: id(d.id), author: cleanText(d.author ?? "", 40), text: cleanText(d.text, MAX_TEXT), created: when(d.created) });
function comment(d) {
  if (!Number.isInteger(d.start) || !Number.isInteger(d.end) || d.start < 0 || d.end < d.start || d.end >= 2 ** 31) throw new Error("not a passage");
  if (typeof d.file !== "string" || !d.file || d.file.length > 400) throw new Error("not a file name");
  return {
    id: id(d.id), file: d.file, start: d.start, end: d.end, quote: cleanText(d.quote ?? "", MAX_QUOTE), author: cleanText(d.author ?? "", 40),
    text: cleanText(d.text, MAX_TEXT), created: when(d.created), resolved: d.resolved === true, private: d.private === true,
    replies: (d.replies ?? []).slice(0, MAX_REPLIES).map(reply),
  };
}
export const isLost = (c) => !!c.quote && c.start === c.end;

/** Where `quote` is, nearest to `start` and no further than `reach` away */
export function locate(text, start, quote, reach = Infinity) {
  if (!quote) return null;
  const at = ot.unit(text, start);
  const found = [text.lastIndexOf(quote, at), text.indexOf(quote, at)]
    .filter((i) => i >= 0)
    .map((i) => ot.point(text, i))
    .filter((i) => Math.abs(i - start) <= reach)
    .sort((a, b) => Math.abs(a - start) - Math.abs(b - start));
  return found.length ? [found[0], found[0] + ot.size(quote)] : null;
}

export const add = (file, start, end, text, said, author, own) => ({
  do: "add",
  c: { id: newId(), file, start, end: Math.min(end, start + MAX_QUOTE), quote: ot.slice(text, start, Math.min(end, start + MAX_QUOTE)), author, text: cleanText(said, MAX_TEXT), created: now(), resolved: false, private: own, replies: [] },
});
export const answer = (to, said, author) => ({ do: "reply", id: to, r: { id: newId(), author, text: cleanText(said, MAX_TEXT), created: now() } });

export class Comments {
  constructor(project) {
    this.dir = `${project}/.opentex/`;
    this.all = new Map();
  }
  async load(names) {
    for (const name of [SHARED, PRIVATE]) {
      if (!names.has(this.dir + name)) continue;
      try {
        for (const d of JSON.parse(await files.text(this.dir + name)))
          try {
            const c = comment(d);
            c.private = name === PRIVATE;
            this.all.set(c.id, c);
          } catch {
            // the others still count
          }
      } catch {
        // Unreadable (say, with merge conflicts): kept rather than overwritten.
        await files.move(this.dir + name, `${this.dir}${name.slice(0, -5)}-unreadable-${Math.trunc(now())}.json`);
      }
    }
    this.names = names;
    return this;
  }
  /** Soon: a passage moves with every letter typed. */
  later() {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.save().catch(console.error), 900);
  }
  async save() {
    clearTimeout(this.timer);
    this.timer = null;
    for (const name of [SHARED, PRIVATE]) {
      const some = [...this.all.values()].filter((c) => c.private === (name === PRIVATE));
      if (!some.length && !this.names.has(this.dir + name)) continue;
      if (name === PRIVATE) await this.keepOutOfGit();
      this.names.add(this.dir + name);
      await files.write(this.dir + name, JSON.stringify(some, null, 1) + "\n");
    }
  }
  async flush() {
    if (this.timer) await this.save();
  }
  async keepOutOfGit() {
    const path = `${this.dir}.gitignore`;
    const lines = this.names.has(path) ? (await files.text(path)).trimEnd().split("\n") : ["build/", "history/"];
    if (lines.includes(PRIVATE)) return;
    this.names.add(path);
    await files.write(path, [...lines, PRIVATE].join("\n") + "\n");
  }
  of(file) {
    return [...this.all.values()].filter((c) => c.file === file).sort((a, b) => a.start - b.start || a.created - b.created);
  }
  /** Carries out a change, which is also what co-workers send each other. False if it is malformed or changes nothing. */
  apply(a) {
    try {
      if (a.do === "add") {
        const c = comment(a.c);
        if (this.all.has(c.id) || this.all.size >= MAX_COMMENTS) return false;
        this.all.set(c.id, c);
        return true;
      }
      const c = this.all.get(id(a.id));
      if (!c) return false;
      if (a.do === "reply") {
        const r = reply(a.r);
        if (c.replies.length >= MAX_REPLIES || c.replies.some((x) => x.id === r.id)) return false;
        c.replies.push(r);
      } else if (a.do === "resolve") {
        if (c.resolved === (a.on === true)) return false;
        c.resolved = !c.resolved;
      } else if (a.do === "delete") this.all.delete(c.id);
      else return false;
      return true;
    } catch {
      return false;
    }
  }
  /** What somebody who joins gets to see. `author` signs what was written without a name. */
  shareable(author) {
    return [...this.all.values()].filter((c) => !c.private).map((c) => ({ ...c, author: c.author || author, replies: c.replies.map((r) => ({ ...r, author: r.author || author })) }));
  }
  /** Finds the passages of a file whose text may have changed in unknown ways. */
  place(file, text) {
    for (const c of this.of(file)) {
      const hit = locate(text, c.start, c.quote, ot.size(c.quote) >= 12 ? Infinity : 2000);
      const end = ot.size(text);
      [c.start, c.end] = hit ?? (c.quote ? [Math.min(c.start, end), Math.min(c.start, end)] : [0, 0]);
    }
  }
  /** Follows an edit; `text` is the text after it. */
  shift(file, op, text) {
    let changed = false;
    for (const c of this.of(file)) {
      if (!c.quote) continue;
      let [start, end] = [ot.move(c.start, op), ot.move(c.end, op)];
      if (end <= start) [start, end] = locate(text, start, c.quote, ot.size(c.quote) + 1) ?? [start, start]; // undo may have brought it back
      end = Math.min(end, start + MAX_QUOTE);
      const quote = ot.slice(text, start, end) || c.quote;
      changed ||= start !== c.start || end !== c.end || quote !== c.quote;
      Object.assign(c, { start, end, quote });
    }
    if (changed) this.later();
    return changed;
  }
  renamed(from, to) {
    for (const c of this.of(from)) c.file = to;
    this.later();
  }
}
