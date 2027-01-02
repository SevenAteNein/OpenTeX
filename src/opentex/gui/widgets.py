"""Shared widgets: themed icons, the text logo, a segmented control, a flow layout,
and the tilting preview card."""

from __future__ import annotations

from functools import lru_cache
from importlib import resources

from PySide6.QtCore import (
    Property,
    QByteArray,
    QCoreApplication,
    QElapsedTimer,
    QEvent,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
    QTransform,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QMenu,
    QSizePolicy,
    QSpinBox,
    QStyle,
    QStyleOptionButton,
    QToolButton,
    QWidget,
)

from . import native
from .motion import Pill

DATA = resources.files("opentex") / "data"


# ───────────────────────────── icons and logo ─────────────────────────────


@lru_cache(maxsize=None)
def _svg(name: str) -> bytes:
    return (DATA / "icons" / f"{name}.svg").read_bytes()


def _render_svg(svg: bytes, size: QSize, dpr: float) -> QPixmap:
    r = QSvgRenderer(QByteArray(svg))
    r.setAspectRatioMode(Qt.KeepAspectRatio)
    img = QImage(int(size.width() * dpr), int(size.height() * dpr), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p)
    p.end()
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(dpr)
    return pm


def icon(name: str, color: str, size: int | QSize = 18, dpr: float = 2.0) -> QIcon:
    """A monochrome icon from data/icons in `color`."""
    svg = _svg(name).replace(b"currentColor", color.encode())
    ic = QIcon()
    ic.addPixmap(_render_svg(svg, size if isinstance(size, QSize) else QSize(size, size), dpr))
    return ic


def logo_pixmap(color: str, height: int, dpr: float = 2.0) -> QPixmap:
    """The OpenTeX text logo (data/text_logo.svg) in `color`."""
    svg = (DATA / "text_logo.svg").read_bytes().replace(b"#000000", color.encode())
    r = QSvgRenderer(QByteArray(svg))
    vb = r.viewBoxF()
    w = max(1, round(height * vb.width() / max(vb.height(), 1e-6)))
    return _render_svg(svg, QSize(w, height), dpr)


class ShortLabel(QLabel):
    """One line that ends in “…” where there is no room for all of it, and never asks for more room."""

    LEAST = 60

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(min(self.LEAST, super().minimumSizeHint().width()), super().minimumSizeHint().height())

    def paintEvent(self, ev):  # noqa: N802
        room = self.contentsRect()
        if self.fontMetrics().horizontalAdvance(self.text()) <= room.width():
            super().paintEvent(ev)
            return
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        text = self.fontMetrics().elidedText(self.text(), Qt.ElideRight, room.width())
        p.drawText(room, int(Qt.AlignLeft | Qt.AlignVCenter), text)


class LogoLabel(QWidget):
    """The text logo, recoloured with the theme."""

    def __init__(self, color: str, height: int = 34, parent=None):
        super().__init__(parent)
        self._h = height
        self.set_color(color)

    def set_color(self, color: str) -> None:
        self._pm = logo_pixmap(color, self._h, max(2.0, self.devicePixelRatioF()))
        self.setFixedSize(round(self._pm.width() / self._pm.devicePixelRatio()), self._h)
        self.update()

    def paintEvent(self, _ev):  # noqa: N802
        QPainter(self).drawPixmap(0, 0, self._pm)


# ───────────────────────────── segmented control ─────────────────────────────


def soft(win: QWidget) -> None:
    """A window that is only what its style sheet draws: otherwise its square corners show behind the round ones."""
    win.setWindowFlags(win.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
    win.setAttribute(Qt.WA_TranslucentBackground, native.composited())


class Check(QCheckBox):
    """Its box is seen on a dark background, too: Qt's own has an edge that is darker than what it lies on."""

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.setAttribute(Qt.WA_Hover)

    def paintEvent(self, _ev):  # noqa: N802
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        style, pal, on = self.style(), self.palette(), self.isChecked()
        box = QRectF(style.subElementRect(QStyle.SE_CheckBoxIndicator, opt, self)).adjusted(0.75, 0.75, -0.75, -0.75)
        p = QPainter(self)
        label = QStyleOptionButton(opt)
        label.rect = style.subElementRect(QStyle.SE_CheckBoxContents, opt, self)
        style.drawControl(QStyle.CE_CheckBoxLabel, label, p, self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(1.0 if self.isEnabled() else 0.45)
        accent = pal.color(QPalette.Link)
        edge = accent if on or self.hasFocus() or self.underMouse() else pal.color(QPalette.PlaceholderText)
        p.setPen(QPen(edge, 1.3))
        p.setBrush(accent if on else pal.color(QPalette.Base))
        p.drawRoundedRect(box, 3.5, 3.5)
        if on:
            p.setPen(QPen(pal.color(QPalette.BrightText), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            x, y, w, h = box.x(), box.y(), box.width(), box.height()
            p.drawPolyline([QPointF(x + 0.24 * w, y + 0.53 * h), QPointF(x + 0.43 * w, y + 0.72 * h), QPointF(x + 0.77 * w, y + 0.31 * h)])


class Menu(QMenu):
    def __init__(self, *args):
        super().__init__(*args)
        soft(self)

    def addMenu(self, *args):  # noqa: N802
        if len(args) == 1 and isinstance(args[0], str):
            sub = Menu(args[0], self)
            super().addMenu(sub)
            return sub
        return super().addMenu(*args)

    def outside(self, _at: QPoint) -> None:
        """A click beside the whole menu, and not only beside this part of it."""

    def _beside(self, at: QPoint) -> Menu | None:
        """The whole menu, if this place is beside all of its open parts."""
        m = self
        while not m.rect().contains(m.mapFromGlobal(at)):
            up = m.parentWidget()
            if not isinstance(up, Menu):
                return m
            m = up
        return None

    def mousePressEvent(self, ev):  # noqa: N802
        at = ev.globalPosition().toPoint()
        whole = self._beside(at)
        super().mousePressEvent(ev)
        if whole:
            whole.outside(at)

    def mouseReleaseEvent(self, ev):  # noqa: N802
        # The end of the click that opened it, on its button, would close it again.
        if not self._beside(ev.globalPosition().toPoint()):
            super().mouseReleaseEvent(ev)


class Stepper(QSpinBox):
    """A number field with two chevrons in the app's style, in place of the system's buttons."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.setButtonSymbols(QSpinBox.NoButtons)
        self.lineEdit().setTextMargins(0, 0, _Chevrons.WIDE, 0)
        self.chevrons = _Chevrons(self)

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self.chevrons.setGeometry(self.width() - _Chevrons.WIDE - 3, 1, _Chevrons.WIDE, self.height() - 2)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(super().sizeHint().width() + _Chevrons.WIDE, self._height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(super().minimumSizeHint().width() + _Chevrons.WIDE, self._height())

    def _height(self) -> int:
        """That of a text field beside it, whose padding theme.py sets: on its own, this would be a bit higher."""
        return self.fontMetrics().height() + 14

    def can(self, way: int) -> bool:
        return self.isEnabled() and bool(self.stepEnabled() & (QSpinBox.StepUpEnabled if way > 0 else QSpinBox.StepDownEnabled))


class _Chevrons(QWidget):
    """Up and down. Held, they go on by themselves."""

    WIDE = 20

    def __init__(self, box: Stepper):
        super().__init__(box)
        self.box, self.over, self.held = box, 0, 0
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self._more = QTimer(self, timeout=self._step)
        box.valueChanged.connect(lambda _v: self.update())

    def _way(self, ev) -> int:
        return 1 if ev.position().y() < self.height() / 2 else -1

    def _step(self) -> None:
        if not self.box.can(self.held):
            return self._more.stop()
        self.box.stepBy(self.held)
        self._more.setInterval(60 if self._more.isActive() else 400)
        if not self._more.isActive():
            self._more.start()

    def mousePressEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.LeftButton:
            self.held = self._way(ev)
            self._step()
            self.update()

    def mouseDoubleClickEvent(self, ev):  # noqa: N802
        self.mousePressEvent(ev)

    def mouseReleaseEvent(self, _ev):  # noqa: N802
        self._more.stop()
        self.held = 0
        self.update()

    def mouseMoveEvent(self, ev):  # noqa: N802
        self.over = self._way(ev)
        self.update()

    def leaveEvent(self, ev):  # noqa: N802
        self.over = 0
        self.update()
        super().leaveEvent(ev)

    def hideEvent(self, ev):  # noqa: N802
        self._more.stop()
        super().hideEvent(ev)

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        x, mid = self.width() / 2, self.height() / 2
        for way in (1, -1):
            colour = QColor(self.box.palette().color(QPalette.Text))
            colour.setAlphaF(0.25 if not self.box.can(way) else 1.0 if self.held == way or (self.over == way and not self.held) else 0.6)
            p.setPen(QPen(colour, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            y = mid - way * 4.5
            p.drawPolyline(QPolygonF([QPointF(x - 3.5, y + way * 1.6), QPointF(x, y - way * 1.6), QPointF(x + 3.5, y + way * 1.6)]))


class Dropdown(QComboBox):
    """Its list shows every entry at once, as far as the screen has room."""

    def __init__(self, *args):
        super().__init__(*args)
        self._list = self.view().window()
        soft(self._list)
        self._list.installEventFilter(self)

    def eventFilter(self, w, ev):  # noqa: N802
        if ev.type() == QEvent.Paint and w is self._list:
            return True  # Qt would put the square frame of a menu behind the round list
        return super().eventFilter(w, ev)

    def showPopup(self):  # noqa: N802
        self.setMaxVisibleItems(max(1, self.count()))
        super().showPopup()
        view = self.view()
        # Qt does not count the padding that the style sheet gives the list
        rows = sum(view.sizeHintForRow(i) for i in range(self.count()))
        box, area = view.window(), self.screen().availableGeometry()
        grown = False
        for _ in range(4):  # the padding only shows once the list was laid out, and the arrows for scrolling go once it fits
            QCoreApplication.sendPostedEvents(box, QEvent.LayoutRequest)
            if box.layout():
                box.layout().activate()
            missing = rows - view.viewport().height()
            if missing == 0 or (missing < 0 and not grown):
                break
            grown = True
            r = box.geometry()
            r.setHeight(min(r.height() + missing, area.height()))
            r.moveTop(max(area.top(), min(r.top(), area.bottom() + 1 - r.height())))
            box.setGeometry(r)
        if rows <= view.viewport().height():
            view.scrollToTop()


class Segmented(QFrame):
    """A macOS-style segmented control. Emits `changed(index)`."""

    changed = Signal(int)

    WIDE = {"people": QSize(28, 21), "layout-linked": QSize(21, 21)}

    def __init__(self, items: list[tuple[str, str]], parent=None, bare: bool = False):  # (icon name, tooltip)
        super().__init__(parent)
        self.setObjectName("segmentedBare" if bare else "segmented")
        self.items = items
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(1, 1, 1, 1)
        lay.setSpacing(0)
        self.buttons: list[QToolButton] = []
        self.dots: dict[int, QLabel] = {}
        for i, (_name, tip) in enumerate(items):
            b = QToolButton()
            b.setCheckable(True)
            if _name:
                b.setToolTip(tip)
            else:  # no icon: the text itself
                b.setText(tip)
            b.setAccessibleName(tip)
            b.setIconSize(self.WIDE.get(_name, QSize(17, 17)))
            self.group.addButton(b, i)
            lay.addWidget(b)
            self.buttons.append(b)
        self.buttons[0].setChecked(True)
        self.group.idClicked.connect(self.changed)
        self._pill, self._colour = Pill(self), QColor()
        self.group.idToggled.connect(lambda i, on: on and self._pill.go(self.buttons[i].geometry().adjusted(1, 1, -1, -1)))

    def _get(self) -> QColor:
        return self._colour

    def _set(self, c: QColor) -> None:
        self._colour = c
        self.update()

    pill = Property(QColor, _get, _set)  # the style sheet gives it

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self.layout().activate()
        self._pill.go(self.buttons[self.index()].geometry().adjusted(1, 1, -1, -1), slide=False)

    def paintEvent(self, ev):  # noqa: N802
        super().paintEvent(ev)
        self._pill.paint(self._colour, 6)

    def set_colors(self, normal: str, active: str) -> None:
        for (name, _), b in zip(self.items, self.buttons, strict=True):
            if not name:
                continue
            ic = QIcon()
            size = b.iconSize()
            ic.addPixmap(icon(name, normal, size).pixmap(size), QIcon.Normal, QIcon.Off)
            ic.addPixmap(icon(name, active, size).pixmap(size), QIcon.Normal, QIcon.On)
            b.setIcon(ic)

    def set_index(self, i: int) -> None:
        self.buttons[i].setChecked(True)

    def index(self) -> int:
        return self.group.checkedId()

    def set_news(self, i: int, colour: str | None) -> None:
        """A dot on a segment: something new is behind it."""
        dot = self.dots.get(i)
        if colour is None:
            if dot:
                dot.hide()
            return
        if dot is None:
            dot = self.dots[i] = QLabel(self.buttons[i])
            dot.setFixedSize(7, 7)
            dot.setAttribute(Qt.WA_TransparentForMouseEvents)
        dot.setStyleSheet(f"background: {colour}; border-radius: 3px;")
        dot.move(self.buttons[i].width() - 10, 2)
        dot.show()


# ───────────────────────────── flow layout ─────────────────────────────


class FlowLayout(QLayout):
    """Lays children out left to right, wrapping (the Qt "flow layout" example)."""

    def __init__(self, parent=None, spacing: int = 18):
        super().__init__(parent)
        self._items = []
        self._spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):  # noqa: N802
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):  # noqa: N802
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):  # noqa: N802
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self):  # noqa: N802
        return True

    def heightForWidth(self, w):  # noqa: N802
        return self._layout(QRect(0, 0, w, 0), True)

    def setGeometry(self, rect):  # noqa: N802
        super().setGeometry(rect)
        self._layout(rect, False)

    def sizeHint(self):  # noqa: N802
        return self.minimumSize()

    def minimumSize(self):  # noqa: N802
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return s + QSize(m.left() + m.right(), m.top() + m.bottom())

    def clear(self) -> None:
        while self._items:
            it = self._items.pop()
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

    def _layout(self, rect: QRect, test: bool) -> int:
        m = self.contentsMargins()
        r = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line_h = r.x(), r.y(), 0
        for it in self._items:
            if it.widget() is not None and it.widget().isHidden():
                continue
            hint = it.sizeHint()
            nx = x + hint.width() + self._spacing
            if nx - self._spacing > r.right() + 1 and line_h > 0:
                x, y = r.x(), y + line_h + self._spacing
                nx = x + hint.width() + self._spacing
                line_h = 0
            if not test:
                it.setGeometry(QRect(QPoint(x, y), hint))
            x = nx
            line_h = max(line_h, hint.height())
        return y + line_h - rect.y() + m.bottom()


# ───────────────────────────── tilt card ─────────────────────────────


class TiltCard(QWidget):
    """A document preview that turns away from the cursor.

    The image is drawn with rounded corners under a perspective transform whose
    rotation follows the pointer, with a soft shadow that moves the other way
    and a sheen where the light would catch the page. Below it: a title and a
    subtitle. Emits `activated` on click, `context_requested(QPoint)` on right click.
    """

    activated = Signal()
    context_requested = Signal(QPoint)

    MAX_TILT = 11.0  # degrees

    def __init__(self, pixmap: QPixmap | None, title: str, subtitle: str = "", colors=None,
                 box: QSize = QSize(176, 228), parent=None):  # fmt: skip
        super().__init__(parent)
        self.box = box
        self.title, self.subtitle = title, subtitle
        self.colors = colors
        self.pm = pixmap
        self.selected = False
        self._target = QPointF(0, 0)  # tilt target, -1..1 on each axis
        self._tilt = QPointF(0, 0)
        self._hover = 0.0
        self._hover_target = 0.0
        self._light = QPointF(0.5, 0.3)
        self._clock = QElapsedTimer()
        self._timer = QTimer(self, interval=16, timeout=self._step)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_Hover)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setFixedSize(self.sizeHint())

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.box.width() + 28, self.box.height() + 64)

    # geometry of the page inside the box (keeps the aspect ratio)
    def page_rect(self) -> QRectF:
        bw, bh = self.box.width(), self.box.height()
        if self.pm and not self.pm.isNull():
            pw = self.pm.width() / self.pm.devicePixelRatio()
            ph = self.pm.height() / self.pm.devicePixelRatio()
            s = min(bw / pw, bh / ph)
            w, h = pw * s, ph * s
        else:
            w, h = bw * 0.78, bh
        x0 = 14 + (bw - w) / 2
        y0 = 12 + (bh - h)  # pages sit on a common baseline
        return QRectF(x0, y0, w, h)

    def set_selected(self, on: bool) -> None:
        self.selected = on
        self.update()

    def set_pixmap(self, pm: QPixmap | None) -> None:
        self.pm = pm
        self.update()

    # ── interaction ──

    def enterEvent(self, ev):  # noqa: N802
        self._hover_target = 1.0
        self._start()

    def leaveEvent(self, ev):  # noqa: N802
        self._hover_target = 0.0
        self._target = QPointF(0, 0)
        self._start()

    def mouseMoveEvent(self, ev):  # noqa: N802
        r = self.page_rect()
        pos = ev.position()
        nx = max(-1.0, min(1.0, (pos.x() - r.center().x()) / (r.width() / 2)))
        ny = max(-1.0, min(1.0, (pos.y() - r.center().y()) / (r.height() / 2)))
        self._target = QPointF(nx, ny)
        self._light = QPointF((nx + 1) / 2, (ny + 1) / 2)
        self._start()

    def mouseReleaseEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.LeftButton and self.rect().contains(ev.position().toPoint()):
            self.activated.emit()
        elif ev.button() == Qt.RightButton:
            self.context_requested.emit(ev.globalPosition().toPoint())

    def mouseDoubleClickEvent(self, ev):  # noqa: N802
        pass

    def _start(self) -> None:
        if not self._timer.isActive():
            self._clock.start()
            self._timer.start()

    def _step(self) -> None:
        k = 0.22  # easing per frame
        self._tilt += (self._target - self._tilt) * k
        self._hover += (self._hover_target - self._hover) * k
        done = (abs(self._tilt.x() - self._target.x()) < 0.002 and abs(self._tilt.y() - self._target.y()) < 0.002
                and abs(self._hover - self._hover_target) < 0.002)  # fmt: skip
        if done:
            self._tilt, self._hover = QPointF(self._target), self._hover_target
            self._timer.stop()
        self.update()

    # ── painting ──

    def _transform(self, r: QRectF) -> QTransform:
        c = r.center()
        t = QTransform()
        t.translate(c.x(), c.y())
        scale = 1.0 + 0.035 * self._hover
        # Sideways, it follows the cursor: the side under the pointer gives way. Up and down, the nearer edge comes forward.
        t.rotate(-self._tilt.x() * self.MAX_TILT, Qt.YAxis, 900)
        t.rotate(-self._tilt.y() * self.MAX_TILT, Qt.XAxis, 900)
        t.scale(scale, scale)
        t.translate(-c.x(), -c.y())
        return t

    def paintEvent(self, _ev):  # noqa: N802
        c = self.colors
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = self.page_rect()
        radius = 9.0
        path = QPainterPath()
        path.addRoundedRect(r, radius, radius)

        # shadow: offset away from the light, stronger when lifted
        lift = self._hover
        sx, sy = self._tilt.x() * 6 * lift, 6 + 6 * lift - self._tilt.y() * 4 * lift
        base_alpha = 70 if (c and c.dark) else 38
        for i in range(10, 0, -1):
            a = int(base_alpha * (1 - i / 11) * (0.55 + 0.45 * lift) / 4)
            sp = QPainterPath()
            grow = i * 1.6
            sp.addRoundedRect(r.adjusted(-grow + sx, -grow + sy + 2, grow + sx, grow + sy + 2), radius + grow, radius + grow)
            p.fillPath(sp, QColor(0, 0, 0, a))

        p.save()
        p.setTransform(self._transform(r), True)
        p.setClipPath(path)
        if self.pm and not self.pm.isNull():
            p.fillPath(path, QColor("white"))
            p.drawPixmap(r, self.pm, QRectF(self.pm.rect()))
        else:
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, QColor(c.accent if c else "#8b7cf6"))
            g.setColorAt(1, QColor(c.surface2 if c else "#333"))
            p.fillPath(path, g)
            f = p.font()
            f.setPointSizeF(r.height() * 0.22)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(255, 255, 255, 220))
            p.drawText(r, Qt.AlignCenter, self.title[:1].upper())
        if lift > 0.01:
            # sheen where the light hits
            lp = QPointF(r.left() + r.width() * self._light.x(), r.top() + r.height() * self._light.y())
            g = QRadialGradient(lp, max(r.width(), r.height()) * 0.8)
            g.setColorAt(0, QColor(255, 255, 255, int(70 * lift)))
            g.setColorAt(1, QColor(255, 255, 255, 0))
            p.fillPath(path, g)
        p.restore()

        # outline (selection ring or hairline)
        p.save()
        p.setTransform(self._transform(r), True)
        if self.selected and c:
            pen_col = QColor(c.accent)
            ring = QPainterPath()
            ring.addRoundedRect(r.adjusted(-3.5, -3.5, 3.5, 3.5), radius + 3, radius + 3)
            p.setPen(QPen(pen_col, 2.5))
            p.drawPath(ring)
        else:
            p.setPen(QPen(QColor(0, 0, 0, 40 if not (c and c.dark) else 90), 1))
            p.drawPath(path)
        p.restore()

        # captions
        if c:
            f = self.font()
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(c.text))
            tr = QRectF(4, self.box.height() + 22, self.width() - 8, 18)
            p.drawText(tr, Qt.AlignHCenter | Qt.AlignVCenter, p.fontMetrics().elidedText(self.title, Qt.ElideRight, int(tr.width())))
            if self.subtitle:
                f.setBold(False)
                f.setPointSizeF(max(8.0, f.pointSizeF() - 1.5))
                p.setFont(f)
                p.setPen(QColor(c.muted))
                sr = QRectF(4, tr.bottom() + 1, self.width() - 8, 16)
                p.drawText(sr, Qt.AlignHCenter | Qt.AlignVCenter, p.fontMetrics().elidedText(self.subtitle, Qt.ElideRight, int(sr.width())))
        p.end()


def rounded(pm: QPixmap, radius: float) -> QPixmap:
    """A copy of `pm` with rounded corners (for places that don't tilt)."""
    out = QPixmap(pm.size())
    out.setDevicePixelRatio(pm.devicePixelRatio())
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    d = pm.devicePixelRatio()
    path.addRoundedRect(QRectF(0, 0, pm.width() / d, pm.height() / d), radius, radius)
    p.setClipPath(path)
    p.drawPixmap(0, 0, pm)
    p.end()
    return out


class FadeLine(QWidget):
    """A hairline that fades out towards both ends."""

    def __init__(self, colour: str = "#666666", parent=None):
        super().__init__(parent)
        self.colour = colour
        self.setFixedHeight(1)

    def paintEvent(self, _ev):  # noqa: N802
        g = QLinearGradient(0, 0, self.width(), 0)
        clear = QColor(self.colour)
        clear.setAlpha(0)
        g.setColorAt(0, clear)
        g.setColorAt(0.53, QColor(self.colour))
        g.setColorAt(1, clear)
        QPainter(self).fillRect(self.rect(), g)
