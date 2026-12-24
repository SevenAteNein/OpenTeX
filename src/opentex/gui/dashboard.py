"""Start screen (your projects) and the template gallery."""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)  # fmt: skip

from opentex.core import templates as tpl
from opentex.core.i18n import ntr, tr
from opentex.core.project import Project, list_projects
from opentex.core.settings import Settings
from opentex.core.zipio import export_zip

from .theme import Colors
from .updates import UpdateNotice
from .widgets import FlowLayout, LogoLabel, ShortLabel, TiltCard, icon

CARD = QSize(176, 228)


def pdf_thumbnail(pdf: Path, box: QSize = CARD) -> QPixmap | None:
    """First page of a PDF, sized for a card (2x for sharp displays)."""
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


KINDS = {"typst": "Typst", "texmacs": "GNU TeXmacs"}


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


# ───────────────────────────── template gallery ─────────────────────────────


class NewProjectDialog(QDialog):
    """Choose a template: categories on the left, live previews on the right."""

    def __init__(self, colors: Colors, parent=None):
        super().__init__(parent)
        self.setObjectName("sheet")
        self.setWindowTitle(tr("New Project"))
        self.resize(1080, 720)
        self.colors = colors
        self.selected: tpl.Template | None = None

        # header
        logo = LogoLabel(colors.logo, 30)
        title = QLabel(tr("Choose a template"))
        title.setObjectName("h2")
        head = QHBoxLayout()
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
        side.setFixedWidth(200)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(10, 12, 10, 12)
        lab = QLabel(tr("CATEGORIES"))
        lab.setObjectName("sectionTitle")
        sl.addWidget(lab)
        self.cats = QListWidget()
        sl.addWidget(self.cats, 1)
        it = QListWidgetItem(tr("All templates"))
        it.setData(Qt.UserRole, "")
        self.cats.addItem(it)
        used = {t.category for t in tpl.list_templates()}
        for c in tpl.categories():
            if c["id"] in used:
                it = QListWidgetItem(tr(c["label"]))
                it.setData(Qt.UserRole, c["id"])
                self.cats.addItem(it)
        self.cats.currentRowChanged.connect(lambda _r: self._filter())

        # grid of previews
        self.grid = _Grid()
        for t in tpl.list_templates():
            card = TiltCard(template_pixmap(t), tr(t.name), t.engine, colors, CARD)
            card.template = t
            card.activated.connect(lambda c=card: self._select(c))
            self.grid.add(card)

        # footer: description, name, buttons
        self.desc = QLabel()
        self.desc.setObjectName("muted")
        self.desc.setWordWrap(True)
        self.name = QLineEdit(placeholderText=tr("Project name"))
        self.name.setFixedWidth(260)
        cancel = QPushButton(tr("Cancel"))
        cancel.clicked.connect(self.reject)
        self.create = QPushButton(tr("Create"))
        self.create.setObjectName("primary")
        self.create.setDefault(True)
        self.create.clicked.connect(self.accept)
        foot = QHBoxLayout()
        foot.setContentsMargins(24, 12, 24, 18)
        foot.addWidget(self.desc, 1)
        foot.addSpacing(16)
        foot.addWidget(self.name)
        foot.addWidget(cancel)
        foot.addWidget(self.create)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(side)
        body.addWidget(_scroll(self.grid), 1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addLayout(head)
        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background: {colors.border};")
        lay.addWidget(sep)
        lay.addLayout(body, 1)
        sep2 = QFrame()
        sep2.setFixedHeight(1)
        sep2.setStyleSheet(f"background: {colors.border};")
        lay.addWidget(sep2)
        lay.addLayout(foot)

        self.cats.setCurrentRow(0)
        first = next((c for c in self.grid.cards if c.template.id == "article"), self.grid.cards[0])
        self._select(first)

    def _select(self, card: TiltCard) -> None:
        if self.selected is card.template:  # second click: create
            self.accept()
            return
        for c in self.grid.cards:
            c.set_selected(c is card)
        t = card.template
        self.selected = t
        self.desc.setText(f"<b>{tr(t.name)}</b> · {t.engine}<br>{tr(t.description)}")
        if not self.name.isModified():
            self.name.setText(tr(t.name) if t.id != "blank" else tr("Untitled"))

    def _filter(self, *_):
        row = self.cats.currentRow()
        cat = self.cats.item(row).data(Qt.UserRole) if row >= 0 else ""
        q = self.search.text().lower().strip()
        for c in self.grid.cards:
            t = c.template
            hay = f"{t.name} {tr(t.name)} {t.description} {tr(t.description)} {' '.join(t.tags)}".lower()
            c.setVisible((not cat or t.category == cat) and (not q or q in hay))
        self.grid.flow.invalidate()

    def result_value(self) -> tuple[str, str]:
        return (self.name.text().strip() or tr("Untitled"), self.selected.id if self.selected else "blank")


# ───────────────────────────── dashboard ─────────────────────────────


class Dashboard(QWidget):
    open_project = Signal(str)
    new_project = Signal()
    import_zip = Signal()
    open_folder = Signal()

    def __init__(self, settings: Settings, colors: Colors, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.settings = settings
        self.colors = colors

        self.logo = LogoLabel(colors.logo, 40)
        self.tagline = ShortLabel(tr("Simple, but powerful typesetting, for all."))
        self.tagline.setObjectName("muted")
        self.search = QLineEdit(placeholderText=tr("Search projects"))
        self.search.setObjectName("search")
        self.search.setMaximumWidth(240)
        self.search.setMinimumWidth(96)
        self.search.textChanged.connect(self._filter)
        self.b_zip = QPushButton(tr("Import .zip…"))
        self.b_zip.clicked.connect(self.import_zip)
        self.b_open = QPushButton(tr("Open Folder…"))
        self.b_open.clicked.connect(self.open_folder)
        self.b_new = QPushButton(tr("New Project"))
        self.b_new.setObjectName("primary")
        self.b_new.clicked.connect(self.new_project)

        head = QHBoxLayout()
        brand = QVBoxLayout()
        brand.setSpacing(4)
        brand.addWidget(self.logo)
        brand.addWidget(self.tagline)
        head.addLayout(brand)
        head.addStretch(1)
        for w in (self.search, self.b_zip, self.b_open, self.b_new):
            head.addWidget(w, 3 if w is self.search else 0, Qt.AlignBottom)

        self.section = QLabel(tr("PROJECTS"))
        self.section.setObjectName("sectionTitle")
        self.grid = _Grid()
        self.empty = QLabel(tr("No projects yet. Create one from a template, open a folder of .tex files, or import an Overleaf .zip."))
        self.empty.setObjectName("muted")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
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
        lay.addWidget(self.empty)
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

    def refresh(self):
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
        self.empty.setVisible(not projects)
        self.section.setVisible(bool(projects))
        self.where.setText(tr("Projects folder: {projects_dir}", projects_dir=self.settings.projects_dir))
        self._filter(self.search.text())

    def _filter(self, text: str):
        t = text.lower().strip()
        for c in self.grid.cards:
            c.setVisible(not t or t in c.title.lower())
        self.grid.flow.invalidate()

    def _menu(self, root: Path, pos):
        m = QMenu(self)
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
            p.meta.name = name.strip()
            p.save_meta()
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
