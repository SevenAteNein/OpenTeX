"""The list of commands that appears while one writes: each with what it is, in the shape of the other popovers."""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractItemView, QListView, QStyle, QStyledItemDelegate

from .theme import Colors, mono_family
from .widgets import soft

ROW, PAD, WIDEST = 27, 10, 520


class _Row(QStyledItemDelegate):
    def __init__(self, view: CompletionList):
        super().__init__(view)
        self.view = view

    def sizeHint(self, _option, _index) -> QSize:  # noqa: N802
        return QSize(100, ROW)

    def paint(self, p: QPainter, option, index) -> None:
        c, r = self.view.c, QRect(option.rect)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if option.state & QStyle.State_Selected:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(c.selection))
            p.drawRoundedRect(QRectF(r).adjusted(1, 1, -1, -1), 7, 7)
        r.adjust(PAD, 0, -PAD, 0)
        name = str(index.data() or "")
        mono = self.view.mono
        fm = QFontMetrics(mono)
        typed = self.view.typed if name.lower().startswith(self.view.typed.lower()) else ""
        p.setFont(mono)
        x = r.left()
        for part, colour in ((name[: len(typed)], c.accent), (name[len(typed) :], c.text)):
            if part:
                p.setPen(QColor(colour))
                shown = fm.elidedText(part, Qt.ElideMiddle, r.right() - x)
                p.drawText(QRect(x, r.top(), r.right() - x, r.height()), Qt.AlignVCenter | Qt.AlignLeft, shown)
                x += fm.horizontalAdvance(part)
        said = str(index.data(Qt.ToolTipRole) or "")
        room = r.right() - x - 18
        if said and room > 30:
            small = self.view.small
            p.setFont(small)
            p.setPen(QColor(c.muted))
            p.drawText(r, Qt.AlignVCenter | Qt.AlignRight, QFontMetrics(small).elidedText(said, Qt.ElideRight, room))
        p.restore()


class CompletionList(QListView):
    EDGE = 1.5

    def __init__(self, colours: Colors):
        super().__init__()
        self.typed = ""
        soft(self)
        self.setObjectName("completions")
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setViewportMargins(6, 6, 6, 6)
        self.dress()
        self.set_colors(colours)

    def dress(self) -> None:
        self.setItemDelegate(_Row(self))

    def set_colors(self, c: Colors) -> None:
        self.c = c
        self.mono, self.small = QFont(mono_family()), QFont(self.font())
        self.mono.setPixelSize(13)
        self.small.setPixelSize(12)
        self.setStyleSheet("QListView#completions { background: transparent; border: none; } QListView#completions::item { border: none; }"
                           "QListView#completions QScrollBar:vertical { margin: 8px 3px 8px 0; }")
        self.viewport().setAutoFillBackground(False)
        self.update()

    def wanted(self, model) -> int:
        """How wide it has to be for its first rows"""
        a, b = QFontMetrics(self.mono), QFontMetrics(self.small)
        wide = 300
        for n in range(min(model.rowCount(), 40)):
            i = model.index(n, 0)
            said = str(i.data(Qt.ToolTipRole) or "")
            wide = max(wide, a.horizontalAdvance(str(i.data() or "")) + (b.horizontalAdvance(said) + 26 if said else 0) + 2 * PAD + 34)
        return min(wide, WIDEST)

    def mouseMoveEvent(self, ev):  # noqa: N802
        i = self.indexAt(ev.position().toPoint())
        if i.isValid():
            self.setCurrentIndex(i)
        super().mouseMoveEvent(ev)

    def event(self, ev):
        if ev.type() == ev.Type.Paint:  # of the window, around and below the rows
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            half = self.EDGE / 2
            path = QPainterPath()
            path.addRoundedRect(QRectF(self.rect()).adjusted(half, half, -half, -half), 11, 11)
            p.fillPath(path, QColor(self.c.toolbar))
            p.setPen(QPen(QColor(self.c.faint), self.EDGE))
            p.drawPath(path)
            p.end()
        return super().event(ev)
