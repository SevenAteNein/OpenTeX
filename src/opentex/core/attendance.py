"""When somebody was connected to which shared project, and so what they missed.

Everybody who joins gets a new copy of the project, so this is kept beside the settings and not in the project. The
key is the project's id (Provenance.share) and the id of the person.
"""

from __future__ import annotations

import json
import os
import time

from .paths import config_dir
from .provenance import Entry

KEEP, PROJECTS = 60, 200
SLACK = 2.0  # seconds: messages take a moment, and clocks are not quite the same


class Attendance:
    def __init__(self, share: str, person: str):
        self.key = f"{share}/{person}"
        self.began = 0.0  # of the visit that is going on

    @staticmethod
    def _all() -> dict[str, list]:
        try:
            found = json.loads((config_dir() / "attendance.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return found if isinstance(found, dict) else {}

    def visits(self) -> list[tuple[float, float]]:
        try:
            return sorted((float(a), float(b)) for a, b in self._all().get(self.key, []))
        except (TypeError, ValueError):
            return []

    def here(self) -> None:
        """Connected right now. Called again and again, so that a crash loses little."""
        now = time.time()
        self.began = self.began or now
        visits = [v for v in self.visits() if v[0] != self.began][-KEEP + 1 :]
        everything = self._all()
        everything.pop(self.key, None)  # the latest go last
        everything[self.key] = [*visits, (self.began, now)]
        for old in list(everything)[:-PROJECTS]:
            del everything[old]
        path = config_dir() / "attendance.json"
        tmp = path.with_suffix(".tmp")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(everything) + "\n", encoding="utf-8")
            os.replace(tmp, path)
        except OSError:
            pass  # a bracket less


def missed(entries: list[Entry], visits: list[tuple[float, float]]) -> list[tuple[int, int, float, float]]:
    """[(first row, last row, left, came back)]: what the others did between two visits."""
    out = []
    for (_, left), (back, _) in zip(visits, visits[1:], strict=False):
        rows = [i for i, e in enumerate(entries) if e.synced and not e.mine and left + SLACK < e.ended < back]
        if rows:
            out.append((rows[0], rows[-1], left, back))
    return sorted(out)
