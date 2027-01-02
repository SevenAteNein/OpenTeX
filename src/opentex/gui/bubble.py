"""Bubbles that point at what they belong to, and the tooltips, which are such bubbles."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPainterPath, QPainterPathStroker, QPen, QRegion
from PySide6.QtWidgets import QAbstractItemView, QApplication, QLabel, QTabBar, QVBoxLayout, QWidget

from . import native
from .motion import fade_in
from .theme import Colors

BELOW, ABOVE, LEFT, RIGHT = "below", "above", "left", "right"  # where the bubble is, seen from its target


def outline(size: QSize, side: str, tip: float, arrow: float, radius: float, edge: float) -> QPainterPath:
    """A rounded box in a widget of `size`, with a point towards the target, `tip` along that side."""
    e = edge / 2
    box = QRectF(QPointF(0, 0), size).adjusted(e, e, -e, -e)
    a = arrow - e
    if side == BELOW:
        box.setTop(arrow)
        point = [(tip - a, box.top()), (tip, e), (tip + a, box.top())]
    elif side == ABOVE:
        box.setBottom(size.height() - arrow)
        point = [(tip + a, box.bottom()), (tip, size.height() - e), (tip - a, box.bottom())]
    elif side == LEFT:
        box.setRight(size.width() - arrow)
        point = [(box.right(), tip - a), (size.width() - e, tip), (box.right(), tip + a)]
    else:
        box.setLeft(arrow)
        point = [(box.left(), tip + a), (e, tip), (box.left(), tip - a)]
    path, r = QPainterPath(QPointF(box.left() + radius, box.top())), radius
    corners = (  # each side, then the corner after it
        (BELOW, box.right() - r, box.top(), box.topRight(), box.right(), box.top() + r),
        (LEFT, box.right(), box.bottom() - r, box.bottomRight(), box.right() - r, box.bottom()),
        (ABOVE, box.left() + r, box.bottom(), box.bottomLeft(), box.left(), box.bottom() - r),
        (RIGHT, box.left(), box.top() + r, box.topLeft(), box.left() + r, box.top()),
    )
    for name, x, y, corner, x2, y2 in corners:
        if name == side:
            for at in point:
                path.lineTo(*at)
        path.lineTo(x, y)
        path.quadTo(corner, QPointF(x2, y2))
    path.closeSubpath()
    return path


SHADE = 18  # pixels that a popover keeps free around itself for its shadow


def draw(p: QPainter, path: QPainterPath, fill: str, line: str, edge: float, dark: bool) -> None:
    """A popover's shape with a soft shadow below it"""
    p.setRenderHint(QPainter.Antialiasing)
    p.save()
    everything = QPainterPath()
    everything.addRect(QRectF(path.boundingRect()).adjusted(-60, -60, 60, 60))
    p.setClipPath(everything.subtracted(path))  # not under the popover itself, whose edge would look dirty
    strength = 13 if dark else 4
    for i in range(SHADE - 4, 0, -2):
        pen = QPen(QColor(0, 0, 0, strength), 2 * i, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path.translated(0, 4))
    p.restore()
    p.setBrush(QColor(fill))
    p.setPen(QPen(QColor(line), edge, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(path)


def trim(window: QWidget, path: QPainterPath) -> None:
    """Without a compositor, as with some window managers on Linux, nothing is translucent: cut away what would be black."""
    if native.composited():
        return
    line = QPainterPathStroker()
    line.setWidth(2)
    mask = QRegion(path.united(line.createStroke(path)).toFillPolygon().toPolygon())
    if window.mask() != mask:
        window.setMask(mask)


def shape(size: QSize, side: str, tip: float, arrow: float, radius: float, edge: float) -> QPainterPath:
    """`outline`, within the room for the shadow. The point reaches the widget's edge, where the target is."""
    left, top = (0 if side == RIGHT else SHADE), (0 if side == BELOW else SHADE)
    right, end = (0 if side == LEFT else SHADE), (0 if side == ABOVE else SHADE)
    inner = QSize(size.width() - left - right, size.height() - top - end)
    return outline(inner, side, tip - (left if side in (BELOW, ABOVE) else top), arrow, radius, edge).translated(left, top)


def room(side: str) -> tuple[int, int, int, int]:
    """What the shadow needs: left, top, right, bottom"""
    return (0 if side == RIGHT else SHADE, 0 if side == BELOW else SHADE, 0 if side == LEFT else SHADE, 0 if side == ABOVE else SHADE)


def place(target: QRect, inner: QSize, arrow: int, area: QRect, gap: int = 2, first: str = BELOW) -> tuple[str, QRect, int]:
    """Centred at the `first` side of the target; if there is no room for that, centred on another side of it.
    `inner` is the box without its point. → side, place, how far along its side the point is"""
    c = target.center()
    tall, wide = inner + QSize(0, arrow), inner + QSize(arrow, 0)
    x, y = c.x() - inner.width() // 2, c.y() - inner.height() // 2
    spots = {
        BELOW: QRect(QPoint(x, target.bottom() + 1 + gap), tall),
        ABOVE: QRect(QPoint(x, target.top() - gap - tall.height()), tall),
        LEFT: QRect(QPoint(target.left() - gap - wide.width(), y), wide),
        RIGHT: QRect(QPoint(target.right() + 1 + gap, y), wide),
    }
    for side in sorted(spots, key=lambda s: s != first):
        spot = spots[side]
        if area.contains(spot):
            return side, spot, c.x() - spot.left() if side in (BELOW, ABOVE) else c.y() - spot.top()
    # Nowhere: below, moved into view, and the point still at the target.
    spot = spots[BELOW]
    spot.moveLeft(max(area.left(), min(spot.left(), area.right() - spot.width())))
    spot.moveTop(min(spot.top(), area.bottom() - spot.height()))
    return BELOW, spot, max(16, min(c.x() - spot.left(), spot.width() - 16))


class Tip(QWidget):
    ARROW, RADIUS, EDGE, WIDEST = 7, 7, 1.0, 380

    def __init__(self, text: str, colours: Colors, over: QWidget):
        super().__init__(over.window(), Qt.ToolTip | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setObjectName("tip")
        self.c, self.side, self.tip = colours, BELOW, 0
        self.text = QLabel(text)
        self.text.setObjectName("tipText")
        if self.text.sizeHint().width() > self.WIDEST:
            self.text.setWordWrap(True)
            self.text.setFixedWidth(self.WIDEST)
        self.lay = QVBoxLayout(self)
        self.lay.addWidget(self.text)

    def point_at(self, target: QRect, first: str = BELOW) -> None:
        a = self.ARROW
        text = QSize(self.WIDEST, self.text.heightForWidth(self.WIDEST)) if self.text.wordWrap() else self.text.sizeHint()
        screen = QGuiApplication.screenAt(target.center()) or self.parentWidget().screen()
        self.side, spot, self.tip = place(target, text + QSize(20, 10), a, screen.availableGeometry().adjusted(4, 4, -4, -4), first=first)
        room = {BELOW: (10, 5 + a, 10, 5), ABOVE: (10, 5, 10, 5 + a), LEFT: (10, 5, 10 + a, 5), RIGHT: (10 + a, 5, 10, 5)}
        self.lay.setContentsMargins(*room[self.side])
        self.setFixedSize(spot.size())
        self.move(spot.topLeft())

    def paintEvent(self, _ev):  # noqa: N802
        path = outline(self.size(), self.side, self.tip, self.ARROW, self.RADIUS, self.EDGE)
        trim(self, path)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(self.c.surface2))
        p.setPen(QPen(QColor(self.c.faint), self.EDGE, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)


class Tips(QObject):
    """Shows every tooltip of the application as such a bubble.

    A widget can have `tip_at(position) -> (text, what it is about)` for its parts, and `tip_side`: where its bubbles go."""

    GONE = (QEvent.MouseButtonPress, QEvent.Wheel, QEvent.KeyPress, QEvent.WindowDeactivate, QEvent.ContextMenu)

    def __init__(self, app: QApplication, colours: Colors):
        super().__init__(app)
        self.colours = colours
        self.shown: Tip | None = None
        self._over: tuple[QWidget, QRect] | None = None
        self._watch = QTimer(self, interval=80, timeout=self._still_there)
        self._long = QTimer(self, singleShot=True, interval=12000, timeout=self.hide)
        app.installEventFilter(self)

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        if not isinstance(ev, QEvent):  # the old PySide may take it for what was at the same address before
            return False
        kind = ev.type()
        if kind == QEvent.ToolTip and isinstance(obj, QWidget):
            text, where = self._ask(obj, ev.pos())
            if text:
                self.show(obj, text, where)
                return True
        elif self.shown and kind in self.GONE:
            self.hide()
        return False

    @staticmethod
    def _ask(w: QWidget, at: QPoint) -> tuple[str, QRect]:
        """The text, and what it is about: a tab or a row, and not the whole of them."""
        view = w.parentWidget()
        for owner in (w, view):  # what it is about may be a part of a page or a text
            if hasattr(owner, "tip_at") and (text := owner.tip_at(at))[0]:
                return text
        if isinstance(w, QTabBar):
            i = w.tabAt(at)
            return (w.tabToolTip(i), w.tabRect(i)) if i >= 0 else ("", QRect())
        if isinstance(view, QAbstractItemView) and w is view.viewport():
            i = view.indexAt(at)
            return (str(i.data(Qt.ToolTipRole) or ""), view.visualRect(i) & w.rect()) if i.isValid() else ("", QRect())
        return w.toolTip(), w.rect()

    def show(self, w: QWidget, text: str, where: QRect) -> None:
        if self.shown and self._over == (w, where) and self.shown.text.text() == text:
            return
        self.hide()
        self._over = (w, QRect(where))
        self.shown = Tip(text, self.colours, w)
        side = getattr(w, "tip_side", None) or getattr(w.parentWidget(), "tip_side", BELOW)
        self.shown.point_at(QRect(w.mapToGlobal(where.topLeft()), where.size()), side)
        fade_in(self.shown)
        self.shown.show()
        self._watch.start()
        self._long.start(max(12000, 60 * len(text)))  # there is time to read it

    def _still_there(self) -> None:
        try:
            w, where = self._over
            if w.isVisible() and where.contains(w.mapFromGlobal(QCursor.pos())):
                return
        except RuntimeError:  # it was deleted
            pass
        self.hide()

    def hide(self) -> None:
        self._watch.stop()
        self._long.stop()
        if self.shown:
            try:
                self.shown.close()
                self.shown.deleteLater()
            except RuntimeError:
                pass
            self.shown = None
