// The sidebar's files: the project as a drawn tree, what a compilation made below a wave, and capsules that say what a
// file is for. As the desktop app's gui/filetree.py.
import { el } from "./dom.js";

const ROLES = {
  root: ["ROOT", "The main document: what is compiled"],
  output: ["OUTPUT", "What the last compilation made"],
  format: ["FORMAT", "The document's formatting: its packages and settings"],
  bib: ["BIB'GRAPHY", "The entries of the bibliography"],
  macros: ["ALIASES & MACROS", "Short names and commands that the document defines for itself"],
  branch: ["BRANCH", "A folder with a part of the document"],
  config: ["BRANCH CONFIG", "Sets up a part of the document, and reads the files that it consists of"],
  leaf: ["LEAF", "Text of the document: the main document reads it, or a branch does"],
  embeds: ["GRAPHIC EMBEDS", "Pictures or fonts that go into the document"],
  makefile: ["MAKEFILE", "Instructions for make, which can build the document"],
  pidgin: ["PIDGIN CONFIG", "How microtype sets one font: protrusion, expansion, and spacing"],
  package: ["PKG. SOURCE", "A package or class of the project's own"],
};
const svg = (width, height, inside) => {
  const box = el("div");
  box.innerHTML = `<svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" aria-hidden="true">${inside}</svg>`;
  return box.firstChild;
};
const FOLDER = `<g stroke-width="37.275" transform="matrix(0.05132959 0 0 0.05608603 0.81882 -36.1873)"><path d="M211.649 958.351 195.322 700.532c-.543-8.572 6.749-15.338 15.339-15.338h141.863c4.295 0 8.283 1.534 11.35 4.294l5.579 41.852c3.068 2.761 7.056 4.295 11.351 4.295h165.227c8.59 0 15.339 6.749 15.339 15.338v42.948"/><path d="M298.772 793.921h325.793c11.044 0 18.406 11.044 14.111 21.168l-62.581 150.318c-2.454 5.829-7.976 9.51-14.112 9.51H228.215c-9.203 0-16.566-7.363-16.566-16.566 0-2.454.614-4.908 1.534-7.055l71.478-147.865c2.454-5.829 7.976-9.51 14.111-9.51z"/></g>`;
const FORK = `${FOLDER}<path d="M21.5 24v8" stroke-width="2"/><path d="M13.5 24h16" stroke-width="2" stroke-linecap="round"/>`;
const WAVE = `<path d="M${Array.from({ length: 480 }, (_, k) => `${k} ${(11.5 + 2.4 * Math.sin((k / 17.8) * 2 * Math.PI)).toFixed(2)}`).join("L")}"/>`;

/** The bar at the end of a folder's twig: two halves, which turn into an arrow as it opens */
const bar = () => {
  const s = svg(14, 14, '<path d="M8 7V1.3"/><path d="M8 7v5.7"/>');
  s.classList.add("twigend");
  return s;
};
const small = () => {
  const s = svg(20, 14, FOLDER);
  s.setAttribute("viewBox", "9.5 1 25.7 18");
  s.classList.add("small");
  return s;
};
const capsule = (what) => (what ? [el("small", { className: ROLES[what][0].length > 12 ? "long" : "", textContent: ROLES[what][0], title: ROLES[what][1] })] : []);

/** `button(name)` makes the button of a file; `pdf` is null or [name, button]; `role(path)`: a key of ROLES for a file or folder, if any; `shut`: the folders that are closed;
 * `reveal`: what a tap on the project's folder does, if anything */
export function tree(into, { names, pdf, role, shut, button, reveal }) {
  const top = { folders: new Map(), files: [] };
  for (const name of names) {
    let at = top;
    const path = name.split("/");
    path.slice(0, -1).forEach((part, i) => {
      if (!at.folders.has(part)) at.folders.set(part, { path: path.slice(0, i + 1).join("/"), folders: new Map(), files: [] });
      at = at.folders.get(part);
    });
    at.files.push(name);
  }
  const entry = (b, name, what, said) => {
    b.append(el("span", { textContent: name }), ...capsule(what));
    b.title = said;
    return el("li", {}, b);
  };
  const branch = ({ folders, files }) =>
    el(
      "ul",
      {},
      ...[...folders].map(([name, folder]) => {
        const b = el("button", { className: "folder", ariaExpanded: String(!shut.has(folder.path)) }, bar(), small(), el("span", { textContent: name }), ...capsule(role(folder.path)));
        const inside = branch(folder);
        inside.hidden = shut.has(folder.path);
        b.onclick = () => {
          inside.hidden = !inside.hidden;
          b.ariaExpanded = String(!inside.hidden);
          if (inside.hidden) shut.add(folder.path);
          else shut.delete(folder.path);
        };
        return el("li", {}, b, inside);
      }),
      ...files.map((name) => entry(button(name), name.split("/").pop(), role(name), name)),
    );
  const all = branch(top);
  const fork = svg(40, 32, FORK);
  into.replaceChildren(reveal ? el("button", { className: "fork", ariaLabel: "Show the project in the Files app", title: "Show in the Files app", onclick: reveal }, fork) : fork, all);
  if (!pdf) return;
  all.className = "goes";
  all.lastChild?.append(el("i", { className: "dots" }));
  into.append(el("div", { className: "wave" }, svg(480, 25, WAVE)), el("ul", { className: "made" }, entry(pdf[1], pdf[0], "output", pdf[0])));
}
