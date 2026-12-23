"""Short movements that show where something went. Nothing waits for them: the change itself is immediate,
and only a picture of how it looked before fades away on top."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Property, QEasingCurve, QPoint, QRect, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPixmap
from PySide6.QtWidgets import QStackedWidget, QTabBar, QTabWidget, QWidget

from . import native

PAGE, PILL, GLIDE, POPOVER = 150, 220, 260, 110  # milliseconds
enabled = True  # the setting


def on() -> bool:
    return enabled and not native.reduced_motion()


class _Veil(QWidget):
    def __init__(self, window: QWidget, place: QRect, before: QPixmap, after: QPixmap, shift: int, ground: QColor | None):
        super().__init__(window)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setGeometry(place)
        self.before, self.after, self.shift, self.ground, self.t = before, after, shift, ground, 0.0
        self.run = QVariantAnimation(self, duration=PAGE, startValue=0.0, endValue=1.0)
        self.run.setEasingCurve(QEasingCurve.OutCubic)
        self.run.valueChanged.connect(self._step)
        self.run.finished.connect(self.close)
        self.show()
        self.raise_()
        self.run.start()

    def _step(self, t: float) -> None:
        self.t = t
        self.update()

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        if self.ground:  # the old page leaves to one side, the new one comes from the other
            p.fillRect(self.rect(), self.ground)
            p.setOpacity(max(0.0, 1 - 2 * self.t))
            p.drawPixmap(round(-self.shift * self.t), 0, self.before)
        else:
            p.drawPixmap(0, 0, self.before)
        p.setOpacity(self.t)
        p.drawPixmap(round(self.shift * (1 - self.t)), 0, self.after)


def change(w: QWidget, do: Callable[[], None], rect: Callable[[], QRect] | None = None, shift: int = 0, ground: str | None = None) -> None:
    """Do something that changes how `w` (or a part of it) looks, and lead over to it."""
    window = w.window()
    if not on() or not w.isVisible() or not window.isVisible() or window.isMinimized():
        do()
        return
    for veil in window.findChildren(_Veil, options=Qt.FindDirectChildrenOnly):
        veil.close()  # a second click must not wait for the first
    part = rect() if rect else w.rect()
    # From the window: what has no background of its own would get the window's, and not that of what it is on.
    look = lambda: window.grab(QRect(w.mapTo(window, part.topLeft()), part.size()))  # noqa: E731
    before = look()
    do()
    if w.isVisible() and part.isValid():
        after = look()
        _Veil(window, QRect(w.mapTo(window, part.topLeft()), part.size()), before, after, shift, QColor(ground) if ground else None)


def fade_in(popup: QWidget) -> None:
    if on() and QGuiApplication.platformName() in ("cocoa", "windows", "xcb"):
        popup.setWindowOpacity(0.0)
        run = QVariantAnimation(popup, duration=POPOVER, startValue=0.0, endValue=1.0)
        run.setEasingCurve(QEasingCurve.OutCubic)
        run.valueChanged.connect(popup.setWindowOpacity)
        run.start(QVariantAnimation.DeleteWhenStopped)


class Glide:
    """Takes a widget to another place in the same row."""

    def __init__(self, w: QWidget):
        self.w = w
        self.run = QVariantAnimation(w, duration=GLIDE)
        self.run.setEasingCurve(QEasingCurve.InOutCubic)
        self.run.valueChanged.connect(lambda x: self.w.move(round(x), self.w.y()))

    def to(self, x: int, y: int, slide: bool) -> None:
        if self.run.state() == QVariantAnimation.Running:
            if round(self.run.endValue()) == x:
                return
            self.run.stop()
        if slide and on() and self.w.isVisible() and self.w.y() == y:
            self.run.setStartValue(float(self.w.x()))
            self.run.setEndValue(float(x))
            self.run.start()
        else:
            self.w.move(x, y)


class Pill:
    """The rounded background of the chosen one in a row, which slides to the next."""

    def __init__(self, w: QWidget):
        self.w = w
        self.rect = QRectF()
        self._from = self._to = QRectF()
        self.run = QVariantAnimation(w, duration=PILL, startValue=0.0, endValue=1.0)
        self.run.setEasingCurve(QEasingCurve.OutCubic)
        self.run.valueChanged.connect(self._step)

    def _step(self, t: float) -> None:
        a, b = self._from, self._to
        self.rect = QRectF(*(x + (y - x) * t for x, y in zip(a.getRect(), b.getRect(), strict=True)))
        self.w.update()

    def go(self, to: QRect, slide: bool = True) -> None:
        to = QRectF(to)
        if slide and on() and self.w.isVisible() and not self.rect.isEmpty() and not to.isEmpty():
            if to != self._to:
                self._from, self._to = QRectF(self.rect), to
                self.run.stop()
                self.run.start()
        elif self.run.state() == QVariantAnimation.Running and not to.isEmpty():
            self._to = to  # it moved while the pill was on its way
        else:
            self._from = self._to = self.rect = to
            self.w.update()

    def paint(self, colour: QColor, radius: float) -> None:
        p = QPainter(self.w)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(colour)
        p.drawRoundedRect(self.rect, radius, radius)
        p.end()


class SmoothTabBar(QTabBar):
    """Tabs whose background slides, and whose pages lead over into each other."""

    def __init__(self, inset: tuple[int, int, int, int], parent=None):
        super().__init__(parent)
        self.setProperty("smooth", True)
        self.inset = inset  # the margins of a tab in the style sheet
        self._pill, self._colour = Pill(self), QColor()
        self.around: Callable[[Callable[[], None]], None] = lambda do: do()
        self.currentChanged.connect(lambda _i: self._place(True))

    def _get(self) -> QColor:
        return self._colour

    def _set(self, c: QColor) -> None:
        self._colour = c
        self.update()

    pill = Property(QColor, _get, _set)

    def _place(self, slide: bool) -> None:
        left, top, right, bottom = self.inset
        r = self.tabRect(self.currentIndex())
        self._pill.go(r.adjusted(left, top, -right, -bottom) if r.isValid() else QRect(), slide)

    def tabLayoutChange(self):  # noqa: N802
        super().tabLayoutChange()
        self._place(False)

    def mousePressEvent(self, ev):  # noqa: N802
        i = self.tabAt(ev.position().toPoint())
        if ev.button() == Qt.LeftButton and i not in (-1, self.currentIndex()):
            self.around(lambda: super(SmoothTabBar, self).mousePressEvent(ev))
        else:
            super().mousePressEvent(ev)

    def paintEvent(self, ev):  # noqa: N802
        self._pill.paint(self._colour, 7)
        super().paintEvent(ev)


class SmoothTabs(QTabWidget):
    def __init__(self, inset: tuple[int, int, int, int] = (2, 4, 2, 4), parent=None):
        super().__init__(parent)
        bar = SmoothTabBar(inset)
        self.setTabBar(bar)
        bar.around = lambda do: change(self.findChild(QStackedWidget), do)


def below(w: QWidget, top: int, left: int = 0) -> QRect:
    return QRect(QPoint(left, top), w.rect().bottomRight())
