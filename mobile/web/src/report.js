// "Report a problem": what helps to find it, without names. Nothing is sent: GitHub opens with it, where the person sends it or not.
const ISSUES = "https://github.com/SevenAteNein/OpenTeX/issues/new";
const MOST = 7000; // signs of an address that GitHub still takes

/** Without what says who or where somebody is. `names`: of the projects and of the person */
export function scrub(text, names = []) {
  for (const name of [...names].filter((n) => n && n.length > 2).sort((a, b) => b.length - a.length)) text = text.replaceAll(name, "<name>");
  return text
    .replace(/opentex:\/\/\S+/g, "<invitation>")
    .replace(/[\w.+-]{1,64}@[\w-]+(?:\.[\w-]+)+/g, "<e-mail>")
    .replace(/https?:\/\/[\w-]+\.[\w-]+\.ts\.net\S*/g, "<address>")
    .replace(/\b(?!127\.0\.0\.1\b)\d{2,3}(?:\.\d{1,3}){3}\b(?!\.\d)/g, "<address>");
}
export const kinds = (names) => {
  const many = new Map();
  for (const n of names) many.set(/\.[^./]+$/.exec(n)?.[0].toLowerCase() ?? "without an ending", (many.get(/\.[^./]+$/.exec(n)?.[0].toLowerCase() ?? "without an ending") ?? 0) + 1);
  return [...many].sort((a, b) => b[1] - a[1]).slice(0, 10).map(([k, n]) => `${n} × ${k}`).join(", ");
};
export const list = (title, rows) => `### ${title}\n${Object.entries(rows).filter(([, v]) => v).map(([k, v]) => `- ${k}: ${v}`).join("\n")}\n`;
/** → [GitHub's page for a new issue with this in it, whether all of it fits into an address] */
export function address(title, body) {
  const make = (b) => `${ISSUES}?title=${encodeURIComponent(title)}&body=${encodeURIComponent(b)}`;
  if (make(body).length <= MOST) return [make(body), true];
  let cut = [...body];
  while (make(cut.join("")).length > MOST - 200) cut = cut.slice(0, Math.floor(cut.length * 0.9));
  return [make(`${cut.join("").trimEnd()}\n\n(The rest was copied: please paste it here.)`), false];
}

const heard = []; // the last errors, only in memory
export const errors = () => heard.join("\n\n");
export function note(e) {
  const said = String(e?.stack || e?.message || e).split("\n").slice(0, 12).join("\n").replaceAll(globalThis.location?.origin ?? "\0", "");
  if (heard.at(-1) !== said) heard.push(said);
  heard.splice(0, heard.length - 4);
}
