"""The text of a document's files, and how to write it back.

Not every document is in UTF-8: many older ones are in Latin-1 or what Windows had, and say so with inputenc. TeX reads such a file
as it is, so it has to keep its encoding, its line endings, and its byte order mark. What cannot be read for certain is still
written back as it was."""

from __future__ import annotations

import codecs
import os
import re
from pathlib import Path

_INPUTENC = {  # the options of inputenc, and the names that editors write into a comment
    "ansinew": "cp1252", "applemac": "mac_roman", "macosroman": "mac_roman", "macce": "mac_latin2", "latin9": "iso8859_15",
    "isolatin": "latin_1", "isolatin1": "latin_1", "isolatin2": "iso8859_2", "isolatin9": "iso8859_15", "windowslatin1": "cp1252",
    "cp437de": "cp437", "utf8x": "utf_8", "utf8unicode": "utf_8", "koi8r": "koi8_r", "koi8u": "koi8_u", "next": "",
    "decmulti": "", "ascii": "",
}  # fmt: skip
_SAYS = re.compile(
    r"^[^%\n]*\\usepackage\s*\[(?P<enc>[^\]]*)\]\s*\{inputenc\}"
    r"|^[^%\n]*\\inputencoding\s*\{(?P<inp>[^}]*)\}"
    r"|^%\s*!TEX\s+encoding\s*=\s*(?P<magic>[^\n]+)"
    r"|^%\s*Encoding:\s*(?P<bib>[^\n]+)"  # of JabRef
    r"|^%[^\n]*-\*-[^\n]*coding:\s*(?P<emacs>[\w-]+)",
    re.M | re.I,
)
_MARKS = ((codecs.BOM_UTF8, "utf_8"), (codecs.BOM_UTF16_LE, "utf_16_le"), (codecs.BOM_UTF16_BE, "utf_16_be"))


def declared(text: str) -> str:
    """The encoding that a document says it has, as Python calls it; nothing if it says none that is known."""
    m = _SAYS.search(text[:20000])
    if not m:
        return ""
    for name in reversed(next(g for g in m.groups() if g is not None).split(",")):
        plain = re.sub(r"[^a-z0-9]", "", name.lower())
        try:
            known = _INPUTENC.get(plain)
            return known if known is not None else codecs.lookup(name.strip()).name.replace("-", "_")
        except LookupError:
            continue
    return ""


def _how(data: bytes, default: str = "") -> tuple[bytes, str]:
    """→ its byte order mark, its encoding. `default`: what the project's main document says"""
    for mark, name in _MARKS:
        if data.startswith(mark):
            return mark, name
    says = declared(data[:20000].decode("latin_1")) or default
    if data.isascii():
        return b"", says or "utf_8"
    for name in ("utf_8", says, "cp1252"):
        try:
            if name:
                data.decode(name)
                return b"", name
        except (UnicodeDecodeError, LookupError):
            continue
    return b"", "latin_1"  # knows every byte


def decode(data: bytes, default: str = "") -> str:
    """With \\n at the end of each line, like what Python reads as text"""
    mark, name = _how(data, default)
    return data[len(mark) :].decode(name, "replace").replace("\r\n", "\n").replace("\r", "\n")


def read(path: Path, default: str = "") -> str:
    return decode(Path(path).read_bytes(), default)


def encode(text: str, old: bytes | None = None, default: str = "") -> tuple[bytes, str, str]:
    """→ `text` as the file `old` was written, and if that is not possible: its encoding, and the letter that it does not have"""
    text = text.replace("\r\n", "\n")
    mark, name = _how(old, default) if old else (b"", declared(text) or default or "utf_8")
    if old and old.isascii() and declared(text):  # it says so only now
        name = declared(text)
    if old:
        plain = old[len(mark) :].decode(name, "replace")
        ends = plain.count("\r\n")
        if ends and ends == plain.count("\n"):
            text = text.replace("\n", "\r\n")
    try:
        return mark + text.encode(name), "", ""
    except UnicodeEncodeError as e:
        letter = text[e.start]
        return text.encode("utf_8", "replace"), "" if name.startswith("utf") else name, letter


def write(path: Path, text: str, default: str = "", like: Path | None = None) -> tuple[str, str]:
    """Write it as the file was until now, or as the file `like` is. → the encoding that it had to give up, if it did, and why

    What was there is put back if the disk is full."""
    path = Path(path)
    try:
        there = path.read_bytes()
    except FileNotFoundError:
        there = None
    try:
        old = like.read_bytes() if like else there
    except FileNotFoundError:
        old = there
    data, was, letter = encode(text, old, default)
    if data == there:
        os.utime(path)  # it counts as saved
        return was, letter
    try:
        path.write_bytes(data)
    except OSError:
        if there is not None:
            try:
                path.write_bytes(there)
            except OSError:
                pass
        raise
    return was, letter


def whole(path: Path, text: str) -> None:
    """For OpenTeX's own files: never half of it, even if the computer stops in the middle"""
    path = Path(os.path.realpath(path))  # a link stays one
    part = path.with_name(f".{path.name}.{os.getpid()}")
    try:
        part.write_text(text, encoding="utf-8")
        os.replace(part, path)
    except OSError:
        part.unlink(missing_ok=True)
        path.write_text(text, encoding="utf-8")
