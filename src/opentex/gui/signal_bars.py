"""Three bars that say how good a co-working connection is."""

from __future__ import annotations

from time import monotonic

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QWidget

from opentex.core.i18n import tr

from . import motion
from .theme import Colors

LOST = -1  # in place of a ping: there is no answer
GOOD, FAIR = 150, 400  # milliseconds there and back, up to which there are three or two bars
SIZE = QSize(13, 11)
YELLOW = {True: "#ffd60a", False: "#d9a300"}  # the palettes' colour for warnings is rather an orange; by whether they are dark


def bars(ms: int | None) -> int | None:
    """How many are lit: 3, 2, 1, or 0 for a connection that failed; None while nothing has been measured."""
    return None if ms is None else 0 if ms < 0 else 3 if ms <= GOOD else 2 if ms <= FAIR else 1


def said(ms: int | None) -> str:
    return tr("measuring the connection…") if ms is None else tr("no answer") if ms < 0 else tr("ping: {n} ms", n=ms)


def _between(a: str, b: str, t: float) -> QColor:
    x, y = QColor(a), QColor(b)
    return QColor(*(round(i + (j - i) * t) for i, j in ((x.red(), y.red()), (x.green(), y.green()), (x.blue(), y.blue()))))


def paint(p: QPainter, ms: int | None, c: Colors, ground: str = "", glow: tuple = ()) -> None:
    """In SIZE. `ground`: what is behind it, to set it off from a symbol that it covers a part of.
    `glow`: while the connection is being built, how much of the accent's colour each bar has."""
    lit = bars(ms)
    colour = {3: c.success, 2: YELLOW[c.dark], 1: c.error}.get(lit, c.faint)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    places = [QRectF(1.5 + 3.5 * i, 7 - 3 * i, 2.5, 3 + 3 * i) for i in range(3)]
    p.setPen(Qt.NoPen)
    if ground:
        p.setBrush(QColor(ground))
        for r in places:
            p.drawRoundedRect(r.adjusted(-1.5, -1.5, 1.5, 1.5), 1.5, 1.5)
    for i, r in enumerate(places):
        p.setBrush(_between(c.faint, c.accent, glow[i]) if glow else QColor(colour if lit and i < lit else c.faint))
        p.drawRoundedRect(r, 0.8, 0.8)
    if lit == 0 and not glow:
        for wide, of in ((3.4, ground or c.sidebar), (1.6, c.error)):
            p.setPen(QPen(QColor(of), wide, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(2.5, 2), QPointF(10.5, 9.5))
            p.drawLine(QPointF(10.5, 2), QPointF(2.5, 9.5))
    p.restore()


def picture(ms: int | None, c: Colors, scale: int = 3) -> QImage:
    im = QImage(SIZE * scale, QImage.Format_ARGB32_Premultiplied)
    im.fill(Qt.transparent)
    p = QPainter(im)
    p.scale(scale, scale)
    paint(p, ms, c)
    p.end()
    return im


class SignalBadge(QWidget):
    """The bars over the bottom right of a button's symbol."""

    LARGER = 1.3
    RUN = 1.3  # seconds from the smallest bar to the biggest and back
    PATIENCE = 10  # seconds: an OpenTeX before 0.22 never answers a ping

    def __init__(self, button: QAbstractButton):
        super().__init__(button)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFixedSize(SIZE * self.LARGER)
        self.ms: int | None = None
        self.colours: Colors | None = None
        self._running = QTimer(self, interval=33, timeout=self._run)
        self._began = self._until = 0.0
        self.building = False
        button.installEventFilter(self)
        self.hide()

    def _settle(self) -> None:
        b = self.parentWidget()
        symbol = b.iconSize()
        self.move((b.width() + symbol.width()) // 2 - self.width() + 4, (b.height() + symbol.height()) // 2 - self.height() + 2)

    def eventFilter(self, _w, ev) -> bool:  # noqa: N802
        if ev.type() == ev.Type.Resize:
            self._settle()
        return False

    def glow(self) -> tuple:
        """The accent's colour runs up and down the bars. Without animations, all of them have it."""
        if not self.building:
            return ()
        if not motion.on():
            return 1.0, 1.0, 1.0
        t = (monotonic() - self._began) / self.RUN % 1
        at = 4 * min(t, 1 - t)  # 0 to 2 and back
        return tuple(max(0.0, 1 - abs(at - i)) for i in range(3))

    def _run(self) -> None:
        if monotonic() > self._until:
            self._built()
        self.update()

    def _built(self) -> None:
        self.building = False
        self._running.stop()

    def hideEvent(self, ev):  # noqa: N802
        self._running.stop()
        super().hideEvent(ev)

    def showEvent(self, ev):  # noqa: N802
        if self.building:
            self._running.start()
        super().showEvent(ev)

    def show_building(self, colours: Colors) -> None:
        """A connection is on its way, for as long as it takes."""
        self._build(None, colours, float("inf"))

    def _build(self, ms: int | None, colours: Colors, patience: float) -> None:
        now = monotonic()
        if not self.building:
            self._began = now
        if not self.building or patience > self.PATIENCE or self._until == float("inf"):
            self._until = now + patience
        self.building = True
        self._running.start()
        self._show(ms, colours)

    def show_ping(self, ms: int | None, colours: Colors) -> None:
        if ms is None and (self.building or self.ms is not None or self.isHidden()):
            return self._build(ms, colours, self.PATIENCE)
        if ms is not None:
            self._built()
        self._show(ms, colours)

    def gone(self) -> None:
        self._built()
        self.ms = None
        self.hide()

    def _show(self, ms: int | None, colours: Colors) -> None:
        self.ms, self.colours = ms, colours
        self._settle()
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, _ev):  # noqa: N802
        if self.colours:
            p = QPainter(self)
            p.scale(self.LARGER, self.LARGER)
            b = self.parentWidget()
            chosen = getattr(b.parentWidget(), "pill", None) if b.isChecked() else None  # what is behind it (widgets.Segmented)
            paint(p, self.ms, self.colours, QColor(chosen).name() if chosen else self.colours.sidebar, self.glow())
