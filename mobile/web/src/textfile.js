// Documents that are not in UTF-8: many older ones are in Latin-1 or what Windows had, and say so with inputenc. TeX reads such a
// file as it is, so it keeps its encoding, its line endings, and its byte order mark. The desktop app has the same in core/textfile.py.
const NAMES = {
  latin1: "windows-1252", isolatin: "windows-1252", isolatin1: "windows-1252", ansinew: "windows-1252", cp1252: "windows-1252", iso88591: "windows-1252",
  latin9: "iso-8859-15", isolatin9: "iso-8859-15", applemac: "macintosh", macosroman: "macintosh", utf8: "utf-8", utf8x: "utf-8", utf8unicode: "utf-8",
  koi8r: "koi8-r", koi8u: "koi8-u",
};
const SAYS =
  /^[^%\n]*\\usepackage\s*\[([^\]]*)\]\s*\{inputenc\}|^[^%\n]*\\inputencoding\s*\{([^}]*)\}|^%\s*!TEX\s+encoding\s*=\s*([^\n]+)|^%\s*Encoding:\s*([^\n]+)|^%[^\n]*-\*-[^\n]*coding:\s*([\w-]+)/im;

/** What a document says that it is in, as browsers call it; nothing if it says nothing that they know */
export function declared(text) {
  const m = SAYS.exec(text.slice(0, 20000));
  if (!m) return "";
  for (const name of m.slice(1).find((g) => g !== undefined).split(",").reverse()) {
    const plain = name.toLowerCase().replace(/[^a-z0-9]/g, "");
    for (const label of [NAMES[plain], name.trim().replace(/^cp(?=\d)/i, "windows-"), plain.replace(/^latin(?=\d)/, "iso-8859-")])
      try {
        if (label) return new TextDecoder(label).encoding;
      } catch {} // not known here
  }
  return "";
}
const starts = (b, ...mark) => mark.every((x, i) => b[i] === x);

/** → { text, way }: `way` is how to write it back; null for plain UTF-8. `usual`: what the project's main document says */
export function decode(data, usual = "") {
  let label = "utf-8";
  let mark = 0;
  if (starts(data, 0xef, 0xbb, 0xbf)) mark = 3;
  else if (starts(data, 0xff, 0xfe)) [label, mark] = ["utf-16le", 2];
  else if (starts(data, 0xfe, 0xff)) [label, mark] = ["utf-16be", 2];
  else {
    const says = declared(new TextDecoder("windows-1252").decode(data.subarray(0, 20000))) || usual;
    if (data.every((x) => x < 128)) label = says || label;
    else
      try {
        new TextDecoder("utf-8", { fatal: true }).decode(data);
      } catch {
        label = says && says !== "utf-8" ? says : "windows-1252"; // which knows every byte
      }
  }
  const raw = new TextDecoder(label, { ignoreBOM: true }).decode(data.subarray(mark));
  const crlf = raw.includes("\r\n") && !/(^|[^\r])\n/.test(raw);
  return { text: raw, way: label === "utf-8" && !mark && !crlf ? null : { label, mark: [...data.subarray(0, mark)], crlf } };
}

const letters = new Map(); // label → letter → byte
/** `text` as bytes, as the file was; in UTF-8 if it has a letter now that its encoding does not */
export function encode(text, way) {
  const utf8 = (t) => new TextEncoder().encode(t);
  if (!way) return utf8(text);
  text = text.replace(/\r\n/g, "\n");
  if (way.crlf) text = text.replace(/\n/g, "\r\n");
  const marked = (b) => Uint8Array.from([...way.mark, ...b]);
  if (way.label === "utf-8") return marked(utf8(text));
  if (way.label.startsWith("utf-16")) {
    const at = way.label === "utf-16le" ? 0 : 1;
    const b = new Uint8Array(2 * text.length);
    for (let i = 0; i < text.length; i++) [b[2 * i + at], b[2 * i + 1 - at]] = [text.charCodeAt(i) & 255, text.charCodeAt(i) >> 8];
    return marked(b);
  }
  if (!letters.has(way.label)) letters.set(way.label, new Map([...new TextDecoder(way.label).decode(Uint8Array.from({ length: 256 }, (_, i) => i))].map((c, i) => [c, i])));
  const known = letters.get(way.label);
  const b = new Uint8Array(text.length);
  for (let i = 0; i < text.length; i++) {
    const x = known.get(text[i]);
    if (x === undefined) return utf8(text);
    b[i] = x;
  }
  return b;
}
