"""Three meshed cogs, for while there is nothing to look at yet."""

from __future__ import annotations

import math

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath
from PySide6.QtWidgets import QWidget

from opentex.core.i18n import tr
from opentex.core.palettes import mix

from . import motion
from .theme import Colors, display_family

TEETH = (18, 14, 11)
SPOKES = (6, 5, 4)
TURN = 0.55  # radians a second, of the first
# Where the second is from the first, and the third from the second. The first and the third must not touch:
# three cogs in a ring lock each other.
ANGLES = (math.radians(-38), math.radians(52))


def phases(first: float) -> tuple[float, float, float]:
    """How far each cog is turned, so that a tooth always meets a gap."""
    out = [first]
    for i, at in enumerate(ANGLES):
        a, b = TEETH[i], TEETH[i + 1]
        out.append(at + math.pi + math.pi / b - (out[-1] - at) * a / b)
    return tuple(out)


def centres(size: float) -> list[QPointF]:
    """With teeth of `size` (the diameter per tooth), around the middle of the group."""
    at = [QPointF(0, 0)]
    for i, angle in enumerate(ANGLES):
        d = size * (TEETH[i] + TEETH[i + 1]) / 2
        at.append(at[-1] + QPointF(d * math.cos(angle), d * math.sin(angle)))
    r = [size * t / 2 for t in TEETH]
    left, right = min(c.x() - x for c, x in zip(at, r, strict=True)), max(c.x() + x for c, x in zip(at, r, strict=True))
    top, bottom = min(c.y() - x for c, x in zip(at, r, strict=True)), max(c.y() + x for c, x in zip(at, r, strict=True))
    middle = QPointF((left + right) / 2, (top + bottom) / 2)
    return [c - middle for c in at]


def cog(teeth: int, size: float, spokes: int) -> QPainterPath:
    """A cog around the origin, with a tooth to the right."""
    r = size * teeth / 2
    tip, root, step = r + 0.88 * size, r - 1.05 * size, 2 * math.pi / teeth
    path = QPainterPath()
    for i in range(teeth):
        for k, (radius, off) in enumerate(((root, -0.29), (tip, -0.125), (tip, 0.125), (root, 0.29))):
            angle = (i + off) * step
            p = QPointF(radius * math.cos(angle), radius * math.sin(angle))
            path.moveTo(p) if i == k == 0 else path.lineTo(p)
    path.closeSubpath()
    holes = QPainterPath()
    holes.addEllipse(QPointF(0, 0), 0.2 * r, 0.2 * r)
    inner, outer = 0.36 * r, root - 0.16 * r
    for i in range(spokes):  # between them
        begin, span = i * 360 / spokes + 9, 360 / spokes - 18
        part = QPainterPath()
        part.arcMoveTo(QRectF(-outer, -outer, 2 * outer, 2 * outer), begin)
        part.arcTo(QRectF(-outer, -outer, 2 * outer, 2 * outer), begin, span)
        part.arcTo(QRectF(-inner, -inner, 2 * inner, 2 * inner), begin + span, -span)
        part.closeSubpath()
        holes.addPath(part)
    return path.subtracted(holes)


class Cogs(QWidget):
    def __init__(self, colours: Colors, parent=None):
        super().__init__(parent)
        self.c = colours
        self.done = 0.0
        self.value = lambda: self.done  # asked while they turn
        self._angle = 0.0
        self._clock = QElapsedTimer()
        self._timer = QTimer(self, interval=16, timeout=self._step)
        self._paths: list[QPainterPath] = []
        self._size = 0.0

    @property
    def percent(self) -> int:
        return min(99, int(self.done * 100))

    @property
    def text(self) -> str:
        return tr("Compilation underway — {percent}% complete…", percent=self.percent)

    def showEvent(self, ev):  # noqa: N802
        super().showEvent(ev)
        self.done = self.value()
        self._clock.start()
        self._timer.setInterval(16 if motion.on() else 250)
        self._timer.start()

    def hideEvent(self, ev):  # noqa: N802
        super().hideEvent(ev)
        self._timer.stop()

    def _step(self) -> None:
        passed = min(self._clock.restart(), 100) / 1000
        if motion.on():
            self._angle = (self._angle + TURN * passed) % (2 * math.pi * TEETH[1] * TEETH[2])
        self.done = max(self.done, self.value()) if self.value() else 0.0
        self.update()

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        size = max(4.0, min(6.5, self.width() / 62, self.height() / 68))
        if size != self._size:
            self._size, self._paths = size, [cog(t, size, n) for t, n in zip(TEETH, SPOKES, strict=True)]
        middle = QPointF(self.width() / 2, self.height() / 2 - 24)
        p.setPen(Qt.NoPen)
        greys = (self.c.muted, "#ffffff") if self.c.dark else (mix(self.c.muted, self.c.text, 0.45), mix(self.c.muted, self.c.bg, 0.5))  # white is nothing on white
        colours = (self.c.accent, *greys)
        for path, at, turn, colour in zip(self._paths, centres(size), phases(self._angle), colours, strict=True):
            p.save()
            p.translate(middle + at)
            p.rotate(math.degrees(turn))
            p.setBrush(QColor(colour))
            p.drawPath(path)
            p.restore()
        f = QFont(display_family())
        f.setPixelSize(15)
        p.setFont(f)
        p.setPen(QColor(self.c.text))
        low = middle.y() + max(c.y() + size * t / 2 for c, t in zip(centres(size), TEETH, strict=True)) + 26
        p.drawText(QRectF(12, low, self.width() - 24, 48), Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, self.text)
