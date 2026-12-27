"""The Files column: the project as a drawn tree, what TeX generated below a wave, and capsules that say what a file is for."""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QByteArray, QModelIndex, QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen, QPolygonF
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QStyledItemDelegate, QTreeView, QWidget

from opentex.core.i18n import N, tr

from .bubble import RIGHT

INDENT = 26
STEM = 9.5  # the trunk's x within one indent
LINE = 2.0
CAPSULE = Qt.UserRole + 40  # in the model: one of ROLES, or nothing
GAP = 8  # between a name and its capsule
EDGE = 17  # between the capsules, or the end of the wave, and the edge of the column
FOLDER = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 32"><g fill="none" stroke="%s" stroke-width="37.275" \
transform="matrix(0.05132959 0 0 0.05608603 0.81882 -36.1873)"><path d="M211.649 958.351 195.322 700.532c-.543-8.572 6.749-15.338 \
15.339-15.338h141.863c4.295 0 8.283 1.534 11.35 4.294l5.579 41.852c3.068 2.761 7.056 4.295 11.351 4.295h165.227c8.59 0 15.339 6.749 \
15.339 15.338v42.948"/><path d="M298.772 793.921h325.793c11.044 0 18.406 11.044 14.111 21.168l-62.581 150.318c-2.454 5.829-7.976 \
9.51-14.112 9.51H228.215c-9.203 0-16.566-7.363-16.566-16.566 0-2.454.614-4.908 1.534-7.055l71.478-147.865c2.454-5.829 7.976-9.51 \
14.111-9.51z"/></g></svg>"""  # the project's: open, as its files hang below it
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
    """A name, and the capsule at the right edge."""

    def paint(self, p, option, index):
        role = index.data(CAPSULE)
        if role:
            text = tr(ROLES[role][0])
            wide = capsule_width(text, option.font)
            name = min(self.sizeHint(option, index).width(), option.rect.width() - round(wide) - GAP - EDGE)
            if name >= LEAST:
                p.save()
                p.setFont(option.font)
                draw_capsule(p, option.rect.right() + 1 - EDGE - wide, option.rect.center().y() + 0.5, text, self.parent().colour)
                p.restore()
                option.rect.setWidth(name)
        super().paint(p, option, index)


def _pen(colour: str, dotted: bool = False, ends: bool = False) -> QPen:
    pen = QPen(QColor(colour), LINE)
    pen.setCapStyle(Qt.RoundCap if ends else Qt.FlatCap)
    if dotted:
        pen.setDashPattern([0.4, 0.8])
    return pen


class FileTree(QTreeView):
    """A QTreeView whose branches are drawn as one trunk with a twig per file."""

    tip_side = RIGHT

    def __init__(self, parent=None):
        super().__init__(parent)
        self.colour = "#666666"
        self.goes_on = False  # files that a compile made follow below: the trunk goes on in dots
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

    def tip_at(self, at: QPoint) -> tuple[str, QRect]:
        """What a file is to the document. The bubble points at the end of its capsule."""
        idx = self.indexAt(at)
        where = self.visualRect(idx).adjusted(0, 0, -EDGE, 0)
        return (str(idx.data(Qt.ToolTipRole) or "") if idx.isValid() and where.contains(at) else ""), where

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
        p.setPen(_pen(self.colour, ends=True))
        p.drawLine(_f(x, mid), _f(left + INDENT - 3, mid))
        p.setPen(_pen(self.colour))
        # the trunks of the folders around it
        at = index.parent()
        outer = index
        for level in range(1, depth + 1):
            if not self._last(at):
                ax = left + STEM - level * INDENT
                p.drawLine(_f(ax, rect.top()), _f(ax, rect.bottom() + 1))
            outer, at = at, at.parent()
        if self.goes_on and self._last(outer):
            p.setPen(_pen(self.colour, dotted=True))
            ax = left + STEM - depth * INDENT
            p.drawLine(_f(ax, rect.top() if depth else end + 1), _f(ax, rect.bottom() + 1))
            p.setPen(_pen(self.colour))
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
    """The top of the trunk: the project's folder, and the bar that its files hang from. A click on the folder opens it."""

    clicked = Signal()
    ICON = QRect(0, 0, 40, 32)
    tip_side = RIGHT

    def __init__(self, parent=None):
        super().__init__(parent)
        self.colour, self.bright = "#666666", "#ffffff"
        self.over = False
        self.setFixedHeight(32)
        self.setMouseTracking(True)

    def _is_over(self, over: bool) -> None:
        if over != self.over:
            self.over = over
            self.setCursor(Qt.PointingHandCursor if over else Qt.ArrowCursor)
            self.update()

    def tip_at(self, at: QPoint) -> tuple[str, QRect]:
        return (tr("Show the project's folder in the file manager") if self.ICON.contains(at) else ""), self.ICON

    def mouseMoveEvent(self, ev):  # noqa: N802
        self._is_over(self.ICON.contains(ev.position().toPoint()))

    def leaveEvent(self, ev):  # noqa: N802
        self._is_over(False)
        super().leaveEvent(ev)

    def mousePressEvent(self, ev):  # noqa: N802
        ev.accept()  # or it would not hear of the release

    def mouseReleaseEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.LeftButton and self.ICON.contains(ev.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(_pen(self.colour))
        x = 12 + STEM
        p.drawLine(_f(x, 24), _f(x, 32))
        p.setPen(_pen(self.colour, ends=True))
        p.drawLine(_f(x - 8, 24), _f(x + 8, 24))
        QSvgRenderer(QByteArray((FOLDER % (self.bright if self.over else self.colour)).encode())).render(p, QRectF(self.ICON))


class GeneratedFiles(QWidget):
    """The files a compile made: a wave, then a dotted continuation of the tree."""

    opened = Signal(str)
    asked = Signal(str, int)  # a right click on one, and how far down it is
    WAVE = 25
    tip_side = RIGHT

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

    def tip_at(self, at: QPoint) -> tuple[str, QRect]:
        i, h = self._row(at.y()), self.row_height()
        where = QRect(0, self.WAVE + max(i, 0) * h, self.width() - EDGE, h)
        return (tr(ROLES["output"][1]) if i >= 0 and self.files[i] == self.output and where.contains(at) else ""), where

    def mouseReleaseEvent(self, ev):  # noqa: N802
        i = self._row(ev.position().y())
        if i >= 0 and ev.button() == Qt.LeftButton:
            self.opened.emit(self.files[i])

    def contextMenuEvent(self, ev):  # noqa: N802
        i = self._row(ev.pos().y())
        if i >= 0:
            self.asked.emit(self.files[i], round(self.WAVE + self.row_height() * (i + 0.5)))

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        x, rh, wave = 12 + STEM, self.row_height(), 11.5
        p.setPen(_pen(self.colour, dotted=True))
        p.drawLine(_f(x, 0), _f(x, wave - 7))
        p.drawLine(_f(x, wave + 9), _f(x, self.WAVE + rh * (len(self.files) - 0.5)))
        for i in range(len(self.files)):
            y = self.WAVE + rh * (i + 0.5)
            p.drawLine(_f(x, y), _f(12 + INDENT - 3, y))
        p.setPen(QPen(QColor(self.colour), 1))
        p.drawPolyline(QPolygonF([_f(k, wave + 2.4 * math.sin((k - 18) / 17.8 * 2 * math.pi)) for k in range(18, max(19, self.width() - EDGE + 1))]))
        fm = self.fontMetrics()
        for i, f in enumerate(self.files):
            p.setPen(QColor(self.bright if f == self.current else self.colour))
            r = QRect(12 + INDENT + 5, round(self.WAVE + rh * i), self.width() - INDENT - 20, rh)
            name = Path(f).name
            if f == self.output:
                text = tr(ROLES["output"][0])
                wide = capsule_width(text, self.font())
                room = self.width() - EDGE - round(wide) - GAP - r.x()
                if room >= LEAST:
                    name = fm.elidedText(name, Qt.ElideMiddle, room)
                    draw_capsule(p, self.width() - EDGE - wide, r.center().y() + 0.5, text, self.colour)
            p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, fm.elidedText(name, Qt.ElideMiddle, r.width()))
