"""The New Project window: templates by category, and the user's own among them."""

from __future__ import annotations

import tempfile
import threading
import zipfile
from pathlib import Path

from PySide6.QtCore import QFile, QObject, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStyledItemDelegate,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from opentex.core import templates as tpl
from opentex.core.compiler import compile_project, resolve_backend
from opentex.core.i18n import tr
from opentex.core.overleaf import Found
from opentex.core.project import TEX, create_project
from opentex.core.translate import FAMILY, possible
from opentex.core.zipio import import_zip

from . import motion, native
from .about_tools import about as about_tool
from .about_tools import host
from .dashboard import CARD, KINDS, _Grid, _scroll, pdf_thumbnail, template_pixmap
from .importbox import ImportBox
from .motion import SmoothTabBar
from .theme import Colors
from .widgets import Dropdown, FadeLine, LogoLabel, Menu, TiltCard, icon

ALL, BUILTIN, CUSTOM = "", "@builtin", "@custom"  # what is not a category
INDENT = Qt.UserRole + 1


def name_of(t: tpl.Template) -> str:
    return t.name if t.custom else tr(t.name)  # the user's own words are not for translating


def about(t: tpl.Template) -> str:
    return t.description if t.custom else tr(t.description)


def engine_of(t: tpl.Template) -> str:
    return KINDS.get(t.format, t.engine)


def why_not(e: Exception) -> str:
    what = getattr(e, "what", "")
    if what == "large":
        return tr(
            "The folder is too large for a template: more than {files} files or {size} MB.", files=tpl.MOST_FILES, size=tpl.MOST_BYTES >> 20
        )
    if what in ("empty", "no-document"):
        return tr("There is no document in this folder: no .tex, .typ, or .tm file to begin with.")
    return str(e)


# ── previews ──


class Previews(QObject):
    """Compiles the user's own templates in the background, for a picture of their first page."""

    made = Signal(str)  # the template's id
    _done = Signal(object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._done.connect(self._draw, Qt.QueuedConnection)

    @classmethod
    def of(cls, app: QApplication) -> Previews:
        return app.findChild(cls, options=Qt.FindDirectChildrenOnly) or cls(app)

    def make(self, t: tpl.Template, pdf: Path | None = None) -> None:
        """`pdf`: the document is compiled already."""
        if pdf and pdf.is_file():
            self._draw(t, pdf)
        elif t.format != "texmacs" and (t.format in KINDS or resolve_backend("auto", t.engine)):
            threading.Thread(target=self._compile, args=(t,), daemon=True).start()

    def _compile(self, t: tpl.Template) -> None:
        try:
            with tempfile.TemporaryDirectory(prefix="opentex-", ignore_cleanup_errors=True) as tmp:
                result = compile_project(create_project(tmp, "template", t))
                if result.pdf:
                    kept = t.folder / ".preview.pdf"
                    kept.write_bytes(Path(result.pdf).read_bytes())
                    self._done.emit(t, kept)
        except (OSError, RuntimeError, ValueError):  # the template was removed, or the program is ending
            pass

    def _draw(self, t: tpl.Template, pdf: Path) -> None:
        pm = pdf_thumbnail(pdf, QSize(240, 10000))
        if pdf.name == ".preview.pdf":
            pdf.unlink(missing_ok=True)
        if pm and t.folder.is_dir() and pm.save(str(t.folder / "preview.png"), "PNG"):
            t.preview = t.folder / "preview.png"
            self.made.emit(t.id)


# ── what a template is called, and where it belongs ──


class TemplateForm(QDialog):
    def __init__(self, title: str, name: str, engine: str, fmt: str = "latex", into: list[str] | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(640)
        f = QFormLayout()
        f.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        f.setVerticalSpacing(12)
        self.name = QLineEdit(name)
        self.name.setMaxLength(80)
        f.addRow(tr("Name"), self.name)
        self.engine = Dropdown()
        for e in tpl.ENGINES if fmt in TEX else (KINDS[fmt],):
            self.engine.addItem(e, e)
        self.engine.setCurrentIndex(max(0, self.engine.findData(engine)))
        self.engine.setEnabled(self.engine.count() > 1)
        self.explained = QLabel()
        self.explained.setObjectName("smallNote")
        self.explained.setWordWrap(True)
        self.explained.setOpenExternalLinks(True)
        beside = QHBoxLayout()
        beside.setSpacing(14)
        beside.addWidget(self.engine, 0, Qt.AlignTop)
        beside.addWidget(self.explained, 1)
        f.addRow(tr("Preferred TeX engine"), beside)
        self._keys = {name: key for key, name in KINDS.items()}
        self.engine.currentIndexChanged.connect(self._explain)
        self._explain()
        self.about = QLineEdit(placeholderText=tr("Optional"))
        self.about.setMaxLength(300)
        f.addRow(tr("Description"), self.about)
        boxes = QGridLayout()
        boxes.setHorizontalSpacing(22)
        boxes.setVerticalSpacing(7)
        self.boxes: dict[str, QCheckBox] = {}
        for i, c in enumerate(tpl.open_categories()):
            box = self.boxes[c["id"]] = QCheckBox(tr(c["label"]).replace("&", "&&"), checked=c["id"] in (into or []))
            boxes.addWidget(box, i // 2, i % 2)
        f.addRow(tr("Categories"), boxes)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        self.name.textChanged.connect(lambda s: bb.button(QDialogButtonBox.Ok).setEnabled(bool(s.strip())))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 16)
        lay.setSpacing(16)
        lay.addLayout(f)
        lay.addWidget(bb)

    def _explain(self, *_) -> None:
        """What the selected engine is, beside it. The room is that of the longest text, so that nothing moves."""
        words = []
        for i in range(self.engine.count()):
            key = self.engine.itemData(i)
            text, page = about_tool(self._keys.get(key, key))
            words.append(f"{text} <a href='{page}'>{host(page)}</a>")
        self.explained.setText(words[self.engine.currentIndex()])
        probe = QLabel(font=self.explained.font(), wordWrap=True)
        probe.setStyleSheet("font-size: 11px;")
        high = 0
        for text in words:
            probe.setText(text)
            high = max(high, probe.heightForWidth(330))
        self.explained.setMinimumSize(330, high)

    def values(self) -> dict:
        engine = self.engine.currentData()
        return {
            "name": self.name.text().strip(),
            "engine": engine if engine in tpl.ENGINES else tpl.ENGINES[0],
            "description": self.about.text().strip(),
            "into": [c for c, box in self.boxes.items() if box.isChecked()],
        }


def import_folder(
    folder: Path, parent: QWidget, title: str, name: str = "", into: list[str] | None = None, engine: str = "", words: str = ""
) -> tpl.Template | None:
    """Ask what the template is called and so on, and copy it. `words`: its description, to begin with."""
    try:
        project, _files = tpl.survey(folder)
        form = TemplateForm(title, name or folder.name, engine or project.effective_engine(), project.meta.format, into, parent)
        form.about.setText(words)
        if not form.exec():
            return None
        t = tpl.add_custom(folder, **form.values())
    except (tpl.TemplateError, OSError) as e:
        QMessageBox.warning(parent, title, why_not(e))
        return None
    beside = project.main_path.with_suffix(".pdf")
    Previews.of(QApplication.instance()).make(t, project.pdf_path() if project.pdf_path().is_file() else beside)
    return t


# ── the window ──


class _Indented(QStyledItemDelegate):
    def paint(self, painter: QPainter, option, index):
        option.rect.setLeft(option.rect.left() + (index.data(INDENT) or 0))
        super().paint(painter, option, index)


class NewProjectDialog(QDialog):
    """Choose a template: categories on the left, live previews on the right."""

    def __init__(self, colors: Colors, parent=None):
        super().__init__(parent)
        self.setObjectName("sheet")
        self.setWindowTitle(tr("New Project"))
        self.bare = QGuiApplication.platformName() == native.MAC and bool(native.extend(self))
        self.resize(1080, 720)
        self.colors = colors
        self.selected: tpl.Template | None = None

        # header
        self.head = QWidget()
        logo = LogoLabel(colors.logo, 30)
        title = QLabel(tr("Choose a template"))
        title.setObjectName("h2")
        head = QHBoxLayout(self.head)
        head.setContentsMargins(24, 18, 24, 10)
        head.addWidget(logo)
        head.addSpacing(16)
        head.addWidget(title)
        head.addStretch(1)
        self.search = QLineEdit(placeholderText=tr("Search templates"))
        self.search.setObjectName("search")
        self.search.setFixedWidth(260)
        self.search.addAction(icon("search", colors.muted), QLineEdit.LeadingPosition)
        self.search.textChanged.connect(self._filter)
        head.addWidget(self.search)

        # sidebar: categories
        side = QWidget()
        side.setObjectName("sidebar")
        sl = QVBoxLayout(side)
        sl.setContentsMargins(10, 12, 10, 12)
        lab = QLabel(tr("CATEGORIES"))
        lab.setObjectName("sectionTitle")
        sl.addWidget(lab, 0, Qt.AlignHCenter)
        self.cats = QListWidget()
        self.cats.setItemDelegate(_Indented(self.cats))
        self.cats.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.cats.currentItemChanged.connect(self._category_changed)
        sl.addWidget(self.cats, 1000)
        self.imports = ImportBox(colors)
        self.b_import = self.imports.b_folder
        self.imports.folder_wanted.connect(self._import)
        self.imports.found.connect(self._from_overleaf)
        sl.addSpacing(6)
        sl.addWidget(self.imports)
        sl.addStretch(1)
        self.side = side

        # within a category: all, built in, the user's own
        self.tabs = SmoothTabBar((2, 4, 2, 4))
        self.tabs.setObjectName("galleryTabs")
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        for _ in range(3):
            self.tabs.addTab("")
        self._tab = 0
        self.tabs.currentChanged.connect(self._tab_changed)
        self.tab_row = QWidget()
        row = QVBoxLayout(self.tab_row)
        row.setContentsMargins(12, 8, 12, 0)
        row.setSpacing(5)
        row.addWidget(self.tabs, 0, Qt.AlignLeft)
        row.addWidget(FadeLine(colors.muted))

        # grid of previews
        self.grid = _Grid()
        self.area = _scroll(self.grid)
        self.none = QLabel()
        self.none.setObjectName("muted")
        self.none.setAlignment(Qt.AlignCenter)
        self.none.setWordWrap(True)
        self.shown = QWidget()
        sh = QVBoxLayout(self.shown)
        sh.setContentsMargins(0, 0, 0, 0)
        sh.addWidget(self.none, 1)
        sh.addWidget(self.area, 1)

        # footer: description, name, buttons
        self.desc = QLabel()
        self.desc.setObjectName("muted")
        self.desc.setWordWrap(True)
        self.name = QLineEdit(placeholderText=tr("Project name"))
        self.name.setFixedWidth(260)
        named = QLabel(tr("This project will be named:"))
        named.setBuddy(self.name)
        named.setObjectName("muted")
        self.cancel = QPushButton(tr("Cancel"))
        self.cancel.setAutoDefault(False)
        self.cancel.clicked.connect(self.reject)
        self.create = QPushButton(tr("Create"))
        self.create.setObjectName("splitMain")
        self.create.setDefault(True)
        self.create.clicked.connect(self.accept)
        self.format = ""  # another one than the template's own
        self.b_as = QToolButton()
        self.b_as.setObjectName("splitMore")
        self.b_as.setIcon(icon("chevron-down", colors.on_accent, 13))
        self.b_as.setToolTip(tr("Create in another format"))
        self.b_as.setAccessibleName(tr("Create in another format"))
        self.b_as.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.b_as.setPopupMode(QToolButton.InstantPopup)
        self.formats = Menu(self.b_as)
        self.b_as.setMenu(self.formats)
        split = QWidget()  # as high as the button beside it
        split.setFixedHeight(self.cancel.sizeHint().height())
        self.create.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        creating = QHBoxLayout(split)
        creating.setContentsMargins(0, 0, 0, 0)
        creating.setSpacing(0)
        creating.addWidget(self.create)
        creating.addWidget(self.b_as)
        naming = QVBoxLayout()
        naming.setSpacing(6)
        naming.addWidget(named, 0, Qt.AlignLeft)
        naming.addWidget(self.name)
        foot = QHBoxLayout()
        foot.setContentsMargins(24, 12, 24, 18)
        foot.setSpacing(0)
        foot.addWidget(self.desc, 1)
        foot.addSpacing(24)
        foot.addLayout(naming)
        foot.addSpacing(20)
        foot.addWidget(self.cancel, 0, Qt.AlignBottom)
        foot.addSpacing(12)
        foot.addWidget(split, 0, Qt.AlignBottom)

        right = QVBoxLayout()
        right.setSpacing(0)
        right.addWidget(self.tab_row)
        right.addWidget(self.shown, 1)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(side)
        body.addLayout(right, 1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.head)
        lay.addWidget(self._line())
        lay.addLayout(body, 1)
        lay.addWidget(self._line())
        lay.addLayout(foot)

        for t in tpl.list_templates():
            self._add(t)
        self._fill_categories(ALL)
        self._select(self.card("article") or self.grid.cards[0])
        Previews.of(QApplication.instance()).made.connect(self._preview_made)

    def _line(self) -> QFrame:
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {self.colors.border};")
        return line

    # ── the cards ──

    def card(self, tid: str) -> TiltCard | None:
        return next((c for c in self.grid.cards if c.template.id == tid), None)

    def _add(self, t: tpl.Template) -> TiltCard:
        card = TiltCard(template_pixmap(t), name_of(t), engine_of(t), self.colors, CARD)
        card.template = t
        card.activated.connect(lambda: self._select(card))
        card.context_requested.connect(lambda pos: self.menu(card).exec(pos))
        self.grid.add(card)
        return card

    def _preview_made(self, tid: str) -> None:
        card = self.card(tid)
        if card:
            card.template.preview = card.template.folder / "preview.png"
            card.set_pixmap(template_pixmap(card.template))

    def _select(self, card: TiltCard) -> None:
        if self.selected is card.template:  # second click: create
            self.accept()
            return
        for c in self.grid.cards:
            c.set_selected(c is card)
        t = card.template
        self.selected = t
        self._offer_formats(t)
        name = QLabel(name_of(t)).text()
        self.desc.setTextFormat(Qt.RichText)
        self.desc.setText(f"<b>{_plain(name)}</b> · {_plain(engine_of(t))}<br>{_plain(about(t))}")
        if not self.name.isModified():
            self.name.setText(name if t.id != "blank" else tr("Untitled"))

    def _offer_formats(self, t: tpl.Template) -> None:
        self.formats.clear()
        for fmt, text in (
            ("texmacs", tr("Create as a TeXmacs project")),
            ("typst", tr("Create as a Typst project")),
            ("latex", tr("Create as a LaTeX project")),
        ):
            if FAMILY[fmt] != FAMILY[t.format] and possible(t.format, fmt):  # "Create" is for its own
                self.formats.addAction(text, lambda fmt=fmt: self._create_as(fmt))
        some = not self.formats.isEmpty()
        self.b_as.setVisible(some)
        self.create.setObjectName("splitMain" if some else "primary")
        self.create.style().polish(self.create)

    def _create_as(self, fmt: str) -> None:
        self.format = fmt
        self.accept()

    # ── categories ──

    def _fill_categories(self, chosen: str) -> None:
        cards = [c.template for c in self.grid.cards]
        self.cats.blockSignals(True)
        self.cats.clear()

        def add(text: str, key: str, indent: int = 0, enabled: bool = True) -> None:
            it = QListWidgetItem(text)
            it.setData(Qt.UserRole, key)
            it.setData(INDENT, indent)
            if not enabled:
                it.setFlags(Qt.NoItemFlags)
                it.setToolTip(tr("There are none yet. Import a folder, or save an open project as one from the File menu."))
            self.cats.addItem(it)

        add(tr("All templates"), ALL)
        add(tr("Built-in templates"), BUILTIN, 14)
        add(tr("Custom templates"), CUSTOM, 14, any(t.custom for t in cards))
        line = QListWidgetItem()
        line.setFlags(Qt.NoItemFlags)
        line.setSizeHint(QSize(10, 13))
        self.cats.addItem(line)
        holder = QWidget()
        inside = QVBoxLayout(holder)
        inside.setContentsMargins(4, 0, 4, 0)
        inside.addWidget(self._line())
        self.cats.setItemWidget(line, holder)
        used = {c for t in cards for c in t.categories}
        for c in tpl.categories():
            if tpl.within(c["id"]) & used:
                add(tr(c["label"]), c["id"], 14 if c.get("parent") else 0)
        found = [i for i in range(self.cats.count()) if self.cats.item(i).data(Qt.UserRole) == chosen and self.cats.item(i).flags()]
        self.cats.setCurrentRow(found[0] if found else 0)
        # Wide enough for the longest name, with the room that the list's own edges take
        wide = max(self.cats.fontMetrics().horizontalAdvance(i.text()) + (i.data(INDENT) or 0) for i in map(self.cats.item, range(self.cats.count())))
        self.side.setFixedWidth(max(200, self.imports.sizeHint().width() + 28, wide + 48))
        high = sum(self.cats.sizeHintForRow(i) for i in range(self.cats.count()))
        self.cats.setMaximumHeight(high + 6)
        self.cats.blockSignals(False)
        self._name_tabs()
        self._filter()

    def category(self) -> str:
        it = self.cats.currentItem()
        return it.data(Qt.UserRole) if it else ALL

    def _name_tabs(self) -> None:
        cat = self.category()
        inside = cat not in (ALL, BUILTIN, CUSTOM) and any(c["id"] == cat for c in tpl.open_categories())  # else, all are of one kind
        self.tab_row.setVisible(inside)
        if inside:
            name = self.cats.currentItem().text()
            texts = (tr("All templates in “{category}”", category=name), tr("Built-ins only"), tr("Customs only"))
            for i, text in enumerate(texts):
                self.tabs.setTabText(i, text.replace("&", "&&"))
        else:
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(0)
            self.tabs.blockSignals(False)
            self._tab = 0

    def _category_changed(self, *_):
        def do() -> None:
            self._name_tabs()
            self._filter()
            self._settle()

        motion.change(self.shown.parentWidget(), do, lambda: self.shown.geometry().united(self.tab_row.geometry()))

    def _tab_changed(self, i: int) -> None:
        """The cards leave to one side, and the others come from the other."""
        step, self._tab = (1 if i > self._tab else -1), i
        motion.change(self.shown, lambda: (self._filter(), self._settle()), shift=70 * step, ground=self.colors.bg, long=motion.SWIPE)

    def _settle(self) -> None:
        self.area.verticalScrollBar().setValue(0)
        for _ in range(2):
            QApplication.sendPostedEvents(None, 76)  # LayoutRequest: the picture of the new state must be right
        self.layout().activate()

    def _filter(self, *_):
        cat, q, some = self.category(), self.search.text().lower().strip(), False
        here = tpl.within(cat)
        for c in self.grid.cards:
            t = c.template
            fits = {ALL: True, BUILTIN: not t.custom, CUSTOM: t.custom}.get(cat)
            if fits is None:
                fits = not here.isdisjoint(t.categories) and (self._tab == 0 or t.custom == (self._tab == 2))
            hay = f"{t.name} {name_of(t)} {t.description} {about(t)} {' '.join(t.tags)}".lower()
            on = fits and (not q or q in hay)
            some |= on
            c.setVisible(on)
        self.grid.flow.invalidate()
        self.none.setVisible(not some)
        self.area.setVisible(some)
        if q:
            self.none.setText(tr("No template matches your search."))
        elif self._tab == 2:
            self.none.setText(tr("None of your own templates is in this category yet. Right-click one to put it here."))
        else:
            self.none.setText(tr("No templates here."))

    # ── the user's own ──

    def menu(self, card: TiltCard) -> QMenu:
        t = card.template
        m = Menu(self)
        m.setAttribute(Qt.WA_DeleteOnClose)
        sub = m.addMenu(tr("Categories"))
        for c in tpl.open_categories():
            a = sub.addAction(tr(c["label"]).replace("&", "&&"))
            a.setCheckable(True)
            a.setChecked(c["id"] in t.categories)
            a.toggled.connect(lambda on, cid=c["id"]: self._put(t, cid, on))
        if t.custom:
            m.addSeparator()
            m.addAction(tr("Remove template…"), lambda: self._remove(card))
        return m

    def _put(self, t: tpl.Template, category: str, on: bool) -> None:
        now = set(t.categories) | {category} if on else set(t.categories) - {category}
        try:
            tpl.set_categories(t, [c["id"] for c in tpl.open_categories() if c["id"] in now])
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, tr("Categories"), str(e))
        self._fill_categories(self.category())

    def _into(self) -> list[str]:
        cat = self.category()
        return [cat] if any(c["id"] == cat for c in tpl.open_categories()) else []

    def _from_overleaf(self, found: Found) -> None:
        title = tr("Import an Overleaf template")
        archive = ""
        if found.missing:
            choice = self._incomplete(found, title)
            if choice is None:
                return
            archive = choice
        about = found.about or " · ".join(x for x in (found.author, found.license, "Overleaf") if x)
        try:
            with tempfile.TemporaryDirectory(prefix="opentex-", ignore_cleanup_errors=True) as tmp:
                if archive:
                    folder = import_zip(archive, tmp, "template").root
                else:
                    folder = Path(tmp) / "template"
                    folder.mkdir()
                    found.write(folder)
                t = import_folder(folder, self, title, found.name, self._into(), found.engine, about)
        except (OSError, ValueError, zipfile.BadZipFile) as e:
            QMessageBox.warning(self, title, str(e))
            return
        if t:
            self.imports.done()
            self.imported(t)

    def _incomplete(self, found: Found, title: str) -> str | None:
        """The template needs files that Overleaf only gives to those who log in. → its .zip, "" to go without, None for neither"""
        while True:
            box = QMessageBox(
                QMessageBox.Information, title, tr("“{name}” has more files than its page shows.", name=found.name), parent=self
            )
            names = ", ".join(found.missing[:6]) + (" …" if len(found.missing) > 6 else "")
            box.setInformativeText(
                tr("It also needs: {files}. Overleaf gives these only to those who log in: open the template there, choose “Open as Template”, "
                   "download the project’s source as a .zip, and choose that file here.", files=names)
            )  # fmt: skip
            b_zip = box.addButton(tr("Choose the .zip"), QMessageBox.AcceptRole)
            b_site = box.addButton(tr("Open Overleaf"), QMessageBox.ActionRole)
            b_alone = box.addButton(tr("Only the main file"), QMessageBox.ActionRole)
            box.addButton(QMessageBox.Cancel)
            box.setDefaultButton(b_zip)
            box.exec()
            if box.clickedButton() is b_site:
                QDesktopServices.openUrl(QUrl(found.url))
                continue
            if box.clickedButton() is b_alone:
                return ""
            if box.clickedButton() is not b_zip:
                return None
            file, _ = QFileDialog.getOpenFileName(self, title, str(Path.home()), "ZIP (*.zip)")
            if file:
                return file

    def _import(self) -> None:
        title = tr("Import a custom template")
        folder = QFileDialog.getExistingDirectory(self, title, str(Path.home()))
        if not folder:
            return
        t = import_folder(Path(folder), self, title, into=self._into())
        if t:
            self.imported(t)

    def imported(self, t: tpl.Template) -> None:
        card = self._add(t)
        self.search.clear()
        self._fill_categories(CUSTOM)
        self._select(card)
        QTimer.singleShot(0, lambda: self.area.ensureWidgetVisible(card))

    def _remove(self, card: TiltCard) -> None:
        t = card.template
        text = tr("Move the template “{name}” to the trash? Projects that were made from it stay as they are.", name=t.name)
        if QMessageBox.question(self, tr("Remove template"), text) != QMessageBox.Yes:
            return
        if not QFile.moveToTrash(str(t.folder)):
            QMessageBox.warning(self, tr("Remove template"), tr("The system trash is not available; the folder was left in place."))
            return
        self.grid.cards.remove(card)
        self.grid.flow.removeWidget(card)
        card.hide()
        card.deleteLater()
        if self.selected is t:
            self.selected = None
            self._select(self.card("article") or self.grid.cards[0])
        self._fill_categories(self.category())

    def was_named(self) -> bool:
        """Whether the name is more than what stood in the field"""
        return self.name.isModified() and bool(self.name.text().strip())

    def result_value(self) -> tuple[str, str]:
        return (self.name.text().strip() or tr("Untitled"), self.selected.id if self.selected else "blank")

    # ── macOS: no bar of the system's on top; the header moves the window ──

    def _bare(self) -> None:
        if self.bare:
            native.hide_bar(self)

    def showEvent(self, ev):  # noqa: N802
        super().showEvent(ev)
        self._bare()

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self._bare()

    def changeEvent(self, ev):  # noqa: N802
        super().changeEvent(ev)
        if getattr(self, "bare", False):
            QTimer.singleShot(0, self, self._bare)

    def mousePressEvent(self, ev):  # noqa: N802
        if self.bare and ev.button() == Qt.LeftButton and ev.position().y() < self.head.height():
            self.windowHandle().startSystemMove()
        else:
            super().mousePressEvent(ev)


def _plain(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;")
