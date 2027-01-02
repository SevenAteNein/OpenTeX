import assert from "node:assert/strict";
import { test } from "node:test";
import { bars, Guest, Host, LOST, parseInvitation, shareable } from "../src/cowork.js";
import { Comments, add, answer, isLost } from "../src/notes.js";
import * as ot from "../src/ot.js";

let seed = 7;
const rnd = (n) => ((seed = (seed * 48271) % 2147483647), seed % n);
const LETTERS = ["a", "b", "\n", "é", "𝔸", "😀", "\\x"];
const some = () => Array.from({ length: rnd(12) }, () => LETTERS[rnd(LETTERS.length)]).join("");
function edited(text) {
  const all = [...text];
  all.splice(rnd(all.length + 1), rnd(4), ...some().slice(0, 0), LETTERS[rnd(LETTERS.length)]);
  return all.join("");
}

test("operations", () => {
  for (let i = 0; i < 3000; i++) {
    const t = some();
    const [x, y] = [edited(t), edited(t)];
    const [a, b] = [ot.diff(t, x) ?? [], ot.diff(t, y) ?? []];
    if (!a.length || !b.length) continue;
    assert.equal(ot.apply(a, t), x);
    const [a2, b2] = ot.transform(a, b);
    assert.equal(ot.apply(b2, x), ot.apply(a2, y));
    const z = edited(x);
    const c = ot.diff(x, z);
    if (c) assert.equal(ot.apply(ot.compose(a, c), t), z);
    let u = "";
    let at = 0;
    for (const { from, to, insert } of ot.changes(a, t)) [u, at] = [u + t.slice(at, from) + insert, to];
    assert.equal(u + t.slice(at), x);
  }
  assert.equal(ot.move(3, [1, "ab", -1, 4]), 4);
  assert.deepEqual([ot.unit("a𝔸b", 2), ot.point("a𝔸b", 3), ot.slice("a𝔸b", 1, 2)], [3, 2, "𝔸"]);
});

function wires() {
  const end = () => ({ here: [], call: null });
  const [a, b] = [end(), end()];
  const wire = (mine, theirs) => {
    const give = (d) => (theirs.call ? (theirs.call(d), (theirs.call = null)) : theirs.here.push(d));
    return {
      read: () => (mine.here.length ? Promise.resolve(mine.here.shift()) : new Promise((r) => (mine.call = r))),
      write: async (d) => {
        for (let i = 0; i < d.length; i += 1000) give(d.slice(i, i + 1000)); // in pieces, as a network does it
      },
      finish: async () => give(undefined),
      close: () => (give(undefined), mine.call?.(undefined)),
    };
  };
  return [wire(a, b), wire(b, a)];
}
export function disk(start = {}) {
  const all = new Map(Object.entries(start).map(([k, v]) => [k, { data: typeof v === "string" ? new TextEncoder().encode(v) : v, time: 1 }]));
  let clock = 1;
  return {
    all,
    text: (p) => new TextDecoder().decode(all.get(p).data),
    list: async () => [...all].map(([path, f]) => ({ path, time: f.time, size: f.data.length })),
    read: async (p) => all.get(p).data,
    write: async (p, data) => void all.set(p, { data, time: ++clock }),
  };
}
const calls = (more = {}) => {
  const log = [];
  const on = {};
  for (const k of ["edited", "replaced", "people", "pings", "ended", "noted", "said", "ready"]) on[k] = (...a) => void log.push([k, ...a]);
  return { log, ...on, ...more };
};
const until = async (f, ms = 4000) => {
  for (const end = Date.now() + ms; Date.now() < end; await new Promise((r) => setTimeout(r, 5))) if (f()) return true;
  return false;
};

async function meeting(files) {
  let knock;
  const node = { address: "K".repeat(43) + "@relay.example", each: (f) => (knock = f), close() {} };
  const there = disk(files);
  const kept = await new Comments("p").load(new Set());
  const notes = { all: () => kept.shareable("Ada"), authorOf: (id) => kept.all.get(id)?.author, accept: (a) => kept.apply(a) };
  const host = new Host(node, { name: "Far", main: "main.tex", engine: "pdflatex" }, "Ada", there, notes, calls());
  await host.start();
  const join = async (name, code = host.code) => {
    const [a, b] = wires();
    knock(a);
    const on = calls();
    const g = new Guest(b, { close() {} }, code, name, on);
    assert.ok(await until(() => on.log.some(([k]) => k === "ready" || k === "ended")));
    if (!g.over) await g.settle((g.home = disk()));
    return g;
  };
  return { host, there, join, kept };
}

test("three people type at once", async () => {
  const { host, there, join, kept } = await meeting({ "main.tex": "Hello wörld 𝔸\r\nSecond\n", "pic.png": new Uint8Array(3000).fill(7), ".hidden/x.tex": "no", latexmkrc: "no" });
  kept.apply(add("main.tex", 0, 5, host.texts.get("main.tex"), "Greeting", "", false));
  kept.apply(add("main.tex", 0, 5, host.texts.get("main.tex"), "secret", "", true));
  const [a, b] = [await join("Grace"), await join("Alan")];
  assert.deepEqual([...a.home.all.keys()].sort(), ["main.tex", "pic.png"]);
  assert.deepEqual(a.comments.map((c) => [c.text, c.author, c.quote]), [["Greeting", "Ada", "Hello"]]);
  assert.equal(a.home.all.get("pic.png").data.length, 3000);
  for (let i = 0; i < 120; i++) {
    for (const s of [host, a, b]) s.localText("main.tex", edited(s.texts.get("main.tex")));
    if (rnd(3) === 0) await new Promise((r) => setTimeout(r, 1));
  }
  const settled = () => host.texts.get("main.tex") === a.texts.get("main.tex") && a.texts.get("main.tex") === b.texts.get("main.tex") && ![a, b].some((g) => g.docs.get("main.tex").sent);
  assert.ok(await until(settled));

  a.presence("main.tex", 2, 1);
  assert.ok(await until(() => [...b.others.values()].some((p) => p.name === "Grace" && p.pos === 2)));
  host.presence("main.tex", 5, 1);
  const ada = () => [...a.others.values()].find((p) => p.name === "Ada");
  assert.ok(await until(() => ada().pos === 5));
  a.localText("main.tex", `123${a.texts.get("main.tex")}`);
  assert.equal(ada().pos, 8);
  a.presence("main.tex", 3, 1);
  assert.ok(await until(() => [...b.others.values()].some((p) => p.name === "Grace" && p.pos === 3)));
  assert.deepEqual([...b.others.values()].filter((p) => p.name === "Ada").map((p) => p.pos), [8]);
  assert.equal(ada().pos, 8);
  await a.home.write("new.tex", new TextEncoder().encode("one"));
  await a.scan();
  assert.ok(await until(() => a.docs.has("new.tex") && b.docs.has("new.tex")));
  b.localText("new.tex", "one two");
  assert.ok(await until(() => a.texts.get("new.tex") === "one two" && host.texts.get("new.tex") === "one two"));
  await host.flush();
  await a.flush();
  assert.equal(there.text("new.tex"), "one two");
  assert.equal(a.home.text("new.tex"), "one two");

  // Guests write under their own name and delete only what is theirs.
  const c = add("main.tex", 0, 1, a.texts.get("main.tex"), "Mine", "Somebody else", false);
  a.note(c);
  assert.ok(await until(() => kept.all.get(c.c.id)?.author === "Grace"));
  b.note({ do: "delete", id: c.c.id });
  b.note(answer(c.c.id, "Yes", "x"));
  assert.ok(await until(() => kept.all.get(c.c.id)?.replies[0]?.author === "Alan"));
  b.say("Hi!");
  assert.ok(await until(() => a.chat.some((m) => m.name === "Alan" && m.text === "Hi!") && host.chat.length === 1));

  await a.leave();
  assert.ok(await until(() => host.others.size === 1));
  await host.leave();
  assert.ok(await until(() => b.over));
  assert.equal(b.on.log.at(-1)[1], "The host ended the session.");
});

test("how good the connections are", async () => {
  const { host, join } = await meeting({ "main.tex": "x" });
  const [a, b] = [await join("Grace"), await join("Alan")];
  assert.ok(await until(() => a.ping >= 0 && a.others.get(0)?.ms >= 0 && host.ping >= 0 && a.others.size === 2));
  const other = () => [...a.others.values()].find((p) => p.name === "Alan");
  assert.equal(other().ms, null); // only the host knows
  assert.ok(await until(() => [...host.others.values()].every((p) => p.ms !== null)));
  host.tellPings();
  assert.ok(await until(() => other().ms >= 0));
  const was = other();
  host.tellPeople(); // what is known stays
  assert.ok(await until(() => other() !== was) && other().ms === was.ms);
  a.link.silent = 4;
  assert.equal(a.ping, LOST);
  assert.deepEqual([null, LOST, 150, 400, 401].map(bars), [null, 0, 3, 2, 1]);
  await b.link.close("The connection was closed.");
  await host.leave();
  assert.ok((await until(() => a.over)) && !a.failed && b.failed);
});

test("a wrong code gets nothing", async () => {
  const { host, join } = await meeting({ "main.tex": "secret" });
  const eve = await join("Eve", "AAAAAAAAAAAAAAAA");
  assert.ok(eve.over && !eve.texts.size && !eve.info);
  await host.leave();
});

test("names and invitations", () => {
  for (const good of ["a.tex", "parts/ö b.tex"]) assert.ok(shareable(good));
  for (const bad of ["", "/a", "../a", "a/../b", ".git/x", "a/.b", "x ", "LatexMkRc", "a\\b", "a:b", "node_modules/x", 5]) assert.ok(!shareable(bad), String(bad));
  const key = "k".repeat(43);
  assert.deepEqual(parseInvitation(` opentex://${key}@r.example:443/abcdefgh `), { key, relay: "r.example:443", code: "abcdefgh" });
  assert.deepEqual(parseInvitation(`${key}@r.example:443/abcdefgh`), { key, relay: "r.example:443", code: "abcdefgh" });
  assert.deepEqual(parseInvitation(`${key}/abcdefgh`), { key, relay: undefined, code: "abcdefgh" });
  for (const at of ["opentex://", ""]) assert.throws(() => parseInvitation(`${at}192.168.0.4:6969/abcdefgh`), /one network/);
  for (const bad of ["abcdefgh", "", `https://${key}/abcdefgh`]) assert.throws(() => parseInvitation(bad), /complete/);
  assert.throws(() => parseInvitation("https://x"), /not a complete/);
});

test("comments follow their passage", async () => {
  const c = await new Comments("p").load(new Set());
  const t = "𝔸 one two three";
  c.apply(add("a.tex", 2, 5, t, "Why?", "Ada", false));
  const [it] = c.all.values();
  assert.equal(it.quote, "one");
  let u = "𝔸 new one two three";
  c.shift("a.tex", ot.diff(t, u), u);
  assert.deepEqual([it.start, it.end, it.quote], [6, 9, "one"]);
  c.shift("a.tex", ot.diff(u, "𝔸 new  two three"), "𝔸 new  two three");
  assert.ok(isLost(it));
  c.shift("a.tex", ot.diff("𝔸 new  two three", u), u);
  assert.deepEqual([it.start, it.end], [6, 9]);
  c.place("a.tex", "one");
  assert.deepEqual([it.start, it.end], [0, 3]);
  clearTimeout(c.timer);
});

test("names of relays", async () => {
  const { undotted } = await import("../src/wire.js");
  assert.equal(undotted("wss://a.example./relay"), "wss://a.example/relay");
  assert.equal(undotted("https://a.example.:443/ping?x=1./"), "https://a.example:443/ping?x=1./");
  assert.equal(undotted("https://a.example/x./"), "https://a.example/x./");
});

test("files that are renamed and removed", async () => {
  const quiet = () => ({ edited: () => false, replaced() {}, people() {}, pings() {}, noted() {}, said() {}, ended() {}, moved() {}, removed() {}, optioned() {} });
  const follow = (d) => ({
    ...quiet(),
    moved: (rel, to) => d.all.has(rel) && (d.all.set(to, d.all.get(rel)), d.all.delete(rel)),
    removed: (rel) => d.all.delete(rel),
  });
  const kept = { all: () => [], authorOf: () => null, accept: () => false };
  const hd = disk({ "main.tex": "Main", "a.tex": "Chapter", "b.tex": "Bye", "p.png": new Uint8Array([1, 2]) });
  let knock;
  const host = new Host({ address: "x", each: (f) => (knock = f), close() {} }, { name: "P", main: "main.tex", engine: "pdflatex" }, "Ada", hd, kept, follow(hd));
  await host.start();
  const guests = [];
  for (const n of [1, 2]) {
    const [near, far] = wires();
    const gd = disk();
    const options = [];
    const ready = new Promise((done) => {
      const g = new Guest(far, { close() {} }, host.code, `G${n}`, { ...follow(gd), ready: () => done(g), optioned: (o) => options.push(o.main) });
      guests.push({ g, d: gd, options });
    });
    knock(near);
    await (await ready).settle(gd);
  }
  const [one, two] = guests;
  const rest = (ms = 30) => new Promise((r) => setTimeout(r, ms));
  two.g.localText("a.tex", "Chapter, typed by two");
  assert.equal(host.move("a.tex", "c.tex"), true); // before that has arrived
  (hd.all.set("c.tex", hd.all.get("a.tex")), hd.all.delete("a.tex"));
  await rest();
  two.g.localText("c.tex", "Chapter, typed by two, and more");
  one.g.localText("c.tex", "One: " + one.g.texts.get("c.tex"));
  await rest();
  for (const s of [host, one.g, two.g]) {
    assert.equal(s.texts.get("c.tex"), "One: Chapter, typed by two, and more");
    assert.equal(s.texts.has("a.tex"), false);
  }
  assert.equal(one.g.move("c.tex", "part/d.tex"), false); // the host has to agree
  two.g.localText("c.tex", "!" + two.g.texts.get("c.tex"));
  await rest();
  for (const s of [host, one.g, two.g]) assert.equal(s.texts.get("part/d.tex"), "!One: Chapter, typed by two, and more");
  assert.equal(one.g.remove("b.tex"), false);
  one.g.link.send({ t: "move", f: "main.tex", to: "../x.tex" });
  one.g.link.send({ t: "move", f: "main.tex", to: "part/d.tex" });
  await rest();
  for (const { g, d } of guests) assert.deepEqual([g.texts.has("b.tex"), d.all.has("b.tex"), g.texts.has("main.tex"), d.all.has("part/d.tex")], [false, false, true, true]);
  assert.equal(hd.all.has("b.tex"), false);
  host.tellOptions({ main: "part/d.tex" });
  await rest();
  assert.deepEqual(one.options, ["part/d.tex"]);
  await host.leave();
});

test("a guest comes back into the same copy", async () => {
  const quiet = () => ({ edited: () => false, replaced() {}, people() {}, pings() {}, noted() {}, said() {}, ended() {}, moved() {}, removed() {}, optioned() {} });
  const kept = { all: () => [], authorOf: () => null, accept: () => false };
  const rest = (ms = 30) => new Promise((r) => setTimeout(r, ms));
  const hd = disk({ "main.tex": "Main text. End.", "old.tex": "Old", "changed.tex": "Some" });
  let knock;
  const start = async (code) => {
    const h = new Host({ address: "x", each: (f) => (knock = f), close() {} }, { name: "P", main: "main.tex", engine: "pdflatex" }, "Ada", hd, kept, quiet());
    if (code) h.code = code;
    await h.start();
    return h;
  };
  let host = await start();
  const enter = async (seat) => {
    const [near, far] = wires();
    let g;
    await new Promise((done) => {
      g = new Guest(far, { close() {} }, host.code, "G", { ...quiet(), ready: done });
      if (seat) g.seat = seat;
      knock(near);
    });
    return g;
  };
  const gd = disk();
  const one = await enter();
  await one.settle(gd);
  one.localText("main.tex", "Before. Main text. End.");
  await rest();
  // The line breaks after this has arrived, and before the answer has
  const d = one.docs.get("main.tex");
  one.localText("main.tex", "Before. Sent. Main text. End.");
  await rest();
  [d.base, d.sent] = ["Before. Main text. End.", ot.diff("Before. Main text. End.", "Before. Sent. Main text. End.")];
  one.link.close("gone");
  assert.equal(one.failed, true);
  host.localText("main.tex", host.texts.get("main.tex").replace("End.", "Ada went on. End."));
  host.remove("old.tex");
  hd.all.delete("old.tex");
  host.remove("changed.tex");
  const mine = new Map([["main.tex", "Before. Sent. Offline. Main text. End."], ["old.tex", "Old"], ["changed.tex", "Some more"]]);
  const two = await enter(one.seat);
  const got = await two.comeBack(gd, one, async (rel) => mine.get(rel));
  assert.equal(got.texts.get("main.tex"), "Before. Sent. Offline. Main text. Ada went on. End.");
  assert.deepEqual(got.gone, ["old.tex"]);
  two.localText("main.tex", got.texts.get("main.tex"));
  await rest();
  assert.equal(host.texts.get("main.tex"), "Before. Sent. Offline. Main text. Ada went on. End.");
  // Another day: only what was written down is left, and the host's app ended without a word, with an older text
  const memory = JSON.parse(JSON.stringify(two.memory));
  assert.ok(!JSON.stringify({ ...memory, texts: 0 }).includes(host.code));
  const code = host.code;
  await host.flush();
  await host.leave();
  hd.all.set("main.tex", { data: new TextEncoder().encode("Before. Main text. Ada went on. End."), time: 99 });
  host = await start(code);
  const three = await enter(memory.seat);
  const again = await three.comeBack(gd, memory, async (rel) => (rel === "main.tex" ? memory.texts[rel] : undefined));
  assert.equal(again.texts.get("main.tex"), "Before. Sent. Offline. Main text. Ada went on. End."); // nothing is taken for deleted
  await host.leave();
});
