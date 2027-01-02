"""Start screen: your projects."""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)  # fmt: skip

from opentex.core import cloud
from opentex.core import templates as tpl
from opentex.core.i18n import ntr, tr
from opentex.core.project import Project, list_projects
from opentex.core.settings import Settings
from opentex.core.zipio import export_zip

from . import foldericon
from .theme import Colors
from .updates import UpdateNotice
from .widgets import FlowLayout, LogoLabel, Menu, ShortLabel, TiltCard, icon

CARD = QSize(176, 228)
NEW, FAMILIAR = "new", "familiar"  # to TeX altogether; only to OpenTeX


def pdf_thumbnail(pdf: Path, box: QSize = CARD) -> QPixmap | None:
    """First page of a PDF, sized for a card (2x for sharp displays)."""
    if cloud.away(pdf):
        return None
    try:
        from .pdfview import _Renderer

        r = _Renderer(pdf.read_bytes())
        w, h = r.page_size(0)
        img = r.render(0, min(box.width() / w, box.height() / h) * 2)
        pm = QPixmap.fromImage(img)
        pm.setDevicePixelRatio(2.0)
        return pm
    except Exception:  # noqa: BLE001 - missing or broken PDF
        return None


def template_pixmap(t: tpl.Template) -> QPixmap | None:
    data = t.preview_bytes()
    if not data:
        return None
    pm = QPixmap()
    if not pm.loadFromData(data, "PNG"):
        return None
    pm.setDevicePixelRatio(2.0)
    return pm


def ago(ts: float) -> str:
    d = time.time() - ts
    if d >= 86400:
        return ntr("{n} day ago", "{n} days ago", int(d // 86400))
    if d >= 3600:
        return ntr("{n} hour ago", "{n} hours ago", int(d // 3600))
    if d >= 60:
        return ntr("{n} minute ago", "{n} minutes ago", int(d // 60))
    return tr("just now")


def _scroll(inner: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidget(inner)
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.NoFrame)
    sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return sa


KINDS = {"typst": "Typst", "texmacs": "GNU TeXmacs", "context": "ConTeXt"}


class _Grid(QWidget):
    """A wrapping grid of cards inside a scroll area."""

    def __init__(self):
        super().__init__()
        self.flow = FlowLayout(self, spacing=14)
        self.flow.setContentsMargins(8, 8, 8, 24)
        self.cards: list[TiltCard] = []

    def clear(self) -> None:
        self.flow.clear()
        self.cards = []

    def add(self, card: TiltCard) -> None:
        self.flow.addWidget(card)
        self.cards.append(card)


# ───────────────────────────── dashboard ─────────────────────────────


class _Equal(QPushButton):
    """As wide and as high as the largest of its group, whatever the language and the font."""

    group: tuple[QPushButton, ...] = ()

    def sizeHint(self) -> QSize:  # noqa: N802
        size = super().sizeHint()
        for b in self.group:
            size = size.expandedTo(QPushButton.sizeHint(b))
        return size


class Welcome(QWidget):
    """In the middle of the empty page when OpenTeX starts for the first time"""

    chosen = Signal(str)  # how much somebody wants to be told: a level of the tour, or nothing

    def __init__(self, parent=None):
        super().__init__(parent)
        title = QLabel(tr("Welcome to {app_name}!", app_name="OpenTeX"))
        title.setObjectName("h1")
        text = QLabel(tr("Since this looks like your first time using the app, would you like a quick walkthrough of its affordances, and if so, how much would you like to be filled in?"))
        text.setObjectName("muted")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        for label in (title, text):
            label.setAlignment(Qt.AlignCenter)
            label.setWordWrap(True)
            lay.addWidget(label)
        lay.addSpacing(10)
        self.buttons = []
        for words, level in (
            (tr("I'm new to TeX altogether!"), NEW),
            (tr("I'm familiar with TeX, but not with OpenTeX."), FAMILIAR),
            (tr("I know what I'm doing!"), ""),
        ):
            b = QPushButton(words)
            b.setMinimumWidth(320)
            b.clicked.connect(lambda _=False, level=level: self.chosen.emit(level))
            lay.addWidget(b, 0, Qt.AlignHCenter)
            self.buttons.append(b)


class Dashboard(QWidget):
    welcomed = Signal(str)
    open_project = Signal(str)
    new_project = Signal()
    join_session = Signal()
    import_zip = Signal()
    open_folder = Signal()
    parse_file = Signal(str)  # a path, or nothing: then it is asked for

    def __init__(self, settings: Settings, colors: Colors, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.settings = settings
        self.colors = colors

        self.logo = LogoLabel(colors.logo, 40)
        self.tagline = ShortLabel(tr("Simple but powerful typesetting for all."))
        self.tagline.setObjectName("muted")
        self.search = QLineEdit(placeholderText=tr("Search projects"))
        self.search.setObjectName("search")
        self.search.setMaximumWidth(240)
        self.search.setMinimumWidth(96)
        self.search.textChanged.connect(self._filter)
        self.b_join = _Equal(tr("Join live session"))
        self.b_join.clicked.connect(self.join_session)
        self.b_zip = _Equal(tr("Import .zip"))
        self.b_zip.clicked.connect(self.import_zip)
        self.b_open = _Equal(tr("Open Folder"))
        self.b_open.clicked.connect(self.open_folder)
        self.b_parse = _Equal(tr("Parse a file"))
        self.b_parse.setToolTip(tr("Make a LaTeX project of a PDF, a Word file, or another document"))
        self.b_parse.clicked.connect(lambda: self.parse_file.emit(""))
        self.b_new = _Equal(tr("New Project"))
        self.b_new.setObjectName("primary")
        for b in (group := (self.b_join, self.b_zip, self.b_parse, self.b_open, self.b_new)):
            b.group = group
        self.b_new.clicked.connect(self.new_project)

        head = self.head = QHBoxLayout()
        brand = QVBoxLayout()
        brand.setSpacing(4)
        brand.addWidget(self.logo)
        brand.addWidget(self.tagline)
        head.addLayout(brand)
        head.setAlignment(brand, Qt.AlignBottom)  # logo and line stay together beside two rows of buttons
        head.addStretch(1)
        head.addWidget(self.search, 3, Qt.AlignBottom)
        self.ways = QGridLayout()
        self.ways.setSpacing(head.spacing() if head.spacing() > 0 else 12)
        head.addLayout(self.ways)
        self._rows = 0
        self._in_rows(1)

        self.section = QLabel(tr("PROJECTS"))
        self.section.setObjectName("sectionTitle")
        self.grid = _Grid()
        # In the middle of the whole page, so in no layout.
        self.empty = QLabel(tr("No projects yet.") + "\n" + tr("Create one from a template, open a folder of .tex files, import an Overleaf .zip, or parse a PDF or Word file."), self)
        self.empty.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.empty.setObjectName("muted")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
        self.welcome = Welcome(self)
        self.welcome.chosen.connect(self._welcomed)
        self.where = ShortLabel()
        self.where.setObjectName("muted")
        self.where.setTextInteractionFlags(Qt.TextSelectableByMouse)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 26, 32, 14)
        lay.setSpacing(12)
        lay.addLayout(head)
        lay.addSpacing(10)
        lay.addWidget(self.section)
        lay.addWidget(_scroll(self.grid), 1)
        self.updates = UpdateNotice()
        foot = QHBoxLayout()
        foot.setSpacing(24)
        foot.addWidget(self.where, 1, Qt.AlignBottom)
        foot.addWidget(self.updates, 0, Qt.AlignBottom)
        lay.addLayout(foot)
        self.refresh()

    def apply_colors(self, colors: Colors) -> None:
        self.colors = colors
        self.logo.set_color(colors.logo)
        for a in self.search.actions():
            self.search.removeAction(a)
        self.refresh()

    def projects(self) -> list[Project]:
        seen: set[Path] = set()
        out: list[Project] = []
        for p in list_projects(self.settings.projects_dir):
            seen.add(p.root)
            out.append(p)
        for r in self.settings.recent_projects:
            rp = Path(r)
            if rp.is_dir() and rp.resolve() not in seen:
                try:
                    out.append(Project(rp))
                    seen.add(rp.resolve())
                except OSError:
                    pass
        out.sort(key=lambda p: p.meta.updated, reverse=True)
        return out

    def _in_rows(self, rows: int) -> None:
        """The buttons in one row, or in two where that has no room: the last one is always at the end."""
        if rows == self._rows:
            return
        self._rows = rows
        for i, b in enumerate(self.b_new.group):
            self.ways.addWidget(b, *((0, i) if rows == 1 else divmod(i + 1, 3)), Qt.AlignBottom)
        # Otherwise they say for a moment that they need the width they had before, and the window grows to it.
        self.head.invalidate()
        self.layout() and self.layout().invalidate()

    def _spared(self) -> int:
        """How much narrower two rows (two and three) are than one"""
        return 2 * (self.b_new.sizeHint().width() + self.ways.spacing())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        s = super().minimumSizeHint()
        return QSize(s.width() - self._spared(), s.height()) if self._rows == 1 else s

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        m = self.layout().contentsMargins()
        needs = self.head.minimumSize().width() + m.left() + m.right() + (self._spared() if self._rows == 2 else 0)
        self._in_rows(1 if self.width() >= needs else 2)
        self._centre()

    def _centre(self) -> None:
        width = max(0, self.width() - 64)
        box = QRect(0, 0, width, max(self.empty.heightForWidth(width), 0))
        box.moveCenter(self.rect().center())
        self.empty.setGeometry(box)
        width = min(560, width)
        box = QRect(0, 0, width, max(self.welcome.heightForWidth(width), self.welcome.minimumSizeHint().height()))
        box.moveCenter(self.rect().center())
        self.welcome.setGeometry(box)

    def _welcomed(self, level: str) -> None:
        self.settings.welcomed = True
        self.settings.save()
        self.refresh()
        self.welcomed.emit(level)

    def refresh(self):
        foldericon.dress(self.settings)
        if not self.search.actions():
            self.search.addAction(icon("search", self.colors.muted), QLineEdit.LeadingPosition)
        self.grid.clear()
        projects = self.projects()
        for p in projects:
            t = tpl.get_template(p.meta.template or "")
            pm = pdf_thumbnail(p.pdf_path()) if p.pdf_path().is_file() else (template_pixmap(t) if t else None)
            card = TiltCard(pm, p.name, f"{KINDS.get(p.meta.format, p.meta.engine)} · {ago(p.meta.updated)}", self.colors, CARD)
            card.root = str(p.root)
            card.setToolTip(str(p.root))
            card.activated.connect(lambda r=str(p.root): self.open_project.emit(r))
            card.context_requested.connect(lambda pos, r=p.root: self._menu(r, pos))
            self.grid.add(card)
        first = not self.settings.welcomed and not projects
        self.empty.setVisible(not projects and not first)
        self.empty.raise_()
        self.welcome.setVisible(first)
        self.welcome.raise_()
        self._centre()
        self.section.setVisible(bool(projects))
        self.where.setText(tr("Projects folder: {projects_dir}", projects_dir=self.settings.projects_dir))
        self._filter(self.search.text())

    def _filter(self, text: str):
        t = text.lower().strip()
        for c in self.grid.cards:
            c.setVisible(not t or t in c.title.lower())
        self.grid.flow.invalidate()

    def _menu(self, root: Path, pos):
        m = Menu(self)
        m.addAction(tr("Open"), lambda: self.open_project.emit(str(root)))
        m.addAction(tr("Rename…"), lambda: self._rename(root))
        m.addAction(tr("Export .zip…"), lambda: self._export(root))
        m.addAction(tr("Show in File Manager"), lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(root))))
        m.addSeparator()
        m.addAction(tr("Move to Trash"), lambda: self._trash(root))
        m.exec(pos)

    def _rename(self, root: Path):
        p = Project(root)
        name, ok = QInputDialog.getText(self, tr("Rename project"), tr("Name:"), text=p.name)
        if ok and name.strip():
            p.rename(name)
            self.refresh()

    def _export(self, root: Path):
        p = Project(root)
        dest, _ = QFileDialog.getSaveFileName(self, tr("Export project"), str(Path.home() / f"{p.name}.zip"), tr("Zip archive (*.zip)"))
        if dest:
            export_zip(p, dest)

    def _trash(self, root: Path):
        from PySide6.QtCore import QFile

        if (
            QMessageBox.question(self, tr("Move to Trash"), tr("Move the project folder “{name}” to the trash?", name=root.name))
            != QMessageBox.Yes
        ):
            return
        if not QFile.moveToTrash(str(root)):
            QMessageBox.warning(self, tr("Move to Trash"), tr("The system trash is not available; the folder was left in place."))
        if str(root) in self.settings.recent_projects:
            self.settings.recent_projects.remove(str(root))
            self.settings.save()
        self.refresh()
