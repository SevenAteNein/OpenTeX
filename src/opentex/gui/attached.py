"""A window that points at a button of the toolbar, until somebody detaches it: the Formula editor and the Asset wizard."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QDialog, QPushButton, QWidget

from opentex.core.i18n import tr

from . import sheet
from .bubble import BELOW, outline
from .motion import fade_in
from .theme import Colors


class Attached(QDialog):
    ARROW = 13
    EDGE = 2.5
    WIDE, HIGH = 700, 640

    def __init__(self, colours: Colors, parent=None):
        super().__init__(parent)
        self.c = colours
        self.first: QWidget = self  # what gets the keyboard
        self.button: QWidget | None = None  # the one it is attached to
        self._tip = 0.0
        self.detach_link = QPushButton(tr("Click here to detach as a floating window"))
        self.detach_link.setObjectName("detach")
        self.detach_link.setFlat(True)
        self.detach_link.setAutoDefault(False)
        self.detach_link.setCursor(Qt.PointingHandCursor)
        self.detach_link.setStyleSheet(
            f"QPushButton#detach {{ border: none; background: transparent; padding: 0; min-height: 0; font-size: 11px; color: {colours.muted}; text-decoration: underline; }}"
            f"QPushButton#detach:hover, QPushButton#detach:focus {{ color: {colours.text}; }}"
        )
        self.detach_link.clicked.connect(self.detach)
        self.detach_link.hide()

    def attach(self, button: QWidget) -> None:
        """Show it below `button`. A click elsewhere does not close it: a formula would be lost too easily."""
        self.button = button
        if sheet.inside(button.window(), popover=True):
            self.setParent(button.window(), Qt.Widget)
        else:
            self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(f"{type(self).__name__} {{ background: transparent; }}")
        self.layout().setContentsMargins(18, self.ARROW + 10, 18, 16)
        self.detach_link.show()
        button.window().installEventFilter(self)
        self._place()
        if self.isWindow():
            fade_in(self)
        self.show()
        self.raise_()
        self.activateWindow()
        self.first.setFocus()

    def event(self, ev):
        return sheet.keeps_keys(self, ev) or super().event(ev)

    def _place(self) -> None:
        button = self.button
        if not self.isWindow():  # it lies upon the main window
            return self._place_in(button.window().rect(), button.mapTo(button.window(), QPoint(button.width() // 2, button.height() - 2)))
        area = button.screen().availableGeometry()
        self._place_in(area, button.mapToGlobal(QPoint(button.width() // 2, button.height() - 2)))

    def _place_in(self, area: QRect, tip: QPoint) -> None:
        self.resize(min(self.WIDE, area.width() - 16), max(self.minimumSizeHint().height(), min(self.HIGH, area.bottom() - tip.y() - 8)))
        x = max(area.left() + 8, min(tip.x() - self.width() // 2, area.right() - 8 - self.width()))
        self._tip = min(max(tip.x() - x, 30), self.width() - 30)
        self.move(x, min(tip.y(), max(area.top(), area.bottom() - self.height())))
        self.update()

    def detach(self) -> None:
        """Into a window that can be moved away from what it covers."""
        if not self.button:
            return
        self.button.window().removeEventFilter(self)
        self.button = None
        at = self.mapToGlobal(QPoint())
        self.hide()
        self.setParent(self.parentWidget(), Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, False)
        self.setAttribute(Qt.WA_NoSystemBackground, False)
        self.setStyleSheet("")
        self.layout().setContentsMargins(16, 14, 16, 14)
        self.detach_link.hide()
        self.move(at + QPoint(24, 48))
        self.show()
        self.activateWindow()
        self.first.setFocus()

    def eventFilter(self, obj, ev):  # noqa: N802
        if self.button and self.isVisible() and ev.type() in (QEvent.Move, QEvent.Resize) and obj is self.button.window():
            self._place()
        return super().eventFilter(obj, ev)

    def done(self, result: int) -> None:
        if self.button:
            self.button.window().removeEventFilter(self)
            self.button = None
        super().done(result)

    def paintEvent(self, ev):  # noqa: N802
        if not self.button:
            return super().paintEvent(ev)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(self.c.toolbar))
        p.setPen(QPen(QColor(self.c.faint), self.EDGE, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(outline(self.size(), BELOW, self._tip, self.ARROW, 10, self.EDGE))
