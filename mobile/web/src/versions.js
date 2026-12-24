// Saved versions as the desktop app keeps them (core/history.py): archives in .opentex/history/, with a label in their comment.
import { strFromU8, strToU8, unzipSync } from "fflate";
import { files } from "./host.js";
import { contents, toZip } from "./project.js";

const folder = (id) => `${id}/.opentex/history/`;
const two = (n, w = 2) => String(n).padStart(w, "0");
export const stamp = (d) =>
  `${d.getFullYear()}${two(d.getMonth() + 1)}${two(d.getDate())}-${two(d.getHours())}${two(d.getMinutes())}${two(d.getSeconds())}-${two(d.getMilliseconds(), 3)}`;

/** Where an archive's end record is; its last field is the comment. */
function end(zip) {
  for (let i = zip.length - 22; i >= 0; i--) if (zip[i] === 0x50 && zip[i + 1] === 0x4b && zip[i + 2] === 5 && zip[i + 3] === 6) return i;
  throw new Error("Not an archive");
}
export function withComment(zip, text) {
  const at = end(zip);
  const said = strToU8(text);
  const out = new Uint8Array(at + 22 + said.length);
  out.set(zip.subarray(0, at + 22));
  out[at + 20] = said.length & 255;
  out[at + 21] = said.length >> 8;
  out.set(said, at + 22);
  return out;
}
export const comment = (zip) => strFromU8(zip.subarray(end(zip) + 22));

export async function saveVersion(id, label = "") {
  const now = new Date();
  const about = { label: label.replace(/[^\p{L}\p{N}_ .-]/gu, "").trim().slice(0, 60), created: now / 1000 };
  await files.write(`${folder(id)}${stamp(now)}.zip`, withComment(await toZip(id), JSON.stringify(about)));
}

export async function versions(id) {
  const found = [];
  for (const { path, time } of (await files.list()).filter((f) => f.path.startsWith(folder(id)) && f.path.endsWith(".zip")))
    try {
      const about = JSON.parse(comment(await files.read(path)) || "{}");
      found.push({ path, id: path.split("/").pop().slice(0, -4), label: about.label ?? "", created: about.created ?? time });
    } catch {
      // damaged: the others still count
    }
  return found.sort((a, b) => b.created - a.created);
}

/** Puts a version in place of the sources, which are saved as a version first. */
export async function restore(id, version) {
  const old = unzipSync(await files.read(version.path));
  await saveVersion(id, `Before restoring ${version.id}`);
  for (const f of await contents(id)) if (!(f in old)) await files.remove(`${id}/${f}`);
  for (const [f, data] of Object.entries(old)) if (!f.endsWith("/") && !f.startsWith("/") && !f.split("/").includes("..")) await files.write(`${id}/${f}`, data);
}
