"""The brackets left of the provenance: what the others did while one was away.

A bracket spans its entries. Its label, turned by 90 degrees, and its point stay where they are while the list scrolls,
until the end of the bracket takes them along.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QListWidget, QToolTip, QWidget

from opentex.core.i18n import tr

POINT, ARM, GAP = 6, 5, 4  # how far the point sticks out, the arms reach, and what is left free beside the label


def stamp(when: float) -> str:
    return time.strftime("%d.%m.%y@%H:%M", time.localtime(when))


@dataclass
class Span:
    first: int  # rows
    last: int
    left: float
    back: float

    @property
    def text(self) -> str:
        return tr("Changes in absentia from {start} to {end}", start=stamp(self.left), end=stamp(self.back))


def wrapped(text: str, fm: QFontMetricsF, lines: int) -> list[str]:
    """In at most so many lines, the longest as short as possible."""
    words = text.replace(" ", " \0").split("\0")

    def best(ws: list[str], n: int) -> list[str]:
        whole = ["".join(ws).strip()]
        if n == 1 or len(ws) == 1:
            return whole
        ways = [whole, *([("".join(ws[:i])).strip(), *best(ws[i:], n - 1)] for i in range(1, len(ws)))]
        return min(ways, key=lambda way: max(map(fm.horizontalAdvance, way)))

    return best(words, lines)


def resting(top: float, bottom: float, half: float, height: float) -> float:
    """Where the middle of the label is, for a bracket from `top` to `bottom` in a view of this height."""
    middle = height / 2 if bottom - top > height else (top + bottom) / 2
    middle = min(max(middle, half), height - half) if height > 2 * half else height / 2  # in view …
    return min(max(middle, top + half), bottom - half) if bottom - top > 2 * half else (top + bottom) / 2  # … but no further


class Brackets(QWidget):
    """The column beside `rows`; hidden while there is nothing to bracket."""

    def __init__(self, rows: QListWidget, colours):
        super().__init__()
        self.rows, self.c = rows, colours
        self.spans: list[Span] = []
        self._lines: list[list[str]] = []
        self._high = 0
        self.setMouseTracking(True)
        rows.verticalScrollBar().valueChanged.connect(self.update)
        rows.verticalScrollBar().rangeChanged.connect(self.update)
        rows.viewport().installEventFilter(self)
        self.hide()

    def _font(self):
        f = self.font()
        f.setPixelSize(11)
        return f

    def stretch(self, rows: int, high: int) -> int:
        """How much higher than `high` each entry of a bracket of so many must be, for three lines of the label."""
        fm = QFontMetricsF(self._font())
        need = max((fm.horizontalAdvance(line) for s in self.spans for line in wrapped(s.text, fm, 3)), default=0) + 12
        return max(0, int((need - rows * high) / rows + 0.99))

    def set_spans(self, spans: list[Span], high: int) -> None:
        """`high`: of an entry as a rule."""
        self.spans, self._high = spans, high
        self._wrap()
        self.setVisible(bool(spans))
        self.update()

    def _wrap(self) -> None:
        """As few lines as fit beside the bracket, and into the view."""
        fm = QFontMetricsF(self._font())
        view = self.height() if self.isVisible() else 10000
        self._lines = []
        for s in self.spans:
            n = s.last - s.first + 1
            room = min(n * (self._high + self.stretch(n, self._high)), view) - 12
            ways = [wrapped(s.text, fm, k) for k in (1, 2, 3)]
            self._lines.append(next((w for w in ways if max(map(fm.horizontalAdvance, w)) <= room), ways[-1]))
        most = max(map(len, self._lines), default=0)
        self.setFixedWidth(round(most * fm.height() + 2 * GAP + POINT + ARM + 2))

    def resizeEvent(self, ev):  # noqa: N802
        if ev.size().height() != ev.oldSize().height():
            self._wrap()
        super().resizeEvent(ev)

    def showEvent(self, ev):  # noqa: N802
        self._wrap()
        super().showEvent(ev)

    def _ends(self, s: Span) -> tuple[float, float]:
        off = self.rows.viewport().mapTo(self.rows, self.rows.viewport().rect().topLeft()).y()
        top = self.rows.visualItemRect(self.rows.item(s.first)).top()
        return off + top + 3, off + self.rows.visualItemRect(self.rows.item(s.last)).bottom() - 2

    def middle(self, i: int) -> float:
        fm = QFontMetricsF(self._font())
        half = max(map(fm.horizontalAdvance, self._lines[i])) / 2
        return resting(*self._ends(self.spans[i]), half, self.height())

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(self._font())
        fm = QFontMetricsF(self._font())
        x = self.width() - ARM - 1.5
        for i, s in enumerate(self.spans):
            top, bottom = self._ends(s)
            if bottom < 0 or top > self.height():
                continue
            at = self.middle(i)
            path = QPainterPath(QPointF(x + ARM, top))
            path.lineTo(x + 3, top)
            path.quadTo(x, top, x, top + 3)
            path.lineTo(x, at - POINT)
            path.lineTo(x - POINT, at)
            path.lineTo(x, at + POINT)
            path.lineTo(x, bottom - 3)
            path.quadTo(x, bottom, x + 3, bottom)
            path.lineTo(x + ARM, bottom)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(self.c.accent), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)
            p.save()
            p.translate(x - POINT - GAP - len(self._lines[i]) * fm.height(), at)
            p.rotate(-90)
            p.setPen(QColor(self.c.muted))
            for k, line in enumerate(self._lines[i]):
                p.drawText(QRectF(-1000, k * fm.height(), 2000, fm.height()), Qt.AlignCenter, line)
            p.restore()

    def tip(self, y: float) -> str:
        return next((s.text for s in self.spans if self._ends(s)[0] <= y <= self._ends(s)[1]), "")

    def event(self, ev):
        if ev.type() == QEvent.ToolTip:
            QToolTip.showText(QCursor.pos(), self.tip(ev.pos().y()), self)
            return True
        return super().event(ev)

    def wheelEvent(self, ev):  # noqa: N802
        QApplication.sendEvent(self.rows.viewport(), ev)

    def eventFilter(self, _obj, ev):  # noqa: N802
        if ev.type() in (QEvent.Resize, QEvent.LayoutRequest):
            self.update()
        return False
