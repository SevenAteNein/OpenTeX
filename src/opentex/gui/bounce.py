"""What was found jumps up for a moment, so that the eye finds it, too."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QRect, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from . import motion

TIME, MORE = 320, 0.32


class Bounce(QWidget):
    def __init__(self, over: QWidget, place: QRect, colour: str):
        """`place` in `over`, whose picture there it takes along"""
        super().__init__(over)
        self.pm = over.grab(place)
        self.place, self.colour, self.scale = place, QColor(colour), 1.0
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        room = 8 + round(max(place.width(), place.height()) * MORE / 2)
        self.setGeometry(place.adjusted(-room, -room, room, room))
        self.run = QVariantAnimation(self, duration=TIME, startValue=0.0, endValue=1.0)
        self.run.setKeyValueAt(0.4, 1.0)
        self.run.setEndValue(0.0)
        self.run.setEasingCurve(QEasingCurve.InOutSine)
        self.run.valueChanged.connect(self._to)
        self.run.finished.connect(self.deleteLater)
        self.show()
        self.raise_()
        self.run.start()

    def _to(self, share: float) -> None:
        wide = max(self.place.width(), 1)
        self.scale = 1 + min(MORE, 46 / wide) * share  # a long passage does not grow as much
        self.update()

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        c = QRectF(self.rect()).center()
        w, h = self.place.width() * self.scale, self.place.height() * self.scale
        r = QRectF(c.x() - w / 2, c.y() - h / 2, w, h)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 50))
        p.drawRoundedRect(r.adjusted(-2, 0, 2, 4), 5, 5)
        p.setBrush(self.colour)
        p.drawRoundedRect(r.adjusted(-2, -1, 2, 1), 4, 4)
        p.setOpacity(0.85)
        p.drawPixmap(r, self.pm, QRectF(self.pm.rect()))


def bounce(over: QWidget, place: QRect, colour: str) -> None:
    for old in over.findChildren(Bounce):
        old.run.stop()
        old.deleteLater()
        old.hide()
    place = place & over.rect()
    if motion.on() and over.isVisible() and place.width() > 2 and place.height() > 2:
        Bounce(over, place, colour)
