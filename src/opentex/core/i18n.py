"""The languages of the interface.

English texts are written in the code, inside `tr("…")`. Other languages are gettext files, data/languages/<code>.po,
which translation platforms and editors such as Poedit know. `python scripts/messages.py` brings them up to date with the code.
What has no translation yet appears in English."""

from __future__ import annotations

import ast
import gettext
import re
from collections.abc import Callable
from importlib import resources

SOURCE = "en"
_texts: dict[str, str | list[str]] = {}
_which: Callable[[int], int] = lambda n: int(n != 1)
_language = SOURCE


def _folder():
    return resources.files("opentex") / "data" / "languages"


def parse(po: str) -> tuple[dict[str, str | list[str]], dict[str, str]]:
    """The texts of a .po file (without the ones marked as fuzzy), and its header."""
    texts: dict[str, str | list[str]] = {}
    for block in re.split(r"\n\s*\n", po):
        fields: dict[str, str] = {}
        key = ""
        lines = block.splitlines()
        if any(line.startswith("#,") and "fuzzy" in line for line in lines) and 'msgid ""\nmsgstr' not in block:
            continue
        for line in lines:
            if m := re.match(r'(msgid|msgid_plural|msgstr(?:\[\d+\])?|msgctxt)\s+(".*")\s*$', line):
                key = m[1]
                fields[key] = ast.literal_eval(m[2])
            elif key and line.startswith('"'):
                fields[key] += ast.literal_eval(line)
        if "msgid" not in fields:
            continue
        forms = [fields[k] for k in sorted(fields) if k.startswith("msgstr[")]
        said = forms or fields.get("msgstr", "")
        if said and all(forms):
            texts[fields["msgid"]] = said
    head = str(texts.pop("", ""))
    return texts, dict(line.split(": ", 1) for line in head.splitlines() if ": " in line)


def languages() -> dict[str, str]:
    """Code → the language's name in itself."""
    found = {SOURCE: "English"}
    folder = _folder()
    if folder.is_dir():
        for f in sorted(folder.iterdir(), key=lambda f: f.name):
            if f.name.endswith(".po"):
                head = parse(f.read_text(encoding="utf-8"))[1]
                found[f.name[:-3]] = head.get("X-Language-Name", f.name[:-3])
    return found


def best(wanted: list[str]) -> str:
    """The first of these (such as de-AT) that there is, with or without its region."""
    have = {code.lower().replace("_", "-"): code for code in languages()}
    for w in wanted:
        w = w.lower().replace("_", "-")
        for name in (w, w.split("-")[0]):
            if name in have:
                return have[name]
    return SOURCE


def use(code: str) -> None:
    global _texts, _which, _language
    _texts, _which, _language = {}, lambda n: int(n != 1), SOURCE
    f = _folder() / f"{code}.po"
    if code == SOURCE or not re.fullmatch(r"[A-Za-z_-]+", code) or not f.is_file():
        return
    _texts, head = parse(f.read_text(encoding="utf-8"))
    if m := re.search(r"plural=([^;]+)", head.get("Plural-Forms", "")):
        _which = gettext.c2py(m[1])
    _language = code


def language() -> str:
    return _language


def _fill(text: str, source: str, values: dict) -> str:
    if not values:
        return text
    try:
        return text.format(**values)
    except (KeyError, IndexError, ValueError):  # a slip in a translation must not stop anything
        return source.format(**values)


def tr(text: str, /, **values) -> str:
    """This text in the language of the interface, with {names} filled in."""
    said = _texts.get(text, text)
    return _fill(said if isinstance(said, str) else text, text, values)


def ntr(one: str, many: str, n: int, /, **values) -> str:
    """As tr(), for a number of things: {n} is the number."""
    values.setdefault("n", n)
    source = one if n == 1 else many
    said = _texts.get(one)
    if isinstance(said, list):
        return _fill(said[min(_which(n), len(said) - 1)], source, values)
    return _fill(source, source, values)


def N(text: str) -> str:  # noqa: N802
    """Marks a text that is translated later, where it is shown."""
    return text
