// Whether there is a newer version: asked on the internet, and only if the settings allow it.
export const VERSION = globalThis.OPENTEX_VERSION ?? "0"; // filled in by build.mjs
export const COMMIT = globalThis.OPENTEX_COMMIT ?? "0"; // which change of the repository this is: scripts/version.py
const LATEST = "https://api.github.com/repos/SevenAteNein/OpenTeX/releases/latest";
// As in the desktop app: gui/help.py.
export const REPOSITORY = "https://www.github.com/SevenAteNein/OpenTeX";
export const FEEDBACK = "https://github.com/SevenAteNein/OpenTeX/issues/new";
export const WEBLATE = "https://hosted.weblate.org/engage/opentex/";
export const PAGE = "https://github.com/SevenAteNein/OpenTeX/releases/latest";

export function isNewer(a, b) {
  const [x, y] = [a, b].map((v) => v.replace(/^v/, "").split(".").map(Number));
  for (let i = 0; i < Math.max(x.length, y.length); i++) if ((x[i] ?? 0) !== (y[i] ?? 0)) return (x[i] ?? 0) > (y[i] ?? 0);
  return false;
}

/** The newer version's number, or null: also when nothing was published yet or the tablet is offline. */
export async function newer(ask = fetch) {
  try {
    const answer = await ask(LATEST, { headers: { Accept: "application/vnd.github+json" }, credentials: "omit", referrerPolicy: "no-referrer" });
    if (!answer.ok) return null;
    const tag = String((await answer.json()).tag_name ?? "");
    return /^v?\d+(\.\d+)+$/.test(tag) && isNewer(tag, VERSION) ? tag.replace(/^v/, "") : null;
  } catch {
    return null;
  }
}
