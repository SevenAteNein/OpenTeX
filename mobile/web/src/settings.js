// What somebody has chosen for the app on this tablet.
const KEY = "opentex";
const DEFAULTS = { size: 15, look: "system", updates: true, follow: false, auto: true, shades: true, macros: [], formulas: [], name: "", runs: [] };
let kept = {};
try {
  kept = JSON.parse(localStorage.getItem(KEY)) ?? {};
} catch {
  // private, or damaged: the defaults
}
export const settings = { ...DEFAULTS, ...kept };

export function apply() {
  const root = document.documentElement;
  if (settings.look === "system") delete root.dataset.look;
  else root.dataset.look = settings.look;
  document.body.style.setProperty("--size", `${settings.size}px`);
  root.dataset.shades = settings.shades ? "on" : "off";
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
