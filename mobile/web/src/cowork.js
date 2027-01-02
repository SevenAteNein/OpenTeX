// Co-working: the desktop app's gui/collab.py, which explains it, in what a tablet needs. Tablets and computers can host
// and join each other. Provenance stays with the desktop app: a tablet that hosts says it has none.
import { hmac } from "@noble/hashes/hmac.js";
import { sha256 } from "@noble/hashes/sha2.js";
import { bytesToHex, utf8ToBytes } from "@noble/hashes/utils.js";
import { base64, bytes } from "./host.js";
import * as ot from "./ot.js";
import { isText } from "./project.js";
import { merge, union } from "./merge.js";
import { decode } from "./textfile.js";

const VERSION = 1;
const MAX_FILE = 20 * 1024 * 1024;
const MAX_FRAME = 40 * 1024 * 1024;
const MAX_GREETING = 4096; // until a peer has proved that it was invited
const MAX_GUESTS = 16;
const MAX_FILES = 5000;
const MAX_SAID = 4000;
const CAN = ["files"]; // what this one understands, and older ones do not: files that are renamed or removed, and changed options
const [PING, SILENT_PINGS, FAREWELL] = [5000, 12, 3000];
const QUIET = 4; // pings without a sign of life: no connection, as far as anybody can tell
export const LOST = -1; // in place of a ping: there is no answer
/** How many bars a connection has: 3, 2, 1, or 0 for one that failed; null while nothing has been measured */
export const bars = (ms) => (ms === null ? null : ms < 0 ? 0 : ms <= 150 ? 3 : ms <= 400 ? 2 : 1);
export const pinged = (ms) => (ms === null ? "measuring the connection…" : ms < 0 ? "no answer" : `ping: ${ms} ms`);
const COLOURS = ["#ff7a90", "#4cc9f0", "#f9c74f", "#80ed99", "#c77dff", "#ff9f1c"];
const IGNORED = new Set([".opentex", ".tmp", ".git", "__pycache__", "_minted", "node_modules"]);

/** Whether a file of this name may cross the network, in either direction */
export function shareable(rel) {
  if (typeof rel !== "string" || !rel || rel.length > 400 || /[\\:*?"<>|\u0000-\u001f]/.test(rel)) return false;
  const parts = rel.split("/");
  if (parts.some((p) => !p || p.startsWith(".") || /[ .]$/.test(p) || IGNORED.has(p))) return false;
  return parts.at(-1).toLowerCase() !== "latexmkrc";
}
export const normal = (text) => text.replace(/\r\n?|\u2029/g, "\n").replaceAll("\0", "");
export const tidyName = (v) => String(v ?? "").replace(/[\u0000-\u001f\u007f]/g, "").trim().slice(0, 40);
export function cleanText(v, limit) {
  if (typeof v !== "string") throw new Error("not a text");
  return ot.slice(v.replaceAll("\r\n", "\n").replace(/[\u0000-\u0008\u000b-\u001f\u007f]/g, "").toWellFormed(), 0, limit);
}
/** `opentex://key@relay/code`, also without the first part. */
export function parseInvitation(text) {
  const m = /^\s*(?:opentex:\/\/)?([\w-]{43})(?:@([A-Za-z0-9.-]+(?::\d{1,5})?))?\/([\w-]{8,64})\/?\s*$/.exec(text);
  if (m) return { key: m[1], relay: m[2], code: m[3] };
  if (/^\s*(?:opentex:\/\/)?[\w.-]+:\d{1,5}\//.test(text)) throw new Error("This invitation is for one network only. Ask the host to share “Anywhere, encrypted”: tablets need that.");
  throw new Error("That is not a complete OpenTeX invitation. Copy all of it; only the opentex:// at the start can be left out.");
}

/** Tells invitations apart without saying what they are, as in the desktop app */
export const nameOf = (code) => bytesToHex(sha256(utf8ToBytes(`OpenTeX session ${code}`))).slice(0, 24);
const random = (n) => bytesToHex(crypto.getRandomValues(new Uint8Array(n)));
const mac = (code, who, ...nonces) => bytesToHex(hmac(sha256, utf8ToBytes(code), utf8ToBytes([who, ...nonces].join("|"))));
function same(a, b) {
  const y = String(b ?? "");
  let off = a.length ^ y.length;
  for (let i = 0; i < a.length; i++) off |= a.charCodeAt(i) ^ y.charCodeAt(i);
  return off === 0;
}

/** JSON messages over a wire: { read(), write(bytes), finish(), close() } */
class Link {
  constructor(wire, message, closed, measured) {
    Object.assign(this, { wire, message, closed, measured, limit: MAX_GREETING, silent: 0, patience: SILENT_PINGS, done: false, queue: [], writing: null, sent: new Map(), pings: 0, took: [] });
    this.pinging = setInterval(() => {
      if (++this.silent > this.patience) return this.close("The other side stopped answering.");
      this.measure();
      this.measured();
    }, PING);
    this.read();
  }
  send(msg) {
    if (this.done) return;
    const data = utf8ToBytes(JSON.stringify(msg));
    const frame = new Uint8Array(4 + data.length);
    new DataView(frame.buffer).setUint32(0, data.length);
    frame.set(data, 4);
    this.queue.push(frame);
    this.writing ??= this.write();
  }
  /** The tablet has slept: is the other side still there? */
  wake() {
    const before = this.received;
    this.measure();
    setTimeout(() => this.received === before && this.close("The connection was lost."), 5000);
  }
  measure() {
    this.sent.set(++this.pings, performance.now());
    this.sent.delete(this.pings - SILENT_PINGS);
    this.send({ t: "ping", n: this.pings }); // who does not know `n` takes it for a sign of life, and does not answer
  }
  /** Milliseconds there and back; LOST without a sign of life, null if the other side does not answer pings */
  get ping() {
    if (this.silent >= QUIET || this.done) return LOST;
    return this.took.length ? [...this.took].sort((a, b) => a - b)[(this.took.length - 1) >> 1] : null;
  }
  answered(n) {
    if (!this.sent.has(n)) return;
    this.took = [...this.took.slice(-2), Math.round(performance.now() - this.sent.get(n))];
    this.sent.delete(n);
    if (this.took.length < 3) this.measure(); // at once: whoever has just joined is busy, and the first answer is late
    this.measured();
  }
  async write() {
    try {
      while (this.queue.length) await this.wire.write(this.queue.shift());
    } catch {
      this.queue = [];
    }
    this.writing = null;
  }
  async read() {
    const decoder = new TextDecoder();
    let buffer = new Uint8Array(1 << 16);
    let have = 0;
    try {
      for (let data; !this.done && (data = await this.wire.read()); ) {
        const was = this.silent;
        this.silent = 0;
        if (was >= QUIET) this.measured();
        this.received = (this.received ?? 0) + data.length;
        if (have + data.length > buffer.length) {
          const more = new Uint8Array(Math.max(2 * buffer.length, have + data.length));
          more.set(buffer.subarray(0, have));
          buffer = more;
        }
        buffer.set(data, have);
        have += data.length;
        let at = 0;
        while (!this.done && have - at >= 4) {
          const n = new DataView(buffer.buffer).getUint32(at);
          if (n > this.limit) return this.close("The other side sent something too large.");
          if (have - at < 4 + n) break;
          const raw = buffer.subarray(at + 4, at + 4 + n);
          at += 4 + n;
          try {
            const msg = JSON.parse(decoder.decode(raw));
            if (!msg || typeof msg !== "object" || Array.isArray(msg)) throw new Error("not an object");
            if (msg.t === "ping") Number.isInteger(msg.n) && this.send({ t: "pong", n: msg.n });
            else if (msg.t === "pong") this.answered(msg.n);
            else this.message(msg);
          } catch (e) {
            console.error(e);
            return this.close("The other side sent something unreadable.");
          }
        }
        buffer.copyWithin(0, at, have);
        have -= at;
      }
    } catch {
      // the connection's errors all mean the same here
    }
    this.close("The connection was closed.");
  }
  async close(why = "") {
    if (this.done) return;
    this.done = true;
    clearInterval(this.pinging);
    this.closed(why);
    const late = new Promise((r) => setTimeout(r, FAREWELL));
    await Promise.race([late, (async () => (await this.writing, await this.wire.finish()))().catch(() => {})]);
    this.wire.close();
  }
}

class Peer {
  constructor(id, name) {
    Object.assign(this, { id, name, file: "", pos: 0, line: 0, ms: null, colour: COLOURS[id % COLOURS.length] });
  }
  place(m) {
    this.file = shareable(m.file) ? m.file : "";
    this.pos = Math.max(0, Math.trunc(Number(m.pos)) || 0);
    this.line = Math.max(0, Math.trunc(Number(m.line)) || 0);
  }
  get public() {
    const { id, name, file, pos, line } = this;
    return { id, name, file, pos, line };
  }
}

/** What host and guest have in common. `texts` is the agreed state of every text file.
 *  disk: { list(): [{ path, time, size }], read(path), write(path, bytes) }
 *  on: edited(file, op, before) → whether it is open here, and so will be saved, replaced(file), people(), pings(), ended(why), noted(action), said(), ready(info) */
class Session {
  constructor(name, disk, on) {
    Object.assign(this, { disk, on, texts: new Map(), others: new Map(), chat: [], over: false, stamps: new Map(), dirty: new Set() });
    this.name = tidyName(name) || (this.hosting ? "Host" : "Guest");
  }
  async files() {
    return (await this.disk.list()).filter((f) => shareable(f.path)).slice(0, MAX_FILES);
  }
  async content(path) {
    const raw = await this.disk.read(path);
    if (raw.length > MAX_FILE) return null;
    return isText(path) ? { text: normal(decode(raw).text) } : { b64: base64(raw) };
  }
  /** A file that a peer sent, as bytes for the disk; null if it isn't acceptable */
  take(m) {
    if (!shareable(m.f)) return null;
    if (typeof m.text === "string" && isText(m.f) && m.text.length <= MAX_FILE) {
      this.texts.set(m.f, normal(m.text));
      return utf8ToBytes(this.texts.get(m.f));
    }
    if (typeof m.b64 !== "string" || isText(m.f) || m.b64.length > MAX_FILE * 1.4) return null;
    return bytes(m.b64);
  }
  /** Texts that others changed and nobody has open here go to the disk in a while, or when somebody asks. */
  later(rel) {
    this.dirty.add(rel);
    this.writing ??= setTimeout(() => this.flush().catch(console.error), 600);
  }
  async flush() {
    clearTimeout(this.writing);
    this.writing = null;
    if (!this.disk) return;
    const waiting = [...this.dirty];
    this.dirty.clear();
    for (const rel of waiting) if (this.texts.has(rel)) await this.disk.write(rel, utf8ToBytes(this.texts.get(rel)));
  }
  /** Files that changed or appeared on the disk, other than the open one */
  async scan(open) {
    if (this.over || !this.disk) return;
    await this.flush();
    for (const { path, time, size } of await this.files()) {
      const stamp = `${time}/${size}`;
      const known = this.stamps.get(path);
      this.stamps.set(path, stamp);
      if (known === stamp || (path === open && this.texts.has(path))) continue;
      const before = this.texts.get(path);
      if (before === undefined && known !== undefined && isText(path)) continue; // too large
      const content = await this.content(path);
      if (!content || this.over) continue;
      if (before === undefined) {
        if (content.text !== undefined) this.texts.set(path, content.text);
        this.shareFile(path, content);
      } else if (this.texts.get(path) === before) this.localText(path, content.text); // not if somebody was faster
    }
  }
  hear(peer, text) {
    this.chat.push({ name: peer?.name ?? this.name, colour: peer?.colour ?? "", text, when: Date.now() / 1000 });
    this.chat.splice(0, this.chat.length - 500);
    this.on.said();
  }
  /** What is known about a file goes on under its new name. */
  rename(rel, to) {
    for (const known of [this.texts, this.stamps])
      if (known.has(rel)) {
        known.set(to, known.get(rel));
        known.delete(rel);
      }
    if (this.dirty.delete(rel)) this.dirty.add(to);
    for (const p of this.others.values()) if (p.file === rel) p.file = to;
  }
  forget(rel) {
    for (const known of [this.texts, this.stamps, this.dirty]) known.delete(rel);
  }
  shift(rel, op, author) {
    for (const p of this.others.values()) if (p.file === rel && p.id !== author) p.pos = ot.move(p.pos, op);
  }
  end(why) {
    if (this.over) return;
    this.over = true;
    this.flush().catch(console.error);
    this.others.clear();
    this.on.ended(why);
  }
}

export class Host extends Session {
  get hosting() {
    return true;
  }
  /** node: what others knock on (wire.js); notes: { all(), authorOf(id), accept(action) } */
  constructor(node, meta, name, disk, notes, on) {
    super(name, disk, on);
    Object.assign(this, { node, meta, notes, history: new Map(), guests: new Set(), accepted: new Map(), run: random(6), next: 1, me: new Peer(0, this.name) });
    const code = crypto.getRandomValues(new Uint8Array(12));
    this.code = base64(code).replaceAll("+", "-").replaceAll("/", "_");
    this.invitation = `opentex://${node.address}/${this.code}`;
  }
  async start() {
    for (const { path, time, size } of await this.files()) {
      this.stamps.set(path, `${time}/${size}`);
      if (!isText(path)) continue;
      const content = await this.content(path);
      if (content) this.texts.set(path, content.text);
    }
    this.survey = setInterval(() => this.tellPings(), PING);
    this.node.each((wire) => {
      if (this.over || this.guests.size >= MAX_GUESTS * 2) return wire.close();
      const g = { nonce: random(16), peer: null, epochs: new Map(), names: new Map(), able: false, seat: "" };
      g.link = new Link(wire, (m) => this.message(g, m), () => this.gone(g), () => this.measured(g));
      this.guests.add(g);
      setTimeout(() => g.peer || g.welcome || g.link.close(), 10000);
      g.link.send({ t: "hello", v: VERSION, nonce: g.nonce, can: CAN });
    });
  }
  measured(g) {
    if (!g.peer || this.over) return;
    g.peer.ms = g.link.ping;
    this.on.pings();
  }
  /** Guests are connected to the host only: how good the others' connections are, it has to tell them. */
  tellPings() {
    for (const g of this.active) g.link.send({ t: "pings", ms: [...this.others.values()].filter((p) => p !== g.peer && p.ms !== null).map((p) => [p.id, p.ms]) });
  }
  /** The best of the connections tells how good this side's own is. */
  get ping() {
    const known = [...this.others.values()].map((p) => p.ms).filter((ms) => ms !== null);
    const good = known.filter((ms) => ms >= 0);
    return good.length ? Math.min(...good) : known.length ? LOST : null;
  }
  get active() {
    return [...this.guests].filter((g) => g.peer);
  }
  gone(g) {
    this.guests.delete(g);
    if (g.peer && this.others.delete(g.peer.id)) this.tellPeople();
  }
  tellPeople() {
    const all = [this.me, ...this.others.values()];
    for (const g of this.active) g.link.send({ t: "peers", peers: all.filter((p) => p !== g.peer).map((p) => p.public) });
    this.on.people();
  }
  message(g, m) {
    if (!g.peer) {
      if (g.welcome) return;
      const nonce = String(m.nonce ?? "");
      const good = m.t === "auth" && same(mac(this.code, "guest", g.nonce, nonce), m.mac);
      if (!good || this.active.length >= MAX_GUESTS) {
        g.link.send({ t: "no", why: good ? "The session is full." : "The invitation is not valid any more." });
        return void g.link.close();
      }
      g.able = Array.isArray(m.can) && m.can.includes("files");
      g.seat = String(m.seat ?? "").slice(0, 64); // the same when somebody comes back
      g.welcome = this.welcome(g, nonce, tidyName(m.name) || "Guest").catch((e) => (console.error(e), g.link.close()));
    } else if (m.t === "op") this.guestOp(g, m);
    else if (m.t === "file") this.guestFile(g, m).catch(console.error);
    else if (m.t === "move") {
      const rel = g.names.get(m.f) ?? m.f;
      if (!this.knows(rel) || !shareable(m.to) || this.knows(m.to) || isText(rel) !== isText(m.to)) return;
      this.tellMoved(rel, m.to, g);
      this.on.moved(rel, m.to, g.peer);
    } else if (m.t === "moved") g.names.delete(m.f); // they know it
    else if (m.t === "remove") {
      const rel = g.names.get(m.f) ?? m.f;
      if (!this.knows(rel)) return;
      this.tellRemoved(rel, g);
      this.on.removed(rel, g.peer);
    } else if (m.t === "at") {
      g.peer.place(m);
      this.passOn(g, { t: "at", ...g.peer.public });
      this.on.people();
    } else if (m.t === "note") this.guestNote(g, m.a);
    else if (m.t === "say") {
      const text = cleanText(m.text, MAX_SAID).trim();
      if (!text) return;
      this.passOn(g, { t: "say", by: g.peer.id, text });
      this.hear(g.peer, text);
    }
  }
  knows(rel) {
    return shareable(rel) && (this.texts.has(rel) || this.stamps.has(rel));
  }
  tellMoved(rel, to, author) {
    this.rename(rel, to);
    for (const [k, n] of [...this.accepted]) if (k.endsWith(`\n${rel}`)) (this.accepted.delete(k), this.accepted.set(k.slice(0, -rel.length) + to, n));
    if (this.history.has(rel)) this.history.set(to, this.history.get(rel));
    else this.history.delete(to);
    this.history.delete(rel);
    for (const g of this.active) {
      if (!g.able) {
        if (this.texts.has(to)) this.sendFile(g, to); // they get it as a new file
        continue;
      }
      if (g.epochs.has(rel)) g.epochs.set(to, g.epochs.get(rel));
      for (const [old, now] of g.names) if (now === rel) g.names.set(old, to); // what they may still call it
      g.names.set(rel, to);
      g.link.send({ t: "moved", f: rel, to, by: author?.peer.id ?? 0 });
    }
  }
  tellRemoved(rel, author) {
    this.forget(rel);
    this.history.delete(rel);
    for (const g of this.active) if (g.able) g.link.send({ t: "removed", f: rel, by: author?.peer.id ?? 0 });
  }
  /** Somebody here renames a file or removes it. Whether that can be done here at once; else it happens when the host has agreed */
  move(rel, to) {
    if (!this.over && shareable(rel) && shareable(to)) this.tellMoved(rel, to, null);
    return true;
  }
  remove(rel) {
    if (!this.over && shareable(rel)) this.tellRemoved(rel, null);
    return true;
  }
  tellOptions(meta) {
    this.meta = { ...this.meta, ...meta };
    for (const g of this.active) if (g.able) g.link.send({ t: "options", main: this.meta.main, engine: this.meta.engine, format: this.meta.format ?? "latex", bib: this.meta.bib_tool ?? "auto" });
  }
  passOn(author, msg) {
    for (const g of this.active) if (g !== author) g.link.send(msg);
  }
  async welcome(g, nonce, name) {
    g.link.limit = MAX_FRAME;
    await this.scan(this.on.openFile?.());
    const others = [];
    const names = new Set();
    for (const { path } of await this.files()) {
      names.add(path);
      if (!isText(path)) others.push([path, await this.content(path)]);
    }
    if (this.over || g.link.done) return;
    // From here to the end without a pause: edits have to come before or after it.
    const { meta } = this;
    const proof = mac(this.code, "host", nonce, g.nonce);
    g.link.send({ t: "welcome", mac: proof, project: meta.name, main: meta.main, engine: meta.engine, format: meta.format ?? "latex", bib: meta.bib_tool ?? "auto", share: "", run: this.run });
    for (const rel of this.texts.keys()) if (names.has(rel) || this.dirty.has(rel)) this.sendFile(g, rel);
    for (const [path, content] of others) if (content) this.sendFile(g, path, content);
    g.link.send({ t: "notes", notes: this.notes.all() });
    g.link.send({ t: "synced" });
    g.peer = new Peer(this.next++, name);
    this.others.set(g.peer.id, g.peer);
    this.tellPeople();
    g.link.measure();
  }
  sendFile(g, rel, content, by = 0) {
    if (!this.texts.has(rel)) return void (content && g.link.send({ t: "file", f: rel, by, ...content }));
    g.epochs.set(rel, (g.epochs.get(rel) ?? 0) + 1);
    g.link.send({ t: "file", f: rel, text: this.texts.get(rel), rev: this.history.get(rel)?.length ?? 0, epoch: g.epochs.get(rel), by, n: this.accepted.get(`${g.seat}\n${rel}`) ?? 0 });
  }
  commit(rel, op, author) {
    const before = this.texts.get(rel);
    this.texts.set(rel, ot.apply(op, before));
    this.past(rel).push(op);
    this.shift(rel, op, author?.peer.id);
    for (const g of this.active) g.link.send(g === author ? { t: "ack", f: rel, epoch: g.epochs.get(rel) } : { t: "op", f: rel, op, by: author?.peer.id ?? 0 });
    return before;
  }
  past(rel) {
    if (!this.history.has(rel)) this.history.set(rel, []);
    return this.history.get(rel);
  }
  localText(rel, text) {
    if (!this.texts.has(rel) || this.over) return;
    const op = ot.diff(this.texts.get(rel), normal(text));
    if (op) this.commit(rel, op, null);
  }
  guestOp(g, m) {
    const rel = g.names.get(m.f) ?? m.f;
    if (!this.texts.has(rel) || m.epoch !== g.epochs.get(rel)) return; // made on a text that was replaced since
    let op, before;
    try {
      const past = this.past(rel);
      op = ot.check(m.op);
      if (!Number.isInteger(m.rev) || m.rev < 0 || m.rev > past.length) throw new Error("unknown revision");
      for (const p of past.slice(m.rev)) [op] = ot.transform(op, p);
      if (this.texts.get(rel).length + op.reduce((n, s) => n + (typeof s === "string" ? s.length : Math.min(s, 0)), 0) > MAX_FILE) throw new Error("too large");
      this.accepted.set(`${g.seat}\n${rel}`, (this.accepted.get(`${g.seat}\n${rel}`) ?? 0) + 1);
      before = this.commit(rel, op, g);
    } catch {
      return this.sendFile(g, rel); // start this file afresh
    }
    if (!this.on.edited(rel, op, before)) this.later(rel);
  }
  async guestFile(g, m) {
    const rel = m.f;
    if (!shareable(rel)) return;
    if (this.texts.has(rel)) return this.sendFile(g, rel); // it exists already: the host's copy stands
    const data = this.stamps.size < MAX_FILES ? this.take(m) : null;
    if (!data) return;
    for (const other of this.active) if (other !== g || this.texts.has(rel)) this.sendFile(other, rel, { b64: m.b64 }, g.peer.id);
    await this.disk.write(rel, data);
    this.on.replaced(rel);
  }
  shareFile(rel, content) {
    for (const g of this.active) this.sendFile(g, rel, content);
  }
  guestNote(g, action) {
    if (!action || typeof action !== "object") return;
    let a = action;
    // Guests write under their own name and delete only what carries it.
    if (a.do === "add") {
      if (!shareable(a.c.file)) return;
      a = { do: "add", c: { ...a.c, author: g.peer.name, private: false, replies: [] } };
    } else if (a.do === "reply") a = { do: "reply", id: a.id, r: { ...a.r, author: g.peer.name } };
    else if (a.do === "delete" && this.notes.authorOf(a.id) !== g.peer.name) return;
    if (this.notes.accept(a)) this.passOn(g, { t: "note", a });
  }
  note(a) {
    this.passOn(null, { t: "note", a });
  }
  say(said) {
    const text = cleanText(said, MAX_SAID).trim();
    if (!text) return;
    this.passOn(null, { t: "say", by: 0, text });
    this.hear(null, text);
  }
  presence(file, pos, line) {
    this.me.place({ file, pos, line });
    this.passOn(null, { t: "at", ...this.me.public });
  }
  async leave() {
    this.over = true;
    clearInterval(this.survey);
    this.others.clear();
    await Promise.all([this.flush(), ...[...this.guests].map((g) => (g.link.send({ t: "no", why: "The host ended the session." }), g.link.close()))]);
    this.node.close();
  }
}

export class Guest extends Session {
  get hosting() {
    return false;
  }
  constructor(wire, node, code, name, on) {
    super(name, null, on);
    Object.assign(this, { node, code, docs: new Map(), blobs: new Map(), info: null, comments: [], nonce: random(16), hostNonce: "", seat: random(8), returns: false });
    this.link = new Link(wire, (m) => this.message(m), (why) => this.end(why), () => this.measured());
    this.link.patience = SILENT_PINGS / 2; // a guest can come back: better soon
    setTimeout(() => this.info || this.link.close("The host did not answer."), 12000);
  }
  get ping() {
    return this.link.ping;
  }
  measured() {
    if (this.over || !this.others.has(0)) return;
    this.others.get(0).ms = this.ping;
    this.on.pings();
  }
  end(why) {
    this.failed ||= !this.over && !this.refused; // nobody wanted it to end
    super.end(why);
    setTimeout(() => this.node.close(), FAREWELL);
  }
  /** Writes what arrived into the new project. */
  async settle(disk) {
    this.disk = disk; // from here on, what arrives goes there by itself
    for (const [rel, data] of this.blobs) await disk.write(rel, data);
    if (this.texts.has(this.info?.main)) this.dirty.add(this.info.main); // first: it says what encoding the others are in
    for (const rel of this.texts.keys()) this.dirty.add(rel);
    await this.flush();
    for (const { path, time, size } of await this.files()) this.stamps.set(path, `${time}/${size}`);
  }
  /** What the host had last, for when we come back */
  get memory() {
    return { session: nameOf(this.code), seat: this.seat, run: String(this.info?.run ?? ""), clean: this.returns, texts: Object.fromEntries([...this.docs].map(([rel, d]) => [rel, d.base])) };
  }
  /**
   * Into the copy that was made when `before` (a session, or its `memory`) was there. `here(rel)`: its text here now, if there is one.
   * → { texts: with the changes of both, gone: files that the others have removed and nobody has changed here }
   */
  async comeBack(disk, before, here) {
    this.disk = disk;
    const docs = before.docs ?? new Map(Object.entries(before.texts ?? {}).map(([rel, base]) => [rel, { base, sent: null, count: -1 }]));
    const broke = !(before.returns ?? before.clean) && String(before.info?.run ?? before.run ?? "") !== String(this.info.run ?? ""); // the host ended without a word
    const texts = new Map();
    for (const [rel, theirs] of this.texts) {
      const mine = await here(rel);
      const d = docs.get(rel);
      if (mine === undefined) {
        this.dirty.add(rel);
        continue;
      }
      if (d?.sent && d.count >= 0 && d.count === this.docs.get(rel).count) [d.base, d.sent] = [ot.apply(d.sent, d.base), null]; // it did arrive, only the answer did not
      const both = broke ? union(normal(mine), theirs) : merge(d?.base ?? "", normal(mine), theirs);
      if (both !== normal(mine) || both !== theirs) texts.set(rel, both);
    }
    for (const [rel, data] of this.blobs) {
      const old = await disk.read(rel).catch(() => null);
      if (!old || old.length !== data.length || old.some((x, i) => x !== data[i])) await disk.write(rel, data);
    }
    this.blobs.clear();
    await this.flush();
    const gone = [];
    if (!broke) for (const [rel, d] of docs) if (!this.texts.has(rel) && normal((await here(rel)) ?? "\0") === d.base) gone.push(rel);
    return { texts, gone };
  }
  message(m) {
    if (m.t === "no") {
      this.returns = Boolean(m.later); // it will be back
      this.refused = !this.returns;
    }
    if (m.t === "no") return void this.link.close(tidyWhy(m.why) || "The host refused.");
    if (!this.info) {
      if (m.t === "hello") {
        if (m.v !== VERSION) return void this.link.close("The host runs an incompatible version of OpenTeX.");
        this.hostNonce = String(m.nonce ?? "");
        this.able = Array.isArray(m.can) && m.can.includes("files");
        this.link.send({ t: "auth", can: CAN, seat: this.seat, nonce: this.nonce, mac: mac(this.code, "guest", this.hostNonce, this.nonce), name: this.name });
      } else if (m.t === "welcome") {
        if (!same(mac(this.code, "host", this.nonce, this.hostNonce), m.mac)) return void this.link.close("The host could not prove that the invitation is its own.");
        this.link.limit = MAX_FRAME;
        this.info = m;
      }
    } else if (m.t === "notes") this.comments = m.notes.filter((n) => n && shareable(n.file));
    else if (m.t === "note") {
      if (m.a && (m.a.do !== "add" || shareable(m.a.c.file))) this.on.noted(m.a);
    } else if (m.t === "say") {
      const text = cleanText(m.text, MAX_SAID).trim();
      if (text) this.hear(this.others.get(m.by) ?? { name: "Somebody", colour: COLOURS[0] }, text);
    } else if (m.t === "synced") {
      this.link.measure();
      this.on.ready(this.info);
    } else if (m.t === "pings") {
      for (const [id, ms] of m.ms.slice(0, MAX_GUESTS + 1)) if (id !== 0 && this.others.has(id) && Number.isFinite(ms)) this.others.get(id).ms = Math.max(LOST, Math.round(ms));
      this.on.pings();
    }
    else if (m.t === "file") this.file(m);
    else if (m.t === "op") this.remoteOp(m);
    else if (m.t === "ack") this.ack(m);
    else if (m.t === "moved" && shareable(m.f) && shareable(m.to)) {
      this.rename(m.f, m.to);
      for (const known of [this.docs, this.blobs])
        if (known.has(m.f)) {
          known.set(m.to, known.get(m.f));
          known.delete(m.f);
        }
      this.link.send({ t: "moved", f: m.f }); // from here on, what we send has the new name
      if (this.disk) this.on.moved(m.f, m.to, this.others.get(m.by));
    } else if (m.t === "removed" && shareable(m.f)) {
      this.forget(m.f);
      this.docs.delete(m.f);
      this.blobs.delete(m.f);
      if (this.disk) this.on.removed(m.f, this.others.get(m.by));
    } else if (m.t === "options") {
      for (const k of ["main", "engine", "format", "bib"]) if (typeof m[k] === "string") this.info[k] = m[k];
      if (this.disk) this.on.optioned(this.info);
    }
    else if (m.t === "peers") {
      const before = new Map(this.others);
      this.others.clear();
      for (const d of m.peers.slice(0, MAX_GUESTS + 1)) {
        const p = new Peer(Math.max(0, Math.trunc(Number(d.id)) || 0), tidyName(d.name));
        p.place(d);
        p.ms = before.get(p.id)?.ms ?? (p.id === 0 ? this.ping : null);
        this.others.set(p.id, p);
      }
      this.on.people();
    } else if (m.t === "at" && this.others.has(m.id)) {
      this.others.get(m.id).place(m);
      this.on.people();
    }
  }
  file(m) {
    if (this.docs.size + this.blobs.size >= MAX_FILES && !this.docs.has(m.f)) return;
    const data = this.take(m);
    if (!data) return;
    if (this.texts.has(m.f)) this.docs.set(m.f, { rev: Number(m.rev), epoch: Number(m.epoch), sent: null, waiting: null, base: this.texts.get(m.f), count: Number(m.n ?? -1) });
    else if (!this.disk) this.blobs.set(m.f, data);
    if (!this.disk) return;
    if (this.texts.has(m.f)) {
      this.later(m.f);
      this.on.replaced(m.f);
    } else this.disk.write(m.f, data).then(() => this.on.replaced(m.f), console.error);
  }
  move(rel, to) {
    if (!this.able || this.over || !shareable(rel) || !shareable(to)) return true; // only here
    this.link.send({ t: "move", f: rel, to });
    return false;
  }
  remove(rel) {
    if (!this.able || this.over || !shareable(rel)) return true;
    this.link.send({ t: "remove", f: rel });
    return false;
  }
  sendOp(rel, d) {
    if (d.count >= 0) d.count++; // how many changes the host has from us, with this one
    this.link.send({ t: "op", f: rel, rev: d.rev, epoch: d.epoch, op: d.sent });
  }
  remoteOp(m) {
    const d = this.docs.get(m.f);
    if (!d) return;
    const before = this.texts.get(m.f);
    let op;
    try {
      op = ot.check(m.op);
      d.base = ot.apply(op, d.base); // what the host has, without what is on its way
      if (d.sent) [d.sent, op] = ot.transform(d.sent, op);
      if (d.waiting) [d.waiting, op] = ot.transform(d.waiting, op);
      this.texts.set(m.f, ot.apply(op, before));
    } catch {
      return void this.link.close("The copies of the project drifted apart. Join again.");
    }
    d.rev++;
    this.shift(m.f, op, m.by ?? 0);
    if (!this.on.edited(m.f, op, before)) this.later(m.f);
  }
  ack(m) {
    const d = this.docs.get(m.f);
    if (!d || m.epoch !== d.epoch || !d.sent) return;
    d.rev++;
    d.base = ot.apply(d.sent, d.base);
    [d.sent, d.waiting] = [d.waiting, null];
    if (d.sent) this.sendOp(m.f, d);
  }
  localText(rel, said) {
    const d = this.docs.get(rel);
    if (!d || this.over) return;
    const text = normal(said);
    const op = ot.diff(this.texts.get(rel), text);
    if (!op) return;
    this.texts.set(rel, text);
    this.shift(rel, op, null);
    if (d.sent) d.waiting = d.waiting ? ot.compose(d.waiting, op) : op;
    else {
      d.sent = op;
      this.sendOp(rel, d);
    }
  }
  shareFile(rel, content) {
    this.link.send({ t: "file", f: rel, ...content }); // the host answers with the agreed text
  }
  presence(file, pos, line) {
    this.link.send({ t: "at", file, pos, line });
  }
  note(a) {
    this.link.send({ t: "note", a });
  }
  say(said) {
    const text = cleanText(said, MAX_SAID).trim();
    if (!text) return;
    this.link.send({ t: "say", text });
    this.hear(null, text);
  }
  async leave() {
    this.over = true;
    this.others.clear();
    await Promise.all([this.flush(), this.link.close()]);
    this.node.close();
  }
}
const tidyWhy = (v) => String(v ?? "").replace(/[\u0000-\u001f\u007f]/g, "").trim().slice(0, 120);
