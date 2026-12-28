"""Choosing the accent's colour from bins of OKLCH, and OpenTeX's icon in the colours that go with it."""

from __future__ import annotations

from importlib import resources

from PySide6.QtCore import QByteArray, QEasingCurve, QEvent, QPointF, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QToolButton, QToolTip, QVBoxLayout, QWidget

from opentex.core import oklch
from opentex.core.i18n import tr
from opentex.core.palettes import contrast

from . import motion
from .popover import Popover
from .theme import Colors
from .widgets import icon

CELL, STEP = 17, 19
TOP = len(oklch.LEVELS) - 1
GRAY = len(oklch.CHROMAS)  # the row below all others: a single bin


def icon_svg(accent: str = "") -> bytes:
    svg = (resources.files("opentex") / "data" / "icon.svg").read_bytes()
    for old, new in zip(oklch.GRADIENT, oklch.gradient(accent)):  # noqa: B905 - Python 3.8
        svg = svg.replace(b"stop-color:" + old.encode(), b"stop-color:" + new.encode())
    return svg


def app_icon(accent: str = "") -> QIcon:
    """For the windows, the Dock, and the task bar while OpenTeX runs."""
    art, out = QSvgRenderer(QByteArray(icon_svg(accent))), QIcon()
    for size in (32, 64, 128, 256, 512):
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        art.render(p)
        p.end()
        out.addPixmap(pm)
    return out


class Bins(QWidget):
    """The colours of one lightness: hues side by side, the stronger the higher, and gray below."""

    chosen = Signal(str)
    moved = Signal()  # another lightness

    def __init__(self, colours: Colors, accent: str, parent=None):
        super().__init__(parent)
        self.c = colours
        self.level, self.row, self.col = oklch.nearest(accent)
        self.at = self.level  # where the chosen one is
        self.lum = oklch.LEVELS[self.level]  # what is drawn, on the way to another level
        self.over: tuple[int, int] | None = None
        self._turned = 0
        self._run = QVariantAnimation(self, duration=motion.PAGE)
        self._run.setEasingCurve(QEasingCurve.OutCubic)
        self._run.valueChanged.connect(self._draw_at)
        self.setFixedSize(STEP * len(oklch.HUES) + 1, STEP * (GRAY + 1) + 1)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(tr("Colours of one lightness"))

    def colour(self, row: int, col: int, lum: float | None = None) -> str | None:
        """None where there is no such colour."""
        lum = oklch.LEVELS[self.level] if lum is None else lum
        if row == GRAY:
            return oklch.to_hex(lum, 0, 0)
        chroma, hue = oklch.CHROMAS[row], oklch.HUES[col]
        return oklch.to_hex(lum, chroma, hue) if oklch.shown(lum, chroma, hue) else None

    def place(self, row: int, col: int) -> QRectF:
        return QRectF(1, row * STEP + 1, self.width() - 3, CELL) if row == GRAY else QRectF(col * STEP + 1, row * STEP + 1, CELL, CELL)

    def bin_at(self, at: QPointF) -> tuple[int, int] | None:
        row, col = int(at.y() // STEP), int(at.x() // STEP)
        if not (0 <= row <= GRAY and 0 <= col < len(oklch.HUES)):
            return None
        col = 0 if row == GRAY else col
        return (row, col) if self.colour(row, col) else None

    def _draw_at(self, lum) -> None:
        self.lum = float(lum)
        self.update()

    def go(self, by: int) -> None:
        """To a lighter or a darker level."""
        level = min(TOP, max(0, self.level + by))
        if level == self.level:
            return
        self.level = level
        self._run.stop()
        if motion.on() and self.isVisible():
            self._run.setStartValue(self.lum)
            self._run.setEndValue(oklch.LEVELS[level])
            self._run.start()
        else:
            self._draw_at(oklch.LEVELS[level])
        self.moved.emit()

    def choose(self, row: int, col: int) -> None:
        self.at, self.row, self.col = self.level, row, col
        self.update()
        self.chosen.emit(self.colour(row, col))

    def wheelEvent(self, ev):  # noqa: N802
        self._turned += ev.angleDelta().y()
        steps = int(self._turned / 120)
        self._turned -= 120 * steps
        self.go(steps)
        ev.accept()

    def mouseMoveEvent(self, ev):  # noqa: N802
        at = ev.position()
        over = self.bin_at(at)
        if over != self.over:
            self.over = over
            self.setCursor(Qt.PointingHandCursor if over else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, ev):  # noqa: N802
        self.over = None
        self.update()
        super().leaveEvent(ev)

    def mousePressEvent(self, ev):  # noqa: N802
        at = self.bin_at(ev.position())
        if at and ev.button() == Qt.LeftButton:
            self.choose(*at)
        ev.accept()

    def keyPressEvent(self, ev):  # noqa: N802
        way = {Qt.Key_Left: (0, -1), Qt.Key_Right: (0, 1), Qt.Key_Up: (-1, 0), Qt.Key_Down: (1, 0)}.get(ev.key())
        if ev.key() in (Qt.Key_PageUp, Qt.Key_Plus):
            self.go(1)
        elif ev.key() in (Qt.Key_PageDown, Qt.Key_Minus):
            self.go(-1)
        elif way:
            row, col = self.row, self.col
            for _ in range(len(oklch.HUES)):  # over the places without a colour
                row, col = row + way[0], (col + way[1]) % len(oklch.HUES)
                if not 0 <= row <= GRAY:
                    return
                if self.colour(row, col):
                    return self.choose(row, col)
        else:
            super().keyPressEvent(ev)

    def event(self, ev) -> bool:
        if ev.type() == QEvent.ToolTip:
            at = self.bin_at(QPointF(ev.pos()))
            QToolTip.showText(ev.globalPos(), self.colour(*at) if at else "", self)
            return True
        return super().event(ev)

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for row in range(GRAY + 1):
            for col in range(1 if row == GRAY else len(oklch.HUES)):
                r = self.place(row, col)
                colour = self.colour(row, col, self.lum)
                if not colour:  # screens have none
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(self.c.border))
                    p.drawEllipse(r.center(), 1.2, 1.2)
                    continue
                p.setPen(QPen(QColor(self.c.text), 1.6) if self.over == (row, col) else Qt.NoPen)
                p.setBrush(QColor(colour))
                p.drawRoundedRect(r, 4, 4)
                if (row, col, self.level) == (self.row, self.col, self.at):
                    mark = "#ffffff" if contrast("#ffffff", colour) >= 2.6 else "#000000"
                    p.setBrush(Qt.NoBrush)
                    p.setPen(QPen(QColor(mark), 2))
                    p.drawRoundedRect(r.adjusted(3, 3, -3, -3), 2.5, 2.5)


class AccentPopover(Popover):
    """The bins between two chevrons, to a lighter and to a darker level."""

    chosen = Signal(str)

    def __init__(self, colours: Colors, accent: str, own: str, parent=None):
        super().__init__(colours, parent)
        self.bins = Bins(colours, accent or own, self)
        self.bins.chosen.connect(self._choose)
        self.bins.moved.connect(self._tell)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 14)
        lay.setSpacing(4)
        self.up, self.down = QToolButton(), QToolButton()
        for b, name, tip, by in ((self.up, "chevron-up", tr("Lighter"), 1), (self.down, "chevron-down", tr("Darker"), -1)):
            b.setObjectName("bare")
            b.setIcon(icon(name, colours.text, 16))
            b.setIconSize(QSize(16, 16))
            b.setFixedSize(64, 24)
            b.setToolTip(tip)
            b.setAccessibleName(tip)
            b.setAutoRepeat(True)
            b.clicked.connect(lambda _=False, by=by: self.bins.go(by))
        lay.addWidget(self.up, 0, Qt.AlignHCenter)
        lay.addWidget(self.bins)
        lay.addWidget(self.down, 0, Qt.AlignHCenter)
        foot = QHBoxLayout()
        self.told = QLabel()
        self.told.setObjectName("muted")
        foot.addWidget(self.told)
        foot.addStretch(1)
        self.own = QPushButton(tr("The palette's own"))
        self.own.setAutoDefault(False)
        self.own.clicked.connect(lambda: (self.chosen.emit(""), self.close()))
        foot.addWidget(self.own)
        lay.addLayout(foot)
        self.colour = accent
        self._tell()
        self.bins.setFocus()

    def _choose(self, colour: str) -> None:
        self.colour = colour
        self._tell()
        self.chosen.emit(colour)

    def _tell(self) -> None:
        level = tr("Lightness: {n} %", n=round(100 * oklch.LEVELS[self.bins.level]))
        self.told.setText(f"{level} • {self.colour}" if self.colour else level)
        self.up.setEnabled(self.bins.level < TOP)
        self.down.setEnabled(self.bins.level > 0)


class AccentButton(QPushButton):
    """The accent that is chosen; a press opens the bins."""

    def __init__(self, accent: str, own, colours: Colors, parent=None):
        """`own` tells the accent of the palette that is chosen."""
        super().__init__(parent)
        self.accent, self._own, self.colours = accent, own, colours
        self.setIconSize(QSize(16, 16))
        self.setAutoDefault(False)
        self.clicked.connect(self._open)
        self.show_accent()

    def show_accent(self) -> None:
        pm = QPixmap(32, 32)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self.accent or self._own()))
        p.drawEllipse(2, 2, 28, 28)
        p.end()
        pm.setDevicePixelRatio(2)
        self.setIcon(QIcon(pm))
        self.setText(self.accent or tr("The palette's own"))

    def _set(self, accent: str) -> None:
        self.accent = accent
        self.show_accent()

    def _open(self) -> None:
        self.pop = AccentPopover(self.colours, self.accent, self._own(), self)
        self.pop.chosen.connect(self._set)
        self.pop.show_at(self)
