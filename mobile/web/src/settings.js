// What somebody has chosen for the app on this tablet.
import { contrast, readable, tint } from "./oklch.js";
import { tinted } from "./host.js";

const KEY = "opentex";
const DEFAULTS = { size: 15, look: "system", accent: "", tint: null, updates: true, follow: false, auto: true, shades: true, macros: [], formulas: [], name: "", runs: [], welcomed: null };
let kept = {};
try {
  kept = JSON.parse(localStorage.getItem(KEY)) ?? {};
} catch {
  // private, or damaged: the defaults
}
export const settings = { ...DEFAULTS, ...kept }; // welcomed: whether somebody has answered the welcome, or needs none; null: nobody has looked yet
/** Whether the app has been here before, as far as the settings tell. An older version kept none until somebody changed one. */
export const USED = Object.keys(kept).length > 0 || Boolean(globalThis.navigator?.serviceWorker?.controller);

const dark = globalThis.matchMedia?.("(prefers-color-scheme: dark)"); // not in the tests
dark?.addEventListener("change", () => apply());
export function apply() {
  const root = document.documentElement;
  if (settings.look === "system") delete root.dataset.look;
  else root.dataset.look = settings.look;
  document.body.style.setProperty("--size", `${settings.size}px`);
  const bright = settings.look === "light" || (settings.look === "system" && !dark?.matches);
  const accent = settings.accent && readable(settings.accent, bright ? "#ffffff" : "#1c1c1e");
  for (const [name, value] of [["--accent", accent], ["--on-accent", accent && (contrast(accent, "#ffffff") >= 3 ? "#fff" : "#000")]])
    value ? root.style.setProperty(name, value) : root.style.removeProperty(name);
  root.dataset.shades = settings.shades ? "on" : "off";
}
/** Another accent, and the colours of the splash that go with it. The tablet's own first picture has to know them, too. */
export function paint(accent) {
  choose({ accent, tint: accent ? tint(accent).map((x) => Number(x.toFixed(5))) : null });
  tinted(settings.tint).catch(() => {});
}
/** Whether a project's R code may run. It is kept here and not in the project, or a project from somebody else could allow it itself. */
export const mayRun = (id) => settings.runs.includes(id);
export const allow = (id, yes) => choose({ runs: [...settings.runs.filter((x) => x !== id), ...(yes ? [id] : [])] });

export function choose(changes) {
  Object.assign(settings, changes);
  try {
    localStorage.setItem(KEY, JSON.stringify(settings));
  } catch {
    // it lasts until the app is closed
  }
  apply();
}
