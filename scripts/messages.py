"""Bring the translations up to date with the texts in the code.

    python scripts/messages.py            write opentex.pot, and add new texts to every language
    python scripts/messages.py fr Français    begin another language
    python scripts/messages.py --check    only say whether opentex.pot is out of date, and how far the languages are

Texts are what stands in tr("…"), ntr("…", "…", n), and N("…"), and what the templates say about themselves."""

from __future__ import annotations

import ast
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "src" / "opentex"
LANGUAGES = PACKAGE / "data" / "languages"
sys.path.insert(0, str(ROOT / "src"))

from opentex.core.i18n import parse  # noqa: E402


def collect() -> dict[str, tuple[str | None, set[str]]]:
    """{text: (its plural, the files it is in)}, in a steady order."""
    found: dict[str, tuple[str | None, set[str]]] = {}

    def add(text: str, plural: str | None, where: Path) -> None:
        old = found.get(text, (None, set()))
        found[text] = (plural or old[0], old[1] | {where.relative_to(ROOT).as_posix()})

    for f in sorted(PACKAGE.rglob("*.py")):
        for x in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if not (isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id in ("tr", "ntr", "N")):
                continue
            texts = [a.value for a in x.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            if x.func.id == "ntr":
                add(texts[0], texts[1], f)
            elif x.args and texts:
                add(texts[0], None, f)
            elif x.args and any(isinstance(a, ast.JoinedStr) for a in x.args):
                raise SystemExit(f"{f}:{x.lineno}: an f-string cannot be translated; use {{names}}")
    index = PACKAGE / "data" / "templates" / "index.json"
    for c in json.loads(index.read_text(encoding="utf-8"))["categories"]:
        add(c["label"], None, index)
    for f in sorted(index.parent.glob("*/template.json")):
        t = json.loads(f.read_text(encoding="utf-8"))
        add(t["name"], None, f)
        add(t["description"], None, f)
    return found


def quoted(key: str, text: str) -> str:
    def one(s: str) -> str:
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t") + '"'

    lines = re.findall(r"[^\n]*\n|[^\n]+", text)
    if len(lines) < 2:
        return f"{key} {one(text)}"
    return "\n".join([f'{key} ""', *map(one, lines)])


def forms(header: str) -> int:
    m = re.search(r"nplurals=(\d+)", header)
    return int(m[1]) if m else 2


def render(header: str, found: dict, texts: dict) -> str:
    out = [f'msgid ""\n{quoted("msgstr", header)}']
    for text, (plural, where) in found.items():
        said = texts.get(text, "")
        block = [f"#: {w}" for w in sorted(where)]
        if "{" in text and "<p>" not in text:  # the help pages have TeX's braces
            block.append("#, python-brace-format")
        block.append(quoted("msgid", text))
        if plural:
            many = said if isinstance(said, list) else [""] * forms(header)
            block += [quoted("msgid_plural", plural), *(quoted(f"msgstr[{i}]", s) for i, s in enumerate(many))]
        else:
            block.append(quoted("msgstr", said if isinstance(said, str) else ""))
        out.append("\n".join(block))
    return "\n\n".join(out) + "\n"


def header(code: str, name: str) -> str:
    return (
        f"Project-Id-Version: OpenTeX\nLanguage: {code}\nX-Language-Name: {name}\nMIME-Version: 1.0\n"
        "Content-Type: text/plain; charset=UTF-8\nContent-Transfer-Encoding: 8bit\n"
        "Plural-Forms: nplurals=2; plural=(n != 1);\n"
    )


def msgid(block: str) -> str | None:
    """What a block of a .po file is about; None for its header, comments, and retired texts."""
    m = re.search(r'^msgid ((?:"[^\n]*"\s*)+)', block, re.M)
    return "".join(ast.literal_eval(part) for part in re.findall(r'^(?:msgid )?(".*")\s*$', m[0], re.M)) or None if m else None


def merged(old: str, found: dict) -> str:
    """The file with new texts added and gone ones taken out. All else stays as it is: translators and Weblate
    have a layout, comments, and unfinished translations of their own in it."""
    blocks = re.split(r"\n\s*\n", old.strip("\n"))
    head = "".join(f"{k}: {v}\n" for k, v in parse(old)[1].items())
    kept, have = [], set()
    for b in blocks:
        text = msgid(b)
        if text is not None:
            plural = found.get(text, (None,))[0]
            if text not in found or bool(plural) != ("msgid_plural" in b):
                continue
            have.add(text)
        kept.append(b)
    new = render(head, {t: w for t, w in found.items() if t not in have}, {}).rstrip("\n").split("\n\n")[1:]
    return "\n\n".join(kept + new) + "\n"


def differences(po: str, found: dict) -> tuple[list[str], list[str]]:
    """(texts that the file lacks, texts that are gone from the code), whatever its layout."""
    have = {t for b in re.split(r"\n\s*\n", po) if (t := msgid(b)) is not None}
    return [t for t in found if t not in have], sorted(have - set(found))


def main() -> int:
    args = sys.argv[1:]
    found = collect()
    LANGUAGES.mkdir(exist_ok=True)
    pot = LANGUAGES / "opentex.pot"
    if args == ["--check"]:
        lacks, gone = differences(pot.read_text(encoding="utf-8") if pot.exists() else "", found)
        for what, texts in (("lacks", lacks), ("still has", gone)):
            for t in texts:
                print(f"{pot.name} {what} {t[:70]!r}")
        if lacks or gone:
            print("Run python scripts/messages.py")
        report(found)
        return bool(lacks or gone)
    if args:
        new = LANGUAGES / f"{args[0]}.po"
        if not new.exists():
            new.write_text(render(header(args[0], " ".join(args[1:]) or args[0]), found, {}), encoding="utf-8", newline="\n")
    pot.write_text(render(header("", ""), found, {}), encoding="utf-8", newline="\n")
    for f in LANGUAGES.glob("*.po"):
        old = f.read_text(encoding="utf-8")
        new_text = merged(old, found)
        if new_text != old:
            f.write_text(new_text, encoding="utf-8", newline="\n")
    report(found)
    return 0


def report(found: dict) -> None:
    """How far each language is. An unfinished one is no error: what it lacks appears in English."""
    for f in sorted(LANGUAGES.glob("*.po")):
        have = parse(f.read_text(encoding="utf-8"))[0]
        n = sum(t in have for t in found)
        print(f"{f.name}: {n} of {len(found)} texts")
        if n < len(found) and os.environ.get("GITHUB_ACTIONS"):
            print(f"::notice title=Translations::{f.name} lacks {len(found) - n} of {len(found)} texts")


if __name__ == "__main__":
    raise SystemExit(main())
