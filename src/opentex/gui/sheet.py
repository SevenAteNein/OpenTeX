"""Windows that are a part of the main window.

On Linux, the desktop decides where a window goes and whether it gets a title bar, and some put one on every window, and each
window in the middle. What points at a button, or is only there for a moment, is therefore no window of its own there: it lies
upon the main window. Windows does the same with what would otherwise need its title bar. macOS has sheets and panels for it."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QDialog, QWidget

from . import native

OWN = (native.MAC,)  # platforms with windows that do as they are told


def inside(window: QWidget | None, popover: bool = False) -> bool:
    """Whether it has to be a part of `window`. `popover`: Windows has no trouble with those."""
    return window is not None and QGuiApplication.platformName() not in (*OWN, *((native.WINDOWS,) if popover else ()))


def keeps_keys(w: QWidget, ev) -> bool:
    """For `event`: the main window's shortcuts are not meant while one works in `w`, which is a part of it."""
    if ev.type() == QEvent.ShortcutOverride and not w.isWindow():
        ev.accept()
        return True
    return False


class Veil(QWidget):
    """Darkens the main window, and keeps it from being used, while a dialog lies upon it."""

    EDGE, RADIUS = 1.5, 12

    def __init__(self, window: QWidget, dialog: QDialog, line: str):
        super().__init__(window)
        self.dialog, self.line = dialog, line
        self.wanted = dialog.size()
        self.setFocusPolicy(Qt.NoFocus)
        window.installEventFilter(self)
        dialog.setParent(self, Qt.Widget)
        dialog.installEventFilter(self)
        self.settle()
        self.show()
        self.raise_()

    def settle(self) -> None:
        window = self.parentWidget()
        self.setGeometry(window.rect())
        size = self.wanted.boundedTo(window.size().shrunkBy(_margins())).expandedTo(self.dialog.minimumSizeHint().boundedTo(window.size()))
        self.dialog.resize(size)
        self.dialog.move(QPoint((self.width() - size.width()) // 2, (self.height() - size.height()) // 2))
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.dialog.rect()), self.RADIUS, self.RADIUS)
        self.dialog.setMask(path.toFillPolygon().toPolygon())

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        if ev.type() == QEvent.Resize and obj is self.parentWidget():
            self.settle()
        elif ev.type() == QEvent.Close and obj is self.parentWidget():
            self.dialog.reject()
        elif ev.type() == QEvent.ShortcutOverride and obj is self.dialog:
            ev.accept()
            return True
        return False

    def focusNextPrevChild(self, forward: bool) -> bool:  # noqa: N802
        """Tab stays within the dialog."""
        its = [w for w in self.dialog.findChildren(QWidget) if w.focusPolicy() & Qt.TabFocus and w.isVisible() and w.isEnabled()]
        if not its:
            return True
        chain, w = [], its[0]
        for _ in range(4000):
            if w in its:
                chain.append(w)
            w = w.nextInFocusChain()
            if w is its[0]:
                break
        now = self.focusWidget()
        at = next((n for n, x in enumerate(chain) if x is now or x.focusProxy() is now), -1 if forward else 0)
        chain[(at + (1 if forward else -1)) % len(chain)].setFocus(Qt.TabFocusReason if forward else Qt.BacktabFocusReason)
        return True

    def mousePressEvent(self, ev):  # noqa: N802
        ev.accept()

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(0, 0, 0, 120))
        p.setPen(QPen(QColor(self.line), 2 * self.EDGE))
        p.drawRoundedRect(QRectF(self.dialog.geometry()), self.RADIUS, self.RADIUS)


def _margins():
    from PySide6.QtCore import QMargins

    return QMargins(28, 24, 28, 24)


def run(dialog: QDialog, window: QWidget, line: str) -> int:
    """dialog.exec(), without a window of its own where that is better"""
    if not inside(window) or not window.isVisible() or min(window.width() - 700, window.height() - 440) < 0:
        return dialog.exec()
    veil = Veil(window, dialog, line)
    try:
        return dialog.exec()
    finally:
        window.removeEventFilter(veil)
        dialog.hide()
        dialog.clearMask()
        dialog.setParent(window, Qt.Dialog)  # it lives on for what is asked of it
        veil.hide()
        veil.deleteLater()
        window.activateWindow()
