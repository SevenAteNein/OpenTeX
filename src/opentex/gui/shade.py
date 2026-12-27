"""A little shadow at the top and bottom of what one scrolls, where it goes on."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QRect, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QAbstractScrollArea, QWidget

HIGH = 18  # pixels
FULL = 40  # pixels away from the end, or lines of the source as high as that: from there on it is as dark as it gets
enabled = True  # the setting
dark = True
_all: dict[int, Shades] = {}


def apply(on: bool, on_dark: bool) -> None:
    global enabled, dark
    enabled, dark = on, on_dark
    for s in list(_all.values()):
        s.refresh()


def paint(p: QPainter, r: QRect, top: bool, much: float) -> None:
    if much <= 0:
        return
    edge, inner = (r.top(), r.top() + r.height()) if top else (r.top() + r.height(), r.top())
    g = QLinearGradient(0, edge, 0, inner)
    for at, part in ((0, 1.0), (0.35, 0.45), (0.7, 0.12), (1, 0.0)):  # softer than a straight line
        g.setColorAt(at, QColor(0, 0, 0, round((120 if dark else 48) * part * much)))
    p.fillRect(r, g)


class _Strip(QWidget):
    def __init__(self, area: QAbstractScrollArea, top: bool):
        super().__init__(area)
        self.top, self.much = top, 0.0
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.hide()

    def show_much(self, much: float) -> None:
        self.setVisible(much > 0)
        if much != self.much:
            self.much = much
            self.update()

    def paintEvent(self, _ev):  # noqa: N802
        paint(QPainter(self), self.rect(), self.top, self.much)


class Shades(QObject):
    """Both of them for one area. They lie on it, and not in its viewport, where they would be scrolled along."""

    def __init__(self, area: QAbstractScrollArea):
        super().__init__(area)
        self.area = area
        self.above, self.below = _Strip(area, True), _Strip(area, False)
        bar = area.verticalScrollBar()
        bar.valueChanged.connect(self.refresh)
        bar.rangeChanged.connect(self.refresh)
        area.viewport().installEventFilter(self)
        _all[id(self)] = self
        area.destroyed.connect(lambda *_, key=id(self): _all.pop(key, None))
        self.refresh()

    def eventFilter(self, w, ev) -> bool:  # noqa: N802
        if ev.type() in (QEvent.Resize, QEvent.Move, QEvent.Show):
            self.refresh()
        return False

    def much(self) -> tuple[float, float]:
        """How dark, above and below."""
        bar = self.area.verticalScrollBar()
        # An editor counts in lines, everything else in pixels.
        unit = max(1.0, self.area.viewport().height() / bar.pageStep()) if bar.pageStep() else 1.0
        return tuple(min(1.0, max(0, n) * unit / FULL) if enabled else 0.0 for n in (bar.value() - bar.minimum(), bar.maximum() - bar.value()))

    def refresh(self, *_) -> None:
        view = self.area.viewport().geometry()
        wide = view.right() + 1  # from the very left: line numbers scroll along
        high = min(HIGH, view.height() // 3)
        self.above.setGeometry(0, view.top(), wide, high)
        self.below.setGeometry(0, view.bottom() + 1 - high, wide, high)
        for strip, much in zip((self.above, self.below), self.much(), strict=True):
            strip.show_much(much)
            strip.raise_()

    def paint_in(self, p: QPainter, r: QRect) -> None:
        """Into a picture of the area, of another size."""
        up, down = self.much()
        paint(p, QRect(r.left(), r.top(), r.width(), HIGH), True, up)
        paint(p, QRect(r.left(), r.bottom() + 1 - HIGH, r.width(), HIGH), False, down)
