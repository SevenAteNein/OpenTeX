import { basicSetup } from "codemirror";
import { EditorView, keymap } from "@codemirror/view";
import { indentWithTab } from "@codemirror/commands";
import { HighlightStyle, StreamLanguage, syntaxHighlighting } from "@codemirror/language";
import { stex } from "@codemirror/legacy-modes/mode/stex";
import { tags } from "@lezer/highlight";
import * as pdfjs from "pdfjs-dist/legacy/build/pdf.mjs"; // with what older tablets lack
import { files, pick, share } from "./host.js";
import { fileOf, issues } from "./log.js";
import * as P from "./project.js";
import { compile } from "./tex.js";
import { MEANING, NotStarted, REPORT, STEPS } from "./trouble.js";

pdfjs.GlobalWorkerOptions.workerSrc = "pdf.worker.js";
const $ = (id) => document.getElementById(id);
const el = (tag, set = {}, ...children) => {
  const e = Object.assign(document.createElement(tag), set);
  e.append(...children);
  return e;
};

let open = null; // { id, meta, names, file, pdf }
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
  $("status").textContent = "";
  $("issues").replaceChildren();
  $("pdf").replaceChildren(el("p", { className: "muted", textContent: "Compile to see the PDF." }));
  const main = names.includes(open.meta.main) ? open.meta.main : names.find(P.isText);
  await edit(main);
  try {
    await draw(await files.read(`${id}/${P.PDF}`));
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
          if (!u.docChanged) return;
          clearTimeout(unsaved);
          unsaved = setTimeout(guard(save), 700);
        }),
      ],
    });
  }
  list();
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
    const { pdf, log } = await compile(sources, meta.main, $("engine").value, say);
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
    await draw(pdf);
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

for (const b of $("view").children) b.onclick = () => view(b.dataset.view);
$("side").onclick = () => ($("panes").classList.toggle("no-side"), dispatchEvent(new Event("resize")));
$("back").onclick = guard(home);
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
view("split");
guard(home)();
