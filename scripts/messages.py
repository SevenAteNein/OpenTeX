"""Bring the translations up to date with the texts in the code.

    python scripts/messages.py            write opentex.pot, and add new texts to every language
    python scripts/messages.py fr Français    begin another language
    python scripts/messages.py --check    only say whether something is out of date

Texts are what stands in tr("…"), ntr("…", "…", n) and N("…"), and what the templates say about themselves."""

from __future__ import annotations

import ast
import json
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


def current(found: dict) -> dict[Path, str]:
    files = {LANGUAGES / "opentex.pot": render(header("", ""), found, {})}
    for f in sorted(LANGUAGES.glob("*.po")):
        old = f.read_text(encoding="utf-8")
        texts, head = parse(old)
        files[f] = render("".join(f"{k}: {v}\n" for k, v in head.items()), found, texts)
    return files


def main() -> int:
    args = sys.argv[1:]
    found = collect()
    LANGUAGES.mkdir(exist_ok=True)
    if args and args[0] != "--check":
        new = LANGUAGES / f"{args[0]}.po"
        if not new.exists():
            new.write_text(render(header(args[0], " ".join(args[1:]) or args[0]), found, {}), encoding="utf-8", newline="\n")
    stale = [f for f, text in current(found).items() if not f.exists() or f.read_text(encoding="utf-8") != text]
    if args == ["--check"]:
        print("\n".join(f"{f.name} is out of date: run python scripts/messages.py" for f in stale) or "All up to date.")
        return bool(stale)
    for f, text in current(found).items():
        f.write_text(text, encoding="utf-8", newline="\n")
    for f in sorted(LANGUAGES.glob("*.po")):
        have = parse(f.read_text(encoding="utf-8"))[0]
        print(f"{f.name}: {sum(t in have for t in found)} of {len(found)} texts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
