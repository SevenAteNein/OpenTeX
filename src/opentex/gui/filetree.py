"""The Files column: the project as a drawn tree, what TeX generated below a wave, and capsules that say what a file is for."""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QEvent, QModelIndex, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QStyledItemDelegate, QTreeView, QWidget

from opentex.core.i18n import N, tr

INDENT = 26
STEM = 9.5  # the trunk's x within one indent
LINE = 2.0
CAPSULE = Qt.UserRole + 40  # in the model: one of ROLES, or nothing
GAP = 8  # between a name and its capsule
LEAST = 48  # what a name keeps; rather no capsule than less
ROLES = {  # what the capsule says, and its tooltip
    "root": (N("ROOT"), N("The main document: what is compiled")),
    "output": (N("OUTPUT"), N("What the last compilation made")),
    "format": (N("FORMAT"), N("The document's formatting: its packages and settings")),
    "bib": (N("BIB'GRAPHY"), N("The entries of the bibliography")),
    "package": (N("PKG. SOURCE"), N("A package or class of the project's own")),
}
PACKAGES = (".sty", ".cls", ".dtx", ".ins", ".bbx", ".cbx", ".lbx", ".bst")


def role_of(rel: str, main: str, preambles: set[str]) -> str:
    """What a file is to the document, as a key of ROLES, or ""."""
    p = Path(rel)
    suffix = p.suffix.lower()
    if rel == main:
        return "root"
    if suffix == ".bib":
        return "bib"
    if suffix in PACKAGES:
        return "package"
    if rel in preambles or (p.stem.lower() in ("formatting", "preamble") and suffix in (".tex", ".typ", ".ts")):
        return "format"
    return ""


def _capsule_font(base: QFont) -> QFont:
    font = QFont(base)
    font.setPixelSize(9)
    font.setWeight(QFont.Medium)
    font.setLetterSpacing(QFont.AbsoluteSpacing, 0.5)
    return font


def capsule_width(text: str, base: QFont) -> float:
    return math.ceil(QFontMetricsF(_capsule_font(base)).horizontalAdvance(text)) + 10


def draw_capsule(p: QPainter, x: float, mid: float, text: str, colour: str) -> None:
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    base = p.font()
    box = QRectF(round(x) + 0.5, round(mid - 7.5) + 0.5, capsule_width(text, base), 14)
    p.setFont(_capsule_font(base))
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(colour), 1))
    p.drawRoundedRect(box, 5, 5)
    fm = QFontMetricsF(p.font())
    # the capitals in the middle; the last letter has its spacing behind it
    p.drawText(QPointF(box.center().x() - (fm.horizontalAdvance(text) - 0.5) / 2, box.center().y() + fm.capHeight() / 2), text)
    p.restore()


class _Entry(QStyledItemDelegate):
    """A name, and right after it the capsule."""

    def paint(self, p, option, index):
        role = index.data(CAPSULE)
        if role:
            text = tr(ROLES[role][0])
            wide = capsule_width(text, option.font)
            name = min(self.sizeHint(option, index).width(), option.rect.width() - round(wide) - GAP - 4)
            if name >= LEAST:
                p.save()
                p.setFont(option.font)
                draw_capsule(p, option.rect.x() + name + GAP - 4, option.rect.center().y() + 0.5, text, self.parent().colour)
                p.restore()
                option.rect.setWidth(name)
        super().paint(p, option, index)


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
        self.setItemDelegate(_Entry(self))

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
        self.output = ""  # the one that is the compiled document
        self.setCursor(Qt.PointingHandCursor)

    def row_height(self) -> int:
        return self.fontMetrics().height() + 7

    def set_files(self, files: list[str], output: str = "") -> None:
        if (files, output) != (self.files, self.output):
            self.output = output
            self.files = files
            self.setVisible(bool(files))
            self.setFixedHeight(self.WAVE + self.row_height() * len(files) + 8)
            self.update()

    def _row(self, y: float) -> int:
        i = int((y - self.WAVE) // self.row_height())
        return i if y >= self.WAVE and i < len(self.files) else -1

    def event(self, ev):
        if ev.type() == QEvent.ToolTip:
            i = self._row(ev.pos().y())
            self.setToolTip(tr(ROLES["output"][1]) if i >= 0 and self.files[i] == self.output else "")
        return super().event(ev)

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
            name = Path(f).name
            if f == self.output:
                text = tr(ROLES["output"][0])
                room = r.width() - round(capsule_width(text, self.font())) - GAP
                if room >= LEAST:
                    name = fm.elidedText(name, Qt.ElideMiddle, room)
                    draw_capsule(p, r.x() + fm.horizontalAdvance(name) + GAP, r.center().y() + 0.5, text, self.colour)
            p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, fm.elidedText(name, Qt.ElideMiddle, r.width()))
