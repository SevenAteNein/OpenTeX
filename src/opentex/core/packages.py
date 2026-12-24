"""What a LaTeX package or class is: CTAN's own words, kept here, so that looking one up asks nobody."""

from __future__ import annotations

import gzip
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

_LOADS = re.compile(
    r"\\(?:usepackage|RequirePackage|documentclass|LoadClass|RequirePackageWithOptions|LoadClassWithOptions)\s*(?:\[[^\]]*\]\s*)?\{([^}]*)\}?"
)


@dataclass(frozen=True)
class Package:
    name: str
    caption: str
    text: str
    ctan: str

    @property
    def page(self) -> str:
        return f"https://ctan.org/pkg/{self.ctan}"


@lru_cache(maxsize=1)
def _data() -> dict:
    raw = (resources.files("opentex") / "data" / "packages.json.gz").read_bytes()
    return json.loads(gzip.decompress(raw))


def find(name: str) -> Package | None:
    data = _data()
    found = data["about"].get(data["files"].get(name, name))
    return Package(name, *found) if found else None


def loaded_at(line: str, column: int) -> tuple[str, int, int] | None:
    """The package or class whose name is at `column` of a line that loads some: name, start, end."""
    for m in _LOADS.finditer(line):
        if "%" in re.sub(r"\\.", "  ", line[: m.start()]):
            return None  # a comment
        for name in re.finditer(r"[^,\s]+", m[1]):
            start, end = m.start(1) + name.start(), m.start(1) + name.end()
            if start <= column <= end:
                return name[0], start, end
    return None
