// "New Project", as in the desktop app: the kinds of templates on the left, their first pages beside them, and the name below.
import { barred, ended } from "./bar.js";
import { $, el, lying } from "./dom.js";

const KINDS = { typst: "Typst" };
export const engineOf = (t) => KINDS[t.format] ?? t.engine;

/** The kinds that have templates, with the kinds within them. */
export function kinds({ categories, templates }) {
  const within = (id) => [id, ...categories.filter((c) => c.parent === id).map((c) => c.id)];
  return categories.map((c) => ({ ...c, all: within(c.id) })).filter((c) => templates.some((t) => c.all.includes(t.category)));
}
/** What a kind (none: all) and words leave of the templates. */
export function chosen(templates, kind, words) {
  const wanted = words.toLowerCase().split(/\s+/).filter(Boolean);
  return templates.filter((t) => {
    const said = `${t.name} ${t.description} ${(t.tags ?? []).join(" ")}`.toLowerCase();
    return (!kind || kind.all.includes(t.category)) && wanted.every((w) => said.includes(w));
  });
}

let ready = false;
let make = null;
/** The formats a tablet can translate a template into; its own needs no translation. */
export const others = (t) => [["typst", "Typst"], ["latex", "LaTeX"]].filter(([format]) => (format === "typst") !== (t.format === "typst"));

/** `create` gets the template, the name, and the format if that is another one. `choose` offers a list of [text, function] above a button. */
export function openGallery(known, create, choose) {
  const dialog = $("gallery");
  const [search, name, list, grid] = ["gallery-search", "gallery-name", "gallery-kinds", "templates"].map($);
  const { templates } = known;
  const all = kinds(known);
  let [kind, template, own] = [null, null, false]; // own: the name is the user's
  const allow = () => ($("gallery-create").disabled = $("gallery-as").disabled = !name.value.trim());
  const fill = (way) => {
    const some = chosen(templates, kind, search.value);
    const nothing = search.value.trim() ? "No template matches your search." : "No templates here.";
    grid.replaceChildren(...(some.length ? some.map(card) : [el("p", { className: "muted", textContent: nothing })]));
    grid.scrollTop = 0;
    mark();
    if (way && !matchMedia("(prefers-reduced-motion: reduce)").matches) grid.animate({ transform: [`translateY(${24 * way}px)`, "none"], opacity: [0, 1] }, { duration: 220, easing: "ease-out" });
  };
  const card = (t) => {
    const b = el("button", { type: "button", className: "card" }, el("img", { className: "sheet", src: `templates/${t.id}/preview.png`, alt: "", onload: lying, loading: "lazy" }), el("b", { textContent: t.name }), el("span", { textContent: engineOf(t) }));
    b.dataset.id = t.id;
    b.onclick = () => (template === t ? make("") : take(t)); // a second tap creates, as on the desktop
    return b;
  };
  const mark = () => {
    for (const b of grid.querySelectorAll(".card")) {
      b.classList.toggle("on", b.dataset.id === template.id);
      b.ariaPressed = String(b.dataset.id === template.id);
    }
  };
  const take = (t) => {
    template = t;
    $("gallery-about").replaceChildren(el("b", { textContent: t.name }), ` · ${engineOf(t)}`, el("br"), t.description);
    if (!own) name.value = t.id === "blank" ? "Untitled" : t.name;
    allow();
    mark();
  };
  const rows = [null, ...all].map((k) => {
    const b = el("button", { type: "button", textContent: k?.label ?? "All templates", className: k?.parent ? "within" : "" });
    b.onclick = () => {
      const way = Math.sign(rows.indexOf(b) - rows.findIndex((r) => r.classList.contains("on")));
      kind = k;
      light();
      b.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "smooth" });
      fill(way);
    };
    b.kind = k;
    return b;
  });
  const light = () => {
    for (const b of rows) {
      b.classList.toggle("on", b.kind === kind);
      b.ariaPressed = String(b.kind === kind);
    }
  };
  list.replaceChildren(...rows);
  search.value = "";
  search.oninput = () => fill(0);
  name.oninput = () => {
    own = !!name.value.trim();
    allow();
  };
  make = (format) => {
    const called = name.value.trim();
    if (!called) return name.focus();
    dialog.close();
    create(template, called, format);
  };
  $("gallery-foot").onsubmit = (e) => {
    e.preventDefault();
    make("");
  };
  $("gallery-as").onclick = () => choose(others(template).map(([format, said]) => [`Create as a ${said} project`, () => make(format)]), $("gallery-as"));
  $("gallery-cancel").onclick = () => dialog.close();
  if (!ready) (barred(grid), ended(list));
  ready = true;
  light();
  template = templates.find((t) => t.id === "article") ?? templates[0];
  fill(0);
  take(template);
  dialog.showModal();
}
