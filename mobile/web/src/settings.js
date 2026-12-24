// What somebody has chosen for the app on this tablet.
const KEY = "opentex";
const DEFAULTS = { size: 15, look: "system", updates: true, follow: false, name: "" };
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
}
export function choose(changes) {
  Object.assign(settings, changes);
  try {
    localStorage.setItem(KEY, JSON.stringify(settings));
  } catch {
    // it lasts until the app is closed
  }
  apply();
}
