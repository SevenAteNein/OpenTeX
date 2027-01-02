"""What the bottom of the window shows of a compile: text with its line numbers, and the light that says how it goes."""

from __future__ import annotations

import math
import re

from PySide6.QtCore import QRect, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QApplication, QPlainTextEdit, QWidget

from opentex.gui import motion
from opentex.gui.editor import plain_copy
from opentex.gui.pinch import Pinch

LONG = 5000  # characters of a line: Qt lays out every one of them, seen or not


def _shorter(text: str) -> str:
    return _TOO_LONG.sub("\\g<0>\n", text)


_TOO_LONG = re.compile(rf"[^\n]{{{LONG}}}(?=[^\n])")


class LogView(QPlainTextEdit):
    """Read-only text. The numbers are beside it: they are not copied with it, and stay in place when it scrolls sideways."""

    def __init__(self, font: QFont, most: int = 0):
        super().__init__(readOnly=True)
        self.setObjectName("plain")
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setFont(font)
        self.setMaximumBlockCount(most)
        self.colour = QColor("gray")
        self._dropped = 0  # lines that went at the top for want of room: the others keep their numbers
        self.gutter = _Numbers(self)
        self.pinch = Pinch(self)
        self.blockCountChanged.connect(self._fit)
        self.updateRequest.connect(self._scrolled)
        self._fit()

    def add(self, lines: list[str]) -> None:
        lines = _shorter("\n".join(lines)).split("\n")
        before = 0 if self.document().isEmpty() else self.blockCount()
        most = self.maximumBlockCount()
        self._dropped += before + len(lines)
        self.appendPlainText("\n".join(lines[-most:] if most else lines))
        self._dropped -= self.blockCount()

    def createMimeDataFromSelection(self):  # noqa: N802
        self._copied = plain_copy(self)
        return self._copied

    def show_all(self, text: str) -> None:
        self._dropped = 0
        self.setPlainText(_shorter(text))
        self._fit()

    def number(self, block: int) -> int:
        return block + 1 + self._dropped

    def set_colour(self, colour: str) -> None:
        self.colour = QColor(colour)
        self.gutter.update()

    def set_size(self, points: float) -> None:
        """Bigger or smaller letters. What is at the bottom stays there if it was the end, else the line at the top."""
        bar, top = self.verticalScrollBar(), self.firstVisibleBlock().blockNumber()
        at_end = bar.value() >= bar.maximum()
        f = self.font()
        f.setPointSizeF(points)
        self.setFont(f)
        self._fit()
        bar.setValue(bar.maximum() if at_end else top)

    def _numbers_font(self) -> QFont:
        f = QFont(QApplication.font())
        f.setPointSizeF(self.font().pointSizeF())
        return f

    def _fit(self, *_) -> None:
        digits = max(3, len(str(self.number(self.blockCount() - 1))))
        wide = 20 + QFontMetrics(self._numbers_font()).horizontalAdvance("9") * digits
        self.setViewportMargins(wide, 0, 0, 0)
        r = self.contentsRect()
        self.gutter.setGeometry(QRect(r.left(), r.top(), wide, r.height()))
        self.gutter.update()

    def _scrolled(self, rect: QRect, dy: int) -> None:
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self._fit()

    def paint_numbers(self, area: QRect) -> None:
        if self.document().isEmpty():
            return
        p = QPainter(self.gutter)
        p.setFont(self._numbers_font())
        p.setPen(self.colour)
        block = self.firstVisibleBlock()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        while block.isValid() and top <= area.bottom():
            tall = self.blockBoundingRect(block).height()
            if top + tall >= area.top():
                p.drawText(QRectF(0, top, self.gutter.width() - 8, tall), int(Qt.AlignRight | Qt.AlignVCenter), str(self.number(block.blockNumber())))
            top += tall
            block = block.next()


class _Numbers(QWidget):
    def __init__(self, view: LogView):
        super().__init__(view)
        self.view = view

    def paintEvent(self, ev):  # noqa: N802
        self.view.paint_numbers(ev.rect())


class Light(QWidget):
    """The dot before the status. It slowly blinks while something is going on, as on the tablets."""

    SIZE, PERIOD, LOW = 14, 2400, 0.15

    def __init__(self):
        super().__init__()
        self.setFixedSize(self.SIZE, self.SIZE)
        self.colour = QColor("gray")
        self._beat = QVariantAnimation(self, duration=self.PERIOD, loopCount=-1, startValue=0.0, endValue=1.0)
        self._beat.valueChanged.connect(lambda _v: self.update())

    @property
    def blinking(self) -> bool:
        return self._beat.state() == QVariantAnimation.Running

    def show_state(self, colour: str, busy: bool) -> None:
        self.colour = QColor(colour)
        blink = busy and motion.enabled
        if blink != self.blinking:  # one compile after another goes on blinking
            self._beat.start() if blink else self._beat.stop()
        self.update()

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.blinking:
            p.setOpacity(self.LOW + (1 - self.LOW) * (1 + math.cos(2 * math.pi * float(self._beat.currentValue()))) / 2)
        p.setPen(Qt.NoPen)
        p.setBrush(self.colour)
        p.drawEllipse(QRectF(4.08, 4.08, 5.84, 5.84))
