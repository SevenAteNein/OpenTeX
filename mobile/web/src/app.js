import { basicSetup } from "codemirror";
import { Annotation, StateEffect, StateField, Transaction } from "@codemirror/state";
import { Decoration, EditorView, keymap, WidgetType } from "@codemirror/view";
import { zipSync } from "fflate";
import { indentWithTab, redo, redoDepth, undo, undoDepth } from "@codemirror/commands";
import { HighlightStyle, StreamLanguage, syntaxHighlighting } from "@codemirror/language";
import { tags } from "@lezer/highlight";
import * as pdfjs from "pdfjs-dist/legacy/build/pdf.mjs"; // with what older tablets lack
import { gotoLine, openSearchPanel } from "@codemirror/search";
import { Guest, Host, normal, parseInvitation } from "./cowork.js";
import { files, incoming, pick, pickFolder, share, stayAwake, visit, WHERE } from "./host.js";
import { fileOf, issues } from "./log.js";
import * as C from "./count.js";
import { convert, EXPORTS } from "./convert.js";
import { latex } from "./knitr-mode.js";
import * as N from "./notes.js";
import * as ot from "./ot.js";
import { outline } from "./outline.js";
import * as P from "./project.js";
import { asTex, hasR, knit, stop as stopR } from "./r.js";
import { allow, apply, choose as set, mayRun, settings } from "./settings.js";
import { find, parse } from "./synctex.js";
import { compile } from "./tex.js";
import { meaning, NotStarted, REPORT, steps as stepsFor } from "./trouble.js";
import { compile as compileTypst } from "./typst.js";
import { typst } from "./typst-mode.js";
import { FEEDBACK, newer, PAGE, REPOSITORY, VERSION, WEBLATE } from "./updates.js";
import { restore, saveVersion, versions } from "./versions.js";
import { dial, listen } from "./wire.js";
import { pinchable } from "./pinch.js";

pdfjs.GlobalWorkerOptions.workerSrc = "pdf.worker.js";
const $ = (id) => document.getElementById(id);
const el = (tag, set = {}, ...children) => {
  const e = Object.assign(document.createElement(tag), set);
  e.append(...children);
  return e;
};

let open = null; // { id, meta, names, file, text, notes, pdf, places }
let live = null; // the co-working session, about the open project
let editor = null;
let unsaved = null; // the timer until the text is written
let busy = false;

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
function choose(options) {
  const menu = $("menu");
  // Closed by hand: iPadOS doesn't submit a form of buttons made just now.
  const button = ([text, do_, danger]) =>
    el("button", { type: "button", textContent: text, className: danger ? "danger" : "", onclick: () => (menu.close(), guard(do_)()) });
  $("menu-items").replaceChildren(...options.map(button));
  menu.showModal();
}
$("menu").onclick = (e) => void (e.target === $("menu") && $("menu").close()); // void: a handler that returns false undoes the tap, on a checkbox too
const guard = (do_) => async (...a) => {
  try {
    await do_(...a);
  } catch (e) {
    console.error(e);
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
  $("work").hidden = true;
  $("home").hidden = false;
  const { templates } = await catalogue();
  const all = await P.projects();
  $("empty").hidden = all.length > 0;
  $("projects").replaceChildren(
    ...(await Promise.all(
      all.map(async (p) => {
        const meta = await P.about(p.id, [...p.files]);
        const t = templates.find((t) => t.id === meta.template);
        const sheet = t ? el("img", { className: "sheet", src: `templates/${t.id}/preview.png`, alt: "" }) : el("div", { className: "sheet" });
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
async function gallery() {
  const { categories, templates } = await catalogue();
  $("templates").replaceChildren(
    ...categories.flatMap(({ id, label }) => {
      const some = templates.filter((t) => t.category === id);
      if (!some.length) return [];
      return [
        el("h2", { textContent: label }),
        el("div", { className: "cards" }, ...some.map((t) => {
          const card = el("button", { className: "card", title: t.description }, el("img", { className: "sheet", src: `templates/${t.id}/preview.png`, alt: "", loading: "lazy" }), el("b", { textContent: t.name }), el("span", { textContent: t.description }));
          card.onclick = guard(async () => {
            const name = await ask("What should the project be called?", t.name, "Create");
            if (!name) return;
            $("gallery").close();
            await show(await P.fromTemplate(t, name));
          });
          return card;
        })),
      ];
    }),
  );
  $("gallery").showModal();
}

// ── one project ──
async function show(id) {
  if (live && live.project !== id) await stop();
  const names = await P.contents(id);
  const kept = await new N.Comments(id).load(new Set((await files.list()).map((f) => f.path)));
  open = { id, names, meta: await P.about(id, names), notes: kept, file: null, text: "", pdf: null };
  $("home").hidden = true;
  $("work").hidden = false;
  $("title").textContent = open.meta.name;
  state("Ready to compile when you are!");
  $("issues").replaceChildren(el("li", {}, el("p", { textContent: "Compile to see whether there are any." })));
  count([]);
  people();
  notes();
  zoom.reset();
  $("pdf").replaceChildren(el("p", { className: "muted", textContent: "Compile to see the PDF." }));
  const main = names.includes(open.meta.main) ? open.meta.main : names.find(P.isText);
  await edit(main);
  try {
    await draw(await files.read(`${id}/${P.PDF}`));
    open.places = parse(await files.read(`${id}/${P.SYNCTEX}`));
  } catch {
    // not compiled yet
  }
}
function list() {
  $("files").replaceChildren(
    ...open.names.map((n) => {
      const b = el("button", { textContent: n, className: n === open.file ? "on" : "", disabled: !P.isText(n) });
      b.onclick = guard(() => edit(n));
      const options = [
        ["Rename…", async () => {
          const to = (await ask("What should the file be called?", n))?.split("/").map(P.tidy).join("/");
          if (!to || to === n) return;
          if (open.names.includes(to)) throw new Error(`There is a file called ${to} already.`);
          await save();
          await files.move(`${open.id}/${n}`, `${open.id}/${to}`);
          open.notes.renamed(n, to);
          if (n === open.meta.main) await P.remember(open.id, (open.meta = { ...open.meta, main: to }));
          await again(open.file === n ? to : open.file);
        }],
        ["Delete…", async () => {
          if (!(await ask(`Delete ${n}? This can't be undone.`, undefined, "Delete"))) return;
          await save();
          await files.remove(`${open.id}/${n}`);
          await again(open.file === n ? open.meta.main : open.file);
        }, true],
      ];
      if (P.isMain(n)) options.unshift(["Use as the main file", async () => (await P.remember(open.id, (open.meta = { ...open.meta, ...asMain(n) })), list())]);
      held(b, () => choose(options));
      if (n === open.meta.main) b.style.fontWeight = 600;
      return el("li", {}, b);
    }),
  );
}
async function again(file) {
  open.names = await P.contents(open.id);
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
        basicSetup,
        keymap.of([{ key: "Mod-Enter", run: () => (guard(run)(), true) }, indentWithTab]),
        StreamLanguage.define(P.isTypst(name ?? "") ? typst : latex),
        syntaxHighlighting(look),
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
        }),
      ],
    });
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
    await files.write(`${open.id}/${open.file}`, editor.state.doc.toString());
  }
  await live?.flush();
  await open?.notes.flush();
}
document.addEventListener("visibilitychange", () => document.hidden && guard(save)());

async function run() {
  if (busy) return;
  busy = true;
  $("compile").disabled = true;
  const say = (t, colour) => {
    state(t, colour);
    const none = $("pdf").querySelector("p"); // no PDF yet
    if (none) none.textContent = t;
  };
  try {
    await save();
    const { id, meta } = open;
    const sources = [];
    const texts = new Map();
    for (const f of open.names) {
      const contents = await (P.isText(f) ? files.text : files.read)(`${id}/${f}`);
      if (typeof contents === "string") texts.set(f, contents);
      sources.push({ path: f, contents });
    }
    const start = performance.now();
    const isTypst = P.isTypst(meta.main);
    let code = { sources, found: [], knitted: [] };
    const withR = isTypst ? null : [...texts].find(([f, t]) => hasR(f, t));
    if (withR && mayRun(id) && !live) {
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
    const { pdf, synctex, log, found = issues(log) } = isTypst ? await compileTypst(sources, meta.main, say) : await compile(code.sources, asTex(meta.main), engine(), say);
    if (open?.id !== id) return;
    // The results moved the lines: only what TeX quotes tells where something is in the source.
    if (code.knitted.length) for (const i of found) if (![...texts].some(([, t]) => i.near && t.split("\n")[i.line - 1]?.includes(i.near))) i.line = null;
    found.unshift(...code.found);
    const errors = found.filter((i) => i.kind === "error").length;
    count(found);
    if (!pdf && !errors) found.unshift({ kind: "error", text: `${isTypst ? "Typst" : "TeX"} made no PDF.`, line: null, near: "" });
    $("issues").replaceChildren(
      ...found.map((i) => {
        const at = i.file || isTypst ? (texts.has(i.file) ? i.file : null) : fileOf(i, texts, meta.main);
        const b = el("button", { textContent: i.text + (at ? ` (${at}${i.line ? `, line ${i.line}` : ""})` : "") });
        if (at) b.onclick = guard(() => edit(at, i.line));
        return el("li", { className: i.kind }, b);
      }),
      ...(found.length ? [] : [el("li", { className: "muted", textContent: "No issues. Isn't that wonderful?" })]),
    );
    if (!pdf) {
      tab("issues", true);
      return say("Not compiled", "error");
    }
    say(`Compiled in ${((performance.now() - start) / 1000).toFixed(1)} s`, errors ? "warning" : "ok");
    await files.write(`${id}/${P.PDF}`, pdf);
    open.places = synctex && !code.knitted.length ? parse(synctex) : null;
    await files.write(`${id}/${P.SYNCTEX}`, open.places ? synctex : ""); // an older one would point to the wrong places
    await draw(pdf);
    follow();
  } catch (e) {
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
    busy = false;
    $("compile").disabled = false;
  }
}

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
async function converted(kind, format, name, what) {
  if (busy) throw new Error("Wait until the document is compiled.");
  busy = $("compile").disabled = true;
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
    busy = $("compile").disabled = false;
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
  following = setTimeout(showPlace, 120);
}
function showPlace() {
  const pane = $("pdf");
  const at = settings.follow && open?.places && open.file && pane.clientWidth ? find(open.places, open.file, editor.state.doc.lineAt(editor.state.selection.main.head).number) : null;
  const sheet = at && pane.querySelectorAll("canvas")[at.page - 1];
  if (!sheet) return $("here")?.remove();
  const mark = $("here") ?? pane.appendChild(el("div", { id: "here" }));
  const k = sheet.offsetWidth / sheet.points;
  const top = sheet.offsetTop + at.y * k;
  mark.style.cssText = `left:${sheet.offsetLeft + at.x * k - 4}px;top:${top - 3}px;width:${at.width * k + 8}px;height:${Math.max(at.height * k, 8) + 6}px`;
  if (top < pane.scrollTop + 24 || top > pane.scrollTop + pane.clientHeight - 60) pane.scrollTo({ top: top - pane.clientHeight / 3, behavior: "smooth" });
}

// ── the PDF ──
let drawing = 0;
async function draw(data) {
  const mine = ++drawing;
  open.pdf = data;
  const base = new URL(".", location.href).href;
  const doc = await pdfjs.getDocument({ data: data.slice(), standardFontDataUrl: `${base}standard_fonts/`, cMapUrl: `${base}cmaps/`, cMapPacked: true, isEvalSupported: false }).promise;
  const pane = $("pdf");
  const top = pane.scrollTop;
  const width = Math.max(200, pane.clientWidth - 32);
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
  pane.replaceChildren(...pages);
  zoom.fit = width;
  zoom.lay();
  pane.scrollTop = top;
  // Only the pages in sight are drawn: a long thesis would not fit into a tablet's memory.
  sight?.disconnect();
  sight = new IntersectionObserver(
    (seen) => {
      for (const { target: c, isIntersecting } of seen) {
        c.seen = isIntersecting;
        if (isIntersecting) paint(c);
        else {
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
  for (const c of $("pdf").querySelectorAll("canvas")) if (c.seen) paint(c);
  follow();
});
let turned;
addEventListener("resize", () => {
  clearTimeout(turned);
  turned = setTimeout(() => open?.pdf && !$("pdf").matches(".hidden") && $("pdf").clientWidth && draw(open.pdf), 250);
});

function view(which) {
  $("panes").dataset.view = which;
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
    tile("sync", "Follow cursor", settings.follow ? "On: the PDF shows where you write" : "Show in the PDF where you write", toggleFollow, { className: settings.follow ? "on" : "", ariaPressed: String(settings.follow) }),
    tile("clock", "Versions", "Save this state, or go back to an earlier one", history),
    tile("sliders", "Project options", P.isTypst(open.meta.main) ? "Name, format, and main file" : "Name, format, and TeX engine", options),
    tile("sparkles", "AI assistant", "Only in the desktop app so far", () => {}, { disabled: true }),
    tile("command", "Commands", "Find anything the app can do", commands),
    tile("tools", "Settings", "Text size, appearance, and updates", preferences),
    tile("info", "About OpenTeX", `Version ${VERSION}`, about, { className: "wide" }),
  );
  document.body.style.setProperty("--top", `${$("nine").getBoundingClientRect().bottom}px`);
  $("more").showModal();
}
$("more").onclick = (e) => void (e.target === $("more") && $("more").close()); // void: a handler that returns false undoes the tap, on a checkbox too
$("nine").onclick = more;

function panel(title, ...content) {
  $("panel-title").textContent = title;
  $("panel-body").replaceChildren(...content);
  if (!$("panel").open) $("panel").showModal();
}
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
      el("small", { textContent: `Version ${VERSION}` }),
      p("A local-first, free and open-source LaTeX studio for Linux, macOS, and Windows."),
      p("Licensed under the GNU Affero General Public License v3.0", el("br"), "by Anton-August Macklin"),
      el("hr"),
      p("Thank you for making use of our app! We want to make powerful typesetting as accessible and easy to approach as possible. If you don’t have experience contributing to open-source projects, feel free to send recommendations ", link("here", FEEDBACK), "!"),
      p("Visit and/or contribute to source at ", link(REPOSITORY, REPOSITORY), ", or help us achieve more natural and diverse translations on ", link("Weblate", WEBLATE), "!")),
  );
}

function preferences() {
  const updates = el("input", { type: "checkbox", checked: settings.updates });
  updates.onchange = () => (set({ updates: updates.checked }), guard(lookForUpdate)());
  panel(
    "Settings",
    row("Text size", "In the source", select([12, 13, 14, 15, 16, 18, 20, 24].map((n) => [n, `${n} pt`]), settings.size, (size) => (set({ size: Number(size) }), editor?.requestMeasure()))),
    row("Appearance", "", select([["system", "As the tablet"], ["light", "Light"], ["dark", "Dark"]], settings.look, (look) => set({ look }))),
    row("Look for updates", "Asks GitHub when the app starts. Nothing about you or your projects is sent.", updates),
    el("small", { textContent: `OpenTeX ${VERSION}` }),
  );
}

async function lookForUpdate() {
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
      if (!P.isText(rel) || f.size > 5e6) continue;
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
  $("tabs").dataset.on = name;
  for (const b of $("tabs").children) {
    b.classList.toggle("on", b.dataset.tab === name);
    b.ariaSelected = String(b.dataset.tab === name);
    if (b.dataset.tab === name) b.classList.remove("news");
  }
  for (const s of document.querySelectorAll("aside section")) s.classList.toggle("on", s.dataset.page === name);
  if (showIt && $("panes").classList.contains("no-side")) $("side").click();
  if (name === "outline") contentsList();
}
for (const b of $("tabs").children) b.onclick = () => tab(b.dataset.tab);
const news = (name) => $("tabs").dataset.on !== name && $("tabs").querySelector(`[data-tab="${name}"]`).classList.add("news");

function contentsList() {
  const items = open?.file ? outline(open.text, open.file) : [];
  const top = Math.min(...items.map((i) => i.level));
  $("outline").replaceChildren(
    ...items.map((i) => {
      const b = el("button", { textContent: i.title, onclick: guard(() => edit(open.file, i.line)) });
      b.style.paddingLeft = `${8 + 14 * (i.level - top)}px`;
      return el("li", {}, b);
    }),
    ...(items.length ? [] : [el("li", {}, el("p", { textContent: "This file has no sections yet." }))]),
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
  write: (path, data) => files.write(`${id}/${path}`, data),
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
  people: () => mine() && (people(), remark()),
  noted(a) {
    if (!mine() || !open.notes.apply(a)) return;
    open.notes.later();
    if (a.do === "add" || a.do === "reply") news("notes");
    notes();
  },
  said: () => mine() && (chat(), live.chat.at(-1).colour && news("notes")),
  ended(why) {
    if (!mine()) return;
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
  const node = await listen().catch((e) => (state("Not shared", "error"), Promise.reject(e)));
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
  began("Anyone with the invitation can join");
}
async function join(text) {
  const to = parseInvitation(text);
  await save();
  state("Connecting…");
  const { node, wire } = await dial(to).catch((e) => (state("Not joined", "error"), Promise.reject(e)));
  let waiting;
  let telling;
  let s;
  try {
    const arrived = new Promise((done, failed) => (waiting = { done, failed }));
    const on = listener(() => live === s && open?.id === s.project);
    const { ended } = on;
    s = new Guest(wire, node, to.code, settings.name, { ...on, ready: () => waiting.done(), ended: (why) => (waiting.failed(new Error(why)), ended(why)) });
    telling = setInterval(() => {
      const got = `Receiving the project… ${((s.link.received ?? 0) / 1e6).toFixed(1)} MB`;
      state(got);
    }, 500);
    await arrived;
    const { project, main, engine, format, bib } = s.info;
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
    await show(id);
    began("Joined");
    if (!["latex", "amslatex", "revtex"].includes(s.info.format)) tell("This is not a LaTeX project. You can edit it here, but compile it only in the desktop app so far.");
  } catch (e) {
    if (live && live === s) await stop();
    else if (s) await s.leave().catch(() => {});
    else node.close();
    state("Not joined", "error");
    throw e;
  } finally {
    clearInterval(telling);
  }
}
function began(text) {
  stayAwake(true);
  state(text, "ok");
  tab("people", true);
  people();
  notes();
  present();
}
async function stop() {
  const s = live;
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
function people() {
  if (!open) return;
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
    const b = el("button", { className: "person", onclick: guard(() => p.file && open.names.includes(p.file) && edit(p.file, p.line)) }, el("span", {}, p.name, el("br"), el("small", { textContent: p.file ? `${p.file}, line ${p.line}` : "no file open" })));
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

// ── what the app was opened with ──
let taking = Promise.resolve();
globalThis.opentexIncoming = () =>
  (taking = taking.then(
    guard(async () => {
      const f = await incoming();
      if (!f) return;
      for (const d of document.querySelectorAll("dialog[open]")) d.close();
      await save();
      if (f.path) {
        const [id, ...rest] = f.path.split("/");
        await show(id);
        if (open.names.includes(rest.join("/"))) await edit(rest.join("/"));
      } else await show(await P.fromTex(f));
    }),
  ));

for (const b of $("view").children) b.onclick = () => view(b.dataset.view);
$("side").onclick = () => ($("panes").classList.toggle("no-side"), dispatchEvent(new Event("resize")));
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
$("gallery").querySelector("header button").onclick = () => $("gallery").close();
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
$("compile").onclick = guard(() => (busy ? stopR() : run()));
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
  ]);
apply();
tab("files");
view("split");
guard(home)().then(() => (globalThis.opentexReady?.(), globalThis.opentexIncoming?.()));
guard(lookForUpdate)();
