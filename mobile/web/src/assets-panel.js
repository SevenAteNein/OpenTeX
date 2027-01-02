// The Asset wizard: figures, tables, and ornaments of a document, and new ones. What it knows about the source, and each
// change to it, comes from the desktop app's own code (assets-worker.js). Offsets are counted in code points there.
import { $, el } from "./dom.js";

const TABS = [["figure", "Figures"], ["table", "Tables"], ["ornament", "Fleurons & dingbats"], ["field", "Forms & fields"]];
// As FIELDS and HAS in the desktop app's gui/assets.py
const FIELDS = {
  text: "Text (filled in on the screen)", check: "Box to tick (on the screen)", choice: "Choice from a list (on the screen)",
  blank: "Line to write on", tick: "Box to tick with a pen", letters: "A box for each letter", sign: "Line to sign on",
};
const HAS = {
  text: ["label", "name", "width", "height", "preset", "about", "most", "boxes", "required"], check: ["label", "name", "about", "on", "required"],
  choice: ["label", "name", "width", "choices", "preset", "about", "required"], blank: ["width"], tick: [], letters: ["count"], sign: ["label", "width"],
};
const ASKS = {
  label: ["Label", "What stands before it: Name, Date of birth"], name: ["Name of the data", "Made of the label"], width: ["Width", "4 cm"], height: ["Height", "Several lines: 3 cm"],
  choices: ["Choices", "With commas between them: yes, no, perhaps"], preset: ["Filled in already", "Nothing"], about: ["Description", "For those who cannot see the form"],
  most: ["Letters at most", "Any"], count: ["Number of boxes", "8"], boxes: ["A box for each letter"], required: ["Has to be filled in"], on: ["Ticked from the beginning"],
};
const PLACES = {
  float: "Where TeX finds room", here: "Exactly here", left: "On the left, with text around it", right: "On the right, with text around it",
  wide: "Across both columns", inline: "In the line, without a caption", other: "As it is in the source",
};
const TYPST_PLACES = { ...PLACES, here: "Here, in its place", float: "At the top or the bottom of a page" };
const LINES = { booktabs: "Above, below, and under the heading", lines: "Around every cell", none: "None", own: "As they are in the source" };
const GROUPS = { leaf: "Fleurons", flourish: "Flourishes", ornament: "Ornaments", break: "Breaks", corner: "Corners", picture: "Pictures", dingbat: "Dingbats", sign: "Signs" };
const HERE = new Set(["pifont", "pgfornament"]); // the tablets' TeX has no other ornaments
const IDLE = 60_000;

let worker = null;
let idle;
let count = 0;
const waiting = new Map();
/** One question to the desk; Python starts with the first. */
function desk(name, ...given) {
  clearTimeout(idle);
  if (!worker) {
    worker = new Worker(new URL("python/assets.js", location.href), { type: "module" });
    worker.onmessage = ({ data: { id, done, failed } }) => {
      const w = waiting.get(id);
      waiting.delete(id);
      failed === undefined ? w?.done(done) : w?.failed(new Error(failed));
    };
    worker.onerror = (e) => {
      for (const w of waiting.values()) w.failed(new Error(e.message || "Python could not be loaded."));
      waiting.clear();
      worker = null;
    };
  }
  return new Promise((done, failed) => {
    waiting.set(++count, { done, failed });
    worker.postMessage({ id: count, name, given });
  });
}
const rest = () => {
  clearTimeout(idle);
  idle = setTimeout(() => (worker?.terminate(), (worker = null)), IDLE); // TeX wants the memory, too
};

let ornaments = null;
const all = async () => (ornaments ??= await (await fetch("ornaments.json")).json());
const bare = (code) => code.replace(/\[[^\]]{0,5000}\]/g, "");
/** As file_of() and svg_of() in core/assets_typst.py */
export const fileOf = ({ code }) => `ornaments/${code.replace(/^\\([A-Za-z]+)(?:\[[^\]]*\])?(?:\{(\d+)\})?.*$/, (_, a, n) => a + (n ? `-${n}` : ""))}.svg`;
export const svgOf = ({ w, h, d }) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" width="${w / 50}pt" height="${h / 50}pt"><path d="${d}"/></svg>\n`;

export const saidWidth = (value) => {
  const m = /^([\d.]+)%$/.exec(value) ?? /^([\d.]*)\s*\\(?:line|text|column)width$/.exec(value);
  return m ? `${Number(((m[0].endsWith("%") ? 1 : 100) * (m[1] || 1)).toPrecision(6))} %` : value;
};
export function texWidth(said, typst, wrapped = false) {
  said = said.trim().replace(",", ".");
  let m = /^([\d.]+)\s*%$/.exec(said);
  if (m) {
    const share = Number(m[1]) / 100;
    if (!(share > 0 && share <= 2)) return null;
    return typst ? `${Number((share * 100).toPrecision(6))}%` : `${share === 1 ? "" : share}${wrapped ? "\\textwidth" : "\\linewidth"}`;
  }
  m = /^([\d.]+)\s*(cm|mm|in|pt|em|ex|pc|bp)$/.exec(said);
  if (m) return m[1] + m[2];
  return said === "" || /^[\d.]*\\[A-Za-z]+$/.test(said) ? said : null;
}

/** host: { text(), caret(), typst, apply(text, packages, imports), show(line), insert(code, inLine), pictures(), add(), picture(name), write(name, text) } */
export async function openAssets(host) {
  const box = $("assets");
  const dialect = host.typst ? "typst" : "latex";
  const now = { kind: "figure", n: null, path: [], which: 0, draft: "", cell: [0, 0], group: "leaf", chosen: "", how: "line", size: "", wide: "3 cm", env: host.typst ? "blank" : "text", values: {} };
  let out = null;
  let queue = Promise.resolve();
  const note = (text) => ($("assets-note").textContent = text);
  const guard = (f) => (...a) => (queue = queue.then(() => f(...a)).catch((e) => note(e.message)));

  const ask = (more) => desk("desk", { text: now.n === null ? now.draft : host.text(), dialect, kind: now.kind, n: now.n ?? 0, path: now.path, which: now.which, ...more });
  const list = () => desk("desk", { text: host.text(), dialect, kind: now.kind, n: now.n, path: now.path, which: now.which });

  /** A change: in the document at once, or in what is not in it yet */
  const change = guard(async (...what) => {
    const made = await ask({ do: what });
    if (now.n === null) now.draft = made.text;
    else await host.apply(made.text, made.packages, made.imports);
    if (made.said) note(made.said);
    await refresh();
  });
  async function refresh() {
    out = await list();
    now.n = out.n;
    let shown = out.shown;
    if (now.n === null) shown = now.draft ? (await ask({})).shown : null;
    if (shown?.path) now.path = shown.path;
    draw(shown);
    rest();
  }
  const go = guard(async (n, path = []) => {
    Object.assign(now, { n, path, which: 0, cell: [0, 0] });
    if (n === null && now.kind === "field") Object.assign(now, { values: {}, draft: await desk("field", now.env, {}, dialect) });
    else if (n === null) now.draft = now.kind === "table" ? await desk("start", "table", dialect) : "";
    await refresh();
    const item = out.items.find((i) => i.n === n);
    if (item) host.show(item.line);
  });
  const tab = guard(async (kind) => {
    Object.assign(now, { kind, n: null, path: [], which: 0, values: {}, draft: kind === "table" ? await desk("start", "table", dialect) : kind === "field" ? await desk("field", now.env, {}, dialect) : "" });
    await refresh();
  });

  // ── the controls ──
  const row = (title, ...controls) => el("div", { className: "row" }, el("span", { textContent: title }), el("div", {}, ...controls.filter(Boolean)));
  const button = (text, do_, set = {}) => el("button", { type: "button", textContent: text, onclick: do_, ...set });
  const entry = (name, value, do_, hint = "", set = {}) => el("input", { ariaLabel: name, value, placeholder: hint, autocomplete: "off", spellcheck: false, onchange: (e) => do_(e.target.value.trim()), ...set });
  const pick = (name, options, value, do_) => {
    const s = el("select", { ariaLabel: name, onchange: () => do_(s.value) }, ...options.map(([v, t]) => el("option", { value: v, textContent: t })));
    s.value = value;
    return s;
  };
  const segments = (name, options, value, do_) => {
    const s = el("div", { className: "choice", role: "group", ariaLabel: name });
    s.append(...options.map(([v, t]) => button(t, () => do_(v), { className: v === value ? "on" : "", ariaPressed: String(v === value) })));
    return s;
  };

  function common(shown) {
    const places = host.typst ? TYPST_PLACES : PLACES;
    const place = (p, w) => change("place", p, w);
    const inline = shown.place === "inline";
    return [
      row("Position", pick("Position", [...out.places, ...(shown.place === "other" ? ["other"] : [])].map((p) => [p, places[p]]), shown.place, (p) => place(p, shown.where)),
        (shown.place === "float" || shown.place === "wide") && entry("Allowed places", shown.where, (w) => place(shown.place, w), host.typst ? "t, b" : "htbp", { className: "short" })),
      !inline && out.spread && row("Alignment", segments("Alignment", [["left", "Left"], ["center", "Middle"], ["right", "Right"]], shown.side, (s) => change("side", s))),
      !inline && row(shown.each ? "Caption for all" : "Caption", entry("Caption", shown.caption, (t) => change("caption", t), "None")),
      !inline && row("Label", entry("Label", shown.label, (t) => change("label", t), now.kind === "figure" ? "fig:…" : "tab:…")),
    ];
  }

  const choose = async () => {
    const name = await host.add();
    if (!name) return;
    if (now.n === null && !now.draft) now.draft = await desk("start", "figure", dialect, [name]);
    else return name;
  };
  function figure(shown) {
    const first = guard(async (name) => {
      name ||= await host.add();
      if (!name) return refresh();
      now.draft = await desk("start", "figure", dialect, [name]);
      await refresh();
    });
    const files = [["", "Choose a picture"], ...host.pictures().map((p) => [p, p]), ["+", "Another picture…"]];
    if (!shown) return [row("Picture", pick("Picture", files, "", (v) => v && first(v === "+" ? "" : v)))];
    const name = shown.images[now.which] ?? "";
    if (name && !files.some(([v]) => v === name)) files.splice(1, 0, [name, name]);
    const picture = el("div", { id: "assets-picture", textContent: shown.images.length ? "" : "Drawn in the source" });
    if (name) host.picture(name).then((url) => picture.replaceChildren(url ? el("img", { src: url, alt: "" }) : "No preview"));
    const width = (said) => {
      const value = texWidth(said, host.typst, shown.env === "wrapfigure");
      return value === null ? note("A width is a share of the line, such as 80 %, or has a unit, such as 6 cm.") : change("width", value);
    };
    const share = /^([\d.]+) %$/.exec(saidWidth(shown.width));
    const trim = (i) => (v) => change("trim", shown.trim.map((t, k) => (k === i ? v : t)));
    const file = async (v) => {
      const chosen = v === "+" ? await choose() : v;
      return chosen ? change("file", chosen) : guard(refresh)();
    };
    const beside = async () => {
      const chosen = await choose();
      if (chosen) change("beside", chosen);
    };
    const several = shown.images.length > 1;
    return [
      row("Picture", picture, el("div", { className: "stack" }, ...[
        several && pick("Which of the pictures", shown.images.map((n, i) => [String(i), `${i + 1}: ${n.split("/").pop()}`]), String(now.which), (v) => ((now.which = Number(v)), guard(refresh)())),
        name && pick("Picture", files, name, file),
        name && button("Add one beside it…", beside)].filter(Boolean))),
      name && row("Width", el("input", { type: "range", min: 10, max: 100, value: share ? share[1] : 100, ariaLabel: "Width in percent of the line", onchange: (e) => width(`${e.target.value} %`) }), entry("Width", saidWidth(shown.width), width, "Its own", { className: "short" })),
      several && row("Captions", segments("Captions", [[false, "One for all"], [true, "One for each"]], shown.each, (v) => change("each", v))),
      shown.each && row("This picture", entry("Caption of this picture", shown.own, (t) => change("own", t), "None")),
      ...common(shown),
      name && row("Description", entry("Description", shown.alt, (t) => change("option", "alt", t), "For those who cannot see the picture")),
      name && !host.typst && row("Crop", ...["left", "below", "right", "above"].map((side, i) => entry(`Crop: ${side}`, shown.trim[i] === "0" ? "" : shown.trim[i], trim(i), side))),
      name && !host.typst && row("Rotation", entry("Rotation", shown.angle, (t) => change("option", "angle", /^-?[\d.]+$/.test(t) && Number(t) ? t : ""), "0°", { className: "short", inputMode: "numeric" })),
    ];
  }

  function table(shown) {
    if (!shown.rows) return [el("p", { className: "muted", textContent: "This table has something in it that cannot be shown as a plain grid. Its cells are changed in the source; the rest can be changed here." }), ...common(shown)];
    const [r, c] = [Math.min(now.cell[0], shown.rows.length - 1), Math.min(now.cell[1], shown.columns.length - 1)];
    now.cell = [r, c];
    const grid = el("table", { id: "assets-cells" });
    let current = null;
    shown.rows.forEach((cells, y) => {
      const line = el("tr");
      let x = 0;
      for (const cell of [...cells, ...Array(Math.max(0, shown.columns.length - cells.reduce((a, b) => a + b.span, 0))).fill({ text: "", span: 1 })]) {
        const at = [y, x];
        if (y === r && x <= c && c < x + cell.span) current = cell;
        const mark = () => {
          now.cell = at;
          for (const t of grid.querySelectorAll(".on")) t.classList.remove("on");
          td.classList.add("on");
          tools.replaceChildren(...buttons(cell));
        };
        const inside = cell.table
          ? button("Table ›", () => go(now.n, [...now.path, [y, cells.indexOf(cell)]]), { onfocus: mark, className: "link" })
          : el("input", { value: cell.text, ariaLabel: `Row ${y + 1}, column ${x + 1}`, autocomplete: "off", autocapitalize: "off", spellcheck: false, onfocus: mark,
              onchange: (e) => change("cell", ...at, e.target.value.trim()),
              onpaste: (e) => {
                const text = e.clipboardData.getData("text/plain");
                if (/\t|\n/.test(text.trim())) (e.preventDefault(), change("paste", ...at, text));
              } });
        inside.style.textAlign = { c: "center", r: "right" }[shown.columns[x]] ?? "left";
        const td = el("td", { colSpan: cell.span, className: y === r && x === c ? "on" : "" }, inside);
        line.append(td);
        x += cell.span;
      }
      grid.append(line);
    });
    const act = (what) => change("grid", ...now.cell, what);
    const buttons = (cell) => [
      button("+ Row", () => act("row+")), button("− Row", () => act("row")), button("+ Column", () => act("col+")), button("− Column", () => act("col")),
      cell?.span > 1 ? button("Split", () => act("split")) : button("Merge with the next", () => act("merge")),
      ...(cell?.table ? [button("Table into text", () => change("flat", ...now.cell))] : [button("Table in this cell", () => change("put", ...now.cell))]),
      segments("Alignment of this column", [["l", "Left"], ["c", "Middle"], ["r", "Right"]], shown.columns[now.cell[1]], act),
    ];
    const tools = el("div", { id: "assets-tools" }, ...buttons(current));
    const way = now.path.length && el("div", { id: "assets-way" }, button("Back", () => go(now.n, now.path.slice(0, -1))), el("small", { textContent: ["Table", ...now.path.map(([y, x]) => `Row ${y + 1}, cell ${x + 1}`)].join(" › ") }));
    return [way, el("div", { className: "wide" }, grid), tools,
      row("Lines", pick("Lines", Object.entries(LINES).filter(([k]) => k !== "own" || shown.style === "own"), shown.style, (v) => v !== "own" && act(v))), ...common(shown)];
  }

  async function ornament(shown) {
    const every = (await all()).filter((o) => host.typst || HERE.has(o.package));
    const letter = button("Begin the paragraph at the cursor with a large letter", guard(async () => {
      const made = await desk("desk", { text: host.text(), dialect, kind: "ornament", do: ["letter", [...host.text().slice(0, host.caret())].length] });
      if (made.said) return note(made.said);
      await host.apply(made.text, made.packages, made.imports);
      now.n = made.n;
      await refresh();
    }));
    if (shown?.env === "lettrine" || shown?.env === "dropcap") {
      const o = shown.options;
      const tall = host.typst ? "height" : "lines";
      const option = (key, name, hint) => row(name, entry(name, o[key], (v) => change("option", key, v), hint, { className: "mid" }));
      return [option(tall, "Height in lines", "2"), ...(host.typst ? [] : [option("lhang", "Into the margin", "0 to 1: how much of the letter"), option("loversize", "Larger by", "0.1 is a tenth"), option("lraise", "Raised by", "0.1 is a tenth"), option("findent", "Space after it", "2pt"), option("nindent", "Indent of the next lines", "0pt")])];
    }
    const item = out.items.find((i) => i.n === now.n);
    const mine = shown?.env === "svg" ? every.find((o) => fileOf(o).split("/").pop() === shown.file.split("/").pop())?.code : item?.code;
    const chosen = bare(now.n === null ? now.chosen : (mine ?? ""));
    const groups = Object.entries(GROUPS).filter(([g]) => every.some((o) => o.group === g));
    if (!groups.some(([g]) => g === now.group)) now.group = groups[0][0];
    const drawn = now.n === null ? now.chosen.includes("pgfornament") : ["pgfornament", "svg"].includes(shown?.env);
    const take = guard(async (o) => {
      if (host.typst) await host.write(fileOf(o), svgOf(o));
      if (now.n !== null) return void change("code", host.typst ? fileOf(o) : o.code);
      now.chosen = o.code;
      await refresh();
    });
    const wide = (said) => {
      const value = texWidth(said, false);
      if (value === null) return;
      now.wide = said;
      if (now.n !== null) change("option", "width", value);
    };
    return [
      letter,
      el("div", { id: "assets-how" }, ...[pick("Kind of ornament", groups, now.group, (g) => ((now.group = g), guard(refresh)())),
        now.n === null && pick("Where the ornament goes", [["line", "In the line"], ["break", "Between paragraphs"]], now.how, (v) => (now.how = v)),
        now.n === null && !drawn && pick("Size", [["", "As the text"], ["large", "Larger"], ["Large", "Large"], ["LARGE", "Very large"], ["Huge", "Huge"]], now.size, (v) => (now.size = v)),
        drawn && entry("Width of the ornament", now.n === null ? now.wide : shown.options.width, wide, "3 cm", { className: "short" })].filter(Boolean)),
      el("div", { id: "assets-ornaments" }, ...every.filter((o) => o.group === now.group).map((o) => {
        const b = button("", () => take(o), { className: `${o.w > 2.4 * o.h ? "long" : ""}${bare(o.code) === chosen ? " on" : ""}`, ariaLabel: bare(o.code) });
        b.innerHTML = `<svg viewBox="0 0 ${o.w} ${o.h}" aria-hidden="true"><path fill="currentColor" d="${o.d}"/></svg>`;
        return b;
      })),
    ];
  }
  async function field(shown) {
    const env = shown?.env ?? now.env;
    const values = shown?.values ?? now.values;
    const put = guard(async (key, value) => {
      if ((key === "width" || key === "height") && value) {
        const size = texWidth(value, host.typst);
        if (size === null) return note("A width is a share of the line, such as 80 %, or has a unit, such as 6 cm.");
        value = size;
      }
      if (now.n !== null) return void change("field", key, value);
      now.values = { ...now.values, [key]: value };
      await sketch();
    });
    const kinds = Object.entries(FIELDS).filter(([k]) => !host.typst || ["blank", "tick", "letters", "sign"].includes(k));
    const number = (key) => key === "most" || key === "count";
    return [
      row("Kind", now.n === null ? pick("Kind of field", kinds, env, guard(async (v) => ((now.env = v), await sketch()))) : el("span", { textContent: FIELDS[env] })),
      ...HAS[env].filter((k) => k !== "boxes" || Number(values.most) > 0).map((key) => {
        const [name, hint] = ASKS[key];
        if (!hint) return row("", el("label", { className: "tick" }, el("input", { type: "checkbox", checked: Boolean(values[key]), onchange: (e) => put(key, e.target.checked) }), name));
        const said = key === "width" || key === "height" ? saidWidth(String(values[key] ?? "")) : String(values[key] || "");
        return row(name, entry(name, said, (v) => put(key, number(key) ? Number(v) || 0 : v), hint, number(key) ? { className: "short", inputMode: "numeric" } : {}));
      }),
    ];
  }
  /** The source of the field that is not in the document yet */
  async function sketch() {
    const v = { ...now.values };
    if (v.label && (now.env === "text" || now.env === "choice") && !/[:?]\s*$/.test(v.label)) v.label += ": ";
    now.draft = await desk("field", now.env, v, dialect);
    await refresh();
  }
  function made() {
    if (now.kind !== "ornament") return now.draft;
    if (!now.chosen) return "";
    const line = now.how === "line";
    if (host.typst) {
      const size = now.chosen.includes("pgfornament") ? `width: ${texWidth(now.wide, false) || "3cm"}` : `height: ${{ "": "0.8em", large: "1.1em", Large: "1.6em", LARGE: "2.2em", Huge: "3em" }[now.size]}`;
      const code = `box(image("${fileOf({ code: now.chosen })}", ${size}))`;
      return line ? `#${code}` : `#align(center, ${code})`;
    }
    const code = now.chosen.replace(/width=[^\]]*/, () => `width=${texWidth(now.wide, false) || "3cm"}`);
    const big = now.size && !code.includes("pgfornament") ? `\\${now.size} ` : "";
    return line ? (big ? `{${big}${code}}` : code) : `\\begin{center}\n  ${big}${code}\n\\end{center}`;
  }

  async function draw(shown) {
    const words = { figure: "New figure", table: "New table", ornament: "New ornament", field: "New field" };
    $("assets-tabs").replaceChildren(...TABS.map(([k, t]) => button(t, () => tab(k), { className: k === now.kind ? "on" : "", role: "tab", ariaSelected: String(k === now.kind) })));
    const same = (n, path) => n === now.n && JSON.stringify(path) === JSON.stringify(now.path);
    $("assets-list").replaceChildren(
      button(words[now.kind], () => go(null), { className: now.n === null ? "on new" : "new" }),
      ...out.items.flatMap((i) => [
        el("button", { type: "button", onclick: () => go(i.n), className: same(i.n, []) ? "on" : "" }, el("span", { textContent: i.title || words[now.kind].slice(4) }), el("small", { textContent: `Line ${i.line}` })),
        ...i.within.map((p) => button(`${"\u2003".repeat(p.length)}↳ Row ${p.at(-1)[0] + 1}, cell ${p.at(-1)[1] + 1}`, () => go(i.n, p), { className: same(i.n, p) ? "on" : "" })),
      ]),
    );
    const top = $("assets-form").scrollTop;
    const rows = now.kind === "field" ? await field(shown) : now.kind === "ornament" ? await ornament(shown) : now.kind === "table" ? table(shown) : figure(shown);
    $("assets-form").replaceChildren(...rows.filter(Boolean));
    $("assets-form").scrollTop = top;
    $("assets-ok").hidden = now.n !== null;
    $("assets-ok").disabled = !made();
    $("assets-remove").hidden = now.n === null;
    note(now.n === null ? "" : "Changes go into the source at once. Undo takes them back.");
  }

  $("assets-ok").onclick = guard(async () => {
    const code = made();
    if (!code) return;
    const inLine = now.kind === "field" ? true : now.kind === "ornament" ? now.how === "line" : /^(?:\\includegraphics|#image|\\begin\{tabular|#table)/.test(code);
    const text = host.text();
    const place = await desk("room", text, dialect, [...text.slice(0, host.caret())].length, inLine);
    const at = await host.insert(code, inLine, [...text].slice(0, place).join("").length);
    const next = await desk("desk", { text: host.text(), dialect, kind: now.kind, caret: at });
    Object.assign(now, { n: next.n, draft: "", chosen: "", path: [], values: {} });
    if (next.n !== null) await host.apply(host.text(), next.packages, next.imports);
    await refresh();
  });
  $("assets-remove").onclick = () => change("remove");
  $("assets-close").onclick = () => box.close();
  box.onclick = (e) => void (e.target === box && box.close());
  $("assets-list").replaceChildren();
  $("assets-form").replaceChildren(el("p", { className: "muted", textContent: "Starting…" }));
  $("assets-ok").hidden = $("assets-remove").hidden = true;
  note("");
  box.showModal();
  await (queue = queue.then(async () => {
    const at = await desk("desk", { text: host.text(), dialect, kind: "figure", caret: [...host.text().slice(0, host.caret())].length });
    Object.assign(now, { kind: at.kind ?? "figure", n: at.n });
    await refresh();
  }).catch((e) => note(e.message)));
}
