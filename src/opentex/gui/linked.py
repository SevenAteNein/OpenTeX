"""Linked scrolling: the PDF follows the source, and the source follows the PDF.

SyncTeX knows where single lines of the source are on the pages. From them comes a continuous map between
places in the source (line 12.4) and places in the PDF, so the side that follows can glide instead of
jumping from line to line."""

from __future__ import annotations

import math
import time
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterable

from PySide6.QtCore import QElapsedTimer, QObject, Qt, QTimer

from opentex.core import synctex

from . import motion

GLIDE = 0.06  # seconds in which the follower makes up two thirds of its delay
PER_LINE = 12  # a long line of source can fill half a page: that many places in it are enough


def _rising(ys: list[tuple[int, float]]) -> list[int]:
    """The longest part that goes down the pages. Page heads, footnotes, and floats are not where the text is."""
    tails: list[tuple[int, float]] = []
    at: list[int] = []
    before = [-1] * len(ys)
    for i, y in enumerate(ys):
        k = bisect_right(tails, y)
        before[i] = at[k - 1] if k else -1
        tails[k : k + 1] = [y]
        at[k : k + 1] = [i]
    out = []
    i = at[-1] if at else -1
    while i >= 0:
        out.append(i)
        i = before[i]
    return out[::-1]


class ScrollMap:
    """Places in one source file and in the PDF: (0-based line with fraction) ↔ (page, y in points)."""

    def __init__(self, points: Iterable[tuple[int, int, float]], ends: tuple[int, int, float] | None = None):
        """`points`: (1-based line, page, y). `ends`: (lines of the file, last page, its height) if the file is the whole document."""
        pts = sorted(set(points))
        kept = [pts[i] for i in _rising([(p, y) for _l, p, y in pts])]
        self.lines: list[float] = []
        self.places: list[tuple[int, float]] = []
        i = 0
        while i < len(kept):
            j = i
            while j < len(kept) and kept[j][0] == kept[i][0]:
                j += 1
            group = kept[i:j]
            if len(group) > PER_LINE:
                group = [group[round(k * (len(group) - 1) / (PER_LINE - 1))] for k in range(PER_LINE)]
            for k, (line, page, y) in enumerate(group):
                self.lines.append(line - 1 + (k + 0.5) / len(group))
                self.places.append((page, y))
            i = j
        if ends and self.lines:
            self.lines = [0.0, *self.lines, max(float(ends[0]), self.lines[-1])]
            self.places = [(1, 0.0), *self.places, max((ends[1], ends[2]), self.places[-1])]

    def __bool__(self) -> bool:
        return bool(self.lines)

    @staticmethod
    def _between(xs: list[float], ys: list[float], x: float) -> float:
        i = bisect_left(xs, x)
        if i == 0:
            return ys[0]
        if i == len(xs):
            return ys[-1]
        x0, x1 = xs[i - 1], xs[i]
        return ys[i] if x1 <= x0 else ys[i - 1] + (ys[i] - ys[i - 1]) * (x - x0) / (x1 - x0)

    def to_pdf(self, line: float, pixel: Callable[[int, float], float]) -> float:
        i = bisect_left(self.lines, line)
        near = range(max(0, i - 1), min(len(self.lines), i + 1))
        return self._between([self.lines[k] for k in near], [pixel(*self.places[k]) for k in near], line)

    def to_source(self, page: int, y: float, pixel: Callable[[int, float], float]) -> float:
        i = bisect_left(self.places, (page, y))
        near = range(max(0, i - 1), min(len(self.lines), i + 1))
        return self._between([pixel(*self.places[k]) for k in near], [self.lines[k] for k in near], pixel(page, y))


def scroll_map(data: synctex.SyncTexData, file: str, ends: tuple[int, int, float] | None = None) -> ScrollMap:
    tags = synctex._tags_for(data, file)
    points = [(r.line, page, round(r.y, 1)) for page, recs in data.records.items() for r in recs if r.tag in tags]
    points += [
        (b.line, page, round(b.baseline or b.y + b.height, 1))
        for page, boxes in data.pages.items()
        for b in boxes
        if b.tag in tags and b.kind in ("hbox", "void-hbox")
    ]
    return ScrollMap(points, ends)


class Glide(QObject):
    """Moves a scroll bar to a target that may keep changing, at the pace of the screen."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.bar = None
        self.moving = False  # it is us, not the user
        self._at = self._target = 0.0
        self._clock = QElapsedTimer()
        self._timer = QTimer(self, interval=8, timeout=self._step)
        self._timer.setTimerType(Qt.PreciseTimer)

    def to(self, bar, target: float) -> None:
        target = max(float(bar.minimum()), min(float(bar.maximum()), target))
        if bar is not self.bar or not self._timer.isActive():
            self.bar, self._at = bar, float(bar.value())
            self._clock.start()
        self._target = target
        if motion.on():
            self._timer.start() if not self._timer.isActive() else None
        else:
            self._at = target
            self._set()

    def active(self) -> bool:
        return self._timer.isActive()

    def stop(self) -> None:
        self._timer.stop()

    def _step(self) -> None:
        passed = min(self._clock.restart(), 50) / 1000
        self._at += (self._target - self._at) * (1 - math.exp(-passed / GLIDE))
        if abs(self._target - self._at) < 0.4:
            self._at = self._target
            self._timer.stop()
        try:
            self._set()
        except RuntimeError:  # its tab was closed
            self._timer.stop()

    def _set(self) -> None:
        self.moving = True
        try:
            self.bar.setValue(round(self._at))
        finally:
            self.moving = False


class Linked(QObject):
    """Who leads is who was scrolled last by hand."""

    def __init__(self, ws):
        super().__init__(ws)
        self.ws = ws
        self.glide = Glide(self)
        self._maps: dict[str, ScrollMap] = {}
        self._quiet_until = 0.0
        self._settle = QTimer(self, singleShot=True, interval=160, timeout=self._other_file)

    def forget(self) -> None:
        self._maps.clear()

    def quiet(self, ms: int) -> None:
        """What scrolls now is not the user: a file is opening, or a PDF is loading."""
        self._quiet_until = max(self._quiet_until, time.monotonic() + ms / 1000)

    def _listens(self) -> bool:
        return self.ws.scroll_link and not self.glide.moving and time.monotonic() >= self._quiet_until

    def stop(self) -> None:
        self.glide.stop()
        self._settle.stop()

    # ── what the workspace tells ──

    def editor_scrolled(self, ed) -> None:
        if self._listens() and ed is self.ws.current_editor():
            self._settle.stop()
            self.pdf_to_editor()

    def pdf_scrolled(self) -> None:
        if self._listens() and not self.ws.pdf.settling:
            self.editor_to_pdf()
            self._settle.start()

    # ── moving ──

    def _map(self, rel: str, ed) -> ScrollMap:
        found = self._maps.get(rel)
        if found is None:
            ends = None
            if rel == self.ws.project.meta.main and self.ws.pdf.pages:
                last = len(self.ws.pdf.pages)
                ends = (ed.blockCount(), last, self.ws.pdf.renderer.page_size(last - 1)[1])
            found = self._maps[rel] = scroll_map(self.ws._syncdata, rel, ends)
        return found

    def page_of(self, ed, line: int) -> int | None:
        """The page of a line of the source, or of what comes next after it."""
        m = self._map(self.ws.rel(ed.path), ed)
        return m.places[min(bisect_left(m.lines, line - 1), len(m.places) - 1)][0] if m else None

    def _ready(self):
        ed = self.ws.current_editor()
        if not ed or not ed.path or not self.ws._syncdata or not self.ws.pdf.pages or self.ws.pdf.isHidden() or self.ws.center.isHidden():
            return None, None
        return ed, self._map(self.ws.rel(ed.path), ed)

    def pdf_to_editor(self) -> None:
        ed, m = self._ready()
        if m:
            f, pdf = self.ws.LINK_FRACTION, self.ws.pdf
            y = m.to_pdf(ed.position_at_fraction(f), pdf.pixel)
            self.glide.to(pdf.scroll.verticalScrollBar(), y - pdf.scroll.viewport().height() * f)

    def editor_to_pdf(self) -> None:
        ed, m = self._ready()
        f, pdf = self.ws.LINK_FRACTION, self.ws.pdf
        place = pdf.point_at(f)
        if m and place:
            page, _x, y = place
            self.glide.to(ed.verticalScrollBar(), ed.scroll_value_for(m.to_source(page, y, pdf.pixel), f))

    def _other_file(self) -> None:
        """The PDF has come to rest in another file of the source (\\input, \\include): open it."""
        ws = self.ws
        ed, _m = self._ready()
        if not ed or not ws.scroll_link:
            return
        rel = ws.file_at_reading_line()
        if rel and rel != ws.rel(ed.path):
            self.quiet(300)
            self.glide.stop()
            if ws.open_file(rel):
                self.editor_to_pdf()
