"""Short movements that show where something went. Nothing waits for them: the change itself is immediate,
and only a picture of how it looked before fades away on top."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Property, QCoreApplication, QEasingCurve, QEvent, QPoint, QRect, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QGuiApplication, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QStackedWidget, QTabBar, QTabWidget, QWidget

from . import native

PAGE, PILL, GLIDE, POPOVER, SWIPE, DRAWER, LEAVE = 150, 220, 260, 110, 260, 160, 340  # milliseconds
enabled = True  # the setting


def on() -> bool:
    return enabled and not native.reduced_motion()


class _Veil(QWidget):
    LONG, CURVE = PAGE, QEasingCurve.OutCubic

    def __init__(self, window: QWidget, place: QRect, before: QPixmap, after: QPixmap, shift: int, ground: QColor | None, long=0):
        super().__init__(window)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setGeometry(place)
        self.before, self.after, self.shift, self.ground, self.t = before, after, shift, ground, 0.0
        self.run = QVariantAnimation(self, duration=long or self.LONG, startValue=0.0, endValue=1.0)
        self.run.setEasingCurve(self.CURVE)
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


class _Leave(_Veil):
    """What was there slides away to the right, and what is behind it comes forward."""

    LONG, CURVE = LEAVE, QEasingCurve.InOutCubic
    EDGE = 24

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        x = round(self.width() * self.t)
        p.fillRect(self.rect(), self.palette().window())
        p.drawPixmap(round(-0.12 * self.width() * (1 - self.t)), 0, self.after)
        p.fillRect(0, 0, x, self.height(), QColor(0, 0, 0, round(110 * (1 - self.t))))
        edge = QLinearGradient(x - self.EDGE, 0, x, 0)
        edge.setColorAt(0, QColor(0, 0, 0, 0))
        edge.setColorAt(1, QColor(0, 0, 0, 70))
        p.fillRect(x - self.EDGE, 0, self.EDGE, self.height(), edge)
        p.drawPixmap(x, 0, self.before)


class _Drawer(_Veil):
    """A column at one side slides in or out, and the rest makes room for it."""

    LONG, CURVE = DRAWER, QEasingCurve.InOutCubic

    def __init__(self, *args, wide: int, left: bool, out: bool, page=None, poses: tuple = ()):
        self.wide, self.left, self.out = wide, left, out
        self.page, self.poses = page, poses
        super().__init__(*args)
        if page:
            page.destroyed.connect(self.close)

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        w, h, wide = self.width(), self.height(), self.wide
        shown = 1 - self.t if self.out else self.t
        full, bare = (self.before, self.after) if self.out else (self.after, self.before)
        seen = round(wide * shown)
        rest = QRect(seen if self.left else 0, 0, w - seen, h)
        p.setClipRect(rest)
        p.drawPixmap(rest.x(), 0, bare)
        # Only while the column is almost all there: longer, and the page would be seen twice, old and new.
        p.setOpacity(max(0.0, (shown - 0.7) / 0.3))  # without the column in it, which slides in below: it would be seen twice
        # Whole pictures, cut off by the clip: a part of a picture would be asked for in the screen's pixels.
        p.setClipRect(rest if self.left else QRect(0, 0, min(w - wide, w - seen), h))
        p.drawPixmap(seen - wide if self.left else 0, 0, full)
        p.setOpacity(1.0)
        p.setClipRect(QRect(0 if self.left else w - seen, 0, seen, h))
        p.drawPixmap(seen - wide if self.left else wide - seen, 0, full)
        if self.page:
            p.setClipRect(rest)
            self.page.paint_between(p, *self.poses, self.t)


class _Tray(_Veil):
    """What is at the bottom slides up or down. What is above it stays where it is, and is only covered."""

    LONG, CURVE = DRAWER, QEasingCurve.InOutCubic

    def __init__(self, *args, tall: int, out: bool):
        self.tall, self.out = tall, out
        super().__init__(*args)

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        w, h, tall = self.width(), self.height(), self.tall
        shown = 1 - self.t if self.out else self.t
        full, bare = (self.before, self.after) if self.out else (self.after, self.before)
        seen = round(tall * shown)
        p.setClipRect(0, 0, w, h - seen)
        p.drawPixmap(0, 0, bare)
        p.setClipRect(0, 0, w, h - tall)  # not the panel itself, which would be seen twice
        p.setOpacity(max(0.0, (shown - 0.7) / 0.3))  # what is centred, or at the bottom, finds its new place at the end
        p.drawPixmap(0, 0, full)
        p.setOpacity(1.0)
        p.setClipRect(0, h - seen, w, seen)
        p.drawPixmap(0, tall - seen, full)


def change(
    w: QWidget,
    do: Callable[[], None],
    rect: Callable[[], QRect] | None = None,
    shift: int = 0,
    ground: str | None = None,
    veil: Callable[..., _Veil] = _Veil,
    long: int = 0,
) -> None:
    """Do something that changes how `w` (or a part of it) looks, and lead over to it."""
    window = w.window()
    if not on() or not w.isVisible() or not window.isVisible() or window.isMinimized():
        do()
        return
    for old in window.findChildren(_Veil, options=Qt.FindDirectChildrenOnly):
        old.close()  # a second click must not wait for the first
    part = rect() if rect else w.rect()
    # From the window: what has no background of its own would get the window's, and not that of what it is on.
    def look() -> QPixmap:
        seen = window.grab(QRect(w.mapTo(window, part.topLeft()), part.size()))
        whole = QPixmap(seen.size())  # where nothing is painted, as around what is in a dock, the window's colour shows
        whole.setDevicePixelRatio(seen.devicePixelRatio())
        whole.fill(window.palette().window().color())
        p = QPainter(whole)
        p.drawPixmap(0, 0, seen)
        p.end()
        return whole

    before = look()
    do()
    if w.isVisible() and part.isValid():
        after = look()
        veil(window, QRect(w.mapTo(window, part.topLeft()), part.size()), before, after, shift, QColor(ground) if ground else None, long)


def leave(w: QWidget, do: Callable[[], None]) -> None:
    """`w` shows something else afterwards, which was behind what it shows now."""

    def settled() -> None:
        do()
        for _ in range(3):  # each may make the next necessary
            QCoreApplication.sendPostedEvents(None, QEvent.LayoutRequest)
        if w.layout():
            w.layout().activate()

    change(w, settled, veil=_Leave)


def drawer(w: QWidget, column: QWidget, do: Callable[[], None], left: bool, page=None, rect=None, line: int = 1) -> None:
    """`do` shows or hides `column` at one side of `w`, or of a part of it, with a `line` between them. A `page` that is
    fitted to the room glides to its new size."""
    out, wide = not column.isHidden(), column.width()
    corner = rect().topLeft() if rect else QPoint()

    def pose() -> tuple:
        place, *rest = page.pose(w)
        return (place.translated(-corner.x(), -corner.y()), *rest)

    before = pose() if page else None

    def make(*args) -> _Veil:
        poses = (before, pose()) if page else ()
        return _Drawer(*args, wide=(wide if out else column.width()) + line, left=left, out=out, page=page, poses=poses)

    change(w, do, rect, veil=make)


def tray(w: QWidget, panel: QWidget, do: Callable[[], None]) -> None:
    """`do` shows or hides `panel` at the bottom of `w`."""
    out, tall = not panel.isHidden(), panel.height()
    change(w, do, veil=lambda *args: _Tray(*args, tall=(tall if out else panel.height()) + 1, out=out))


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
