"""The Files column: the project as a drawn tree, and what TeX generated below a wave."""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QModelIndex, QPointF, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTreeView, QWidget

INDENT = 26
STEM = 9.5  # the trunk's x within one indent
LINE = 2.0


def _pen(colour: str, dotted: bool = False) -> QPen:
    pen = QPen(QColor(colour), LINE)
    pen.setCapStyle(Qt.FlatCap)
    if dotted:
        pen.setDashPattern([0.4, 0.8])
    return pen


class FileTree(QTreeView):
    """A QTreeView whose branches are drawn as one trunk with a twig per file."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.colour = "#666666"
        self.setObjectName("fileTree")
        self.setIndentation(INDENT)
        self.setIconSize(QSize(0, 0))
        self.setRootIsDecorated(True)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def setModel(self, model):  # noqa: N802
        super().setModel(model)
        for col in range(1, model.columnCount()):
            self.hideColumn(col)
        self.header().hide()
        self.header().setSectionResizeMode(0, QHeaderView.Stretch)

    def _last(self, idx: QModelIndex) -> bool:
        return idx.row() == self.model().rowCount(idx.parent()) - 1

    def drawBranches(self, p: QPainter, rect: QRect, index: QModelIndex) -> None:  # noqa: N802
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(_pen(self.colour))
        mid = rect.center().y() + 0.5
        depth, at = 0, index.parent()
        while at.isValid() and at != self.rootIndex():
            depth, at = depth + 1, at.parent()
        left = rect.right() + 1 - INDENT
        x = left + STEM
        end = mid + LINE / 2 if self._last(index) else rect.bottom() + 1
        p.drawLine(_f(x, rect.top()), _f(x, end))
        p.drawLine(_f(x, mid), _f(left + INDENT - 3, mid))
        # the trunks of the folders around it
        at = index.parent()
        for level in range(1, depth + 1):
            if not self._last(at):
                ax = left + STEM - level * INDENT
                p.drawLine(_f(ax, rect.top()), _f(ax, rect.bottom() + 1))
            at = at.parent()
        if self.model().hasChildren(index):  # a folder: a fork that opens and closes
            cx = left + INDENT - 7
            open_ = self.isExpanded(index)
            pts = [(cx - 4, mid - 3), (cx, mid + 2), (cx + 4, mid - 3)] if open_ else [(cx - 2, mid - 4), (cx + 3, mid), (cx - 2, mid + 4)]
            p.drawPolyline(QPolygonF([_f(*q) for q in pts]))
        p.restore()

    def content_height(self) -> int:
        h, idx = 0, self.model().index(0, 0, self.rootIndex())
        while idx.isValid():
            h += self.rowHeight(idx)
            idx = self.indexBelow(idx)
        return h


def _f(x: float, y: float) -> QPointF:
    return QPointF(x, y)


class Fork(QWidget):
    """The fork at the top of the trunk."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.colour = "#666666"
        self.setFixedHeight(30)

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(_pen(self.colour))
        x = 12 + STEM
        p.drawPolyline(QPolygonF([_f(x - 8, 13), _f(x, 21), _f(x + 8, 13)]))
        p.drawLine(_f(x, 21), _f(x, 30))


class GeneratedFiles(QWidget):
    """The files a compile made: a wave, then a dotted continuation of the tree."""

    opened = Signal(str)
    WAVE = 34

    def __init__(self, parent=None):
        super().__init__(parent)
        self.files: list[str] = []
        self.colour, self.bright = "#666666", "#ffffff"
        self.current: str | None = None
        self.setCursor(Qt.PointingHandCursor)

    def row_height(self) -> int:
        return self.fontMetrics().height() + 7

    def set_files(self, files: list[str]) -> None:
        if files != self.files:
            self.files = files
            self.setVisible(bool(files))
            self.setFixedHeight(self.WAVE + self.row_height() * len(files) + 8)
            self.update()

    def _row(self, y: float) -> int:
        i = int((y - self.WAVE) // self.row_height())
        return i if y >= self.WAVE and i < len(self.files) else -1

    def mouseReleaseEvent(self, ev):  # noqa: N802
        i = self._row(ev.position().y())
        if i >= 0 and ev.button() == Qt.LeftButton:
            self.opened.emit(self.files[i])

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        x, rh, wave = 12 + STEM, self.row_height(), 15
        p.setPen(_pen(self.colour, dotted=True))
        p.drawLine(_f(x, 0), _f(x, wave - 5))
        p.drawLine(_f(x, wave + 5), _f(x, self.WAVE + rh * (len(self.files) - 0.5)))
        for i in range(len(self.files)):
            y = self.WAVE + rh * (i + 0.5)
            p.drawLine(_f(x, y), _f(12 + INDENT - 3, y))
        p.setPen(QPen(QColor(self.colour), 1))
        p.drawPolyline(QPolygonF([_f(k, wave + 2.4 * math.sin((k - 18) / 17.8 * 2 * math.pi)) for k in range(18, max(19, self.width() - 16))]))
        fm = self.fontMetrics()
        for i, f in enumerate(self.files):
            p.setPen(QColor(self.bright if f == self.current else self.colour))
            r = QRect(12 + INDENT + 5, round(self.WAVE + rh * i), self.width() - INDENT - 20, rh)
            p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, fm.elidedText(Path(f).name, Qt.ElideMiddle, r.width()))
