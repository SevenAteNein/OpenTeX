"""What stands where the Compile button was, when compiling goes by itself."""

from __future__ import annotations

import math

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QSizePolicy

from opentex.core.i18n import N, tr

from . import motion
from .theme import Colors, display_family

TEXTS = {
    "ok": N("Automatic compilation is active"),
    "busy": N("Automatic compilation is underway…"),
    "warning": N("Automatic compilation found some snags…"),
    "error": N("Automatic compilation has hit a bump…"),
}

YELLOW = "#ffcc00"  # the palettes' colour for warnings is orange in most


class AutoStatus(QAbstractButton):
    DOT, GAP, PERIOD = 9, 8, 1800  # of the blinking, in milliseconds
    SOON = 300  # a compile that is over by then does not change the words

    def __init__(self, colours: Colors):
        super().__init__()
        self.c = colours
        self.state = "ok"
        self.compact = False
        self._since = QElapsedTimer()
        self._blink = QTimer(self, interval=40, timeout=self.update)
        self._soon = QTimer(self, singleShot=True, interval=self.SOON, timeout=lambda: self._show("busy"))
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)
        self.setFocusPolicy(Qt.TabFocus)
        self._tabbed = False  # reached with the Tab key: a click must not leave the underline behind
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._show("ok")

    def set_state(self, state: str) -> None:
        state = state if state in TEXTS else "ok"
        if state != "busy":
            self._soon.stop()
            self._show(state)
        elif self.state != "busy" and not self._soon.isActive():
            self._soon.start()

    def _show(self, state: str) -> None:
        self.state = state
        if state == "busy" and motion.on():
            self._since.start()
            self._blink.start()
        else:
            self._blink.stop()
        text = tr(TEXTS[state])
        self.setText(text)
        self.setAccessibleName(text)
        does = {
            "busy": tr("Click to stop."),
            "ok": tr("Click to compile now (Ctrl+Enter)."),
        }.get(state, tr("Click to see the problems."))
        self.setToolTip(f"{text}\n{does}" if self.compact else does)
        self.update()

    def focusInEvent(self, ev) -> None:  # noqa: N802
        self._tabbed = ev.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason)
        super().focusInEvent(ev)

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        self._tabbed = False
        super().mousePressEvent(ev)

    def refresh(self, colours: Colors, compact: bool) -> None:
        self.c = colours
        if compact != self.compact:
            self.compact = compact
            self._show(self.state)
        self.updateGeometry()
        self.setFixedSize(self.sizeHint())
        self.update()

    def _font(self) -> QFont:
        f = QFont(display_family())
        f.setPixelSize(13)
        f.setWeight(QFont.DemiBold)
        return f

    def sizeHint(self) -> QSize:  # noqa: N802
        """Room for the longest text: what is beside it must not move."""
        fm = QFontMetrics(self._font())
        text = 0 if self.compact else self.GAP + max(fm.horizontalAdvance(tr(t)) for t in TEXTS.values()) + 4
        return QSize(self.DOT + 14 + text, 28)

    def glow(self) -> float:
        """How bright the dot is."""
        if self.state != "busy" or not self._blink.isActive():
            return 1.0
        return 0.6 + 0.4 * math.cos(2 * math.pi * self._since.elapsed() / self.PERIOD)

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = self.c
        font = self._font()
        fm = QFontMetrics(font)
        x = 7.0
        if not self.compact:  # beside what follows it, as the button was
            x = self.width() - 7 - fm.horizontalAdvance(self.text()) - self.GAP - self.DOT
        dot = QColor({"ok": c.success, "error": c.error}.get(self.state, YELLOW))
        dot.setAlphaF(self.glow())
        p.setPen(Qt.NoPen)
        p.setBrush(dot)
        p.drawEllipse(QPointF(x + self.DOT / 2, self.height() / 2), self.DOT / 2, self.DOT / 2)
        if not self.compact:
            p.setFont(font)
            p.setPen(QColor(c.accent))
            p.drawText(QRectF(x + self.DOT + self.GAP, 0, self.width(), self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        if self.underMouse() or (self._tabbed and self.hasFocus()):
            left, wide, y = x, self.DOT, self.height() / 2 + self.DOT / 2 + 3
            if not self.compact:
                left, wide = x + self.DOT + self.GAP, fm.horizontalAdvance(self.text())
                y = (self.height() + fm.ascent() - fm.descent()) / 2 + 3
            p.setPen(QPen(QColor(c.accent), 1.2, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(left, y), QPointF(left + wide, y))
