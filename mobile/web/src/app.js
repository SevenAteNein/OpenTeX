import { basicSetup } from "codemirror";
import { autocompletion, startCompletion } from "@codemirror/autocomplete";
import { Annotation, RangeSet, StateEffect, StateField, Transaction } from "@codemirror/state";
import { Decoration, EditorView, GutterMarker, gutterLineClass, keymap, WidgetType } from "@codemirror/view";
import { zipSync } from "fflate";
import { indentWithTab, redo, redoDepth, undo, undoDepth } from "@codemirror/commands";
import { HighlightStyle, StreamLanguage, syntaxHighlighting } from "@codemirror/language";
import { tags } from "@lezer/highlight";
import * as pdfjs from "pdfjs-dist/legacy/build/pdf.mjs"; // with what older tablets lack
import { gotoLine, openSearchPanel } from "@codemirror/search";
import { bars, Guest, Host, LOST, nameOf, normal, parseInvitation, pinged } from "./cowork.js";
import { files, incoming, pick, pickFolder, pickPicture, reveal, share, stay, stayAwake, visit, WEB, WHERE } from "./host.js";
import { fileOf, issues } from "./log.js";
import { barred } from "./bar.js";
import * as C from "./count.js";
import { convert, EXPORTS } from "./convert.js";
import { closeEnvironment, completion, index } from "./complete.js";
import { $, el, lying } from "./dom.js";
import { openGallery } from "./gallery.js";
import { tree } from "./filelist.js";
import { facts, find as rolesOf, prose } from "./roles.js";
import * as TeXFormulas from "./formula.js";
import * as TypstFormulas from "./formula-typst.js";
import { openFormula } from "./formula-panel.js";
import { openAssets } from "./assets-panel.js";
import { latex } from "./knitr-mode.js";
import { AROUND, lacks, load, preambleEnd, surround } from "./macros.js";
import * as N from "./notes.js";
import * as ot from "./ot.js";
import { outline } from "./outline.js";
import { commentOutTodos, findTodos } from "./todos.js";
import { cogs } from "./cogs.js";
import * as P from "./project.js";
import { asTex, hasR, knit, stop as stopR } from "./r.js";
import { CHROMAS, HUES, LEVELS, nearest, shown as exists, toHex } from "./oklch.js";
import { allow, apply, choose as set, mayRun, paint as setAccent, settings, USED } from "./settings.js";
import { shade } from "./shade.js";
import { find, parse, source as sourceOf } from "./synctex.js";
import { compile, stop as stopTex } from "./tex.js";
import { around, tour } from "./tour.js";
import { meaning, NotStarted, REPORT, steps as stepsFor } from "./trouble.js";
import { compile as compileTypst, stop as stopTypst } from "./typst.js";
import { typst } from "./typst-mode.js";
import * as R from "./report.js";
import { COMMIT, FEEDBACK, newer, PAGE, REPOSITORY, VERSION, WEBLATE } from "./updates.js";
import { restore, saveVersion, versions } from "./versions.js";
import { dial, listen } from "./wire.js";
import { pinchable } from "./pinch.js";

pdfjs.GlobalWorkerOptions.workerSrc = "pdf.worker.js";

let open = null; // { id, meta, names, file, text, notes, pdf, places }
let live = null; // the co-working session, about the open project
let editor = null;
let unsaved = null; // the timer until the text is written
let busy = false; // compiling or converting: a promise of its end

// ── questions ──
function ask(text, value, yes = "OK") {
  $("ask-text").textContent = text;
  $("ask-field").hidden = value === undefined;
  $("ask-field").value = value ?? "";
  $("ask-yes").textContent = yes;
  $("ask-no").hidden = false;
  $("ask").returnValue = "";
  $("ask").showModal();
  if (value !== undefined) $("ask-field").select();
  return new Promise((done) => ($("ask").onclose = () => done($("ask").returnValue ? (value === undefined ? true : $("ask-field").value.trim()) : null)));
}
function tell(e) {
  const said = ask(e?.message ?? String(e));
  $("ask-no").hidden = true;
  return said;
}
function explain(e) {
  $("trouble-title").textContent = e.message;
  $("trouble-meaning").textContent = meaning(e.program);
  $("trouble-steps").replaceChildren(...stepsFor(e.program).map((s) => el("li", { textContent: s })));
  $("trouble-report").textContent = REPORT.replace("https://", "");
  $("trouble-detail").textContent = e.detail;
  $("trouble").showModal();
}
/** A list to choose from; with a button as `from`, right above that one and pointing at it, or on its right. */
/** `beside`: true to the right of `from`, "below" under it, else above; `more`: what the menu has in place of options */
function choose(options, from, beside = false, more = null, asks = "") {
  const menu = $("menu");
  // Closed by hand: iPadOS doesn't submit a form of buttons made just now.
  const button = ([text, do_, danger]) =>
    el("button", { type: "button", textContent: text, className: danger ? "danger" : "", onclick: () => (menu.close(), guard(do_)()) });
  $("menu-items").replaceChildren(...(asks ? [el("p", { className: "asks", textContent: asks })] : []), ...(more ? [more] : options.map(button)));
  menu.classList.toggle("above", !!from && !beside);
  menu.classList.toggle("beside", beside === true);
  menu.classList.toggle("below", beside === "below");
  menu.style = "";
  menu.showModal();
  if (!from) return;
  const [b, wide] = [from.getBoundingClientRect(), menu.offsetWidth];
  if (beside === true) {
    const [mid, high] = [b.top + b.height / 2, menu.offsetHeight];
    const y = Math.max(12, Math.min(mid - high / 2, innerHeight - 12 - high));
    menu.style = `left: ${Math.min(b.right + 8, innerWidth - 12 - wide)}px; top: ${y}px; --at: ${Math.max(20, Math.min(mid - y, high - 20))}px`;
    return;
  }
  const middle = b.left + b.width / 2;
  const edge = from.closest("dialog")?.getBoundingClientRect().right ?? innerWidth;
  const x = Math.max(12, Math.min(middle - wide / 2, edge - 12 - wide));
  if (beside === "below") {
    // Above it only where there is more room; again as the menu grows.
    choose.settle = () => {
      const high = menu.offsetHeight;
      const under = b.bottom + 24 + high <= innerHeight || b.top < innerHeight - b.bottom;
      menu.classList.toggle("below", under);
      menu.classList.toggle("above", !under);
      menu.style = `left: ${x}px; ${under ? `top: ${Math.min(b.bottom + 12, innerHeight - 12 - high)}px` : `bottom: ${Math.min(innerHeight - b.top + 12, innerHeight - 12 - high)}px`}; --at: ${middle - x}px`;
    };
    return choose.settle();
  }
  menu.style = `left: ${x}px; bottom: ${innerHeight - b.top + 12}px; --at: ${middle - x}px`;
}
$("menu").onclick = (e) => void (e.target === $("menu") && $("menu").close()); // void: a handler that returns false undoes the tap, on a checkbox too
const guard = (do_) => async (...a) => {
  try {
    await do_(...a);
  } catch (e) {
    console.error(e);
    R.note(e);
    tell(e);
  }
};
function held(node, do_) {
  let timer;
  let was = false;
  node.addEventListener("pointerdown", () => ((was = false), (timer = setTimeout(() => ((was = true), do_()), 550))));
  for (const e of ["pointerup", "pointercancel", "pointerleave", "pointermove"])
    node.addEventListener(e, (ev) => (e !== "pointermove" || Math.hypot(ev.movementX, ev.movementY) > 4) && clearTimeout(timer));
  node.addEventListener("contextmenu", (e) => (e.preventDefault(), clearTimeout(timer), was || do_(), (was = true)));
  node.addEventListener("click", (e) => was && (e.stopImmediatePropagation(), (was = false)), true);
}

// ── all projects ──
async function home() {
  await save();
  if (live) {
    const what = live.hosting ? "This ends co-working for everybody." : "This ends co-working here. You keep your copy.";
    if (!(await ask(`${what} Go to your projects?`, undefined, "Go"))) return;
    await stop();
  }
  open = null;
  if ($("formula").open) $("formula").close();
  $("work").hidden = true;
  $("home").hidden = false;
  const { templates } = await catalogue();
  const all = await P.projects();
  if (settings.welcomed === null) set({ welcomed: USED || all.length > 0 }); // whoever has only updated is not asked
  $("welcome").hidden = settings.welcomed || all.length > 0;
  $("empty").hidden = all.length > 0 || !$("welcome").hidden;
  $("projects").replaceChildren(
    ...(await Promise.all(
      all.map(async (p) => {
        const meta = await P.about(p.id, [...p.files]);
        const t = templates.find((t) => t.id === meta.template);
        const sheet = t ? el("img", { className: "sheet", src: `templates/${t.id}/preview.png`, alt: "", onload: lying }) : el("div", { className: "sheet" });
        const card = el("button", { className: "card" }, sheet, el("b", { textContent: meta.name }), el("span", { textContent: new Date(p.time * 1000).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }) }));
        card.onclick = guard(() => show(p.id));
        held(card, () =>
          choose([
            ["Rename…", () => rename(p.id, meta)],
            ["Share as .zip", async () => share(`${P.tidy(meta.name)}.zip`, await P.toZip(p.id))],
            ["Delete…", async () => (await ask(`Delete “${meta.name}” and all of its files? This can't be undone.`, undefined, "Delete")) && (await files.remove(p.id), allow(p.id, false), home()), true],
          ]),
        );
        return card;
      }),
    )),
  );
}
async function rename(id, meta) {
  const name = await ask("What should the project be called?", meta.name);
  if (name) await P.remember(id, { ...meta, name });
  await home();
}

let known;
const catalogue = () => (known ??= fetch("templates/index.json").then((r) => r.json()));
const gallery = async () => openGallery(await catalogue(), guard(async (t, name, format) => {
  await show(await P.fromTemplate(t, name));
  if (format) await translated(format);
}), choose);

// ── one project ──
async function show(id) {
  if (live && live.project !== id) await stop();
  const names = await P.contents(id);
  const kept = await new N.Comments(id).load(new Set((await files.list()).map((f) => f.path)));
  open = { id, names, meta: await P.about(id, names), notes: kept, file: null, text: "", pdf: null, shut: new Set() };
  open.facts = await learned();
  if (!settings.welcomed) set({ welcomed: true });
  $("home").hidden = true;
  $("work").hidden = false;
  $("title").textContent = open.meta.name;
  state("Ready to compile when you are!");
  $("issues").replaceChildren(el("li", {}, el("p", { textContent: "Compile to see whether there are any." })));
  count([]);
  people();
  notes();
  zoom.reset();
  $("pdf").replaceChildren(el("p", { className: "muted", textContent: "A PDF will appear as soon as you make your first compilation." }));
  const main = names.includes(open.meta.main) ? open.meta.main : names.find(P.isText);
  await edit(main);
  try {
    await draw(await files.read(`${id}/${P.PDF}`));
    open.places = parse(await files.read(`${id}/${P.SYNCTEX}`));
    placed();
  } catch {
    if (open?.id === id && !open.pdf) touched(); // not compiled yet
  }
}
function list() {
  const pdf = open.pdf && el("button", { onclick: () => view($("panes").dataset.view === "source" ? "split" : "pdf") });
  const roles = rolesOf(open.names, open.meta.main, open.facts);
  tree($("files"), {
    names: open.names,
    pdf: pdf && [open.meta.main.split("/").pop().replace(/\.[^.]*$/, ".pdf"), pdf],
    role: (n) => roles.get(n),
    shut: open.shut,
    reveal: reveal && guard(() => reveal(open.id)),
    button(n) {
      const b = el("button", { className: n === open.file ? "on" : P.isText(n) ? "" : "other", ariaDisabled: String(!P.isText(n)) }); // disabled, it would not hear of a finger that is held down
      b.onclick = guard(() => P.isText(n) && edit(n));
      const options = [
        ["Rename…", async () => {
          const to = (await ask("What should the file be called?", n))?.split("/").map(P.tidy).join("/");
          if (!to || to === n) return;
          if (open.names.includes(to)) throw new Error(`There is a file called ${to} already.`);
          await save();
          if (live && !live.hosting && !live.move(n, to)) return state("Renaming it for everybody…");
          await files.move(`${open.id}/${n}`, `${open.id}/${to}`);
          if (live?.hosting) live.move(n, to);
          open.notes.renamed(n, to);
          if (n === open.meta.main) await change({ main: to });
          await again(open.file === n ? to : open.file);
        }],
        ["Duplicate", async () => {
          await save(); // as it is in the window
          const to = P.copyOf(n, open.names);
          await files.write(`${open.id}/${to}`, await files.read(`${open.id}/${n}`));
          await again(open.file);
          state(`The copy is called ${to.split("/").pop()}.`);
        }],
        ["Delete…", async () => {
          if (!(await ask(`Delete ${n}? This can't be undone.`, undefined, "Delete"))) return;
          await save();
          if (live && !live.remove(n)) return state("Deleting it for everybody…");
          await files.remove(`${open.id}/${n}`);
          await again(open.file === n ? open.meta.main : open.file);
        }, true],
      ];
      if (P.isMain(n)) options.unshift(["Use as the main file", async () => (await change(asMain(n)), list())]);
      held(b, () => choose(options, b, true));
      return b;
    },
  });
}
/** What the sources' texts tell about their part in the document (roles.js) */
async function learned() {
  const { id, names } = open;
  const read = async (n) => {
    const text = await files.text(`${id}/${n}`);
    return [n, facts(n, text, prose(text))];
  };
  return new Map(await Promise.all(names.filter((n) => /\.(tex|typ|Rnw|Rtex)$/i.test(n)).map(read)));
}
async function again(file) {
  open.names = await P.contents(open.id);
  open.facts = await learned();
  offered = null;
  await live?.scan(open.file);
  await edit(open.names.includes(file) ? file : open.names.find(P.isText));
}

const look = HighlightStyle.define([
  { tag: tags.tagName, color: "var(--accent)" },
  { tag: [tags.keyword, tags.atom], color: "var(--ok)" },
  { tag: tags.heading, fontWeight: "600" },
  { tag: tags.comment, color: "var(--muted)", fontStyle: "italic" },
  { tag: [tags.special(tags.variableName), tags.number, tags.string], color: "var(--warning)" },
  { tag: tags.bracket, color: "var(--muted)" },
  { tag: tags.invalid, color: "var(--error)" },
]);
/** The numbers of the lines around the cursor stand out, whatever the language, as in the desktop app's editor. */
const NEAR = [0, 1, 2].map((n) => new (class extends GutterMarker {
  elementClass = `cm-near${n}`;
})());
const glow = gutterLineClass.compute(["selection", "doc"], ({ doc, selection }) => {
  const at = doc.lineAt(selection.main.head).number;
  const some = [-2, -1, 0, 1, 2].filter((d) => at + d >= 1 && at + d <= doc.lines);
  return RangeSet.of(some.map((d) => NEAR[Math.abs(d)].range(doc.line(at + d).from)));
});
async function edit(name, line) {
  if (name !== open.file || !editor) {
    const text = name ? normal(await files.text(`${open.id}/${name}`)) : "";
    await save();
    const doc = live?.texts.get(name) ?? text;
    open.file = name ?? null;
    open.text = doc;
    editor?.destroy();
    if (name) open.notes.place(name, doc);
    editor = new EditorView({
      parent: $("source"),
      doc,
      extensions: [
        EditorView.domEventHandlers({ keydown: ownKeys }),
        keymap.of([
          { key: "Enter", run: (v) => !P.isTypst(open.file ?? "") && closeEnvironment(v) },
          ...Object.entries({ "Mod-b": "Bold", "Mod-i": "Italic", "Mod-u": "Underline", "Mod-Shift-x": "Strikethrough" }).map(([key, style]) => ({ key, run: () => (guard(styled)(style), true) })),
          { key: "Mod-Shift-f", run: () => (guard(formula)(), true) },
        ]),
        basicSetup,
        P.isTypst(name ?? "") ? [] : autocompletion({ override: [completion(offers)], icons: false }),
        keymap.of([{ key: "Mod-Enter", run: () => (guard(run)(), true) }, indentWithTab]),
        StreamLanguage.define(P.isTypst(name ?? "") ? typst : latex),
        syntaxHighlighting(look),
        glow,
        EditorView.lineWrapping,
        EditorView.contentAttributes.of({ autocapitalize: "off", autocorrect: "off", spellcheck: "true" }),
        EditorView.editable.of(!!name),
        marks,
        EditorView.updateListener.of((u) => {
          if (u.selectionSet || u.docChanged) {
            follow();
            present();
          }
          if (!u.docChanged) return;
          const before = open.text;
          open.text = u.state.doc.toString();
          const op = ot.diff(before, open.text);
          const others = u.transactions.some((t) => t.annotation(remote));
          if (op && !others) live?.localText(open.file, open.text);
          if (op && open.notes.shift(open.file, op, open.text)) setTimeout(notes);
          steps();
          sums();
          clearTimeout(unsaved);
          unsaved = setTimeout(guard(save), 700);
          touched();
        }),
      ],
    });
    shade($("source"), editor.scrollDOM);
  }
  list();
  steps();
  follow();
  present();
  sums();
  notes();
  if (line) {
    if ($("panes").dataset.view === "pdf") view("split");
    const at = editor.state.doc.line(Math.min(line, editor.state.doc.lines)).from;
    editor.dispatch({ selection: { anchor: at }, effects: EditorView.scrollIntoView(at, { y: "center" }) });
    editor.focus();
  }
}
async function save() {
  if (unsaved !== null) {
    clearTimeout(unsaved);
    unsaved = null;
    offered = null;
    await files.write(`${open.id}/${open.file}`, editor.state.doc.toString());
  }
  await live?.flush();
  await open?.notes.flush();
}
let slept = 0;
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    slept = Date.now();
    guard(async () => (await save(), await remember()))(); // the page may not wake up again
    return;
  }
  soon();
  if (live && !live.hosting && Date.now() - slept > 15000) live.link.wake();
  comeBack();
});
addEventListener("online", () => comeBack());

// ── compiling by itself ──
let waiting;
let took = 0; // ms, the last time
const LONGEST = 60_000; // what is half written can make TeX go round in circles
/** Something changed that the PDF does not show yet. */
function touched() {
  open.dirty = true;
  soon();
}
function soon() {
  clearTimeout(waiting);
  if (settings.auto && open?.dirty && !open.stuck) waiting = setTimeout(byItself, Math.min(10_000, Math.max(1500, took * 1.5)));
}
function byItself() {
  if (document.hidden) return; // and again when it is seen
  if (busy || document.querySelector("dialog:modal")) return soon();
  run(true);
}

/** One thing at a time: `do_` begins when nothing else is under way. */
async function alone(do_) {
  while (busy) await busy;
  const work = do_();
  busy = work.catch(() => {}).then(() => (busy = false));
  return work;
}
/** `quiet`: by itself, so that nothing takes the place of what somebody is looking at */
const run = (quiet) => alone(() => {
  $("status").classList.add("busy");
  const none = $("pdf").querySelector("p"); // nothing to look at yet
  const turning = none && cogs();
  if (none) none.replaceWith(turning), turning.append(none);
  return compiled(quiet === true).finally(() => {
    $("status").classList.remove("busy");
    if (turning?.isConnected) turning.replaceWith(none);
  });
});
async function compiled(quiet) {
  if (!open) return;
  const mine = open;
  $("compile").disabled = !quiet;
  if (!quiet) mine.stuck = false;
  const late = quiet && setTimeout(() => (stopTex(TOO_LONG), stopTypst(TOO_LONG)), LONGEST);
  let long; // it says so when it takes long
  const say = (t, colour) => {
    clearTimeout(long);
    if (t === "Compiling…") long = setTimeout(() => open === mine && say("Still compiling…"), 10_000);
    state(t, colour);
    const none = $("pdf").querySelector("p"); // no PDF yet
    if (none) none.textContent = t;
  };
  try {
    await save();
    if (open !== mine) return;
    mine.dirty = false;
    const { id, meta } = mine;
    const sources = [];
    const texts = new Map();
    for (const f of open.names) {
      const contents = await (P.isText(f) ? files.text : files.read)(`${id}/${f}`);
      if (typeof contents === "string") texts.set(f, contents);
      sources.push({ path: f, contents: typeof contents === "string" && /\.(tex|Rnw|Rtex)$/.test(f) ? commentOutTodos(P.commentOutMagic(contents)) : contents, way: files.way(`${id}/${f}`) });
    }
    const start = performance.now();
    const isTypst = P.isTypst(meta.main);
    let code = { sources, found: [], knitted: [] };
    const withR = isTypst ? null : [...texts].find(([f, t]) => hasR(f, t));
    if (withR && mayRun(id) && !live) {
      if (quiet) return; // code may do anything: not as often as this
      Object.assign($("compile"), { textContent: "Stop", disabled: false });
      try {
        code = await knit(sources, meta.main, say);
      } finally {
        Object.assign($("compile"), { textContent: "Compile", disabled: true });
      }
    } else if (withR) {
      const why = live ? "This document contains R code, which does not run while co-working." : "This document contains R code, which was not run. Allow it in the project options.";
      code.found.push({ kind: "warning", text: why, line: null, near: "", file: withR[0] });
      code.sources = sources.map((f) => ({ ...f, path: asTex(f.path) }));
    }
    const { pdf, synctex, log, partly, later, found = issues(log).filter((i) => !partly || i.kind === "error") } = isTypst ? await compileTypst(sources, meta.main, say) : await compile(code.sources, asTex(meta.main), P.asksFor(texts.get(meta.main) ?? "") ?? engine(), say);
    if (open?.id !== id) return;
    // The results moved the lines: only what TeX quotes tells where something is in the source.
    if (code.knitted.length) for (const i of found) if (![...texts].some(([, t]) => i.near && t.split("\n")[i.line - 1]?.includes(i.near))) i.line = null;
    found.unshift(...code.found);
    const errors = found.filter((i) => i.kind === "error").length;
    if (!pdf && !errors) found.unshift({ kind: "error", text: `${isTypst ? "Typst" : "TeX"} made no PDF.`, line: null, near: "" });
    count(found);
    $("issues").replaceChildren(
      ...found.map((i) => {
        const at = i.file || isTypst ? (texts.has(i.file) ? i.file : null) : fileOf(i, texts, meta.main);
        const b = el("button", { textContent: i.text + (at ? ` (${at}${i.line ? `, line ${i.line}` : ""})` : "") });
        if (at) b.onclick = guard(() => edit(at, i.line));
        return el("li", { className: i.kind }, b);
      }),
      ...(found.length ? [] : [el("li", { className: "muted", textContent: "No issues. Isn't that wonderful?" })]),
    );
    took = mine.took = performance.now() - start;
    if (!pdf) {
      if (quiet) return say("Automatic compilation has hit a bump…", "error");
      tab("issues", true);
      return say("Not compiled", "error");
    }
    say(`Compiled in ${((performance.now() - start) / 1000).toFixed(1)} s`, errors ? "warning" : "ok");
    await files.write(`${id}/${P.PDF}`, pdf);
    mine.places = synctex && !code.knitted.length ? parse(synctex) : null;
    await files.write(`${id}/${P.SYNCTEX}`, mine.places ? synctex : ""); // an older one would point to the wrong places
    await draw(pdf);
    placed();
    later?.then(async (written) => {
      if (!written || open !== mine || took !== mine.took) return; // there is another PDF by now
      mine.places = parse(new TextEncoder().encode(written));
      placed();
      await files.write(`${id}/${P.SYNCTEX}`, written);
    }).catch((e) => console.error(e));
  } catch (e) {
    if (quiet) {
      console.error(e.message, e.detail);
      mine.stuck = true; // it would only happen again
      return say(e.message === TOO_LONG ? TOO_LONG : "Automatic compilation has stopped. Press Compile to see why.", "error");
    }
    if (!(e instanceof NotStarted)) {
      say("Not compiled", "error");
      throw e;
    }
    console.error(e.message, e.detail);
    say(`${e.program} failed to launch; the issues tab has more information.`, "error");
    count([{ kind: "error" }]);
    $("issues").replaceChildren(el("li", { className: "error" }, el("button", { textContent: `${e.message} What to do…`, onclick: () => explain(e) })));
    tab("issues", true);
    explain(e);
  } finally {
    clearTimeout(late);
    clearTimeout(long);
    $("compile").disabled = false;
    if (mine.dirty) soon();
  }
}
const TOO_LONG = "This takes long: automatic compilation has stopped until you press Compile.";

// ── other formats ──
/** What Python asks of the rest of the app: a drawing by TeX, and a figure that is a PDF as a picture. */
const tools = {
  tex: (sources, main, engine) => compile(sources, main, engine, () => {}),
  async png(data, page, dpi) {
    const doc = await pdfjs.getDocument({ data: data.slice(), isEvalSupported: false }).promise;
    try {
      const sheet = await doc.getPage(page);
      const one = sheet.getViewport({ scale: 1 });
      const viewport = sheet.getViewport({ scale: Math.min(dpi / 72, Math.sqrt(MOST / (one.width * one.height))) });
      const canvas = el("canvas", { width: Math.ceil(viewport.width), height: Math.ceil(viewport.height) });
      await sheet.render({ canvas, viewport }).promise;
      const made = await new Promise((done) => canvas.toBlob(done, "image/png"));
      if (!made) throw new Error("The picture could not be made.");
      return new Uint8Array(await made.arrayBuffer());
    } finally {
      doc.loadingTask.destroy();
    }
  },
};
const converted = (...what) => alone(() => conversion(...what));
async function conversion(kind, format, name, what) {
  $("compile").disabled = true;
  try {
    await save();
    const { id, meta } = open;
    const all = [{ path: ".opentex/project.json", contents: new TextEncoder().encode(JSON.stringify(meta)) }];
    for (const f of open.names) all.push({ path: f, contents: await files.read(`${id}/${f}`) });
    const made = await convert({ files: all, kind, format, name }, tools, state);
    return open?.id === id ? made : null;
  } catch (e) {
    state(what, "error");
    if (!(e instanceof NotStarted)) throw e;
    console.error(e.message, e.detail);
    explain(e);
    return null;
  } finally {
    $("compile").disabled = false;
  }
}
const without = (lost) => (lost.length ? `, without ${lost.length > 2 ? `${lost.slice(0, -1).join(", ")}, and ${lost.at(-1)}` : lost.join(" and ")}: please look through it.` : ".");

async function exported(format, ending) {
  const title = P.tidy(open.meta.name);
  const made = await converted("export", format, `${title}.${ending}`, "Not exported");
  if (!made) return;
  const several = Object.entries(made.files);
  state(`Exported${without(made.lost)}`, made.lost.length ? "warning" : "ok");
  if (several.length === 1) await share(several[0][0], several[0][1]);
  else await share(`${title}-${format}.zip`, zipSync(made.files)); // a document and its pictures, or one file for each formula
}
function exportAs() {
  const list = ([title, all]) => [
    el("h2", { textContent: title }),
    el("ul", { className: "commands two" }, ...all.map(([format, ending, name]) => el("li", {}, el("button", { type: "button", textContent: name, onclick: () => ($("panel").close(), guard(exported)(format, ending)) })))),
  ];
  panel("Export as…", ...Object.entries(EXPORTS).flatMap(list), el("p", { className: "muted", textContent: "Text, tables, formulas, pictures, and citations come along; the look of the pages does not." }));
}

async function translated(format) {
  const old = open.meta.main;
  const made = await converted("translate", format, "", "Not translated");
  if (!made) return;
  for (const [path, data] of Object.entries(made.files)) if (!path.startsWith(".opentex/")) await files.write(`${open.id}/${path}`, data);
  await change({ main: made.main, format, translations: made.translations });
  $("panel").close();
  await again(made.main);
  await run();
  state(`${made.translated ? `Translated into ${made.main}${without(made.lost)}` : `Back in ${made.main}.`} ${old} is unchanged.`, made.lost.length ? "warning" : "ok");
}

// ── undo and redo ──
function steps() {
  $("undo").disabled = !editor || !undoDepth(editor.state);
  $("redo").disabled = !editor || !redoDepth(editor.state);
}
const step = (way) => editor && way(editor);

// ── the cursor's place in the PDF ──
let following;
function follow() {
  clearTimeout(following);
  following = setTimeout(showPlace, 120, true);
}
/** It is known anew where the source is in the PDF. */
function placed() {
  follow();
  if ($("tabs").dataset.on === "outline") contentsList();
}
/** `go`: scroll to it, if it is out of sight */
function showPlace(go) {
  const pane = $("pdf");
  const line = settings.follow && open?.places && open.file && pane.clientWidth ? find(open.places, asTex(open.file), editor.state.doc.lineAt(editor.state.selection.main.head).number) : [];
  const sheets = pane.querySelectorAll("canvas");
  const all = line.filter((at) => sheets[at.page - 1]).map(({ page, x, y, width, height }) => {
    const sheet = sheets[page - 1];
    const k = sheet.offsetWidth / sheet.points;
    return { page, left: sheet.offsetLeft + x * k - 4, top: sheet.offsetTop + y * k - 3, width: width * k + 8, height: Math.max(height * k, 8) + 6 };
  });
  if (!all.length) return $("here")?.remove();
  all.forEach((a, k) => { // no stripes between the lines of a paragraph
    const next = all[k + 1];
    if (next?.page === a.page && next.top > a.top + a.height && next.top < a.top + 2 * a.height) a.height = next.top - a.top;
  });
  const mark = $("here") ?? pane.appendChild(el("div", { id: "here" }));
  mark.replaceChildren(...all.map((a) => {
    const part = el("i");
    for (const side of ["left", "top", "width", "height"]) part.style[side] = `${a[side]}px`;
    return part;
  }));
  const { top } = all[0];
  if (!go) return;
  if (top < pane.scrollTop + 20 || top > pane.scrollTop + pane.clientHeight - 60) pane.scrollTo({ top: top - pane.clientHeight / 3, behavior: "smooth" });
}

/** And back: from two taps on the PDF to the source of what is there */
async function pointed(x, y) {
  const pages = [...$("pdf").querySelectorAll("canvas")];
  const n = pages.findIndex((c) => ((r) => x >= r.left && x <= r.right && y >= r.top && y <= r.bottom)(c.getBoundingClientRect()));
  if (n < 0) return;
  if (!open.places) return state("Compile once to get from the PDF to the source.");
  const r = pages[n].getBoundingClientRect();
  const k = pages[n].points / r.width;
  const own = new Map(open.names.map((f) => [asTex(f), f]));
  const at = sourceOf(open.places, n + 1, (x - r.left) * k, (y - r.top) * k, [...own.keys()]);
  if (at) await edit(own.get(at.file), at.line);
  else state("This place has no line in your files.");
}

// ── completion ──
let offered = null; // the project's labels, sources, and so on, until something is saved
const offers = () => (offered ??= (async () => {
  const { id, names, file, text } = open;
  const texts = await Promise.all(names.filter((n) => /\.(tex|sty|cls|bib)$/i.test(n)).map(async (n) => [n, n === file ? text : await files.text(`${id}/${n}`)]));
  return index(names, texts);
})().catch(() => index([], [])));

// ── formulas and macros ──
const isTeX = () => !!open.file && !P.isTypst(open.file);
async function formula() {
  if ($("formula").open) return $("formula-keys").focus();
  if (!open.file) return;
  const typst = !isTeX();
  const { formulaAt, tryParse, whole, wrap } = typst ? TypstFormulas : TeXFormulas;
  const text = editor.state.doc.toString();
  const { from, to, head } = editor.state.selection.main;
  const found = formulaAt(text, head);
  const chosen = found ? "" : text.slice(from, to).trim();
  const made = await openFormula({ found, text: found ? found.body.trim() : /\n\s*\n/.test(chosen) || chosen.length > 5000 || !tryParse(chosen) ? "" : chosen, kind: found?.kind ?? "inline", typst });
  if (!open) return; // it floated, and the project was closed
  if (!made) return editor.focus();
  if (!open.file || typst === isTeX()) return state(`The formula was not inserted: this file is not ${typst ? "Typst" : "LaTeX"}.`, "warning");
  // Others may have written in the meantime.
  const now = editor.state.doc.toString();
  const main = editor.state.selection.main;
  const same = found && formulaAt(now, main.head);
  const there = same && same.kind === found.kind && same.body === found.body;
  let [a, b] = there ? [same.start, same.end] : [main.from, main.to];
  let insert;
  if (there && made.kind === found.kind) {
    [a, b] = same.inner;
    insert = /^\s*/.exec(found.body)[0] + whole(made.tex) + (found.body.trim() ? /\s*$/.exec(found.body)[0] : "");
  } else {
    insert = wrap(made.tex, made.kind);
    const line = editor.state.doc.lineAt(a);
    if (made.kind !== "inline") insert = (now.slice(line.from, a).trim() ? "\n" : "") + insert + (now.slice(b, editor.state.doc.lineAt(b).to).trim() ? "\n" : "");
  }
  editor.dispatch({ changes: { from: a, to: b, insert }, selection: { anchor: a + insert.length }, scrollIntoView: true, userEvent: "input" });
  editor.focus();
  await needs(made.packages);
}
// ── figures, tables, and ornaments ──
const PICTURE = /\.(png|jpe?g|gif|webp|svg|pdf|eps)$/i;
const TYPES = { png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", gif: "image/gif", webp: "image/webp", svg: "image/svg+xml" };
async function wizard() {
  if (!open.file || !(isTeX() || P.isTypst(open.file))) return;
  const { id, file } = open;
  const shown = new Map(); // pictures: name → an address
  const there = () => open?.id === id && open.file === file;
  const text = () => editor.state.doc.toString();
  /** Only what is different, so that the cursor and the others' work stay where they are */
  const apply = async (now, packages = [], imports = []) => {
    if (!there()) return;
    const old = text();
    let a = 0;
    while (a < old.length && old[a] === now[a]) a++;
    let b = 0;
    while (b < Math.min(old.length, now.length) - a && old.at(-1 - b) === now.at(-1 - b)) b++;
    if (old !== now) editor.dispatch({ changes: { from: a, to: old.length - b, insert: now.slice(a, now.length - b) }, userEvent: "input" });
    const missing = imports.filter((line) => !text().includes(line.split(":")[0]));
    if (missing.length) editor.dispatch({ changes: { from: 0, insert: missing.join("") }, userEvent: "input" });
    if (!imports.length) await needs(packages);
  };
  const write = async (name, data) => {
    await files.write(`${id}/${name}`, data);
    if (!open.names.includes(name)) await again(file);
  };
  await openAssets({
    typst: P.isTypst(file),
    text,
    caret: () => editor.state.selection.main.head,
    apply,
    write: (name, data) => (open.names.includes(name) ? undefined : write(name, data)),
    pictures: () => open.names.filter((n) => PICTURE.test(n) && !(open.pdf && n === open.meta.main.replace(/\.\w+$/, ".pdf"))),
    show: (line) => {
      const { from } = editor.state.doc.line(Math.min(line, editor.state.doc.lines));
      editor.dispatch({ selection: { anchor: from }, effects: EditorView.scrollIntoView(from, { y: "center" }) });
    },
    insert: async (code, inLine, head) => {
      const line = editor.state.doc.lineAt(head);
      const at = inLine ? head : line.to;
      const insert = inLine ? code : `${line.text.trim() ? "\n" : ""}${code}\n`;
      editor.dispatch({ changes: { from: at, insert }, userEvent: "input" });
      return [...text().slice(0, at + insert.indexOf(code) + 1)].length;
    },
    add: async () => {
      const f = await pickPicture();
      if (!f) return null;
      const [, stem, end] = /^(.*?)(\.\w+)?$/.exec(f.name);
      const clean = stem.replace(/[\s#%&{}\\~$^_/]+/g, "-").replace(/^-+|-+$/g, "") || "picture";
      let name = `figures/${clean}${(end ?? ".png").toLowerCase()}`;
      for (let n = 2; open.names.includes(name); n++) name = `figures/${clean}-${n}${(end ?? ".png").toLowerCase()}`;
      await write(name, f.data);
      return name;
    },
    picture: async (name) => {
      const found = [name, ...["png", "jpg", "jpeg", "svg"].map((e) => `${name}.${e}`)].find((n) => open.names.includes(n));
      const type = TYPES[found?.split(".").pop().toLowerCase()];
      if (!type) return null;
      if (!shown.has(found)) shown.set(found, URL.createObjectURL(new Blob([await files.read(`${id}/${found}`)], { type })));
      return shown.get(found);
    },
  });
  $("assets").addEventListener("close", () => (shown.forEach((u) => URL.revokeObjectURL(u)), editor.focus()), { once: true });
}
/** Have the document load what it needs now. */
async function needs(names) {
  if (!names.length) return;
  await save();
  const texts = new Map();
  for (const f of open.names) if (/\.(tex|sty|cls|[rs]nw|rtex)$/i.test(f)) texts.set(f, f === open.file ? open.text : normal(await files.text(`${open.id}/${f}`)));
  const missing = names.filter((n) => lacks([...texts.values()], n));
  if (!missing.length) return;
  const file = [open.meta.main, ...texts.keys()].find((f) => preambleEnd(texts.get(f) ?? "") >= 0);
  if (!file) return state(`Needs in the preamble: ${missing.join(", ")}`, "warning");
  const insert = missing.map((n) => `${load(n)}\n`).join("");
  const at = preambleEnd(texts.get(file));
  if (file === open.file) editor.dispatch({ changes: { from: at, insert }, userEvent: "input" });
  else {
    await files.write(`${open.id}/${file}`, texts.get(file).slice(0, at) + insert + texts.get(file).slice(at));
    await live?.scan(open.file);
    touched();
  }
  state(`Added to ${file}: ${missing.map(load).join(", ")}`);
}
async function styled(style) {
  if (!open.file) return;
  surround(editor, ...AROUND[isTeX() ? "latex" : "typst"][style]);
  if (style === "Strikethrough" && isTeX()) await needs(["ulem"]);
}
/** A combination of keys, as it is kept and shown; "" for a key alone */
const combination = (e) => {
  const key = e.code?.replace(/^(Key|Digit)/, "") ?? "";
  if (!(e.ctrlKey || e.metaKey || e.altKey) || /^(Control|Meta|Alt|Shift|OS)/.test(key) || !key) return "";
  return [e.metaKey && "Cmd", e.ctrlKey && "Ctrl", e.altKey && "Alt", e.shiftKey && "Shift", key].filter(Boolean).join("+");
};
function ownKeys(e, v) {
  const keys = combination(e);
  const own = keys && settings.macros.find((m) => m.keys === keys);
  if (own) surround(v, own.before, own.after);
  return !!own;
}
function macros() {
  const button = (name, about, do_, more) => el("li", {}, el("button", { type: "button", onclick: () => ($("panel").close(), guard(do_)()) }, name, ...(about ? [el("small", { textContent: about })] : [])), ...(more ? [more] : []));
  const styles = AROUND[isTeX() ? "latex" : "typst"];
  panel(
    "Macros",
    el("h2", { textContent: "Text styles" }),
    el("ul", { className: "commands two" }, ...Object.entries(styles).map(([name, [a, b]]) => button(name, `${a}…${b}`, () => styled(name)))),
    el("h2", { textContent: "Your macros" }),
    el("ul", { className: "commands" }, ...settings.macros.map((m) => button(m.name, `${m.before}…${m.after}${m.keys ? `  ·  ${m.keys}` : ""}`, () => surround(editor, m.before, m.after), el("button", { type: "button", className: "change", textContent: "Change", onclick: () => macro(m) })))),
    el("div", { className: "row" }, el("button", { type: "button", textContent: "Add a custom macro", onclick: () => macro() })),
    el("p", { className: "muted", textContent: "They go around what is selected, or around the cursor." }),
  );
}
function macro(old) {
  const field = (value, label) => el("input", { value: value ?? "", ariaLabel: label, autocomplete: "off", autocapitalize: "off", spellcheck: false });
  const [name, before, after, keys] = [field(old?.name, "Name"), field(old?.before, "Before the selection"), field(old?.after, "After the selection"), field(old?.keys, "Shortcut")];
  keys.readOnly = true;
  keys.placeholder = "Press the keys";
  keys.onkeydown = (e) => {
    if (["Tab", "Escape"].includes(e.key)) return;
    e.preventDefault();
    if (e.key === "Backspace") keys.value = "";
    else keys.value = combination(e) || keys.value;
  };
  const others = settings.macros.filter((m) => m !== old);
  const keep = (all) => (set({ macros: all }), macros());
  const yes = el("button", { type: "button", className: "primary", textContent: old ? "Save" : "Add" });
  const said = el("small");
  yes.onclick = () => {
    const made = { name: name.value.trim(), before: before.value, after: after.value, keys: keys.value };
    const taken = made.keys && others.find((m) => m.keys === made.keys);
    if (!made.name) said.textContent = "It needs a name.";
    else if (!made.before && !made.after) said.textContent = "Write what goes before the selection, after it, or both.";
    else if (others.some((m) => m.name === made.name)) said.textContent = `There is a macro called ${made.name} already.`;
    else if (taken) said.textContent = `${made.keys} is the shortcut of ${taken.name} already.`;
    else keep(old ? settings.macros.map((m) => (m === old ? made : m)) : [...settings.macros, made]);
  };
  panel(
    old ? "Change a custom macro" : "Add a custom macro",
    row("Name", "", name), row("Before the selection", "Such as \\textcolor{red}{", before), row("After the selection", "Such as }", after),
    row("Shortcut", "Optional, for a keyboard", keys), said,
    el("div", { className: "row" }, ...(old ? [el("button", { type: "button", className: "danger", textContent: "Remove", onclick: () => keep(others) })] : []), el("button", { type: "button", textContent: "Back", onclick: macros }), yes),
  );
}

// ── the PDF ──
let drawing = 0;
let shown = null; // the open document of pdf.js
async function draw(data) {
  const mine = ++drawing;
  const before = open.pdf;
  open.pdf = data;
  if (!before) list(); // it is one of the files now
  const base = new URL(".", location.href).href;
  const doc = await pdfjs.getDocument({ data: data.slice(), standardFontDataUrl: `${base}standard_fonts/`, cMapUrl: `${base}cmaps/`, cMapPacked: true, isEvalSupported: false }).promise;
  const pane = $("pdf");
  const { scrollTop: top, scrollLeft: left } = pane;
  const pages = [];
  for (let n = 1; n <= doc.numPages; n++) {
    const page = await doc.getPage(n);
    const v = page.getViewport({ scale: 1 });
    const c = el("canvas");
    c.points = v.width;
    c.shape = v.height / v.width;
    c.page = page;
    pages.push(c);
  }
  if (mine !== drawing) return doc.loadingTask.destroy();
  // What was there stays in sight until the new picture is drawn.
  [...pane.querySelectorAll("canvas")].forEach((old, i) => {
    old.job?.cancel();
    if (!old.width || !old.drawn || pages[i]?.shape !== old.shape) return;
    [pages[i].width, pages[i].height] = [old.width, old.height];
    pages[i].getContext("2d").drawImage(old, 0, 0);
    old.width = old.height = 0;
  });
  pane.replaceChildren(...pages);
  shown?.loadingTask.destroy();
  shown = doc;
  zoom.fit = breadth();
  zoom.lay();
  [pane.scrollTop, pane.scrollLeft] = [top, left];
  zoom.mark();
  // Only the pages in sight are drawn: a long thesis would not fit into a tablet's memory.
  sight?.disconnect();
  sight = new IntersectionObserver(
    (seen) => {
      for (const { target: c, isIntersecting } of seen) {
        c.seen = isIntersecting;
        if (isIntersecting) paint(c);
        else if (pane.clientWidth) { // or else it only waits behind the source
          c.job?.cancel();
          c.job = c.drawn = null;
          c.width = c.height = 0;
        }
      }
    },
    { root: pane, rootMargin: "600px" },
  );
  pages.forEach((c) => sight.observe(c));
  follow();
}
let sight;
const MOST = 12e6; // pixels of one page: WebKit draws nothing on a canvas of more than 16 million
/** Draw a page as sharply as its size asks for. What it shows stays until the new picture is there. */
async function paint(c) {
  const wide = c.offsetWidth * Math.min(devicePixelRatio, 2);
  const scale = Math.min(wide / c.points, Math.sqrt(MOST / c.shape) / c.points);
  if (!scale || c.drawn === scale) return;
  c.job?.cancel();
  c.drawn = scale;
  const viewport = c.page.getViewport({ scale });
  const fresh = el("canvas", { width: viewport.width, height: viewport.height });
  const job = (c.job = c.page.render({ canvas: fresh, viewport }));
  try {
    await job.promise;
    if (c.job !== job) return;
    c.width = fresh.width;
    c.height = fresh.height;
    c.getContext("2d").drawImage(fresh, 0, 0);
  } catch {
    // cancelled: it left the window, or has another size by now
  } finally {
    fresh.width = fresh.height = 0; // WebKit frees the memory late otherwise
  }
}
const zoom = pinchable($("pdf"), $("paper"), () => {
  showPlace();
  for (const c of $("pdf").querySelectorAll("canvas")) if (c.seen) paint(c);
}, (x, y) => open && guard(pointed)(x, y));
shade($("paper"), $("pdf"));
const breadth = () => Math.max(200, $("pdf").clientWidth - 32);
addEventListener("resize", () => open?.pdf && $("pdf").clientWidth && (zoom.refit(breadth()), showPlace()));

/** The panes move to their new places, where the web engine can do that. `change` has to change the page at once. */
let gliding;
function glide(change) {
  if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) return change();
  const all = document.documentElement.classList;
  all.add("gliding");
  const mine = (gliding = document.startViewTransition(change));
  mine.ready.catch(() => {}); // another one has begun
  mine.finished.catch(() => {}).then(() => mine === gliding && all.remove("gliding"));
}
function view(which) {
  zoom.mark();
  $("panes").dataset.view = which;
  $("view").style.setProperty("--at", ["source", "split", "pdf"].indexOf(which));
  for (const b of $("view").children) b.classList.toggle("on", b.dataset.view === which);
  dispatchEvent(new Event("resize"));
}

// ── the buttons under the nine dots, as in the desktop app's toolbar ──
function more() {
  const tile = (icon, title, about, do_, set = {}) => {
    const b = el("button", { type: "button", onclick: () => ($("more").close(), guard(do_)()), ...set }, el("b", { textContent: title }), el("span", { textContent: about }));
    b.style.setProperty("--i", `url(icons/${icon}.svg)`);
    return b;
  };
  $("more-items").replaceChildren(
    tile("follow", "Follow cursor", settings.follow ? "On: the PDF shows where you write" : "Show in the PDF where you write", toggleFollow, { className: settings.follow ? "wide on" : "wide", ariaPressed: String(settings.follow) }),
    tile("clock", "Versions", "Save this state, or go back to an earlier one", history),
    tile("sliders", "Project options", P.isTypst(open.meta.main) ? "Name, format, and main file" : "Name, format, and TeX engine", options),
    tile("sparkles", "AI assistant", "Only in the desktop app so far", () => {}, { disabled: true }),
    tile("sigma", "Formula editor", "Build a formula, or change the one at the cursor", formula, { disabled: !open.file }),
    tile("assets", "Asset wizard", "Figures, tables, and ornaments", wizard, { disabled: !open.file }),
    tile("macros", "Macros", "Text styles, and your own", macros, { disabled: !open.file }),
    tile("command", "Commands", "Find anything the app can do", commands),
    tile("tools", "Settings", "Text size, appearance, and updates", preferences),
    tile("compass", "Walkthrough", "What is where, step by step", walkthrough),
    tile("warning", "Report a problem", "With what helps to find it", report),
    tile("info", "About OpenTeX", `Version ${VERSION}`, about),
  );
  document.body.style.setProperty("--top", `${$("nine").getBoundingClientRect().bottom}px`);
  $("more").showModal();
}
$("more").onclick = (e) => void (e.target === $("more") && $("more").close()); // void: a handler that returns false undoes the tap, on a checkbox too
$("nine").onclick = more;
$("sigma").onclick = guard(formula);
$("wizard").onclick = guard(wizard);

function panel(title, ...content) {
  $("panel-title").textContent = title;
  $("panel-body").replaceChildren(...content);
  if (!$("panel").open) $("panel").showModal();
}
barred($("panel-body"));
$("panel-close").onclick = () => $("panel").close();
$("panel").onclick = (e) => void (e.target === $("panel") && $("panel").close()); // void: a handler that returns false undoes the tap, on a checkbox too
const row = (title, about, control) => el("label", {}, el("span", {}, title, ...(about ? [el("small", { textContent: about })] : [])), control);
const select = (options, value, onchange) => {
  const s = el("select", { onchange: () => guard(onchange)(s.value) }, ...options.map(([v, t]) => el("option", { value: v, textContent: t })));
  s.value = value;
  return s;
};

function toggleFollow() {
  set({ follow: !settings.follow });
  if (settings.follow && $("panes").dataset.view === "source") view("split");
  if (settings.follow && !open.places) state("Compile once to see your place in the PDF.");
  follow();
}

async function history() {
  await save();
  const { id } = open;
  const label = el("input", { placeholder: "Label (optional)", ariaLabel: "Label", autocomplete: "off" });
  const keep = el("button", { type: "button", className: "primary", textContent: "Save version" });
  keep.onclick = guard(async () => (await saveVersion(id, label.value), history()));
  const all = await versions(id);
  const entries = all.map((v) => {
    const back = el("button", { type: "button", textContent: "Restore" });
    back.onclick = guard(async () => {
      if (!(await ask("Go back to this version? What you have now is saved as a version first.", undefined, "Restore"))) return;
      await save();
      await restore(id, v);
      $("panel").close();
      const file = open.file;
      if (live) await live.scan(); // tells the others, too
      open.file = null; // its text has changed
      await again(file);
      state("Version restored");
    });
    const when = new Date(v.created * 1000).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
    return el("li", {}, el("div", {}, v.label || when, ...(v.label ? [el("small", { textContent: when })] : [])), back);
  });
  panel("Versions", label, el("div", { className: "row" }, keep), all.length ? el("ul", {}, ...entries) : el("small", { textContent: "No versions yet. The desktop app shows those you save here, too." }));
}

const change = async (changes) => {
  await P.remember(open.id, (open.meta = { ...open.meta, ...changes }));
  if (live?.hosting) live.tellOptions({ main: open.meta.main, engine: engine(), format: open.meta.format, bib_tool: open.meta.bib_tool });
  $("title").textContent = open.meta.name;
  list();
};
/** A file as the main one; the format follows it, as in the desktop app. */
const asMain = (main) => ({ main, format: P.isTypst(main) ? "typst" : P.isTypst(open.meta.main) ? "latex" : (open.meta.format ?? "latex") });
const ENGINES = { pdflatex: "pdfLaTeX", xelatex: "XeLaTeX", lualatex: "LuaLaTeX" };
/** The open project's; what a tablet does not have becomes pdfLaTeX. */
const engine = () => (open.meta.engine in ENGINES ? open.meta.engine : "pdflatex");
function options() {
  const name = el("input", { value: open.meta.name, autocomplete: "off" });
  name.onchange = guard(async () => (name.value.trim() ? change({ name: name.value.trim() }) : (name.value = open.meta.name)));
  const code = el("input", { type: "checkbox", checked: mayRun(open.id) && !live, disabled: !!live });
  code.onchange = () => allow(open.id, code.checked);
  const mains = open.names.filter(P.isMain);
  panel(
    "Project options",
    row("Name", "", name),
    row("Document format", "Another one is written to a new file. Yours stays as it is.", select([["latex", "LaTeX"], ["typst", "Typst"]], P.isTypst(open.meta.main) ? "typst" : "latex", async (format) => {
      try {
        await translated(format);
      } finally {
        if ($("panel").open) options(); // it shows the format that did not come about
      }
    })),
    row("Main file", "Where the document begins", select(mains.map((n) => [n, n]), open.meta.main, async (main) => (await change(asMain(main)), options()))),
    ...(P.isTypst(open.meta.main) ? [] : [row("TeX engine", "pdfLaTeX suits most documents. The others can use fonts of any script.", select(Object.entries(ENGINES), engine(), (engine) => change({ engine }))),
      row("Compile embedded R code?", live ? "Off while co-working." : "Runs the code of this document on the tablet, by knitr. Allow it only if you trust the document: the code can use the internet.", code)]),
  );
}

function commands() {
  const all = [
    ["Compile", run],
    ["Undo", () => step(undo)],
    ["Redo", () => step(redo)],
    ["Find and replace", () => openSearchPanel(editor)],
    ["Go to line", () => gotoLine(editor)],
    ["Complete what I am writing", () => (editor.focus(), startCompletion(editor))],
    ["Formula editor", formula],
    ["Asset wizard", wizard],
    ["Macros", macros],
    ...Object.keys(AROUND.latex).map((s) => [s, () => styled(s)]),
    ...settings.macros.map((m) => [m.name, () => surround(editor, m.before, m.after)]),
    ["Compile automatically, or stop that", () => (automatic(!settings.auto), state(settings.auto ? "Automatic compilation is active" : "Automatic compilation is off"))],
    ["Source only", () => view("source")],
    ["Source and PDF", () => view("split")],
    ["PDF only", () => view("pdf")],
    ["Show or hide the sidebar", () => $("side").click()],
    ["Files", () => tab("files", true)],
    ["Outline", () => tab("outline", true)],
    ["Issues", () => tab("issues", true)],
    ["Co-working", () => tab("people", true)],
    ["Comments and chat", () => tab("notes", true)],
    ["Comment on selection", comment],
    ["Follow the cursor in the PDF", toggleFollow],
    ["New file", () => $("add").click()],
    ["Save version", async () => (await save(), saveVersion(open.id), state("Version saved"))],
    ["Versions", history],
    ["Share", () => $("share").click()],
    ["Export as…", exportAs],
    ["Project options", options],
    ["Settings", preferences],
    ["Guided walkthrough", walkthrough],
    ["Report a problem", report],
    ["About OpenTeX", about],
    ["All projects", home],
  ];
  const field = el("input", { type: "search", placeholder: "Search commands", ariaLabel: "Search commands", autocomplete: "off" });
  const found = el("ul", { className: "commands" });
  const show = () => {
    const words = field.value.toLowerCase().split(/\s+/).filter(Boolean);
    found.replaceChildren(...all.filter(([t]) => words.every((w) => t.toLowerCase().includes(w))).map(([t, do_]) => el("li", {}, el("button", { type: "button", textContent: t, onclick: () => ($("panel").close(), guard(do_)()) }))));
  };
  field.oninput = show;
  field.onkeydown = (e) => e.key === "Enter" && found.querySelector("button")?.click();
  show();
  panel("Commands", field, found);
  field.focus();
}

/** As in the desktop app: AboutDialog in gui/dialogs.py. */
function about() {
  const link = (text, url) => el("a", { href: url, textContent: text, onclick: (e) => (e.preventDefault(), guard(visit)(url)) });
  const p = (...content) => el("p", {}, ...content);
  panel(
    "About OpenTeX",
    el("div", { className: "about" },
      el("div", { className: "logo", role: "img", ariaLabel: "OpenTeX" }),
      el("small", { textContent: `Version ${VERSION} (${COMMIT})` }),
      p("OpenTeX is a local-first, free and open-source, co-working-capable LaTeX, Typst, and TeXmacs studio for Linux, BSD, macOS, Windows, iPadOS, and Android, with support available for select legacy systems and multiple typesetting paradigms, distributions, and languages."),
      p("Licensed under the GNU Affero General Public License v3.0", el("br"), "by Anton-August Macklin"),
      el("hr"),
      p("Thank you for making use of our app! We want to make powerful typesetting as accessible and easy to approach as possible. If you don’t have experience contributing to open-source projects, feel free to send recommendations ", link("here", FEEDBACK), "!"),
      p("Visit and/or contribute to source at ", link(REPOSITORY, REPOSITORY), ", or help us achieve more natural and diverse translations on ", link("Weblate", WEBLATE), "!")),
  );
}

addEventListener("error", (e) => R.note(e.error ?? e.message));
addEventListener("unhandledrejection", (e) => R.note(e.reason));
async function report() {
  const names = [settings.name, ...(await P.projects?.().catch(() => []) ?? []).map((p) => p.id ?? p.name), open?.meta.name, open?.id, ...(open?.names ?? []).map((n) => n.replace(/\.[^./]+$/, "")).filter((n) => !/^(main|references|formatting|bibliography)$/.test(n))];
  const memory = navigator.deviceMemory ? `${navigator.deviceMemory} GB or more` : "";
  const details = [
    R.list("System", { OpenTeX: `${VERSION} (${COMMIT}), ${WEB ? "web" : "app"}`, Browser: navigator.userAgent, Screen: `${innerWidth} × ${innerHeight}, scale ${devicePixelRatio}`, Memory: memory, Language: navigator.language, Online: String(navigator.onLine) }),
    open ? R.list("Project", { Format: open.meta.format ?? "latex", Engine: engine(), Files: R.kinds(open.names), "Co-working": live ? (live.hosting ? "hosting" : "guest") : "no" }) : "",
    R.errors() ? `### Errors\n\`\`\`\n${R.errors()}\n\`\`\`\n` : "",
  ].filter(Boolean).join("\n");
  const area = (rows, set) => Object.assign(el("textarea", { rows, autocapitalize: "sentences", ...set }));
  const title = el("input", { placeholder: "In a few words: what does not work?", ariaLabel: "Title", maxLength: 160, autocomplete: "off" });
  const said = area(5, { placeholder: "What did you do, what happened, and what did you expect?", ariaLabel: "What happened" });
  const more = area(9, { value: R.scrub(details, names), ariaLabel: "Details that help", className: "source", spellcheck: false });
  const text = () => `### What happened\n${said.value.trim() || "…"}\n\n${more.value.trim()}\n`;
  const keep = el("button", { type: "button", textContent: "Copy" });
  keep.onclick = () => (copy(text()) ? state("Copied", "ok") : 0, (keep.textContent = "Copied"), setTimeout(() => (keep.textContent = "Copy"), 1600));
  const send = el("button", { type: "button", className: "primary", textContent: "Continue on GitHub" });
  send.onclick = guard(async () => {
    const [page, whole] = R.address(title.value.trim(), text());
    if (!whole && copy(text())) keep.textContent = "Copied: paste it there";
    await visit(page);
  });
  const note = (t) => el("small", { className: "muted", textContent: t });
  panel("Report a problem", el("div", { className: "report" },
    note("Nothing is sent until you do it. The report then opens on GitHub, where you can send it with a GitHub account. Everyone can read it there."),
    title, said, note("Details that help. Names, addresses, and invitations are taken out. Read it through: you can change or delete anything."), more,
    el("div", { className: "row" }, keep, send)));
}

function automatic(auto) {
  set({ auto });
  if (open && auto) open.stuck = false;
  soon();
}
/** The accent's button, which opens bins of colours of one lightness. Scrolling, dragging, and the chevrons go to a lighter or darker one. */
function accent() {
  const own = () => getComputedStyle(document.documentElement).getPropertyValue("--accent").trim();
  const dot = el("i", { className: "dot" });
  const name = el("span");
  const b = el("button", { type: "button", className: "accent" }, dot, name);
  const tell = () => (name.textContent = settings.accent || "OpenTeX's own");
  tell();
  b.onclick = () => {
    let [level, row, col] = nearest(settings.accent || own());
    let at = settings.accent ? level : -1;
    const told = el("small");
    const chevron = (up) => el("button", { type: "button", className: up ? "chevron up" : "chevron", ariaLabel: up ? "Lighter" : "Darker", onclick: () => go(up ? 1 : -1) });
    const [up, down] = [chevron(true), chevron(false)];
    const bins = [...CHROMAS.keys(), CHROMAS.length].flatMap((r) => (r === CHROMAS.length ? [0] : [...HUES.keys()]).map((c) => {
      const bin = el("button", { type: "button", className: r === CHROMAS.length ? "gray" : "" });
      bin.onclick = () => {
        if (moved) return;
        [at, row, col] = [level, r, c];
        setAccent(toHex(LEVELS[level], CHROMAS[r] ?? 0, HUES[c]));
        draw();
      };
      return { bin, r, c };
    }));
    const draw = () => {
      for (const { bin, r, c } of bins) {
        const there = exists(LEVELS[level], CHROMAS[r] ?? 0, HUES[c]);
        const colour = there ? toHex(LEVELS[level], CHROMAS[r] ?? 0, HUES[c]) : "";
        bin.disabled = !there;
        bin.style.background = colour;
        bin.ariaLabel = colour;
        bin.classList.toggle("on", there && level === at && r === row && c === col);
      }
      [up.disabled, down.disabled] = [level === LEVELS.length - 1, level === 0];
      told.textContent = `Lightness: ${Math.round(100 * LEVELS[level])} %${settings.accent ? ` • ${settings.accent}` : ""}`;
      tell();
    };
    const go = (by) => {
      level = Math.min(LEVELS.length - 1, Math.max(0, level + by));
      draw();
    };
    const grid = el("div", { className: "bins" }, ...bins.map((x) => x.bin));
    let turned = 0;
    const turn = (by, step) => {
      turned += by;
      const steps = Math.trunc(turned / step);
      turned -= steps * step;
      if (steps) go(steps);
      return steps;
    };
    grid.addEventListener("wheel", (e) => (e.preventDefault(), turn(-e.deltaY, 60)), { passive: false });
    let from = null;
    let moved = false;
    grid.onpointerdown = (e) => ([from, moved, turned] = [e.clientY, false, 0]);
    grid.onpointermove = (e) => {
      if (from === null || !e.buttons) return;
      if (turn(from - e.clientY, 28)) moved = true;
      from = e.clientY;
    };
    grid.onpointerup = grid.onpointercancel = () => (from = null);
    const reset = el("button", { type: "button", className: "own", textContent: "OpenTeX's own", onclick: () => (setAccent(""), $("menu").close(), tell()) });
    draw();
    choose([], b, "below", el("div", { className: "accents" }, up, grid, down, el("footer", {}, told, reset)));
  };
  return b;
}
function preferences() {
  const auto = el("input", { type: "checkbox", checked: settings.auto });
  auto.onchange = () => automatic(auto.checked);
  const updates = el("input", { type: "checkbox", checked: settings.updates });
  updates.onchange = () => (set({ updates: updates.checked }), guard(lookForUpdate)());
  const shades = el("input", { type: "checkbox", checked: settings.shades });
  shades.onchange = () => set({ shades: shades.checked });
  panel(
    "Settings",
    row("Text size", "In the source", select([12, 13, 14, 15, 16, 18, 20, 24].map((n) => [n, `${n} pt`]), settings.size, (size) => (set({ size: Number(size) }), editor?.requestMeasure()))),
    row("Appearance", "", select([["system", "As the tablet"], ["light", "Light"], ["dark", "Dark"]], settings.look, (look) => set({ look }))),
    row("Accent colour", "Of buttons and chosen things. The picture while OpenTeX starts goes with it.", accent()),
    row("Shadows", "Show where the source and the PDF go on above and below.", shades),
    row("Compile automatically", "A moment after you stop writing. Documents whose code may run wait for you to press Compile.", auto),
    ...(WEB ? [] : [row("Look for updates", "Asks GitHub when the app starts. Nothing about you or your projects is sent.", updates)]),
    el("small", { textContent: `OpenTeX ${VERSION}` }),
  );
}

async function lookForUpdate() {
  if (WEB) return; // it renews itself: see `stay`
  const version = settings.updates ? await newer() : null;
  $("update").hidden = !version;
  $("update").textContent = `OpenTeX ${version} is available`;
}

// ── the bar at the bottom ──
function state(text, kind) {
  $("status").textContent = text;
  $("status").style.setProperty("--state", kind ? `var(--${kind})` : "");
}
function count(found) {
  for (const [id, kind] of [["errors", "error"], ["warnings", "warning"]]) {
    const n = found.filter((i) => i.kind === kind).length;
    $(id).textContent = n;
    $(id).classList.toggle("some", n > 0);
  }
}
$("errors").onclick = $("warnings").onclick = () => tab("issues", true);
let summing;
const counted = new Map(); // path → { stamp, n: [lines, words] }
function sums() {
  clearTimeout(summing);
  summing = setTimeout(guard(async () => {
    if (!open) return;
    if ($("tabs").dataset.on === "outline") contentsList();
    const { id } = open;
    let [lines, words, size, n] = [0, 0, 0, 0];
    for (const f of await files.list()) {
      const rel = f.path.startsWith(id + "/") ? f.path.slice(id.length + 1) : "";
      if (!open.names.includes(rel)) continue;
      n++;
      size += f.size;
      const texmacs = rel.endsWith(".tm") && open.meta.format === "texmacs"; // in another format, it is a translation of the document
      if (!(P.isText(rel) || texmacs) || f.size > 5e7) continue;
      const stamp = `${f.time} ${f.size}`;
      if (rel === open.file) counted.set(f.path, { n: C.count(rel, open.text) });
      else if (counted.get(f.path)?.stamp !== stamp) counted.set(f.path, { stamp, n: C.count(rel, await files.text(f.path)) });
      if (open?.id !== id) return;
      const [l, w] = counted.get(f.path).n;
      lines += l;
      words += w;
    }
    const all = (x) => x.toLocaleString("en");
    $("counts").textContent = `${all(lines)} lines • ${all(words)} words • ${C.amount(size)} across ${n} file${n === 1 ? "" : "s"}`;
  }), 400);
}

// ── the sidebar's five tabs ──
function tab(name, showIt) {
  const pages = [...$("tabs").children].map((b) => b.dataset.tab);
  const [from, to] = [pages.indexOf($("tabs").dataset.on), pages.indexOf(name)];
  $("tabs").dataset.on = name;
  $("tabs").style.setProperty("--at", to);
  for (const b of $("tabs").children) {
    b.classList.toggle("on", b.dataset.tab === name);
    b.ariaSelected = String(b.dataset.tab === name);
    if (b.dataset.tab === name) b.classList.remove("news");
  }
  for (const s of document.querySelectorAll("aside section")) s.classList.toggle("on", s.dataset.page === name);
  if (showIt && $("panes").classList.contains("no-side")) $("side").click();
  if (name === "outline") contentsList();
  if (name === "people" && !live && cutOff) {
    cutOff = false;
    connection();
  }
  if (from >= 0 && from !== to) slide(pages[from], name, Math.sign(to - from));
}
/** One page of the sidebar leaves to one side, and the other comes from the other side. */
let sliding = [];
function slide(from, to, way) {
  for (const a of sliding) a.finish();
  const [old, now] = [from, to].map((n) => document.querySelector(`aside section[data-page="${n}"]`));
  if (!now.offsetWidth || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const top = now.offsetTop;
  old.classList.add("leaves");
  old.style.top = `${top}px`;
  const [long, far] = [220, 40 * way];
  sliding = [
    old.animate({ transform: ["none", `translateX(${-far}px)`], opacity: [1, 0, 0] }, { duration: long, easing: "ease-out" }),
    now.animate({ transform: [`translateX(${far}px)`, "none"], opacity: [0, 1] }, { duration: long, easing: "ease-out" }),
  ];
  sliding[0].onfinish = () => old.classList.remove("leaves");
}
for (const b of $("tabs").children) b.onclick = () => tab(b.dataset.tab);
const news = (name) => $("tabs").dataset.on !== name && $("tabs").querySelector(`[data-tab="${name}"]`).classList.add("news");

let paged = { of: null, at: new Map() }; // the pages of headings, for one state of the PDF
function pageOf(line) {
  if (!open.places) return 0;
  if (paged.of !== open.places) paged = { of: open.places, at: new Map() };
  const key = `${line} ${open.file}`;
  if (!paged.at.has(key)) paged.at.set(key, find(open.places, asTex(open.file), line)[0]?.page ?? 0);
  return paged.at.get(key);
}
let withTodos = false;
for (const [i, b] of [...$("outline-tabs").children].entries())
  b.onclick = () => {
    withTodos = i === 1;
    contentsList();
  };
let tapped = null; // the to-do that was tapped once, which may become twice
let asking = null; // the box about a to-do, while it is open
const OUTLINED = 5000; // rows: more would only make a tablet slow
function contentsList() {
  $("outline-tabs").style.setProperty("--at", Number(withTodos));
  for (const [i, b] of [...$("outline-tabs").children].entries()) {
    b.classList.toggle("on", withTodos === (i === 1));
    b.ariaSelected = String(withTodos === (i === 1));
  }
  $("outline").classList.toggle("todos", withTodos);
  const items = open?.file ? outline(open.text, open.file) : [];
  const least = () => items.reduce((n, i) => Math.min(n, i.level), Infinity); // Math.min(...) takes only so many
  const top = least();
  const todos = withTodos && open?.file ? findTodos(open.text) : [];
  if (todos.length) {
    const all = [...items, ...todos.map((todo) => ({ todo, line: todo.line, title: todo.text || "To-do" }))].sort((a, b) => a.line - b.line);
    let above = top - 1;
    for (const i of all) i.todo ? (i.level = above + 1) : (above = i.level);
    items.splice(0, items.length, ...all);
  }
  const base = items.length ? least() : 0;
  const more = items.splice(OUTLINED).length;
  $("outline").replaceChildren(
    ...items.map((i) => {
      const page = pageOf(i.line);
      const b = el("button", { onclick: guard(() => edit(open.file, i.line)) }, el("span", { textContent: i.title }), el("i"), el("small", { textContent: `${page || ""} (ln. ${i.line})`.trim() }));
      b.ariaLabel = `${i.title}, ${page ? `page ${page}, ` : ""}line ${i.line}`;
      b.style.paddingLeft = `${8 + 14 * (i.level - base)}px`;
      if (i.todo) {
        const go = b.onclick;
        b.className = "todo";
        b.onclick = (e) => {
          const again = tapped?.line === i.line;
          clearTimeout(tapped?.timer);
          tapped = null;
          // The dots end where the page and the line begin. A press of a key has no place, and opens the box.
          if (again || (e.detail && e.clientX >= b.querySelector("small").getBoundingClientRect().left - 6)) return go(e);
          tapped = { line: i.line, timer: setTimeout(() => ((tapped = null), aboutTodo(i.todo, b)), 300) };
        };
      }
      return el("li", {}, b);
    }),
    ...(more ? [el("li", {}, el("p", { textContent: `and ${more.toLocaleString("en")} more` }))] : []),
    ...(withTodos && !todos.length ? [el("li", {}, el("p", { textContent: "Write #TODO or #TO-DO in a comment, and what is to be done after it." }))] : []),
    ...(withTodos || items.length ? [] : [el("li", {}, el("p", { textContent: "This file has no sections yet." }))]),
  );
}

// ── others' carets and commented passages in the source ──
const remote = Annotation.define();
const mark = StateEffect.define();
const marks = StateField.define({
  create: () => Decoration.none,
  update: (old, t) => t.effects.find((e) => e.is(mark))?.value ?? old.map(t.changes),
  provide: (f) => EditorView.decorations.from(f),
});
class Caret extends WidgetType {
  constructor(peer) {
    super();
    Object.assign(this, { name: peer.name, colour: peer.colour });
  }
  eq(other) {
    return other.name === this.name && other.colour === this.colour;
  }
  toDOM() {
    const e = el("span", { className: "cm-peer" });
    e.dataset.name = this.name;
    e.style.setProperty("--peer", this.colour);
    return e;
  }
}
let marking;
function remark() {
  clearTimeout(marking);
  marking = setTimeout(() => {
    if (!open?.file || !editor) return;
    const all = [];
    for (const c of open.notes.of(open.file)) if (!c.resolved && c.end > c.start) all.push(Decoration.mark({ class: "cm-note" }).range(ot.unit(open.text, c.start), ot.unit(open.text, c.end)));
    for (const p of live?.others.values() ?? []) if (p.file === open.file) all.push(Decoration.widget({ widget: new Caret(p), side: 1 }).range(Math.min(ot.unit(open.text, p.pos), open.text.length)));
    editor.dispatch({ effects: mark.of(Decoration.set(all, true)) });
  }, 30);
}

// ── co-working ──
let presenting;
function present() {
  if (!live) return;
  clearTimeout(presenting);
  presenting = setTimeout(() => {
    const at = editor?.state.selection.main.head ?? 0;
    if (live && open?.file) live.presence(open.file, ot.point(open.text, at), editor.state.doc.lineAt(at).number);
  }, 120);
}
const diskOf = (id) => ({
  list: async () => (await files.list()).filter((f) => f.path.startsWith(id + "/")).map((f) => ({ ...f, path: f.path.slice(id.length + 1) })),
  read: (path) => files.read(`${id}/${path}`),
  write: (path, data) => (P.isText(path) ? files.put(`${id}/${path}`, new TextDecoder().decode(data)) : files.write(`${id}/${path}`, data)),
});
/** What a session tells. `mine` says whether it is the one that goes on here. */
const listener = (mine) => ({
  openFile: () => open?.file,
  edited(rel, op, before) {
    if (!mine()) return false;
    if (rel === open.file) {
      editor.dispatch({ changes: ot.changes(op, before), annotations: [remote.of(true), Transaction.addToHistory.of(false)] });
      remark();
      return true;
    }
    if (open.notes.shift(rel, op, live.texts.get(rel))) notes();
    return false;
  },
  replaced: (rel) => mine() && guard(async () => {
    const op = rel === open.file && ot.diff(open.text, live.texts.get(rel) ?? "");
    if (op) editor.dispatch({ changes: ot.changes(op, open.text), annotations: [remote.of(true), Transaction.addToHistory.of(false)] });
    open.names = [...new Set([...open.names, rel])].sort();
    list();
    sums();
  })(),
  moved: (rel, to, peer) => mine() && guard(async () => {
    await save();
    if (open.file === rel) open.file = to; // at once: what is typed from now on belongs there
    if (open.names.includes(rel)) await files.move(`${open.id}/${rel}`, `${open.id}/${to}`);
    open.notes.renamed(rel, to);
    if (rel === open.meta.main) await change({ main: to });
    open.names = await P.contents(open.id);
    list();
    state(`${rel} is called ${to} now${peer ? ` (${peer.name})` : ""}`);
  })(),
  removed: (rel, peer) => mine() && guard(async () => {
    if (open.names.includes(rel) && live.hosting) await saveVersion(open.id, `Before ${peer?.name ?? "somebody"} deleted ${rel}`); // tablets have no trash
    if (open.file === rel) {
      clearTimeout(unsaved);
      unsaved = null;
    }
    await files.remove(`${open.id}/${rel}`).catch(() => {}); // it may be gone already
    await again(open.file === rel ? open.meta.main : open.file);
    state(`${peer?.name ?? "You"} deleted ${rel}`);
  })(),
  optioned: (info) => mine() && guard(async () => {
    const said = {};
    if (info.main !== open.meta.main && open.names.includes(info.main)) Object.assign(said, asMain(info.main));
    if (info.engine in ENGINES) said.engine = info.engine;
    await change(said);
    list();
  })(),
  people: () => mine() && (people(), remark()),
  pings: () => mine() && people(),
  noted(a) {
    if (!mine() || !open.notes.apply(a)) return;
    open.notes.later();
    if (a.do === "add" || a.do === "reply") news("notes");
    notes();
  },
  said: () => mine() && (chat(), live.chat.at(-1).colour && news("notes")),
  ended(why) {
    if (!mine()) return;
    if (live.failed && !live.hosting) return lostHost(live);
    cutOff = Boolean(live.failed);
    live = null;
    stayAwake(false);
    people();
    notes();
    remark();
    state("Co-working has ended");
    tell(why || "Co-working has ended.");
  },
});
async function host() {
  await save();
  state("Getting an address…");
  const { id, meta } = open;
  const node = await built(listen).catch((e) => (state("Not shared", "error"), Promise.reject(e)));
  if (open?.id !== id || live) return node.close();
  const about = { ...meta, engine: engine() };
  const kept = {
    all: () => open.notes.shareable(s.name),
    authorOf: (c) => (open.notes.all.get(c)?.private ? null : open.notes.all.get(c)?.author),
    accept(a) {
      if (open.notes.all.get(a.id)?.private || !open.notes.apply(a)) return false;
      open.notes.later();
      if (a.do === "add" || a.do === "reply") news("notes");
      notes();
      return true;
    },
  };
  const s = new Host(node, about, settings.name, diskOf(id), kept, listener(() => live === s && open?.id === id));
  s.project = id;
  await s.start();
  live = s;
  cutOff = false;
  began("Anyone with the invitation can join");
}

// ── coming back after the connection was lost ──

const MEMORY = ".opentex/history/session.json";
let back = null; // { text, before, id, tries, timer }: the session that was lost
const PAUSES = [1, 3, 8, 15, 30, 60, 120, 300]; // seconds before each attempt; then every five minutes
/** What the host had last, for when we come back, even on another day */
async function remember() {
  if (live && !live.hosting && live.project && live.docs.size) await files.write(`${live.project}/${MEMORY}`, JSON.stringify(live.memory)).catch(console.error);
}
setInterval(() => live && !live.hosting && remember(), 60_000);
async function copyOf(code) {
  for (const f of await files.list())
    if (f.path.endsWith(`/${MEMORY}`) && f.path.split("/").length === 4) {
      try {
        const kept = JSON.parse(await files.text(f.path));
        if (kept.session === nameOf(code)) return { id: f.path.split("/")[0], kept };
      } catch (e) {
        console.error(e);
      }
    }
  return null;
}
function lostHost(s) {
  remember();
  back = { text: s.invitation, before: s, id: s.project, tries: 0, timer: 0 };
  live = null;
  stayAwake(false);
  people();
  notes();
  remark();
  state(s.returns ? "The host has closed the project for now. Go on writing: your changes go to the others when it is back." : "The connection is lost. Go on writing: OpenTeX tries to come back.", "error");
  back.timer = setTimeout(comeBack, 1000 * PAUSES[0]);
}
async function comeBack() {
  const b = back;
  if (!b || live || b.busy || document.hidden) return;
  if (open?.id !== b.id) return void (back = null);
  clearTimeout(b.timer);
  b.busy = true;
  try {
    await joining(b.text, b);
  } catch (e) {
    console.error(e);
    if (back !== b) return;
    if (b.refused) {
      back = null;
      cutOff = true;
      people();
      state("Co-working has ended");
      return tell(`Co-working has ended. ${e.message} Your copy of the project stays.`);
    }
    b.tries++;
    b.timer = setTimeout(comeBack, 1000 * PAUSES[Math.min(b.tries, PAUSES.length - 1)]);
    state("No connection to the others yet. Go on writing: OpenTeX tries to come back.", "error");
  } finally {
    b.busy = false;
  }
}
/** The texts of both sides into a copy that was there before */
async function intoCopy(s, id, before) {
  await save();
  const here = async (rel) => (open?.id === id && open.file === rel && editor ? editor.state.doc.toString() : files.text(`${id}/${rel}`).catch(() => undefined));
  const there = new Set((await files.list()).map((f) => f.path));
  const { texts, gone } = await s.comeBack(diskOf(id), before, async (rel) => (there.has(`${id}/${rel}`) ? here(rel) : undefined));
  if (gone.length) await saveVersion(id, "Before files that others deleted went");
  for (const rel of gone) await files.remove(`${id}/${rel}`);
  for (const [rel, text] of texts)
    if (open?.id === id && open.file === rel && editor) {
      const was = editor.state.doc.toString();
      const op = ot.diff(was, text);
      if (op) editor.dispatch({ changes: ot.changes(op, was), annotations: [remote.of(true), Transaction.addToHistory.of(false)] });
    } else await files.put(`${id}/${rel}`, text);
  return texts;
}
const join = (text) => built(() => ((back = null), joining(text)));
/** `again`: into the copy of this session, which was lost */
async function joining(text, again = null) {
  const to = parseInvitation(text);
  await save();
  if (!again) state("Connecting…");
  const known = again ? { id: again.id, kept: again.before } : await copyOf(to.code);
  const { node, wire } = await dial(to).catch((e) => (again || state("Not joined", "error"), Promise.reject(e)));
  let waiting;
  let telling;
  let s;
  try {
    const arrived = new Promise((done, failed) => (waiting = { done, failed }));
    const on = listener(() => live === s && open?.id === s.project);
    const { ended } = on;
    s = new Guest(wire, node, to.code, settings.name, { ...on, ready: () => waiting.done(), ended: (why) => (waiting.failed(new Error(why)), ended(why)) });
    s.invitation = text;
    if (known) s.seat = known.kept.seat ?? s.seat;
    telling = setInterval(() => {
      const got = `Receiving the project… ${((s.link.received ?? 0) / 1e6).toFixed(1)} MB`;
      state(got);
    }, 500);
    await arrived;
    const { project, main, engine, format, bib } = s.info;
    if (known) {
      const texts = await intoCopy(s, known.id, known.kept);
      s.project = known.id;
      if (s.over) throw new Error("The connection was closed.");
      if (live) await stop();
      if (open?.id !== known.id) await show(known.id);
      live = s;
      [back, cutOff] = [null, false];
      for (const [rel, both] of texts) s.localText(rel, rel === open.file ? editor.state.doc.toString() : both);
      if (open.file) s.localText(open.file, editor.state.doc.toString()); // what was typed in the meantime
      await remember();
      await s.scan(open.file);
      open.names = await P.contents(known.id);
      list();
      return began(again ? "The connection is back" : "You are back in your copy of the project", !again);
    }
    const id = await P.free(String(project ?? "Project"));
    s.project = id;
    await s.settle(diskOf(id));
    await P.remember(id, { name: P.tidy(String(project ?? "Project")), main: String(main), engine: String(engine), format: String(format ?? "latex"), bib_tool: String(bib ?? "auto"), created: Date.now() / 1000 });
    const kept = await new N.Comments(id).load(new Set());
    for (const c of s.comments) if (kept.apply({ do: "add", c })) kept.all.get(c.id).private = false;
    for (const rel of s.texts.keys()) kept.place(rel, s.texts.get(rel));
    await kept.save();
    if (s.over) throw new Error("The connection was closed.");
    if (live) await stop();
    live = s;
    cutOff = false;
    await show(id);
    began("Joined");
    if (!["latex", "amslatex", "revtex"].includes(s.info.format)) tell("This is not a LaTeX project. You can edit it here, but compile it only in the desktop app so far.");
  } catch (e) {
    if (again && s) again.refused = Boolean(s.refused);
    if (live && live === s) await stop();
    else if (s) await s.leave().catch(() => {});
    else node.close();
    if (!again) state("Not joined", "error");
    throw e;
  } finally {
    clearInterval(telling);
  }
}
function began(text, look = true) {
  stayAwake(true);
  state(text, "ok");
  if (look) tab("people", true);
  people();
  notes();
  present();
}
async function stop() {
  const s = live;
  if (back) clearTimeout(back.timer);
  back = null;
  await remember();
  live = null;
  stayAwake(false);
  people();
  notes();
  remark();
  state("Co-working has ended");
  await s?.leave();
}
function copy(text) {
  // navigator.clipboard is only for pages that came over https.
  const t = document.body.appendChild(el("textarea", { value: text, readOnly: true }));
  t.style.cssText = "position:fixed;opacity:0;user-select:text;-webkit-user-select:text";
  t.select();
  t.setSelectionRange(0, text.length);
  const done = document.execCommand("copy");
  t.remove();
  return done;
}
const nameField = () => {
  const f = el("input", { value: settings.name, placeholder: "Shown to the others", ariaLabel: "Your name", maxLength: 40, autocomplete: "off" });
  f.onchange = () => set({ name: f.value.trim() });
  return f;
};
const invitationField = () => el("input", { placeholder: "opentex://…", ariaLabel: "Invitation address", autocomplete: "off", autocapitalize: "off", spellcheck: false });
/** Keeps a button from being pressed twice while it works. */
const working = (b, do_) => guard(async () => {
  b.disabled = true;
  try {
    await do_();
  } finally {
    b.disabled = false;
  }
});
let cutOff = false; // the last session ended because the connection failed: shown until somebody looks there, or tries again
/** Three bars that say how good a connection is, as in the desktop app's gui/signal_bars.py */
function signal(ms) {
  const n = bars(ms);
  const box = el("i", { className: `signal${n === null ? "" : ` b${n}`}`, title: pinged(ms), role: "img", ariaLabel: pinged(ms) });
  box.innerHTML = '<svg viewBox="0 0 13 11" width="13" height="11"><rect x="1.5" y="7" width="2.5" height="3" rx=".8"/><rect x="5" y="4" width="2.5" height="6" rx=".8"/><rect x="8.5" y="1" width="2.5" height="9" rx=".8"/><path d="M2.5 2l8 7.5M10.5 2l-8 7.5"/></svg>';
  return box;
}
let building = 0; // connections on their way
async function built(f) {
  building++;
  connection();
  try {
    return await f();
  } finally {
    building--;
    connection();
  }
}
function connection() {
  const b = $("tabs").querySelector('[data-tab="people"]');
  const was = b.querySelector(".signal");
  const [ms, said] = live?.others.size ? [live.ping, pinged(live.ping)] : building ? [null, "connecting…"] : !live && cutOff ? [LOST, "the connection failed"] : [];
  b.ariaLabel = b.title = ms === undefined ? "Co-working" : `Co-working: ${said}`;
  if (ms === null && was?.classList.contains("builds")) return void was.classList.toggle("measures", !building); // it goes on running
  was?.remove();
  if (ms === undefined) return;
  const box = signal(ms);
  if (ms === null) box.classList.add("builds", ...(building ? [] : ["measures"]));
  b.append(box);
}
function people() {
  if (!open) return;
  connection();
  if (!live) {
    if ($("people").dataset.live === "no" && $("people").contains(document.activeElement)) return;
    $("people").dataset.live = "no";
    const share = el("button", { className: "primary", textContent: "Start co-working" });
    share.onclick = working(share, host);
    const to = invitationField();
    const go = el("button", { className: "wide", textContent: "Join" });
    go.onclick = working(go, () => join(to.value));
    return $("people").replaceChildren(
      el("h2", { textContent: "Your name" }), nameField(),
      el("h2", { textContent: "Share this project" }), share,
      el("p", { textContent: "Whoever has the invitation can read and change every file of the project while you share it. Keep the app open: a tablet that sleeps ends it." }),
      el("h2", { textContent: "Join a live co-working session" }), to, go,
    );
  }
  $("people").dataset.live = "yes";
  const others = [...live.others.values()].map((p) => {
    const b = el("button", { className: "person", onclick: guard(() => p.file && open.names.includes(p.file) && edit(p.file, p.line)) }, el("span", {}, p.name, ...(p.ms === null ? [] : [signal(p.ms)]), el("br"), el("small", { textContent: p.file ? `${p.file}, line ${p.line}` : "no file open" }), ...(p.ms === null ? [] : [el("br"), el("small", { textContent: pinged(p.ms) })])));
    b.style.setProperty("--peer", p.colour);
    return b;
  });
  const invite = el("button", { className: "primary", textContent: "Copy invitation" });
  invite.onclick = () => (copy(live.invitation) ? (invite.textContent = "Copied") : tell(live.invitation));
  $("people").replaceChildren(
    el("h2", { textContent: "Co-working" }),
    el("p", { textContent: live.hosting ? "Anyone with the invitation can join, from anywhere, on a computer or a tablet." : "You are in somebody else's session. You keep your copy when you leave." }),
    ...(live.hosting ? [invite] : []),
    el("h2", { textContent: "Here now" }),
    ...(others.length ? others : [el("p", { textContent: "Nobody else yet." })]),
    el("button", { className: "wide", textContent: live.hosting ? "Stop co-working" : "Leave", onclick: guard(stop) }),
  );
}

// ── comments and chat ──
const drafts = new Map(); // what was typed about a to-do and not sent
/** What people say about a to-do: the comments on its passage, which are those in the speech bubble's column. */
function aboutTodo(todo, row_) {
  const { file, text, notes: kept } = open;
  const quote = text.slice(todo.start, todo.end);
  const key = `${file}\n${quote}`;
  const about = () => {
    const now = open?.file === file ? open.text : text;
    const same = findTodos(now).filter((t) => now.slice(t.start, t.end) === quote);
    if (!same.length) return [];
    const t = same.reduce((a, b) => (Math.abs(b.start - todo.start) < Math.abs(a.start - todo.start) ? b : a));
    const [begins, start, end] = [now.lastIndexOf("\n", t.start - 1) + 1, t.start, t.end].map((i) => ot.point(now, i)); // a comment may be about the whole line
    return [...kept.all.values()].filter((c) => c.file === file && c.quote && c.start >= begins && c.start < end && c.end > start).sort((a, b) => a.start - b.start || a.created - b.created);
  };
  const cards = el("div", { className: "talk" });
  const field = el("textarea", { value: drafts.get(key) ?? "" });
  drafts.delete(key);
  const own = el("input", { type: "checkbox" });
  const onlyMe = el("label", {}, own, "Only for me");
  const all = el("button", { type: "button", className: "all", textContent: "Comments and chat", onclick: () => ($("menu").close(), tab("notes", true)) });
  const ok = el("button", { type: "button", className: "primary" });
  let now = [];
  const draw = () => {
    now = about();
    const when = (t) => new Date(t * 1000).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
    const by = (x, more = []) => el("small", { textContent: [x.author || "You", ...more, when(x.created)].join(" · ") });
    cards.replaceChildren(...now.map((c) => el("div", { className: `note${c.resolved ? " done" : ""}` },
      el("div", { textContent: c.text }), by(c, c.private ? ["only for me"] : []),
      ...c.replies.map((r) => el("div", { className: "reply" }, el("div", { textContent: r.text }), by(r))),
      el("nav", {}, el("button", { type: "button", textContent: c.resolved ? "Reopen" : "Resolve", onclick: () => act({ do: "resolve", id: c.id, on: !c.resolved }) })),
    )));
    onlyMe.hidden = !!now.length;
    all.hidden = !now.length;
    ok.textContent = now.length ? "Reply" : "Comment";
    field.placeholder = field.ariaLabel = now.length ? "Reply" : "Comment on this to-do";
    cards.scrollTop = cards.scrollHeight;
  };
  ok.onclick = guard(() => {
    const said = field.value.trim();
    if (!said) return field.focus();
    field.value = "";
    if (now.length) return act(N.answer(now.at(-1).id, said, myName()));
    const source = open.text;
    const at = N.locate(source, ot.point(text, todo.start), quote) ?? [0, 0];
    act(N.add(file, ...at, source, said, myName(), own.checked));
  });
  draw();
  asking = () => (draw(), choose.settle());
  choose([], row_, "below", el("div", { className: "said-about" }, el("div", { textContent: short(todo.text || quote) }), cards, field, onlyMe, el("footer", {}, all, ok)));
  $("menu").addEventListener("close", () => {
    asking = null;
    if (field.value.trim()) drafts.set(key, field.value);
  }, { once: true });
}
let showDone = false;
const myName = () => live?.name ?? settings.name;
function act(a) {
  const own = a.do === "add" ? a.c.private : open.notes.all.get(a.id)?.private;
  if (!open.notes.apply(a)) return;
  if (!own) live?.note(a);
  open.notes.later();
  notes();
}
function write(title, about, button, done, extra = []) {
  const field = el("textarea", { ariaLabel: title });
  const ok = el("button", { type: "button", className: "primary", textContent: button });
  ok.onclick = guard(async () => {
    if (!field.value.trim()) return field.focus();
    done(field.value.trim());
    $("panel").close();
  });
  panel(title, ...(about ? [el("q", { textContent: about })] : []), field, ...extra, el("div", { className: "row" }, ok));
  field.focus();
}
const short = (t) => (ot.size(t) > 90 ? ot.slice(t, 0, 90) + "…" : t).replace(/\s+/g, " ");
function comment() {
  if (!open.file) return;
  const { text, file } = open;
  let { from, to } = editor.state.selection.main;
  if (from === to) {
    const line = editor.state.doc.lineAt(from);
    [from, to] = [line.from + (line.text.length - line.text.trimStart().length), line.to]; // nothing selected: the caret's line
  }
  const own = el("input", { type: "checkbox" });
  const quote = text.slice(from, to);
  write("New comment", quote ? `“${short(quote)}”` : `On ${file} as a whole`, "Add", (said) => {
    // Somebody may have typed meanwhile: the passage is where its words are now.
    const now = open.file === file ? open.text : text;
    const at = N.locate(now, ot.point(text, from), quote) ?? [0, 0];
    act(N.add(file, ...at, now, said, myName(), own.checked));
  }, [row("Only for me", "Never sent to the people you co-work with", own)]);
}
function notes() {
  if (!open) return;
  asking?.();
  remark();
  const all = [...open.notes.all.values()].sort((a, b) => (b.file === open.file) - (a.file === open.file) || a.file.localeCompare(b.file) || a.start - b.start || a.created - b.created);
  const done = all.filter((c) => c.resolved).length;
  const when = (t) => new Date(t * 1000).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
  const about = (x, more = []) => el("small", { textContent: [x.author, ...more, when(x.created)].filter(Boolean).join(" · ") });
  const cards = all.filter((c) => showDone || !c.resolved).map((c) => {
    const place = N.isLost(c) ? "passage deleted" : !c.quote ? `all of ${c.file}` : c.file === open.file ? `line ${editor.state.doc.lineAt(Math.min(ot.unit(open.text, c.start), open.text.length)).number}` : c.file;
    const mayDelete = !live || live.hosting || c.private || c.author === live.name;
    const button = (t, do_) => el("button", { textContent: t, onclick: guard(do_) });
    return el("div", { className: `note${c.resolved ? " done" : ""}` },
      ...(c.quote ? [el("q", { className: N.isLost(c) ? "lost" : "", textContent: short(c.quote) })] : []),
      el("div", { textContent: c.text }), about(c, [place, ...(c.private ? ["only for me"] : [])]),
      ...c.replies.map((r) => el("div", { className: "reply" }, el("div", { textContent: r.text }), about(r))),
      el("nav", {},
        ...(N.isLost(c) ? [] : [button("Show", async () => {
          if (!open.names.includes(c.file)) return;
          await edit(c.file);
          const at = ot.unit(open.text, c.start);
          editor.dispatch({ selection: { anchor: at }, effects: EditorView.scrollIntoView(at, { y: "center" }) });
        })]),
        button("Reply", () => write("Reply", `“${short(c.text)}”`, "Reply", (said) => act(N.answer(c.id, said, myName())))),
        button(c.resolved ? "Reopen" : "Resolve", () => act({ do: "resolve", id: c.id, on: !c.resolved })),
        ...(mayDelete ? [button("Delete", async () => (await ask(c.replies.length ? "Delete this comment and its replies? This can't be undone." : "Delete this comment? This can't be undone.", undefined, "Delete")) && act({ do: "delete", id: c.id }))] : []),
      ),
    );
  });
  const add = el("button", { className: "primary", textContent: "Comment on selection", onclick: guard(comment) });
  add.onpointerdown = (e) => e.preventDefault(); // the selection stays
  $("notes").replaceChildren(
    add,
    ...cards,
    ...(done ? [el("button", { className: "wide", textContent: showDone ? `Hide resolved (${done})` : `Show resolved (${done})`, onclick: () => ((showDone = !showDone), notes()) })] : []),
    ...(cards.length || done ? [] : [el("p", { textContent: "Comments stay with the project and never show up in the PDF. Select a passage to begin." })]),
  );
  chat();
}
function chat() {
  if (!live) return $("chat").replaceChildren();
  const typed = $("chat").querySelector("input");
  const line = typed ?? el("input", { placeholder: "Message everybody", ariaLabel: "Message everybody", autocomplete: "off", enterKeyHint: "send" });
  line.onkeydown = (e) => {
    if (e.key !== "Enter" || e.isComposing || !line.value.trim()) return;
    live.say(line.value);
    line.value = "";
  };
  const said = live.chat.map((m) => {
    const p = el("div", { className: "said" }, el("b", { textContent: m.name }), ` ${m.text}`);
    if (m.colour) p.style.setProperty("--peer", m.colour);
    return p;
  });
  if (typed) {
    for (const old of $("chat").querySelectorAll(".said, p")) old.remove();
    line.before(...said);
  } else $("chat").replaceChildren(el("h2", { textContent: "Chat" }), ...said, line, el("p", { textContent: "Messages are gone when the session ends. A comment stays." }));
}

// ── the guided walkthrough ──
let touring = null;
const PRACTICE = "First steps";
/** The project for it: the one from the last time, or a new one */
async function practice() {
  if ((await files.list()).some((f) => f.path === `${PRACTICE}/main.tex`)) return PRACTICE;
  const { templates } = await catalogue();
  const id = await P.fromTemplate(templates.find((t) => t.id === "blank"), PRACTICE);
  await files.write(`${id}/main.tex`, await (await fetch("tour/practice.tex")).text());
  return id;
}
/** A passage in the source, or the whole of it if somebody has taken that out */
function passage(start, end) {
  const all = around($("source"));
  if (!editor || !all) return all;
  const said = editor.state.doc.toString();
  const from = said.indexOf(start);
  const to = from < 0 ? -1 : said.indexOf(end, from + start.length);
  const [a, b] = to < 0 ? [] : [editor.coordsAtPos(from), editor.coordsAtPos(to + end.length, -1)];
  if (!a || !b || a.top < all.y - 1 || b.bottom > all.y + all.h + 1) return all;
  const lines = [];
  for (let n = editor.state.doc.lineAt(from).number; n <= editor.state.doc.lineAt(to).number; n++) {
    const l = editor.state.doc.line(n);
    for (const p of [Math.max(from, l.from), Math.min(to + end.length, l.to)]) lines.push(editor.coordsAtPos(p));
  }
  const seen = lines.filter(Boolean);
  const [x, y] = [Math.min(...seen.map((r) => r.left)) - 2, Math.min(...seen.map((r) => r.top))];
  return { x, y, w: Math.max(...seen.map((r) => r.right)) + 2 - x, h: Math.max(...seen.map((r) => r.bottom)) - y };
}
const reach = (start) => {
  const at = editor?.state.doc.toString().indexOf(start) ?? -1;
  if (at >= 0) editor.dispatch({ effects: EditorView.scrollIntoView(at, { y: "nearest", yMargin: 90 }) });
  return new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
};
/** Without a `level`, it asks how much somebody wants to be told. */
async function walkthrough(level) {
  if (touring && !touring.over) return;
  if (live || back) throw new Error("The walkthrough opens a project of its own. Stop co-working first.");
  if (typeof level !== "string") {
    const was = open ? " Your project is saved, and opened again afterwards." : "";
    return choose([["I'm new to TeX altogether!", () => walkthrough("new")], ["I'm familiar with TeX, but not with OpenTeX.", () => walkthrough("familiar")], ["Not now", () => {}]], null, false, null, `How much would you like to be filled in?${was}`);
  }
  const was = open?.id;
  const isNew = level === "new";
  if (open) await home();
  let mine = null;
  const inside = () => open && open.id === mine;
  const both = () => $("panes").dataset.view === "split" || view("split");
  const column = (name) => () => (tab(name, true), new Promise((done) => setTimeout(done, 260))); // it slides
  const step = (title, text, target, more_ = {}) => ({ title, text, target, here: inside, ...more_ });
  const start = { here: undefined };
  const steps = [
    step("Every document starts here", isNew ? "“New Project” shows the templates: letters, articles, theses, slides, and more. Choose one, and put your own words in place of its text." : "“New Project” shows the templates, for LaTeX, Typst, and others. TeX itself runs on this tablet, without the internet.", () => around($("new")), start),
    step("Or bring something along", "“Import .zip” takes what you have on Overleaf or on another computer, and “Open Folder” any folder with .tex files. With “Join live session”, you write in somebody else's project, together with them.", () => around($("join"), $("import"), $("folder")), start),
    step("Now a look inside", `For this, OpenTeX makes a small practice project, “${PRACTICE}”, among your projects. Try what you like in it, and throw it away whenever you want.`, null, {
      ...start,
      action: "Open it",
      then: async () => {
        mine = await practice();
        await show(mine);
        both();
        tab("files", true);
      },
    }),
    ...(isNew
      ? [
          step("You write here…", "This is the source: your text, with commands that say what something is. TeX makes pages of it. So you think about the content, and the layout comes out right by itself.", () => around($("source")), { side: "right", before: both }),
          step("Commands begin with a backslash", "This one begins a section, and its title stands in the braces. TeX gives it its number, its size, and its place in the table of contents. Type a backslash, and OpenTeX suggests what could follow.", () => passage("\\section{", "}"), { before: () => reach("\\section{") }),
          step("Formulas are what TeX is famous for", "Between these signs, TeX sets mathematics. You need not know the commands by heart: the formula editor writes them for you. We come to it in a moment.", () => passage("\\[", "\\]"), { before: () => reach("\\[") }),
          step("Try it: your name", "Tap between these braces, and put your own name there. OpenTeX saves by itself.", () => passage("\\author{", "}"), { before: () => reach("\\author{"), use: true }),
        ]
      : []),
    step("Make pages of it", `${settings.auto ? "OpenTeX compiles by itself, shortly after you have stopped typing. This button does it at once." : "This button does it."} The first time takes a little longer. Try it!`, () => around($("compile")), { before: () => document.activeElement?.blur?.(), use: true }),
    step(isNew ? "…and the pages appear here" : "The PDF", "Tap a word in it twice, and the source goes to the same place. Two fingers make it larger.", () => around($("paper")), { side: "left", before: both }),
    step("As much of each as you like", "Only the source, both, or only the pages.", () => around($("view"))),
    step("Files and outline", isNew ? "The files of your project are here, and beside them, the outline of your document. Tap a heading to go there." : "The files are here, with the main file marked, and beside them, the outline. Hold a file to rename, copy, or delete it.", () => around(document.querySelector("aside")), { side: "right", before: column("files") }),
    step("If something goes wrong", isNew ? "It does for everybody. Here, OpenTeX says what the matter is, and leads you to the line." : "Errors and warnings, with the line they are about.", () => around(document.querySelector("aside")), { side: "right", before: column("issues") }),
    step("Write together", "Start co-working here, and send the invitation to somebody. You then write in the same document at the same time, without an account, also with the desktop app.", () => around(document.querySelector("aside")), { side: "right", before: column("people") }),
    step("Formulas, tables, pictures, and more", isNew ? "The formula editor and the Asset wizard let you put these together with your fingers, and write the code for you." : "The formula editor and the Asset wizard (figures, tables, and ornaments) write plain LaTeX into your source, without a package of their own.", () => around($("sigma"), $("wizard")), { before: column("files") }),
    step("Hand it out", "The PDF, or the whole project as an archive, or as a Word file, a web page, and more.", () => around($("share"))),
    step("Everything else is under the nine dots", `Earlier versions of your document, ${isNew ? "" : "the engine, macros, "}the commands, and the settings. This walkthrough is there, too, if you want to see it again.`, () => around($("nine"))),
    step("That is all you need!", was && was !== PRACTICE ? "Your own project is opened again now." : "Have a look around in the practice project, or go back to your projects with the arrow at the top left.", null),
  ];
  touring = tour(steps, () => was && was !== mine && (!open || inside()) && guard(show)(was));
}
for (const b of $("welcome").querySelectorAll("button"))
  b.onclick = guard(async () => {
    set({ welcomed: true });
    await home();
    if (b.dataset.level) await walkthrough(b.dataset.level);
  });
$("again").onclick = guard(() => walkthrough());

// ── what the app was opened with ──
let taking = Promise.resolve();
globalThis.opentexIncoming = () =>
  (taking = taking.then(
    guard(async () => {
      const f = await incoming();
      if (!f) return;
      for (const d of document.querySelectorAll("dialog[open]")) d.close();
      touring?.end();
      await save();
      if (f.path) {
        const [id, ...rest] = f.path.split("/");
        await show(id);
        if (open.names.includes(rest.join("/"))) await edit(rest.join("/"));
      } else await show(await P.fromTex(f));
    }),
  ));

for (const b of $("view").children) b.onclick = () => b.classList.contains("on") || glide(() => view(b.dataset.view));
$("side").onclick = () => glide(() => {
  zoom.mark();
  $("panes").classList.toggle("no-side");
  dispatchEvent(new Event("resize"));
});
$("back").onclick = guard(home);
$("undo").onclick = () => step(undo);
$("redo").onclick = () => step(redo);
$("folder").onclick = guard(async () => {
  const before = new Set((await P.projects()).map((p) => p.id));
  const id = await pickFolder();
  if (!id) return;
  if (!before.has(id)) allow(id, false);
  await show(id);
});
$("update").onclick = guard(() => visit(PAGE));
$("where").textContent = `Projects folder: ${WHERE}`;
$("new").onclick = guard(gallery);
$("join").onclick = () => {
  const to = invitationField();
  const go = el("button", { type: "button", className: "primary", textContent: "Join" });
  const progress = el("small");
  const watch = new MutationObserver(() => (progress.textContent = $("status").textContent));
  watch.observe($("status"), { childList: true, characterData: true, subtree: true });
  go.onclick = working(go, async () => {
    await join(to.value);
    watch.disconnect();
    $("panel").close();
  });
  panel("Join a live co-working session", row("Your name", "Shown to the others", nameField()), row("Invitation address", "From the host's co-working tab, with or without opentex:// at the start", to), progress, el("div", { className: "row" }, go));
};
$("import").onclick = guard(async () => {
  const f = await pick();
  if (f) await show(await P.fromZip(f));
});
$("compile").onclick = guard(() => ($("compile").textContent === "Stop" ? stopR() : run()));
$("add").onclick = guard(async () => {
  let name = (await ask("What should the file be called?", P.isTypst(open.meta.main) ? "chapter.typ" : "chapter.tex"))?.split("/").map(P.tidy).join("/");
  if (!name) return;
  if (!/\.\w+$/.test(name)) name += P.isTypst(open.meta.main) ? ".typ" : ".tex";
  if (open.names.includes(name)) throw new Error(`There is a file called ${name} already.`);
  await files.write(`${open.id}/${name}`, "");
  await again(name);
});
$("share").onclick = () =>
  choose([
    ...(open.pdf ? [["Share the PDF", () => share(`${P.tidy(open.meta.name)}.pdf`, open.pdf)]] : []),
    ["Share the project as .zip", async () => (await save(), share(`${P.tidy(open.meta.name)}.zip`, await P.toZip(open.id)))],
    ["Export as…", exportAs],
  ], $("share"), "below");
apply();
tab("files");
view("split");
guard(home)().then(() => (globalThis.opentexReady?.(), globalThis.opentexIncoming?.()));
guard(lookForUpdate)();
stay((version) => {
  $("update").textContent = `OpenTeX ${version} is ready: open it`;
  $("update").onclick = () => location.reload(); // on the main page, where everything is saved
  $("update").hidden = false;
});
