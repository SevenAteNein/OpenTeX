"""How far a compile is. TeX does not say: this is a guess from its output and from the time, which only ever rises."""

from __future__ import annotations

import math
import re
import time

# A first compile runs TeX, then the bibliography or index, then TeX again until the references settle.
STEPS = (0.0, 0.5, 0.72, 0.86, 0.93, 0.97)
RX_TEX = re.compile(r"Run number \d+ of rule '(?:pdf|xe|lua)?(?:la)?tex|^\$ (?:pdflatex|xelatex|lualatex|pdftex|xetex|luatex|latex|etex|aleph|tectonic)\b|executing runner 'run (?:luameta|lua)tex format'")
LINES, SECONDS = 160, 9.0  # after which two thirds of a step are probably done


class Progress:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._began = clock()
        self._step = -1
        self._lines = 0
        self._shown = 0.0

    def feed(self, line: str) -> None:
        if RX_TEX.search(line):
            self._step = min(self._step + 1, len(STEPS) - 2)
            self._began, self._lines = self._clock(), 0
        else:
            self._lines += 1

    def value(self) -> float:
        """From 0 to nearly 1."""
        i = max(0, self._step)
        done = 1 - math.exp(-self._lines / LINES - (self._clock() - self._began) / SECONDS)
        self._shown = max(self._shown, STEPS[i] + (STEPS[i + 1] - STEPS[i]) * done)
        return self._shown
