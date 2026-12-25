// Co-working: the desktop app's gui/collab.py, which explains it, in what a tablet needs. Tablets and computers can host
// and join each other. Provenance stays with the desktop app: a tablet that hosts says it has none.
import { hmac } from "@noble/hashes/hmac.js";
import { sha256 } from "@noble/hashes/sha2.js";
import { bytesToHex, utf8ToBytes } from "@noble/hashes/utils.js";
import { base64, bytes } from "./host.js";
import * as ot from "./ot.js";
import { isText } from "./project.js";

const VERSION = 1;
const MAX_FILE = 20 * 1024 * 1024;
const MAX_FRAME = 40 * 1024 * 1024;
const MAX_GREETING = 4096; // until a peer has proved that it was invited
const MAX_GUESTS = 16;
const MAX_FILES = 5000;
const MAX_SAID = 4000;
const [PING, SILENT_PINGS, FAREWELL] = [15000, 4, 3000];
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
  constructor(wire, message, closed) {
    Object.assign(this, { wire, message, closed, limit: MAX_GREETING, silent: 0, done: false, queue: [], writing: null });
    this.pinging = setInterval(() => (++this.silent > SILENT_PINGS ? this.close("The other side stopped answering.") : this.send({ t: "ping" })), PING);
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
        this.silent = 0;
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
            if (msg.t !== "ping") this.message(msg);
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
    Object.assign(this, { id, name, file: "", pos: 0, line: 0, colour: COLOURS[id % COLOURS.length] });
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
 *  on: edited(file, op, before) → whether it is open here, and so will be saved, replaced(file), people(), ended(why), noted(action), said(), ready(info) */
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
    return isText(path) ? { text: normal(new TextDecoder().decode(raw)) } : { b64: base64(raw) };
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
    Object.assign(this, { node, meta, notes, history: new Map(), guests: new Set(), next: 1, me: new Peer(0, this.name) });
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
    this.node.each((wire) => {
      if (this.over || this.guests.size >= MAX_GUESTS * 2) return wire.close();
      const g = { nonce: random(16), peer: null, epochs: new Map() };
      g.link = new Link(wire, (m) => this.message(g, m), () => this.gone(g));
      this.guests.add(g);
      setTimeout(() => g.peer || g.welcome || g.link.close(), 10000);
      g.link.send({ t: "hello", v: VERSION, nonce: g.nonce });
    });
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
      g.welcome = this.welcome(g, nonce, tidyName(m.name) || "Guest").catch((e) => (console.error(e), g.link.close()));
    } else if (m.t === "op") this.guestOp(g, m);
    else if (m.t === "file") this.guestFile(g, m).catch(console.error);
    else if (m.t === "at") {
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
    g.link.send({ t: "welcome", mac: proof, project: meta.name, main: meta.main, engine: meta.engine, format: meta.format ?? "latex", bib: meta.bib_tool ?? "auto", share: "" });
    for (const rel of this.texts.keys()) if (names.has(rel) || this.dirty.has(rel)) this.sendFile(g, rel);
    for (const [path, content] of others) if (content) this.sendFile(g, path, content);
    g.link.send({ t: "notes", notes: this.notes.all() });
    g.link.send({ t: "synced" });
    g.peer = new Peer(this.next++, name);
    this.others.set(g.peer.id, g.peer);
    this.tellPeople();
  }
  sendFile(g, rel, content, by = 0) {
    if (!this.texts.has(rel)) return void (content && g.link.send({ t: "file", f: rel, by, ...content }));
    g.epochs.set(rel, (g.epochs.get(rel) ?? 0) + 1);
    g.link.send({ t: "file", f: rel, text: this.texts.get(rel), rev: this.history.get(rel)?.length ?? 0, epoch: g.epochs.get(rel), by });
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
    const rel = m.f;
    if (!this.texts.has(rel) || m.epoch !== g.epochs.get(rel)) return; // made on a text that was replaced since
    let op, before;
    try {
      const past = this.past(rel);
      op = ot.check(m.op);
      if (!Number.isInteger(m.rev) || m.rev < 0 || m.rev > past.length) throw new Error("unknown revision");
      for (const p of past.slice(m.rev)) [op] = ot.transform(op, p);
      if (this.texts.get(rel).length + op.reduce((n, s) => n + (typeof s === "string" ? s.length : 0), 0) > MAX_FILE) throw new Error("too large");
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
    Object.assign(this, { node, code, docs: new Map(), blobs: new Map(), info: null, comments: [], nonce: random(16), hostNonce: "" });
    this.link = new Link(wire, (m) => this.message(m), (why) => this.end(why));
    setTimeout(() => this.info || this.link.close("The host did not answer."), 12000);
  }
  end(why) {
    super.end(why);
    setTimeout(() => this.node.close(), FAREWELL);
  }
  /** Writes what arrived into the new project. */
  async settle(disk) {
    this.disk = disk; // from here on, what arrives goes there by itself
    for (const [rel, data] of this.blobs) await disk.write(rel, data);
    for (const rel of this.texts.keys()) this.dirty.add(rel);
    await this.flush();
    for (const { path, time, size } of await this.files()) this.stamps.set(path, `${time}/${size}`);
  }
  message(m) {
    if (m.t === "no") return void this.link.close(tidyWhy(m.why) || "The host refused.");
    if (!this.info) {
      if (m.t === "hello") {
        if (m.v !== VERSION) return void this.link.close("The host runs an incompatible version of OpenTeX.");
        this.hostNonce = String(m.nonce ?? "");
        this.link.send({ t: "auth", nonce: this.nonce, mac: mac(this.code, "guest", this.hostNonce, this.nonce), name: this.name });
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
    } else if (m.t === "synced") this.on.ready(this.info);
    else if (m.t === "file") this.file(m);
    else if (m.t === "op") this.remoteOp(m);
    else if (m.t === "ack") this.ack(m);
    else if (m.t === "peers") {
      this.others.clear();
      for (const d of m.peers.slice(0, MAX_GUESTS + 1)) {
        const p = new Peer(Math.max(0, Math.trunc(Number(d.id)) || 0), tidyName(d.name));
        p.place(d);
        this.others.set(p.id, p);
      }
      this.on.people();
    } else if (m.t === "at" && this.others.has(m.id)) {
      this.others.get(m.id).place(m);
      this.on.people();
    }
  }
  file(m) {
    if (this.docs.size + this.blobs.size >= MAX_FILES) return;
    const data = this.take(m);
    if (!data) return;
    if (this.texts.has(m.f)) this.docs.set(m.f, { rev: Number(m.rev), epoch: Number(m.epoch), sent: null, waiting: null });
    else if (!this.disk) this.blobs.set(m.f, data);
    if (!this.disk) return;
    if (this.texts.has(m.f)) {
      this.later(m.f);
      this.on.replaced(m.f);
    } else this.disk.write(m.f, data).then(() => this.on.replaced(m.f), console.error);
  }
  sendOp(rel, d) {
    this.link.send({ t: "op", f: rel, rev: d.rev, epoch: d.epoch, op: d.sent });
  }
  remoteOp(m) {
    const d = this.docs.get(m.f);
    if (!d) return;
    const before = this.texts.get(m.f);
    let op;
    try {
      op = ot.check(m.op);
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
