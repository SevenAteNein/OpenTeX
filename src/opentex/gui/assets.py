"""The Asset wizard: figures, tables, and ornaments, put into a LaTeX document or changed where they are. What it shows of
the document it reads from the source each time, and each change goes there at once, as a step that can be undone."""

from __future__ import annotations

import json
import re
import shutil
from functools import cache
from importlib import resources
from pathlib import Path

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QKeySequence, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opentex.core import assets as A
from opentex.core import fields
from opentex.core.i18n import N, tr

from .attached import Attached
from .dialogs import TextCheck
from .motion import SmoothTabBar
from .theme import Colors, mono_family
from .widgets import Dropdown, FlowLayout, Menu, Segmented, Stepper

PICTURES = (".png", ".jpg", ".jpeg", ".pdf", ".eps")
TYPST_PICTURES = (".png", ".jpg", ".jpeg", ".svg", ".gif", ".webp", ".pdf")
KINDS = ("figure", "table", "ornament", "field")
TABS = (N("Figures"), N("Tables"), N("Fleurons & dingbats"), N("Forms & fields"))
FIELDS = {
    "text": N("Text (filled in on the screen)"), "check": N("Box to tick (on the screen)"), "choice": N("Choice from a list (on the screen)"),
    "blank": N("Line to write on"), "tick": N("Box to tick with a pen"), "letters": N("A box for each letter"), "sign": N("Line to sign on"),
}  # fmt: skip
HAS = {
    "text": ("label", "name", "width", "height", "preset", "about", "most", "boxes", "required"), "check": ("label", "name", "about", "on", "required"),
    "choice": ("label", "name", "width", "choices", "preset", "about", "required"), "blank": ("width",), "tick": (), "letters": ("count",), "sign": ("label", "width"),
}  # fmt: skip
ABOUT_FIELDS = {
    "filled": N("PDF viewers fill this in, and programs can read the data out of the PDF by their name."),
    "blank": N("Write its name before it in the source, such as “Name:”. “Parse a file” knows such a line again in a PDF."),
    "tick": N("Write what it is for behind it."),
    "letters": N("Programs that read handwriting (OCR) do best with one box for each letter or digit."),
    "sign": N("What stands below the line, such as “Signature”, is its label."),
}
PLACES = {
    "float": N("Where TeX finds room"),
    "here": N("Exactly here"),
    "left": N("On the left, with text around it"),
    "right": N("On the right, with text around it"),
    "wide": N("Across both columns"),
    "inline": N("In the line, without a caption"),
    "other": N("As it is in the source"),
}
TYPST_PLACES = {"here": N("Here, in its place"), "float": N("At the top or the bottom of a page")}
SIDES = ("left", "center", "right")
LINES = {"booktabs": N("Above, below, and under the heading"), "lines": N("Around every cell"), "none": N("None"), "own": N("As they are in the source")}
GROUPS = {
    "leaf": N("Fleurons"),
    "flourish": N("Flourishes"),
    "ornament": N("Ornaments"),
    "break": N("Breaks"),
    "corner": N("Corners"),
    "picture": N("Pictures"),
    "dingbat": N("Dingbats"),
    "sign": N("Signs"),
}
SIZES = {"": N("As the text"), "large": N("Larger"), "Large": N("Large"), "LARGE": N("Very large"), "Huge": N("Huge")}
WAIT = 350  # ms after the last key, until a caption goes into the source


@cache
def ornaments() -> list[dict]:
    return json.loads((resources.files("opentex") / "data" / "ornaments.json").read_text(encoding="utf-8"))


@cache
def drawing(d: str) -> QPainterPath:
    path = QPainterPath()
    path.setFillRule(Qt.WindingFill)
    for op, args in re.findall(r"([MLQCZ])([^MLQCZ]*)", d):
        n = [float(x) for x in args.split()]
        if op == "M":
            path.moveTo(*n)
        elif op == "Z":
            path.closeSubpath()
        else:
            step, add = {"L": (2, path.lineTo), "Q": (4, path.quadTo), "C": (6, path.cubicTo)}[op]
            for i in range(0, len(n), step):
                add(*n[i : i + step])
    return path


def bare(code: str) -> str:
    """An ornament without its size: what makes it this one"""
    return re.sub(r"\[[^\]]{0,5000}\]", "", code)


@cache
def known() -> dict[str, dict]:
    return {bare(x["code"]): x for x in ornaments()}


def picture_of(entry: dict, colour: str, size: int, dpr: float) -> QPixmap:
    pm = QPixmap(QSize(size, size) * dpr)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    k = (size - 2) / max(entry["w"], entry["h"])
    p.translate((size - entry["w"] * k) / 2, (size - entry["h"] * k) / 2)
    p.scale(k, k)
    p.fillPath(drawing(entry["d"]), QColor(colour))
    p.end()
    return pm


def said_width(value: str) -> str:
    """0.8\\linewidth, or 80%, as people say it: 80 %"""
    if m := re.fullmatch(r"([\d.]+)%", value.strip()):
        return f"{float(m[1]):g} %"
    m = re.fullmatch(r"([\d.]*)\s*\\(?:line|text|column)width", value.strip())
    return f"{float(m[1] or 1) * 100:g} %" if m else value


def tex_width(said: str, unit: str = "\\linewidth") -> str | None:
    said = said.strip().replace(",", ".")
    if m := re.fullmatch(r"([\d.]+)\s*%", said):
        share = float(m[1]) / 100
        if unit == "%":
            return f"{share * 100:g}%" if 0 < share <= 2 else None
        return (unit if share == 1 else f"{share:g}{unit}") if 0 < share <= 2 else None
    if m := re.fullmatch(r"([\d.]+)\s*(cm|mm|in|pt|em|ex|pc|bp)", said):
        return m[1] + m[2]
    return said if re.fullmatch(r"[\d.]*\\[A-Za-z]+", said) else "" if not said else None


class Ornament(QAbstractButton):
    """One ornament of the picker"""

    def __init__(self, entry: dict, colours: Colors):
        super().__init__()
        self.entry, self.c = entry, colours
        self.path = drawing(entry["d"])
        wide = entry["w"] > 2.4 * entry["h"]
        self.setFixedSize(116 if wide else 54, 54)
        self.setCheckable(True)
        self.setToolTip(bare(entry["code"]))
        self.setAccessibleName(entry["code"])
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        p.setPen(QPen(QColor(self.c.accent), 1.6) if self.isChecked() or self.hasFocus() else Qt.NoPen)
        p.setBrush(QColor(self.c.hover) if self.underMouse() or self.isChecked() else Qt.NoBrush)
        p.drawRoundedRect(r, 8, 8)
        w, h = self.entry["w"], self.entry["h"]
        k = min((self.width() - 18) / w, (self.height() - 18) / h)
        p.translate((self.width() - w * k) / 2, (self.height() - h * k) / 2)
        p.scale(k, k)
        p.fillPath(self.path, QColor(self.c.text))


class Cells(QTableWidget):
    """A small sheet: writing begins at once, and the clipboard of a spreadsheet can be pasted."""

    pasted = Signal(list)

    def __init__(self):
        super().__init__()
        self.setObjectName("cells")
        self.setAccessibleName(tr("Cells of the table"))
        self.horizontalHeader().setDefaultSectionSize(104)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.verticalHeader().setDefaultSectionSize(30)
        self.setEditTriggers(QAbstractItemView.AllEditTriggers & ~QAbstractItemView.CurrentChanged)
        self.setSelectionMode(QAbstractItemView.ContiguousSelection)
        self.setTabKeyNavigation(True)

    def event(self, ev):
        if ev.type() == QEvent.ShortcutOverride and ev.matches(QKeySequence.Paste):
            ev.accept()  # for the cells, not for the source behind them
            return True
        return super().event(ev)

    def keyPressEvent(self, ev):  # noqa: N802
        if ev.matches(QKeySequence.Paste) and (rows := A.from_spreadsheet(QGuiApplication.clipboard().text())):
            self.pasted.emit(rows)
        elif ev.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self.selectedIndexes():
            for i in self.selectedIndexes():
                if item := self.item(i.row(), i.column()):
                    item.setText("")
        else:
            super().keyPressEvent(ev)


class AssetWizard(Attached):
    WIDE, HIGH = 880, 680

    def __init__(self, target, workspace, colours: Colors, parent=None, dialect: str = "latex"):
        super().__init__(colours, parent)
        self.d = A.of(dialect)  # what reads and writes the source
        self.typst = dialect == "typst"
        self.pictures = TYPST_PICTURES if self.typst else PICTURES
        self.setWindowTitle(tr("Asset wizard"))
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.target, self.ws = target, workspace
        self.all: list[A.Asset] = []
        self._seen: set[str] = set()  # kinds whose form shows one of the document
        self.at: int | None = None  # which of `all` is being changed; None: a new one
        self._busy = False
        self._later: dict[str, object] = {}
        self.draft = self.d.draft(A.new_grid(3, 3))  # a new table, before it is in the document
        self.within: list[tuple[int, int]] = []  # the way to a table in a cell of the table
        self.new_files: list[str] = []
        self.new_own: list[str] = []  # their captions, if each has one

        self.tabs = SmoothTabBar((2, 4, 2, 4))
        self.tabs.setObjectName("galleryTabs")
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        for t in TABS:
            self.tabs.addTab(tr(t).replace("&", "&&"))
        self.tabs.currentChanged.connect(self._tab)

        self.list = QListWidget()
        self.list.setObjectName("assetList")
        self.list.setAccessibleName(tr("In this file"))
        self.list.setFixedWidth(208)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.setIconSize(QSize(30, 30))
        self.list.currentRowChanged.connect(self._choose)
        title = QLabel(tr("IN THIS FILE"))
        title.setObjectName("sectionTitle")
        side = QVBoxLayout()
        side.setSpacing(6)
        side.addWidget(title, 0, Qt.AlignHCenter)
        side.addWidget(self.list, 1)

        self.pages = QStackedWidget()
        for page in (self._figure_page(), self._table_page(), self._ornament_page(), self._field_page()):
            area = QScrollArea()
            area.setObjectName("assetPage")
            area.setFrameShape(QScrollArea.NoFrame)
            area.setWidgetResizable(True)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            area.setWidget(page)
            self.pages.addWidget(area)

        for form in self.pages.findChildren(QFormLayout):  # a name in the middle of its field, not above it
            for w in [*_widgets(form, form.parentWidget()), *(c for c in form.children() if isinstance(c, QLayout))]:
                name = form.labelForField(w)
                if name and w.sizeHint().height() < 60:
                    name.setMinimumHeight(w.sizeHint().height())
        self.code = QPlainTextEdit(readOnly=True)
        self.code.setObjectName("plain")
        self.code.setAccessibleName(tr("The LaTeX for this"))
        f = QFont(mono_family())
        f.setPixelSize(12)
        self.code.setFont(f)
        self.code.setFixedHeight(96)
        self.code.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.note = QLabel()
        self.note.setObjectName("smallNote")
        self.note.setWordWrap(True)

        self.b_remove = QPushButton(tr("Remove"))
        self.b_close = QPushButton(tr("Close"))
        self.b_ok = QPushButton(tr("Insert"))
        self.b_ok.setObjectName("primary")
        for b in (self.b_remove, self.b_close, self.b_ok):
            b.setAutoDefault(False)
        self.b_remove.clicked.connect(self._remove)
        self.b_close.clicked.connect(self.close)
        self.b_ok.clicked.connect(self._insert)
        foot = QHBoxLayout()
        foot.addWidget(self.note, 1)
        foot.addWidget(self.b_remove)
        foot.addWidget(self.b_close)
        foot.addWidget(self.b_ok)

        right = QVBoxLayout()
        right.setSpacing(10)
        right.addWidget(self.pages, 1)
        right.addWidget(self.code)
        middle = QHBoxLayout()
        middle.setSpacing(16)
        middle.addLayout(side)
        middle.addLayout(right, 1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)
        lay.addWidget(self.detach_link, 0, Qt.AlignHCenter)
        lay.addWidget(self.tabs, 0, Qt.AlignHCenter)
        lay.addLayout(middle, 1)
        lay.addLayout(foot)
        self.first = self.list
        self.resize(self.WIDE, self.HIGH)

        self._soon = QTimer(self, singleShot=True, interval=WAIT, timeout=self._now)
        self._look = QTimer(self, singleShot=True, interval=WAIT, timeout=self.refresh)
        target.textChanged.connect(self._changed_outside)
        target.destroyed.connect(self.close)
        self._begin()

    # ── the pages ──

    def _form(self) -> tuple[QWidget, QFormLayout]:
        page = QWidget()
        page.setObjectName("assetForm")
        form = QFormLayout(page)
        form.setContentsMargins(2, 4, 12, 4)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(9)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        return page, form

    def _line(self, name: str, do, hint: str = "") -> QLineEdit:
        """A field whose text goes into the source a moment after the last key"""
        e = QLineEdit(placeholderText=hint)
        e.setAccessibleName(name)
        e.textEdited.connect(lambda _t, e=e, do=do: self._after(name, lambda: do(e.text())))
        e.editingFinished.connect(self._now)
        return e

    def _common(self, kind: str) -> dict:
        """What figures and tables have in common"""
        w = {
            "caption": self._line(tr("Caption"), lambda t: self._set("caption", t), tr("None")),
            "label": self._line(tr("Label"), lambda t: self._set("label", t), "fig:…" if kind == "figure" else "tab:…"),
            "place": Dropdown(),
            "where": self._line(tr("Allowed places"), lambda t: self._place_changed(), "htbp"),
            "side": Segmented([("", tr("Left")), ("", tr("Middle")), ("", tr("Right"))]),
        }
        for key, name in PLACES.items():
            if key in self.d.PLACES or key == "other":
                w["place"].addItem(tr(TYPST_PLACES.get(key, name) if self.typst else name), key)
        w["place"].setAccessibleName(tr("Position"))
        w["place"].activated.connect(lambda _i: self._place_changed())
        w["where"].setFixedWidth(76)
        w["where"].setToolTip(tr("h: here, t: at the top of a page, b: at the bottom, p: on a page of its own, !: even if it is not beautiful"))
        w["side"].changed.connect(lambda i: self._set("side", SIDES[i]))
        return w

    def _rows(self, form: QFormLayout, w: dict) -> None:
        place = QHBoxLayout()
        place.addWidget(w["place"], 1)
        place.addWidget(w["where"])
        form.addRow(tr("Position"), place)
        w["side_row"] = _left(w["side"])
        form.addRow(tr("Alignment"), w["side_row"])
        form.addRow(tr("Caption"), w["caption"])
        form.addRow(tr("Label"), w["label"])

    def _figure_page(self) -> QWidget:
        page, form = self._form()
        self.f = f = self._common("figure")
        self.shown = QLabel()
        self.shown.setFixedSize(150, 104)
        self.shown.setAlignment(Qt.AlignCenter)
        self.shown.setWordWrap(True)
        self.shown.setObjectName("assetPicture")
        self.which = Dropdown()  # of several side by side
        self.which.setAccessibleName(tr("Which of the pictures"))
        self.which.activated.connect(lambda _i: self._fill())
        self.file = Dropdown()
        self.file.setAccessibleName(tr("Picture"))
        self.file.activated.connect(self._file_chosen)
        self.b_beside = QPushButton(tr("Add one beside it…"))
        self.b_beside.setAutoDefault(False)
        self.b_beside.clicked.connect(self._beside)
        files = QVBoxLayout()
        files.setSpacing(7)
        files.addWidget(self.which)
        files.addWidget(self.file)
        files.addWidget(self.b_beside, 0, Qt.AlignLeft)
        files.addStretch(1)
        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(self.shown)
        top.addLayout(files, 1)
        form.addRow(tr("Picture"), top)
        self.how_wide = self._line(tr("Width"), self._width_said, tr("Its own"))
        self.how_wide.setFixedWidth(92)
        self.how_wide.setToolTip(tr("In percent of the line, or with a unit: 80 %, 6 cm, 2.5 in"))
        self.slide = QSlider(Qt.Horizontal)
        self.slide.setRange(10, 100)
        self.slide.setAccessibleName(tr("Width in percent of the line"))
        self.slide.valueChanged.connect(self._slid)
        self.wide_row = wide = QHBoxLayout()
        wide.addWidget(self.slide, 1)
        wide.addWidget(self.how_wide)
        form.addRow(tr("Width"), wide)
        self._rows(form, f)
        self.many = Segmented([("", tr("One for all")), ("", tr("One for each"))])
        self.many.setAccessibleName(tr("Captions"))
        self.many.changed.connect(self._each)
        self.many_row = _left(self.many)
        form.insertRow(4, tr("Captions"), self.many_row)
        self.own_caption = self._line(tr("Caption of this picture"), lambda t: self._own("caption", t), tr("None"))
        self.own_label = self._line(tr("Label of this picture"), lambda t: self._own("label", t), "fig:…")
        self.own_label.setMaximumWidth(170)
        self.own_row = QHBoxLayout()
        self.own_row.addWidget(self.own_caption, 1)
        self.own_row.addWidget(self.own_label)
        form.insertRow(5, tr("This picture"), self.own_row)
        self.alt = self._line(tr("Description"), lambda t: self._option("alt", t), tr("For those who cannot see the picture"))
        form.addRow(tr("Description"), self.alt)
        self.turn = Stepper(minimum=-180, maximum=180, suffix="°")
        self.turn.setAccessibleName(tr("Rotation"))
        self.turn.valueChanged.connect(lambda v: self._option("angle", str(v) if v else ""))
        self.crop = [self._line(n, lambda _t: self._cropped()) for n in (tr("Crop on the left"), tr("Crop below"), tr("Crop on the right"), tr("Crop above"))]
        crop = QHBoxLayout()
        crop.setSpacing(6)
        for e, hint in zip(self.crop, (tr("left"), tr("below"), tr("right"), tr("above"))):  # noqa: B905 - Python 3.8
            e.setPlaceholderText(hint)
            e.setToolTip(tr("In points (1/72 inch), or with a unit, such as 5mm"))
            crop.addWidget(e)
        self.crop_row, self.turn_row = crop, _left(self.turn)
        form.addRow(tr("Crop"), crop)
        form.addRow(tr("Rotation"), self.turn_row)
        return page

    def _table_page(self) -> QWidget:
        page, form = self._form()
        self.t = t = self._common("table")
        self.cells = Cells()
        self.cells.setMinimumHeight(168)
        self.cells.itemChanged.connect(self._cell_changed)
        self.cells.pasted.connect(self._paste)
        self.cells.currentCellChanged.connect(lambda *_: self._cell_buttons())
        tools = QWidget()
        tools.setObjectName("assetForm")
        bar = FlowLayout(tools, spacing=6)  # they wrap where there is less room
        self.grid_buttons = []
        self.row_menu, self.col_menu = Menu(self), Menu(self)
        for menu, entries in (
            (self.row_menu, ((N("Add a row above"), "row-"), (N("Add a row below"), "row+"), (N("Remove this row"), "row"))),
            (self.col_menu, ((N("Add a column on the left"), "col-"), (N("Add a column on the right"), "col+"), (N("Remove this column"), "col"))),
        ):
            for text, what in entries:
                menu.addAction(tr(text), lambda what=what: self._grid(what))
        for text, menu in ((tr("Rows"), self.row_menu), (tr("Columns"), self.col_menu)):
            b = QPushButton(text)
            b.setMenu(menu)
            b.setAutoDefault(False)
            bar.addWidget(b)
            self.grid_buttons.append(b)
        self.b_merge = QPushButton(tr("Merge"))
        self.b_merge.setAutoDefault(False)
        self.b_merge.setFocusPolicy(Qt.NoFocus)
        self.b_merge.clicked.connect(lambda: self._grid("merge"))
        self.column = Segmented([("", tr("Left")), ("", tr("Middle")), ("", tr("Right"))])
        self.column.setToolTip(tr("Alignment of this column"))
        self.column.changed.connect(lambda i: self._grid("lcr"[i]))
        bar.addWidget(self.b_merge)
        bar.addWidget(self.column)
        self.in_menu = Menu(self)
        self.a_put = self.in_menu.addAction(tr("Put a table into this cell"), lambda: self._inside("put"))
        self.a_open = self.in_menu.addAction(tr("Open the table in this cell"), lambda: self._inside("open"))
        self.a_flat = self.in_menu.addAction(tr("Turn the table in this cell into text"), lambda: self._inside("flat"))
        self.b_in = QPushButton(tr("In this cell"))
        self.b_in.setMenu(self.in_menu)
        self.b_in.setAutoDefault(False)
        bar.addWidget(self.b_in)
        self.cells.cellDoubleClicked.connect(lambda _r, _c: self._inside("open"))
        self.grid_buttons += [self.b_merge, self.column, self.b_in]
        self.way = QWidget()
        self.way.setObjectName("assetForm")
        way = QHBoxLayout(self.way)
        way.setContentsMargins(0, 0, 0, 0)
        self.b_back = QPushButton(tr("Back"))
        self.b_back.setAutoDefault(False)
        self.b_back.clicked.connect(lambda: self._go(self.within[:-1]))
        self.way_text = QLabel()
        self.way_text.setObjectName("smallNote")
        way.addWidget(self.b_back)
        way.addWidget(self.way_text, 1)
        grid = QVBoxLayout()
        grid.setSpacing(7)
        grid.addWidget(self.way)
        grid.addWidget(self.cells, 1)
        grid.addWidget(tools)
        self.only = QLabel(tr("This table has something in it that cannot be shown as a plain grid. Its cells are changed in the source; the rest can be changed here."))
        self.only.setObjectName("smallNote")
        self.only.setWordWrap(True)
        grid.addWidget(self.only)
        form.addRow(grid)
        self.lines = Dropdown()
        self.lines.setAccessibleName(tr("Lines"))
        for key, name in LINES.items():
            self.lines.addItem(tr(name), key)
        self.lines.activated.connect(lambda _i: self._grid("lines"))
        form.addRow(tr("Lines"), self.lines)
        self._rows(form, t)
        return page

    def _ornament_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("assetForm")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(2, 4, 12, 4)
        lay.setSpacing(10)
        self.group = Dropdown()
        self.group.setAccessibleName(tr("Kind of ornament"))
        for key, name in GROUPS.items():
            self.group.addItem(tr(name), key)
        self.group.currentIndexChanged.connect(lambda _i: self._fill_ornaments())
        self.how = Dropdown()
        self.how.setAccessibleName(tr("Where the ornament goes"))
        self.how.addItem(tr("In the line"), "line")
        self.how.addItem(tr("Between paragraphs"), "break")
        self.how.activated.connect(lambda _i: self._preview())
        self.size_ = Dropdown()
        self.size_.setAccessibleName(tr("Size"))
        for key, name in SIZES.items():
            self.size_.addItem(tr(name), key)
        self.size_.activated.connect(lambda _i: self._preview())
        self.wide = self._line(tr("Width of the ornament"), self._ornament_width, "3 cm")
        self.wide.setFixedWidth(92)
        self.b_letter = QPushButton(tr("Begin the paragraph at the cursor with a large letter"))
        self.b_letter.setAutoDefault(False)
        self.b_letter.clicked.connect(self._letter)
        row = QHBoxLayout()
        row.setSpacing(8)
        for w in (self.group, self.how, self.size_, self.wide):
            row.addWidget(w)
        row.addStretch(1)
        lay.addWidget(self.b_letter, 0, Qt.AlignLeft)
        lay.addLayout(row)

        self.letter = QWidget()  # the details of a large first letter
        form = QFormLayout(self.letter)
        form.setContentsMargins(0, 4, 0, 4)
        form.setHorizontalSpacing(14)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.letter_fields = {}
        self.deep = Stepper(minimum=1, maximum=12)
        self.deep.setAccessibleName(tr("Height in lines"))
        self.deep.valueChanged.connect(lambda v: self._option("height" if self.typst else "lines", str(v)))
        form.addRow(tr("Height in lines"), _left(self.deep))
        for key, name, hint in (
            ("lhang", N("Into the margin"), N("0 to 1: how much of the letter")),
            ("loversize", N("Larger by"), N("0.1 is a tenth")),
            ("lraise", N("Raised by"), N("0.1 is a tenth")),
            ("findent", N("Space after it"), "2pt"),
            ("nindent", N("Indent of the next lines"), "0pt"),
        ):
            e = self._line(tr(name), lambda text, key=key: self._option(key, text), tr(hint) if " " in hint else hint)
            e.setMaximumWidth(260)
            self.letter_fields[key] = e
            form.addRow(tr(name), e)
        lay.addWidget(self.letter)

        self.picker = QWidget()
        self.picker.setObjectName("assetForm")
        self.flow = FlowLayout(self.picker, spacing=6)
        self.buttons: list[Ornament] = []
        lay.addWidget(self.picker)
        lay.addStretch(1)
        return page

    # ── forms and fields ──

    def _field_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("assetForm")
        form = QFormLayout(page)
        form.setContentsMargins(0, 2, 12, 8)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(9)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.sort = Dropdown()
        self.sort.setAccessibleName(tr("Kind of field"))
        for env in fields.envs("typst" if self.typst else "latex"):
            self.sort.addItem(tr(FIELDS[env]), env)
        self.sort.activated.connect(lambda _i: self._fill())
        form.addRow(tr("Kind"), self.sort)
        self.field_form, self.q, self.q_rows = form, {}, {}
        for key, name, hint in (
            ("label", N("Label"), N("What stands before it: Name, Date of birth")),
            ("name", N("Name of the data"), N("Made of the label")),
            ("width", N("Width"), "4 cm"),
            ("height", N("Height"), N("Several lines: 3 cm")),
            ("choices", N("Choices"), N("With commas between them: yes, no, perhaps")),
            ("preset", N("Filled in already"), N("Nothing")),
            ("about", N("Description"), N("For those who cannot see the form")),
        ):
            e = self._line(tr(name), lambda text, key=key: self._field(key, text), hint if hint[0].isdigit() else tr(hint))
            self.q[key] = e
            self._row_of(key, tr(name), e)
        for key, name, most in (("most", N("Letters at most"), 200), ("count", N("Number of boxes"), 60)):
            n = Stepper(minimum=0 if key == "most" else 1, maximum=most)
            n.setAccessibleName(tr(name))
            if key == "most":
                n.setSpecialValueText(tr("Any"))
            else:
                n.setValue(8)
            n.valueChanged.connect(lambda v, key=key: self._field(key, v))
            self.q[key] = n
            self._row_of(key, tr(name), n)
        for key, name in (("boxes", N("A box for each letter")), ("required", N("Has to be filled in")), ("on", N("Ticked from the beginning"))):
            c = TextCheck(tr(name), False)
            c.box.toggled.connect(lambda on, key=key: self._field(key, on))
            self.q[key] = c
            self._row_of(key, "", c)
        self.field_note = QLabel()
        self.field_note.setObjectName("muted")
        self.field_note.setWordWrap(True)
        form.addRow("", self.field_note)
        return page

    def _row_of(self, key: str, name: str, w: QWidget) -> None:
        label = QLabel(name)
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(w)
        if isinstance(w, Stepper):
            lay.addStretch(1)
        self.field_form.addRow(label, row)
        self.q_rows[key] = (label, row)

    def _show_field(self, key: str, on: bool) -> None:
        for w in self.q_rows[key]:
            w.setVisible(on)

    def _field_values(self) -> dict:
        v = {}
        for key, w in self.q.items():
            said = w.value() if isinstance(w, Stepper) else w.isChecked() if isinstance(w, TextCheck) else w.text().strip()
            if key in ("width", "height") and said:
                said = tex_width(said, "%" if self.typst else "\\linewidth") or ""
            v[key] = said
        if not v["name"]:
            taken = {o.options.get("name") for o in self.all if o.kind == "field" and o.options is not None}
            v["name"] = fields.name_of(v["label"], taken)
        if v["label"] and self.sort.currentData() in ("text", "choice") and not v["label"].endswith((":", "?")):
            v["label"] += ": "
        return v

    def _field(self, key: str, value) -> None:
        if self._busy:
            return
        a = self.asset
        if a is None:
            if key == "most":
                self._show_field("boxes", bool(value) and self.sort.currentData() == "text")
            return self._preview()
        if key in ("width", "height") and value:
            value = tex_width(value, "%" if self.typst else "\\linewidth")
            if value is None:
                self.note.setText(tr("A width is a share of the line, such as 80 %, or has a unit, such as 6 cm."))
                return
        self._edit(fields.change(self.target.text(), a, key, value))

    def _fill_field(self, text: str, a: A.Asset | None) -> None:
        if a:
            self.sort.setCurrentIndex(self.sort.findData(a.env))
            v = fields.values(text, a)
            for key, w in self.q.items():
                if isinstance(w, Stepper):
                    w.setValue(int(v.get(key) or 0) if str(v.get(key) or 0).isdigit() else 0)
                elif isinstance(w, TextCheck):
                    w.box.setChecked(bool(v.get(key)))
                else:
                    _say(w, said_width(v.get(key) or "") if key in ("width", "height") else v.get(key) or "")
        elif self.kind in self._seen:
            for w in self.q.values():
                w.setValue(0) if isinstance(w, Stepper) else w.box.setChecked(False) if isinstance(w, TextCheck) else w.clear()
            self.q["count"].setValue(8)
        (self._seen.add if a else self._seen.discard)(self.kind)
        env = self.sort.currentData()
        self.sort.setEnabled(a is None)
        for key in self.q:
            self._show_field(key, key in HAS[env] and (key != "boxes" or self.q["most"].value() > 0))
        self.field_note.setText(tr(ABOUT_FIELDS["filled" if env in fields.FILLED else env]))
        self.b_ok.setVisible(a is None)
        self.b_remove.setVisible(a is not None)
        self._busy = False
        self._preview()

    # ── what is in the file ──

    @property
    def kind(self) -> str:
        return KINDS[self.tabs.currentIndex()]

    @property
    def asset(self) -> A.Asset | None:
        return self.all[self.at] if self.at is not None and self.at < len(self.all) else None

    @property
    def fields(self) -> dict:
        return self.f if self.kind == "figure" else self.t

    def _begin(self) -> None:
        """What the cursor is in is taken up; else a new one begins."""
        text, caret = self.target.text(), self.target.caret()
        self.all = self.d.find_assets(text)
        here = next((n for n, a in enumerate(self.all) if a.start <= caret <= a.end), None)
        if here is not None:
            self.at = here
            self.tabs.setCurrentIndex(KINDS.index(self.all[here].kind))
        self._tab()

    def _tab(self, *_) -> None:
        self._now()
        self.pages.setCurrentIndex(self.tabs.currentIndex())
        if self.asset and self.asset.kind != self.kind:
            self.at = None
        if self.kind == "ornament" and not self.buttons:
            self._fill_ornaments()
        self.refresh()

    def refresh(self) -> None:
        """The list and the form, from the source"""
        text = self.target.text()
        self.all = self.d.find_assets(text)
        if self.at is not None and (self.at >= len(self.all) or self.all[self.at].kind != self.kind):
            self.at = None
        self._busy = True
        self.list.clear()
        new = QListWidgetItem({"figure": tr("New figure"), "table": tr("New table"), "ornament": tr("New ornament"), "field": tr("New field")}[self.kind])
        new.setData(Qt.UserRole, None)
        f = new.font()
        f.setBold(True)
        new.setFont(f)
        new.setSizeHint(QSize(0, self.list.fontMetrics().height() + 16))
        self.list.addItem(new)
        for n, a in enumerate(self.all):
            if a.kind == self.kind:
                name = a.title(text) or {"figure": tr("Figure"), "table": tr("Table"), "field": tr(FIELDS.get(a.env, a.env))}.get(a.kind, a.env)
                entry = self._entry(text, a) if a.kind == "ornament" else None
                item = QListWidgetItem(f"{tr(GROUPS[entry['group']]) if entry else name}\n{tr('Line {n}', n=a.line)}")
                if entry:
                    item.setIcon(QIcon(picture_of(entry, self.c.text, 30, self.devicePixelRatioF())))
                item.setSizeHint(QSize(0, 2 * self.list.fontMetrics().height() + 14))
                item.setData(Qt.UserRole, n)
                item.setToolTip(name)
                item.setData(Qt.UserRole + 1, [])
                self.list.addItem(item)
                if n == self.at:
                    self.list.setCurrentItem(item)
                for path in self.d.nested(text, a) if a.kind == "table" else ():
                    r, c = path[-1]
                    inner = QListWidgetItem("    " * len(path) + "↳ " + tr("Row {row}, cell {cell}", row=r + 1, cell=c + 1))
                    inner.setData(Qt.UserRole, n)
                    inner.setData(Qt.UserRole + 1, path)
                    inner.setSizeHint(QSize(0, self.list.fontMetrics().height() + 12))
                    self.list.addItem(inner)
                    if n == self.at and path == self.within:
                        self.list.setCurrentItem(inner)
        if self.at is None:
            self.list.setCurrentRow(0)
        self._busy = False
        self._fill()

    def _choose(self, row: int) -> None:
        if self._busy or row < 0:
            return
        self._now()
        self.at = self.list.item(row).data(Qt.UserRole)
        self.within = [tuple(step) for step in self.list.item(row).data(Qt.UserRole + 1) or []]
        if self.asset:
            self._show_in_source()
        if self.kind == "figure":
            self.which.setCurrentIndex(0)
        self._fill()

    def _show_in_source(self) -> None:
        """The source and the PDF go there, and the keyboard stays here."""
        ed = self.target
        cur = ed.textCursor()
        cur.setPosition(ed.document().findBlockByNumber(self.asset.line - 1).position())
        ed.setTextCursor(cur)
        ed.centerCursor()

    def _changed_outside(self) -> None:
        if not self._busy and self.isVisible():
            self._look.start()

    # ── from the source into the form ──

    def _fill(self) -> None:
        self._busy = True
        text, a = self.target.text(), self.asset
        if self.kind == "field":
            self._fill_field(text, a)
        elif self.kind == "ornament":
            self._fill_ornament(text, a)
        else:
            w = self.fields
            if a is None and self.kind in self._seen:  # a new one takes nothing from the one looked at before, least of all its label
                for key in ("caption", "label", "where"):
                    w[key].clear()
                w["place"].setCurrentIndex(w["place"].findData(self.d.PLACES[0]))
                w["side"].setProperty("touched", False)
                self.how_wide.setProperty("tex", "")
            (self._seen.add if a else self._seen.discard)(self.kind)
            _say(w["caption"], a.caption.of(text) if a and a.caption else "" if a else w["caption"].text())
            _say(w["label"], a.label.of(text) if a and a.label else "" if a else w["label"].text())
            place = self.d.position(text, a) if a else w["place"].currentData() if w["place"].currentData() != "other" else self.d.PLACES[0]
            w["place"].setCurrentIndex(w["place"].findData(place))
            _say(w["where"], self.d.where(text, a) if a else w["where"].text() or ("" if self.typst else "htbp"))
            self._allow(place)
            if a:
                side = self.d.alignment(text, a) or "left"
                w["side"].set_index(SIDES.index(side))
            elif not w["side"].property("touched"):
                w["side"].set_index(1)
            if self.kind == "figure":
                self._fill_figure(text, a)
            else:
                self._fill_table(text, a)
        if self.typst:
            for w in (self.f, self.t):
                form = w["side"].parentWidget().layout()
                _show_row(form, w["side_row"], False)
            form = self.pages.widget(0).widget().layout()
            for row in (self.crop_row, self.turn_row):
                _show_row(form, row, False)
            self.own_label.hide()
            for _key, e in self.letter_fields.items():
                self.letter.layout().labelForField(e).setVisible(False)
                e.setVisible(False)
        self.b_ok.setVisible(a is None)
        self.b_remove.setVisible(a is not None)
        self._busy = False
        self._preview()

    def _allow(self, place: str) -> None:
        w = self.fields
        w["where"].setVisible(place in ("float", "wide"))
        for key in ("caption", "label", "side"):
            w[key].setEnabled(place != "inline")

    def _image(self) -> A.Image | None:
        a = self.asset
        return a.images[min(max(0, self.which.currentIndex()), len(a.images) - 1)] if a and a.images else None

    def _fill_figure(self, text: str, a: A.Asset | None) -> None:
        names = [i.file.of(text).strip() for i in a.images] if a else self.new_files
        keep = min(max(0, self.which.currentIndex()), max(0, len(names) - 1))
        self.which.clear()
        self.which.addItems([f"{n + 1}: {name.rsplit('/', 1)[-1]}" for n, name in enumerate(names)])
        self.which.setCurrentIndex(keep if names else -1)
        self.which.setVisible(len(names) > 1)
        name = names[keep] if names else ""
        drawn = bool(a) and not names  # by TikZ, for instance
        for w in (self.file, self.b_beside, self.how_wide, self.slide):
            w.setVisible(not drawn)
        self.how_wide.parentWidget().layout().labelForField(self.wide_row).setVisible(not drawn)
        self.file.clear()
        there = self.ws.project.files() if self.ws else []
        for rel in sorted(f for f in there if f.lower().endswith(self.pictures) and not self._is_output(f)):
            self.file.addItem(rel, rel)
        if name and self.file.findData(name) < 0:
            same = next((i for i in range(self.file.count()) if self.file.itemData(i).rsplit(".", 1)[0] == name), -1)
            if same >= 0:
                self.file.setItemData(same, name)
            else:
                self.file.insertItem(0, name, name)
        self.file.addItem(tr("Another file…"), "")
        self.file.setCurrentIndex(self.file.findData(name) if name else -1)
        self.file.setPlaceholderText(tr("Choose a picture"))
        self.b_beside.setEnabled(bool(names))
        self._show_picture(name)
        if drawn:
            self.shown.setText(tr("Drawn in the source"))
        img = self._image()
        o = img.options if img else None
        wide = o.get("width") if o else self.how_wide.property("tex") or ("80%" if self.typst else "0.8\\linewidth")
        if a and a.wrap:
            wide = a.wrap[1].of(text)
        _say(self.how_wide, said_width(wide))
        self.how_wide.setProperty("tex", wide)
        m = re.fullmatch(r"([\d.]+) %", said_width(wide))
        self.slide.setValue(round(float(m[1])) if m else 100)
        for w in (self.alt, self.turn, *self.crop):
            w.setEnabled(bool(img))
        several = len(names) > 1
        own = self.d.each(a) if a else bool(self.new_own)
        self.many.set_index(int(own))
        form = self.pages.widget(0).widget().layout()
        for row, on in ((self.many_row, several), (self.own_row, own)):
            _show_row(form, row, on)
        part = img.part if img else None
        _say(self.own_caption, part.caption.of(text) if part and part.caption else self.new_own[keep] if own and not a and keep < len(self.new_own) else "")
        _say(self.own_label, part.label.of(text) if part and part.label else "")
        self.own_label.setVisible(own and bool(a))
        if part and part.wrap:  # the width is that of the part around it
            wide = part.wrap[1].of(text)
            _say(self.how_wide, said_width(wide))
            self.how_wide.setProperty("tex", wide)
        _say(self.alt, o.get("alt") if o else "")
        try:
            self.turn.setValue(round(float(o.get("angle", "0"))) if o else 0)
        except ValueError:
            self.turn.setEnabled(False)
        trim = o.get("trim").split() if o else []
        for n, e in enumerate(self.crop):
            _say(e, trim[n] if len(trim) == 4 and trim[n] not in ("0", "0pt") else "")

    def _is_output(self, rel: str) -> bool:
        return rel.endswith(".pdf") and rel.rsplit(".", 1)[0] == str(self.ws.project.meta.main).rsplit(".", 1)[0]

    def _picture_path(self, name: str) -> Path | None:
        if not name or not self.ws:
            return None
        root = self.ws.project.root
        m = re.search(r"\\graphicspath\s*\{((?:\s*\{[^{}]*\})+)\s*\}", self.target.text())
        for folder in ("", *(re.findall(r"\{([^{}]*)\}", m[1]) if m else ())):
            for end in ("", *self.pictures):
                p = root / folder / (name + end)
                if p.is_file():
                    return p
        return None

    def _show_picture(self, name: str) -> None:
        p = self._picture_path(name)
        pm = QPixmap()
        if p and p.suffix.lower() == ".pdf":
            pm = _first_page(p, QSize(300, 208))
        elif p:
            pm = QPixmap(str(p))
        self.shown.setText("" if not pm.isNull() else tr("No picture yet") if not name else tr("No preview") if p else tr("Not in the project"))
        if not pm.isNull():
            r = self.devicePixelRatioF()
            pm = pm.scaled(self.shown.size() * r, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            pm.setDevicePixelRatio(r)
            self.shown.setPixmap(pm)

    def _table_now(self) -> tuple[str, A.Asset | None]:
        """The table that is shown, which may be within another, and the text that it is in"""
        text, a = (self.target.text(), self.asset) if self.asset else (self.draft, self.d.find_assets(self.draft)[0])
        inner = self.d.within(text, a, self.within)
        if inner is None:
            self.within = []
        return text, inner or a

    def _grid_now(self) -> A.Grid | None:
        return self.d.read_grid(*self._table_now())

    def _put(self, edits: list[A.Edit]) -> None:
        if self.asset:
            self._edit(edits)
        else:
            self.draft = A.apply(self.draft, edits)
            self._fill()

    def _go(self, path: list[tuple[int, int]]) -> None:
        self._now()
        self.within = path
        self.cells.setCurrentCell(0, 0)
        self.refresh()

    def _fill_way(self) -> None:
        """Where a table within another one is"""
        self.way.setVisible(bool(self.within))
        steps = [tr("Table"), *(tr("Row {row}, cell {cell}", row=r + 1, cell=c + 1) for r, c in self.within)]
        self.way_text.setText(" › ".join(steps))

    def _fill_table(self, text: str, a: A.Asset | None) -> None:
        g = self._grid_now()
        self._fill_way()
        self.only.setVisible(g is None)
        self.cells.setVisible(g is not None)
        for b in (*self.grid_buttons, self.lines):
            b.setEnabled(g is not None)
        if not g:
            return
        r, c = max(0, self.cells.currentRow()), max(0, self.cells.currentColumn())
        self.cells.clearSpans()
        self.cells.setRowCount(len(g.rows))
        self.cells.setColumnCount(len(g.columns))
        for y, row in enumerate(g.rows):
            at = 0
            for cell in row:
                item = QTableWidgetItem(cell.text)
                if cell.table:
                    source, at_ = self._table_now()
                    inner = self.d.within(source, at_, [(y, row.index(cell))])
                    h = self.d.read_grid(source, inner) if inner else None
                    item.setText(tr("Table, {rows} × {columns}", rows=len(h.rows), columns=len(h.columns)) if h else tr("Table"))
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                    item.setForeground(QColor(self.c.accent))
                    item.setToolTip(tr("Double-click to open the table in this cell"))
                align = (cell.align or g.columns[at].kind)[:1] if at < len(g.columns) else "l"
                item.setTextAlignment(Qt.AlignVCenter | {"c": Qt.AlignHCenter, "r": Qt.AlignRight}.get(align, Qt.AlignLeft))
                self.cells.setItem(y, at, item)
                if cell.span > 1:
                    self.cells.setSpan(y, at, 1, cell.span)
                at += cell.span
            for x in range(at, len(g.columns)):
                self.cells.setItem(y, x, QTableWidgetItem(""))
        self.cells.setCurrentCell(min(r, len(g.rows) - 1), min(c, len(g.columns) - 1))
        self.lines.setCurrentIndex(self.lines.findData(g.style()))
        self._cell_buttons()

    def _cell_buttons(self) -> None:
        g = self._grid_now()
        r, c = self.cells.currentRow(), self.cells.currentColumn()
        if not g or r < 0 or r >= len(g.rows) or c < 0 or c >= len(g.columns):
            return
        cell = self._cell_now(g)
        self.a_put.setVisible(bool(cell) and not cell.table)
        self.a_open.setVisible(bool(cell) and bool(cell.table))
        self.a_flat.setVisible(bool(cell) and bool(cell.table))
        self.column.set_index("lcr".index(k) if (k := g.columns[c].kind) in ("l", "c", "r") else 0)
        self.b_merge.setText(tr("Split") if self.cells.columnSpan(r, c) > 1 else tr("Merge"))

    def _fill_ornaments(self) -> None:
        while self.flow.count():
            self.flow.takeAt(0).widget().deleteLater()
        self.buttons = []
        for entry in ornaments():
            if entry["group"] == self.group.currentData():
                b = Ornament(entry, self.c)
                b.clicked.connect(lambda _=False, b=b: self._ornament_chosen(b))
                self.flow.addWidget(b)
                self.buttons.append(b)
        self._mark()

    def _entry(self, text: str, a: A.Asset) -> dict | None:
        """Which of the ornaments one in the document is"""
        if a.env == "svg":
            name = a.values[0].of(text).rsplit("/", 1)[-1]
            return next((x for x in ornaments() if self.d.file_of(x).endswith("/" + name)), None)
        return known().get(bare(text[a.start : a.end]))

    def _mark(self) -> None:
        a = self.asset
        entry = self._entry(self.target.text(), a) if a and a.kind == "ornament" else None
        code = bare(entry["code"] if entry else "" if a else self.picker.property("code") or "")
        for b in self.buttons:
            b.setChecked(bare(b.entry["code"]) == code)

    def _fill_ornament(self, text: str, a: A.Asset | None) -> None:
        letter = bool(a and a.env == "lettrine")
        self.letter.setVisible(letter)
        self.picker.setVisible(not letter)
        self.group.setVisible(not letter)
        self.how.setVisible(a is None)
        drawn = bool(a and a.env in ("pgfornament", "svg")) or a is None and "pgfornament" in (self.picker.property("code") or "")
        self.size_.setVisible(a is None and not drawn)
        self.wide.setVisible(drawn)
        self.b_letter.setVisible(not letter)
        if letter:
            o = a.options
            try:
                self.deep.setValue(int(o.get("height" if self.typst else "lines", "2")))
                self.deep.setEnabled(True)
            except ValueError:
                self.deep.setEnabled(False)
            for key, e in self.letter_fields.items():
                _say(e, o.get(key))
            return
        if a:
            if a.env in ("pgfornament", "svg"):
                _say(self.wide, a.options.get("width"))
            group = (self._entry(text, a) or {}).get("group")
            if group and group != self.group.currentData():
                self.group.setCurrentIndex(self.group.findData(group))
        self._mark()

    # ── from the form into the source ──

    def _after(self, name: str, do) -> None:
        if self._busy:
            return
        self._later[name] = do
        self._soon.start()

    def _now(self) -> None:
        """What was written into fields, at the latest when something else happens"""
        self._soon.stop() if hasattr(self, "_soon") else None
        waiting, self._later = self._later, {}
        for do in waiting.values():
            do()

    def _edit(self, edits: list[A.Edit]) -> None:
        text = self.target.text()
        edits = [e for e in edits if text[e[0] : e[1]] != e[2]]
        if not edits:
            return
        self._busy = True
        self.target.change(edits)
        if (a := self._again()) and self.parent() is not None:
            self._need(self.d.packages(self.target.text()[a.start : a.end]))
            self._again()
        self._busy = False
        focus = self.focusWidget()
        self.refresh()
        if focus and focus.isVisible():
            focus.setFocus()

    def _need(self, names: list[str]) -> None:
        if not self.typst:
            return self.parent().need_packages(self.target, names)
        for line in map(self.d.loads, names):
            if line.split('"')[1].split(":")[0] not in self.target.text():
                self.target.insert_beside(0, line)

    def _again(self) -> A.Asset | None:
        self.all = self.d.find_assets(self.target.text())
        return self.asset

    def _set(self, what: str, value: str) -> None:
        if self._busy:
            return
        a, text = self.asset, self.target.text()
        if not a:
            if what == "side":
                self.fields["side"].setProperty("touched", True)
            return self._preview()
        self._edit({"caption": self.d.set_caption, "label": self.d.set_label, "side": self.d.set_alignment}[what](text, a, value))

    def _place_changed(self) -> None:
        if self._busy:
            return
        w = self.fields
        place = w["place"].currentData()
        where = re.sub(r"[^htbpH!]", "", w["where"].text())
        self._allow(place)
        if self.asset:
            self._edit(self.d.set_position(self.target.text(), self.asset, place, where))
        else:
            self._preview()

    def _option(self, key: str, value: str) -> None:
        if self._busy:
            return
        a = self.asset
        o = a.options if a and a.kind == "ornament" else img.options if (img := self._image()) else None
        if o:
            self._edit(o.change({key: value.strip() or None}))

    def _width_said(self, said: str) -> None:
        a = self.asset
        wrapped = a and a.wrap
        value = tex_width(said, "%" if self.typst else "\\textwidth" if wrapped else "\\linewidth")
        if value is None:
            return self.note.setText(tr("A width is a share of the line, such as 80 %, or has a unit, such as 6 cm."))
        self.how_wide.setProperty("tex", value)
        if wrapped:
            self._edit(self.d.set_wrap_width(self.target.text(), a, value))
        elif (img := self._image()) and img.part and img.part.wrap:
            self._edit(self.d.set_wrap_width(self.target.text(), img.part, value))
        elif img:
            self._edit(img.options.change({"width": value or None}))
        else:
            self._preview()

    def _each(self, i: int) -> None:
        """A caption for each picture, or one for all"""
        self._now()
        if self.asset:
            self._edit(self.d.set_each(self.target.text(), self.asset, bool(i)))
        else:
            self.new_own = [""] * len(self.new_files) if i else []
            self._fill()

    def _own(self, what: str, value: str) -> None:
        img, text = self._image(), self.target.text()
        if img and img.part:
            self._edit((self.d.set_caption if what == "caption" else self.d.set_label)(text, img.part, value))
        elif not self.asset and self.new_own:
            self.new_own[max(0, self.which.currentIndex())] = value.strip()
            self._preview()

    def _slid(self, percent: int) -> None:
        if self._busy:
            return
        _say(self.how_wide, f"{percent} %")
        self._after("width", lambda: self._width_said(self.how_wide.text()))

    def _cropped(self) -> None:
        sides = [re.sub(r"[^\d.a-z-]", "", e.text().strip()) or "0" for e in self.crop]
        if img := self._image():
            some = any(s != "0" for s in sides)
            self._edit(img.options.change({"trim": " ".join(sides) if some else None, "clip": "true" if some else None}))

    def _pick(self) -> str | None:
        """A picture from elsewhere is copied into the project."""
        start = str(self.ws.project.root) if self.ws else ""
        name, _ = QFileDialog.getOpenFileName(self, tr("Choose a picture"), start, tr("Pictures") + " (" + " ".join("*" + e for e in self.pictures) + ")")
        if not name:
            return None
        src, root = Path(name), self.ws.project.root
        try:
            return src.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            pass
        folder = root / "figures"
        folder.mkdir(exist_ok=True)
        clean = re.sub(r"[\s#%&{}\\~$^_]+", "-", src.stem).strip("-") or "picture"
        to, n = folder / (clean + src.suffix.lower()), 2
        while to.exists() and to.read_bytes() != src.read_bytes():
            to, n = folder / f"{clean}-{n}{src.suffix.lower()}", n + 1
        if not to.exists():
            shutil.copy2(src, to)
            self.ws.added(to)
        return to.relative_to(root).as_posix()

    def _file_chosen(self, i: int) -> None:
        name = self.file.itemData(i) or self._pick()
        if not name:
            return self._fill()
        n = max(0, self.which.currentIndex())
        if self.asset:
            self._edit(self.d.set_file(self.asset, n, name))
        else:
            self.new_files[n : n + 1] = [name]
            self._fill()

    def _beside(self) -> None:
        name = self._pick()
        if not name:
            return
        if self.asset:
            self._edit(self.d.add_beside(self.target.text(), self.asset, name))
        else:
            self.new_files.append(name)
            if self.new_own:
                self.new_own.append("")
            self._fill()

    def _cell_changed(self, item: QTableWidgetItem) -> None:
        g = self._grid_now()
        if self._busy or not g or item.row() >= len(g.rows):
            return
        r, new = item.row(), item.text().strip()
        n, _ = A._which(g.rows[r], item.column())
        if n < len(g.rows[r]):
            return None if g.rows[r][n].table else self._put(self.d.set_cell(g, r, n, new))
        if new:
            while len(g.rows[r]) <= n:
                g.rows[r].append(A.Cell(""))
            g.rows[r][n].text = new
            self._put(self.d.write_grid(*self._table_now(), g))

    def _cell_now(self, g: A.Grid) -> A.Cell | None:
        r, c = self.cells.currentRow(), self.cells.currentColumn()
        if not 0 <= r < len(g.rows) or c < 0:
            return None
        n, _ = A._which(g.rows[r], c)
        return g.rows[r][n] if n < len(g.rows[r]) else None

    def _inside(self, what: str) -> None:
        """A table within a cell"""
        g = self._grid_now()
        cell = self._cell_now(g) if g else None
        if not cell or (what != "put") != bool(cell.table):
            return
        self._now()
        r = self.cells.currentRow()
        n, _ = A._which(g.rows[r], self.cells.currentColumn())
        text, a = self._table_now()
        if what == "flat":
            return self._put(self.d.dissolve(text, a, r, n))
        if what == "put":
            self._put(self.d.put_table(text, a, r, n))
        self._go([*self.within, (r, n)])

    def _grid(self, what: str) -> None:
        g = self._grid_now()
        if self._busy or not g:
            return
        r, c = max(0, self.cells.currentRow()), max(0, self.cells.currentColumn())
        if what in ("row-", "row+"):
            self.d.add_row(g, r + (what == "row+"))
        elif what == "row":
            A.drop_row(g, r)
        elif what in ("col-", "col+"):
            self.d.add_column(g, c + (what == "col+"))
        elif what == "col":
            A.drop_column(g, c)
        elif what in "lcr":
            g.columns[c].kind = what
        elif what == "lines":
            if self.lines.currentData() == "own":
                return self._fill()
            self.d.set_style(g, self.lines.currentData())
        elif self.cells.columnSpan(r, c) > 1:
            A.split(g, r, c)
        else:
            chosen = [i.column() for i in self.cells.selectedIndexes() if i.row() == r]
            if len(chosen) < 2:
                self.note.setText(tr("Select cells beside each other first, with the mouse or with Shift and the arrow keys."))
                return
            A.merge(g, r, min(chosen), max(chosen))
        self._put(self.d.write_grid(*self._table_now(), g))

    def _paste(self, rows: list[list[str]]) -> None:
        g = self._grid_now()
        if not g:
            return
        r0, c0 = max(0, self.cells.currentRow()), max(0, self.cells.currentColumn())
        while len(g.rows) < r0 + len(rows):
            self.d.add_row(g, len(g.rows))
        while len(g.columns) < c0 + len(rows[0]):
            self.d.add_column(g, len(g.columns))
        for y, row in enumerate(rows, r0):
            for x, said in enumerate(row, c0):
                n, _ = A._which(g.rows[y], x)
                while len(g.rows[y]) <= n:
                    g.rows[y].append(A.Cell(""))
                g.rows[y][n].text = said
        self._put(self.d.write_grid(*self._table_now(), g))

    def _ornament_width(self, said: str) -> None:
        value = tex_width(said)
        if value is None:
            return
        a = self.asset
        if a and a.env in ("pgfornament", "svg"):
            self._edit(a.options.change({"width": value or None, **({"height": None} if value and a.env == "svg" else {})}))
        else:
            self._preview()

    def _ornament_file(self, entry: dict) -> str:
        """Typst has no package for them: the outline goes into the project as a small picture."""
        name = self.d.file_of(entry)
        path = self.ws.project.root / name
        if not path.exists():
            path.parent.mkdir(exist_ok=True)
            path.write_text(self.d.svg_of(entry), encoding="utf-8")
            self.ws.added(path)
        return name

    def _ornament_chosen(self, b: Ornament) -> None:
        a, code = self.asset, b.entry["code"]
        if self.typst and a and a.env == "svg":
            f = a.values[0]
            return self._edit([(f.start, f.end, self._ornament_file(b.entry))])
        if a and a.env != "lettrine":
            if a.env == "pgfornament" and "pgfornament" in code:
                self._edit([(a.values[0].start, a.values[0].end, re.search(r"\{(\d+)\}", code)[1])])
            else:
                self._edit([(a.start, a.end, code)])
            return
        self.picker.setProperty("code", code)
        self._fill()

    def _letter(self) -> None:
        """The paragraph at the cursor"""
        edits = self.d.lettrine_at(self.target.text(), self.target.caret())
        if not edits:
            return self.note.setText(tr("The paragraph at the cursor does not begin with a word."))
        at = edits[0][0]
        self._busy = True
        self.target.change(edits)
        self._busy = False
        self.all = self.d.find_assets(self.target.text())
        self.at = next((n for n, a in enumerate(self.all) if a.start == at), None)
        if self.parent() is not None:
            self._need(["droplet" if self.typst else "lettrine"])
        self.refresh()

    # ── a new one ──

    def _made(self) -> str:
        if self.kind == "field":
            return fields.make(self.sort.currentData(), self._field_values(), "typst" if self.typst else "latex")
        if self.kind == "ornament":
            code = self.picker.property("code") or ""
            if self.typst:
                big = tex_width(self.wide.text()) if "pgfornament" in code else ""
                tall = {"": "0.8em", "large": "1.1em", "Large": "1.6em", "LARGE": "2.2em", "Huge": "3em"}[self.size_.currentData()]
                size = f"width: {big or '3cm'}" if "pgfornament" in code else f"height: {tall}"
                return self.d.ornament(self.d.file_of(known()[bare(code)]), self.how.currentData(), size) if code else ""
            if "pgfornament" in code:
                code = re.sub(r"width=[^\]]*", lambda _m: f"width={tex_width(self.wide.text()) or '3cm'}", code)
                return self.d.ornament(code, self.how.currentData())
            return self.d.ornament(code, self.how.currentData(), self.size_.currentData()) if code else ""
        w = self.fields
        place, where = w["place"].currentData(), re.sub(r"[^htbpH!]", "", w["where"].text())
        caption, label = w["caption"].text().strip(), w["label"].text().strip()
        if self.kind == "table":
            g = self.d.read_grid(self.draft, self.d.find_assets(self.draft)[0])
            return self.d.table(g, place, where, caption, label) if self.typst else self._sided(self.d.table(g, place, where, caption, label))
        elif not self.new_files:
            return ""
        else:
            wide = self.how_wide.property("tex") or ""
            if place in ("left", "right"):
                wide = wide.replace("\\linewidth", "\\textwidth")
            code = self.d.figure(self.new_files, place, where, wide, caption, label, self.new_own if len(self.new_files) > 1 and self.new_own else None)
        return code if self.typst else self._sided(code)

    def _sided(self, code: str) -> str:
        side = SIDES[self.fields["side"].index()]
        return code.replace("  \\centering\n", f"  {A.ALIGN[side]}\n", 1) if side != "center" else code

    def _preview(self) -> None:
        text, a = self.target.text(), self.asset
        code = text[a.start : a.end] if a else self._made()
        self.code.setPlainText(code.strip("\n"))
        self.b_ok.setEnabled(bool(code.strip()))
        need = [] if self.typst else self.d.packages(code)
        self.note.setText(tr("Needs in the preamble: {packages}", packages=", ".join(need)) if need and not a else tr("Changes go into the source at once. Undo takes them back.") if a else "")

    def _insert(self) -> None:
        self._now()
        code = self._made()
        if self.asset or not code.strip():
            return
        if self.typst and self.kind == "ornament":
            self._ornament_file(known()[bare(self.picker.property("code"))])
        ed = self.target
        cur = ed.textCursor()
        in_line = True if self.kind == "field" else self.how.currentData() == "line" if self.kind == "ornament" else self.fields["place"].currentData() == "inline"
        text = ed.text()
        cur.setPosition(cur.selectionEnd())
        ed.setTextCursor(cur)
        at = A.room(self.all, text, ed.caret(), in_line)
        cur.setPosition(len(text[:at].encode("utf-16-le", "surrogatepass")) // 2)
        if not in_line:
            line = cur.block().text()
            if line.strip():  # after the line, not in the middle of a sentence
                cur.movePosition(cur.MoveOperation.EndOfBlock)
                code = "\n" + code.strip("\n") + ("\n" if cur.block().next().text().strip() else "")
            else:
                code = code.strip("\n")
        self._busy = True
        cur.insertText(code)
        ed.setTextCursor(cur)
        self._busy = False
        if self.parent() is not None:
            self._need(self.d.packages(code))
        self.all = self.d.find_assets(ed.text())
        caret = ed.caret()
        mine = [n for n, a in enumerate(self.all) if a.kind == self.kind and a.start < caret]
        self.at = mine[-1] if mine else None  # what was just put in can be changed right away
        if self.kind == "figure":
            self.new_files, self.new_own = [], []
        elif self.kind == "table":
            self.draft = self.d.draft(A.new_grid(3, 3))
        for w in (self.f, self.t):
            w["caption"].clear()
            w["label"].clear()
        self.refresh()

    def _remove(self) -> None:
        if a := self.asset:
            self._later = {}
            edits, self.at = self.d.remove(self.target.text(), a), None
            self._edit(edits)

    def keyPressEvent(self, ev):  # noqa: N802
        if ev.matches(QKeySequence.Undo):
            self.target.undo()
        elif ev.matches(QKeySequence.Redo):
            self.target.redo()
        else:
            super().keyPressEvent(ev)

    def done(self, result: int) -> None:
        self._now()
        super().done(result)


def _say(e: QLineEdit, text: str) -> None:
    """Without moving the cursor of whoever is writing there"""
    if e.text() != text and not (e.hasFocus() and e.text().strip() == text.strip()):
        e.setText(text)
        e.setCursorPosition(0)


def _show_row(form: QFormLayout, row, on: bool) -> None:
    form.labelForField(row).setVisible(on)
    for w in _widgets(row, form.parentWidget()):
        w.setVisible(on)


def _widgets(layout: QLayout, parent: QWidget) -> list[QWidget]:
    """Without `itemAt`: the old PySide keeps what that returns after Qt has deleted it, and takes an event at the same address for it."""
    return [w for w in parent.children() if isinstance(w, QWidget) and layout.indexOf(w) >= 0]


def _left(w: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    row.addWidget(w)
    row.addStretch(1)
    return row


def _first_page(path: Path, room: QSize) -> QPixmap:
    try:
        import pymupdf

        with pymupdf.open(path) as doc:
            page = doc[0]
            k = min(room.width() / page.rect.width, room.height() / page.rect.height)
            got = page.get_pixmap(matrix=pymupdf.Matrix(k, k)).tobytes("png")
    except Exception:  # noqa: BLE001 - only a preview, and not everybody has PyMuPDF
        return QPixmap()
    pm = QPixmap()
    pm.loadFromData(got)
    return pm


