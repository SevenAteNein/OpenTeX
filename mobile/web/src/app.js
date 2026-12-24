import { basicSetup } from "codemirror";
import { EditorView, keymap } from "@codemirror/view";
import { indentWithTab, redo, redoDepth, undo, undoDepth } from "@codemirror/commands";
import { HighlightStyle, StreamLanguage, syntaxHighlighting } from "@codemirror/language";
import { stex } from "@codemirror/legacy-modes/mode/stex";
import { tags } from "@lezer/highlight";
import * as pdfjs from "pdfjs-dist/legacy/build/pdf.mjs"; // with what older tablets lack
import { gotoLine, openSearchPanel } from "@codemirror/search";
import { files, incoming, pick, pickFolder, share, visit, WHERE } from "./host.js";
import { fileOf, issues } from "./log.js";
import * as P from "./project.js";
import { apply, choose as set, settings } from "./settings.js";
import { find, parse } from "./synctex.js";
import { compile } from "./tex.js";
import { MEANING, NotStarted, REPORT, STEPS } from "./trouble.js";
import { newer, PAGE, VERSION } from "./updates.js";
import { restore, saveVersion, versions } from "./versions.js";

pdfjs.GlobalWorkerOptions.workerSrc = "pdf.worker.js";
const $ = (id) => document.getElementById(id);
const el = (tag, set = {}, ...children) => {
  const e = Object.assign(document.createElement(tag), set);
  e.append(...children);
  return e;
};

let open = null; // { id, meta, names, file, pdf, places }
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
  $("trouble-meaning").textContent = MEANING;
  $("trouble-steps").replaceChildren(...STEPS.map((s) => el("li", { textContent: s })));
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
$("menu").onclick = (e) => e.target === $("menu") && $("menu").close();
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
            ["Delete…", async () => (await ask(`Delete “${meta.name}” and all of its files? This can't be undone.`, undefined, "Delete")) && (await files.remove(p.id), home()), true],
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
  const names = await P.contents(id);
  open = { id, names, meta: await P.about(id, names), file: null, pdf: null };
  $("home").hidden = true;
  $("work").hidden = false;
  $("title").textContent = open.meta.name;
  $("engine").value = open.meta.engine in { xelatex: 1, lualatex: 1 } ? open.meta.engine : "pdflatex";
  $("status").textContent = "Ready to compile when you are!";
  $("issues").replaceChildren();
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
      if (n.endsWith(".tex")) options.unshift(["Use as the main file", async () => (await P.remember(open.id, (open.meta = { ...open.meta, main: n })), list())]);
      held(b, () => choose(options));
      if (n === open.meta.main) b.style.fontWeight = 600;
      return el("li", {}, b);
    }),
  );
}
async function again(file) {
  open.names = await P.contents(open.id);
  await edit(open.names.includes(file) ? file : open.names.find(P.isText));
}

const look = HighlightStyle.define([
  { tag: tags.tagName, color: "var(--accent)" },
  { tag: [tags.keyword, tags.atom], color: "var(--ok)" },
  { tag: tags.comment, color: "var(--muted)", fontStyle: "italic" },
  { tag: [tags.special(tags.variableName), tags.number, tags.string], color: "var(--warning)" },
  { tag: tags.bracket, color: "var(--muted)" },
  { tag: tags.invalid, color: "var(--error)" },
]);
async function edit(name, line) {
  await save();
  if (name !== open.file || !editor) {
    open.file = name ?? null;
    editor?.destroy();
    editor = new EditorView({
      parent: $("source"),
      doc: name ? await files.text(`${open.id}/${name}`) : "",
      extensions: [
        basicSetup,
        keymap.of([{ key: "Mod-Enter", run: () => (guard(run)(), true) }, indentWithTab]),
        StreamLanguage.define(stex),
        syntaxHighlighting(look),
        EditorView.lineWrapping,
        EditorView.contentAttributes.of({ autocapitalize: "off", autocorrect: "off", spellcheck: "true" }),
        EditorView.editable.of(!!name),
        EditorView.updateListener.of((u) => {
          if (u.selectionSet || u.docChanged) follow();
          if (!u.docChanged) return;
          steps();
          clearTimeout(unsaved);
          unsaved = setTimeout(guard(save), 700);
        }),
      ],
    });
  }
  list();
  steps();
  follow();
  if (line) {
    if ($("panes").dataset.view === "pdf") view("split");
    const at = editor.state.doc.line(Math.min(line, editor.state.doc.lines)).from;
    editor.dispatch({ selection: { anchor: at }, effects: EditorView.scrollIntoView(at, { y: "center" }) });
    editor.focus();
  }
}
async function save() {
  if (unsaved === null) return;
  clearTimeout(unsaved);
  unsaved = null;
  await files.write(`${open.id}/${open.file}`, editor.state.doc.toString());
}
document.addEventListener("visibilitychange", () => document.hidden && guard(save)());

async function run() {
  if (busy) return;
  busy = true;
  $("compile").disabled = true;
  const say = (t) => {
    $("status").textContent = t;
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
    const { pdf, synctex, log } = await compile(sources, meta.main, $("engine").value, say);
    if (open?.id !== id) return;
    const found = issues(log);
    const errors = found.filter((i) => i.kind === "error").length;
    if (!pdf && !errors) found.unshift({ kind: "error", text: "TeX made no PDF.", line: null, near: "" });
    $("issues").replaceChildren(
      ...found.map((i) => {
        const at = fileOf(i, texts, meta.main);
        const b = el("button", { textContent: i.text + (at ? ` (${at}, line ${i.line})` : "") });
        if (at) b.onclick = guard(() => edit(at, i.line));
        return el("li", { className: i.kind }, b);
      }),
      ...(found.length ? [] : [el("li", { className: "muted", textContent: "No issues. Isn't that wonderful?" })]),
    );
    if (!pdf) {
      $("panes").classList.remove("no-side");
      return say("Not compiled");
    }
    say(`Compiled in ${((performance.now() - start) / 1000).toFixed(1)} s`);
    await files.write(`${id}/${P.PDF}`, pdf);
    open.places = synctex && parse(synctex);
    if (synctex) await files.write(`${id}/${P.SYNCTEX}`, synctex);
    await draw(pdf);
    follow();
  } catch (e) {
    if (!(e instanceof NotStarted)) {
      say("Not compiled");
      throw e;
    }
    console.error(e.message, e.detail);
    say(e.message);
    $("issues").replaceChildren(el("li", { className: "error" }, el("button", { textContent: `${e.message} What to do…`, onclick: () => explain(e) })));
    $("panes").classList.remove("no-side");
    explain(e);
  } finally {
    busy = false;
    $("compile").disabled = false;
  }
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
  const sharp = Math.min(devicePixelRatio, 2);
  const pages = [];
  for (let n = 1; n <= doc.numPages; n++) {
    const page = await doc.getPage(n);
    const v = page.getViewport({ scale: 1 });
    const c = el("canvas");
    c.style.cssText = `width:${width}px;height:${(width * v.height) / v.width}px`;
    c.points = v.width;
    pages.push([c, page, width / v.width]);
  }
  if (mine !== drawing) return doc.loadingTask.destroy();
  pane.replaceChildren(...pages.map((p) => p[0]));
  pane.scrollTop = top;
  // Only the pages in sight are drawn: a long thesis would not fit into a tablet's memory.
  const sight = new IntersectionObserver(
    (seen) => {
      for (const s of seen) {
        const [c, page, scale] = pages[[...pane.children].indexOf(s.target)] ?? [];
        if (!c) continue;
        if (!s.isIntersecting) {
          c.width = c.height = 0;
          c.job?.cancel();
          c.job = null;
        } else if (!c.job) {
          const viewport = page.getViewport({ scale: scale * sharp });
          c.width = viewport.width;
          c.height = viewport.height;
          c.job = page.render({ canvas: c, viewport });
          c.job.promise.catch(() => {});
        }
      }
    },
    { root: pane, rootMargin: "600px" },
  );
  pages.forEach(([c]) => sight.observe(c));
  follow();
}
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

// ── the six buttons under the nine dots, as in the desktop app's toolbar ──
function more() {
  const tile = (icon, title, about, do_, set = {}) => {
    const b = el("button", { type: "button", onclick: () => ($("more").close(), guard(do_)()), ...set }, el("b", { textContent: title }), el("span", { textContent: about }));
    b.style.setProperty("--i", `url(icons/${icon}.svg)`);
    return b;
  };
  $("more-items").replaceChildren(
    tile("sync", "Follow cursor", settings.follow ? "On: the PDF shows where you write" : "Show in the PDF where you write", toggleFollow, { className: settings.follow ? "on" : "", ariaPressed: String(settings.follow) }),
    tile("clock", "Versions", "Save this state, or go back to an earlier one", history),
    tile("sliders", "Project options", "Name, main file and TeX engine", options),
    tile("sparkles", "AI assistant", "Only in the desktop app so far", () => {}, { disabled: true }),
    tile("command", "Commands", "Find anything the app can do", commands),
    tile("tools", "Settings", "Text size, appearance and updates", preferences),
  );
  document.body.style.setProperty("--top", `${$("nine").getBoundingClientRect().bottom}px`);
  $("more").showModal();
}
$("more").onclick = (e) => e.target === $("more") && $("more").close();
$("nine").onclick = more;

function panel(title, ...content) {
  $("panel-title").textContent = title;
  $("panel-body").replaceChildren(...content);
  if (!$("panel").open) $("panel").showModal();
}
$("panel-close").onclick = () => $("panel").close();
$("panel").onclick = (e) => e.target === $("panel") && $("panel").close();
const row = (title, about, control) => el("label", {}, el("span", {}, title, ...(about ? [el("small", { textContent: about })] : [])), control);
const select = (options, value, onchange) => {
  const s = el("select", { onchange: () => guard(onchange)(s.value) }, ...options.map(([v, t]) => el("option", { value: v, textContent: t })));
  s.value = value;
  return s;
};

function toggleFollow() {
  set({ follow: !settings.follow });
  if (settings.follow && $("panes").dataset.view === "source") view("split");
  if (settings.follow && !open.places) $("status").textContent = "Compile once to see your place in the PDF.";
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
      open.file = null; // its text has changed
      await again(file);
      $("status").textContent = "Version restored";
    });
    const when = new Date(v.created * 1000).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
    return el("li", {}, el("div", {}, v.label || when, ...(v.label ? [el("small", { textContent: when })] : [])), back);
  });
  panel("Versions", label, el("div", { className: "row" }, keep), all.length ? el("ul", {}, ...entries) : el("small", { textContent: "No versions yet. The desktop app shows those you save here, too." }));
}

const change = async (changes) => {
  await P.remember(open.id, (open.meta = { ...open.meta, ...changes }));
  $("title").textContent = open.meta.name;
  $("engine").value = open.meta.engine;
  list();
};
function options() {
  const name = el("input", { value: open.meta.name, autocomplete: "off" });
  name.onchange = guard(async () => (name.value.trim() ? change({ name: name.value.trim() }) : (name.value = open.meta.name)));
  const mains = open.names.filter((n) => n.endsWith(".tex"));
  panel(
    "Project options",
    row("Name", "", name),
    row("Main file", "Where TeX begins", select(mains.map((n) => [n, n]), open.meta.main, (main) => change({ main }))),
    row("TeX engine", "pdfLaTeX suits most documents. The others can use fonts of any script.", select([...$("engine").options].map((o) => [o.value, o.text]), $("engine").value, (engine) => change({ engine }))),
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
    ["Show or hide files and issues", () => $("side").click()],
    ["Follow the cursor in the PDF", toggleFollow],
    ["New file", () => $("add").click()],
    ["Save version", async () => (await save(), saveVersion(open.id), ($("status").textContent = "Version saved"))],
    ["Versions", history],
    ["Share", () => $("share").click()],
    ["Project options", options],
    ["Settings", preferences],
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
  const id = await pickFolder();
  if (id) await show(id);
});
$("update").onclick = guard(() => visit(PAGE));
$("where").textContent = `Projects folder: ${WHERE}`;
$("new").onclick = guard(gallery);
$("gallery").querySelector("header button").onclick = () => $("gallery").close();
$("import").onclick = guard(async () => {
  const f = await pick();
  if (f) await show(await P.fromZip(f));
});
$("compile").onclick = guard(run);
$("engine").onchange = guard(() => P.remember(open.id, (open.meta = { ...open.meta, engine: $("engine").value })));
$("add").onclick = guard(async () => {
  let name = (await ask("What should the file be called?", "chapter.tex"))?.split("/").map(P.tidy).join("/");
  if (!name) return;
  if (!/\.\w+$/.test(name)) name += ".tex";
  if (open.names.includes(name)) throw new Error(`There is a file called ${name} already.`);
  await files.write(`${open.id}/${name}`, "");
  await again(name);
});
$("share").onclick = () =>
  choose([
    ...(open.pdf ? [["Share the PDF", () => share(`${P.tidy(open.meta.name)}.pdf`, open.pdf)]] : []),
    ["Share the project as .zip", async () => (await save(), share(`${P.tidy(open.meta.name)}.zip`, await P.toZip(open.id)))],
  ]);
apply();
view("split");
guard(home)().then(globalThis.opentexIncoming);
guard(lookForUpdate)();
