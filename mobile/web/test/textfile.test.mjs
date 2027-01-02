// Documents that are not in UTF-8 come back as they were.
import assert from "node:assert/strict";
import { test } from "node:test";
import { declared, decode, encode } from "../src/textfile.js";

const bytes = (s) => Uint8Array.from(s, (c) => c.charCodeAt(0));

test("other encodings, line endings, and marks are kept", () => {
  for (const [raw, text] of [
    ["\\usepackage[latin1]{inputenc}\nGr\xf6\xdfe", "\\usepackage[latin1]{inputenc}\nGröße"],
    ["\\usepackage[applemac]{inputenc}\nGr\x9a\xa7e", "\\usepackage[applemac]{inputenc}\nGröße"],
    ["\\usepackage[cp1251]{inputenc}\n\xcf\xf0", "\\usepackage[cp1251]{inputenc}\nПр"],
    ["caf\xe9 \x81\xff", "café \x81ÿ"],
    ["\xef\xbb\xbff\xc3\xbcr", "für"],
    ["f\xc3\xbcr", "für"],
    ["\xff\xfeh\x00\xfc\x00", "hü"],
    ["one\r\ntwo\r\n", "one\r\ntwo\r\n"],
  ]) {
    const got = decode(bytes(raw));
    assert.equal(got.text, text);
    assert.deepEqual(encode(text.replaceAll("\r\n", "\n"), got.way), bytes(raw));
  }
});

test("the first umlaut, and a letter that is not in it", () => {
  const { way } = decode(bytes("\\usepackage[latin1]{inputenc}\n"));
  assert.deepEqual(encode("ä", way), bytes("\xe4"));
  assert.deepEqual(encode("ä", decode(bytes("plain"), "windows-1252").way), bytes("\xe4"));
  assert.deepEqual(encode("ж", way), new TextEncoder().encode("ж"));
  assert.equal(decode(bytes("plain")).way, null);
  assert.equal(declared("% \\usepackage[latin1]{inputenc}"), "");
});
