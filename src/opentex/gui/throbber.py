"""A circle that turns in a tab while its file has changes that are not saved yet."""

from __future__ import annotations

from PySide6.QtCore import QElapsedTimer, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QConicalGradient, QPainter, QPen
from PySide6.QtWidgets import QTabBar, QWidget

from . import motion

WIDE, TALL, INSET, TURN = 18, 14, 17, 1100  # ms for once around
SLIDE = 160


class Throbber(QWidget):
    """It makes room for itself to the left of the tab's name, which moves over."""

    def __init__(self, bar: QTabBar, colour: str):
        super().__init__(bar)
        self.bar, self.colour = bar, colour
        self.share = 0.0  # of its room
        self.on = False
        self.clock = QElapsedTimer()
        self.clock.start()
        self._last = 0
        self.timer = QTimer(self, interval=33, timeout=self._step)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFixedSize(0, TALL)

    def turn(self, on: bool) -> None:
        if on == self.on:
            return
        self.on = on
        if not motion.on():
            self._room(1.0 if on else 0.0)
            return self.update()
        self._last = self.clock.elapsed()
        self.timer.start()

    def _step(self) -> None:
        now = self.clock.elapsed()
        part, self._last = (now - self._last) / SLIDE, now
        goal = 1.0 if self.on else 0.0
        if self.share != goal:
            self._room(min(goal, self.share + part) if self.on else max(goal, self.share - part))
        elif not self.on:
            self.timer.stop()
        self.update()

    def _room(self, share: float) -> None:
        self.share = share
        wide = round(WIDE * share * (2 - share))
        if wide == self.width():
            return
        self.setFixedWidth(wide)
        i = next((i for i in range(self.bar.count()) if self.bar.tabButton(i, QTabBar.LeftSide) is self), -1)
        if i >= 0:
            self.bar.setTabButton(i, QTabBar.LeftSide, self)  # so that the bar measures again
            self.show()  # it hides what was there before, which is the same

    def moveEvent(self, ev):  # noqa: N802
        """The bar puts it at the very edge of the tab, outside of its coloured part."""
        super().moveEvent(ev)
        i = next((i for i in range(self.bar.count()) if self.bar.tabButton(i, QTabBar.LeftSide) is self), -1)
        x = self.bar.tabRect(i).left() + INSET if i >= 0 else self.x()
        if self.x() != x:
            QTimer.singleShot(0, self, lambda: self.move(x, self.y()))

    def paintEvent(self, _ev):  # noqa: N802
        if self.share < 0.3:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(self.share)
        size = 10.0
        r = QRectF(self.width() - WIDE + 4, (self.height() - size) / 2, size, size)
        angle = -360 * (self.clock.elapsed() % TURN) / TURN if motion.on() else 90
        g = QConicalGradient(r.center(), angle)
        full, none = QColor(self.colour), QColor(self.colour)
        none.setAlpha(0)
        g.setColorAt(0, full)
        g.setColorAt(0.9, none)
        g.setColorAt(1, none)
        p.setPen(QPen(g, 2.2, Qt.SolidLine, Qt.FlatCap))
        p.drawEllipse(r)
