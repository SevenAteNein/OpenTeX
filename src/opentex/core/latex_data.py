"""LaTeX catalog for completion, hover help, and the symbol palette.

`data/latex_data.json` holds commands, environments, packages, and math symbol
groups (taken from TexIt's `latex-data.ts`). Snippets use `${1:placeholder}`
markers; `expand_snippet` turns them into plain text plus the cursor offset.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources


@dataclass(frozen=True)
class Command:
    name: str  # without backslash
    snippet: str | None = None
    detail: str | None = None
    package: str | None = None
    category: str | None = None
    symbol: str | None = None


@dataclass(frozen=True)
class Environment:
    name: str
    snippet: str | None = None
    args: str | None = None
    detail: str | None = None
    package: str | None = None
    math: bool = False


@lru_cache(maxsize=1)
def _data() -> dict:
    return json.loads((resources.files("opentex") / "data" / "latex_data.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def commands() -> tuple[Command, ...]:
    return tuple(Command(**{k: c.get(k) for k in Command.__dataclass_fields__}) for c in _data()["commands"])


@lru_cache(maxsize=1)
def environments() -> tuple[Environment, ...]:
    return tuple(
        Environment(**{k: (e.get(k) if k != "math" else bool(e.get(k))) for k in Environment.__dataclass_fields__})
        for e in _data()["environments"]
    )


@lru_cache(maxsize=1)
def packages() -> tuple[tuple[str, str], ...]:
    return tuple((p["name"], p.get("detail", "")) for p in _data()["packages"])


def symbol_groups() -> list[dict]:
    """[{group, symbols: [{cmd, char, name?, package?}]}]."""
    return _data()["symbols"]


@lru_cache(maxsize=None)
def get_command(name: str) -> Command | None:
    return next((c for c in commands() if c.name == name), None)


_PH = re.compile(r"\$\{(\d+)(?::([^}]*))?\}|\$(\d+)")


def expand_snippet(snippet: str) -> tuple[str, int, int]:
    """Replace `${n:text}` placeholders by their text.

    Returns (text, selection_start, selection_end) for the first placeholder,
    so the editor can select it right after inserting.
    """
    first: tuple[int, int, int] | None = None  # (index, start, end)
    out: list[str] = []
    pos = 0
    length = 0
    for m in _PH.finditer(snippet):
        chunk = snippet[pos : m.start()]
        out.append(chunk)
        length += len(chunk)
        idx = int(m.group(1) or m.group(3))
        text = m.group(2) or ""
        if idx > 0 and (first is None or idx < first[0]):
            first = (idx, length, length + len(text))
        out.append(text)
        length += len(text)
        pos = m.end()
    out.append(snippet[pos:])
    text = "".join(out)
    if first is None:
        return text, len(text), len(text)
    return text, first[1], first[2]
