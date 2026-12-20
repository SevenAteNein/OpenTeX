"""Start screen: local projects, new project from a template, import."""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from opentex.core import templates as tpl
from opentex.core.project import Project, list_projects
from opentex.core.settings import Settings
from opentex.core.zipio import export_zip

THUMB = QSize(180, 232)


def tile(colors: list[str], letter: str, size: QSize = THUMB) -> QPixmap:
    pm = QPixmap(size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(0, 0, size.width(), size.height())
    cs = colors or ["#94a3b8", "#475569"]
    g.setColorAt(0, QColor(cs[0]))
    g.setColorAt(1, QColor(cs[-1]))
    p.setBrush(g)
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(0, 0, size.width(), size.height(), 12, 12)
    f = QFont()
    f.setPointSize(int(size.height() * 0.28))
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor(255, 255, 255, 220))
    p.drawText(pm.rect(), Qt.AlignCenter, letter[:1].upper())
    p.end()
    return pm


def pdf_thumbnail(pdf: Path) -> QPixmap | None:
    try:
        from .pdfview import _Renderer

        r = _Renderer(pdf.read_bytes())
        w, h = r.page_size(0)
        img = r.render(0, min(THUMB.width() / w, THUMB.height() / h) * 2)
        return QPixmap.fromImage(img).scaled(THUMB, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    except Exception:  # noqa: BLE001 - missing or broken PDF
        return None


def ago(ts: float) -> str:
    d = time.time() - ts
    for unit, sec in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if d >= sec:
            n = int(d // sec)
            return f"{n} {unit}{'s' if n > 1 else ''} ago"
    return "just now"


class NewProjectDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("New project")
        self.resize(900, 560)
        self.cats = QListWidget()
        self.cats.setMaximumWidth(170)
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setIconSize(QSize(96, 124))
        self.list.setGridSize(QSize(140, 176))
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Static)
        self.list.setWordWrap(True)
        self.info = QTextBrowser()
        self.info.setMaximumWidth(260)
        self.name = QLineEdit(placeholderText="Project name")

        self.cats.addItem(QListWidgetItem("All templates"))
        self.cats.item(0).setData(Qt.UserRole, "")
        used = {t.category for t in tpl.list_templates()}
        for c in tpl.categories():
            if c["id"] in used:
                it = QListWidgetItem(c["label"])
                it.setData(Qt.UserRole, c["id"])
                self.cats.addItem(it)
        for t in tpl.list_templates():
            it = QListWidgetItem(QIcon(tile(t.colors, t.name, QSize(96, 124))), t.name)
            it.setData(Qt.UserRole, t.id)
            self.list.addItem(it)
        self.cats.currentRowChanged.connect(self._filter)
        self.list.currentItemChanged.connect(self._show)
        self.list.itemDoubleClicked.connect(lambda _: self.accept())

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Create")
        buttons.button(QDialogButtonBox.Ok).setObjectName("primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        right = QVBoxLayout()
        right.addWidget(self.info, 1)
        form = QFormLayout()
        form.addRow("Name", self.name)
        right.addLayout(form)
        row = QHBoxLayout()
        row.addWidget(self.cats)
        row.addWidget(self.list, 1)
        row.addLayout(right)
        lay = QVBoxLayout(self)
        lay.addLayout(row, 1)
        lay.addWidget(buttons)
        self.cats.setCurrentRow(0)
        self.list.setCurrentRow(1 if self.list.count() > 1 else 0)

    def _filter(self, row: int):
        cat = self.cats.item(row).data(Qt.UserRole) if row >= 0 else ""
        for i in range(self.list.count()):
            it = self.list.item(i)
            t = tpl.get_template(it.data(Qt.UserRole))
            it.setHidden(bool(cat) and t is not None and t.category != cat)

    def _show(self, it: QListWidgetItem | None):
        if not it:
            return
        t = tpl.get_template(it.data(Qt.UserRole))
        if not t:
            return
        files = "".join(f"<li><code>{f}</code></li>" for f in t.files)
        self.info.setHtml(
            f"<h3>{t.name}</h3><p>{t.description}</p><p><b>Engine:</b> {t.engine}<br><b>Tags:</b> {', '.join(t.tags)}</p><p><b>Files</b></p><ul>{files}</ul>"
        )
        if not self.name.isModified():
            self.name.setText(t.name if t.id != "blank" else "Untitled")

    def result_value(self) -> tuple[str, str]:
        it = self.list.currentItem()
        return (self.name.text().strip() or "Untitled", it.data(Qt.UserRole) if it else "blank")


class Dashboard(QWidget):
    open_project = Signal(str)
    new_project = Signal()
    import_zip = Signal()
    open_folder = Signal()

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        title = QLabel("OpenTeX")
        title.setObjectName("h1")
        sub = QLabel("Your LaTeX projects, on your computer.")
        sub.setObjectName("muted")
        self.search = QLineEdit(placeholderText="Search projects…")
        self.search.textChanged.connect(self._filter)
        self.search.setMaximumWidth(320)
        bnew = QPushButton("New project")
        bnew.setObjectName("primary")
        bnew.clicked.connect(self.new_project)
        bopen = QPushButton("Open folder…")
        bopen.clicked.connect(self.open_folder)
        bzip = QPushButton("Import .zip…")
        bzip.clicked.connect(self.import_zip)
        self.where = QLabel()
        self.where.setObjectName("muted")
        self.where.setTextInteractionFlags(Qt.TextSelectableByMouse)

        head = QHBoxLayout()
        col = QVBoxLayout()
        col.addWidget(title)
        col.addWidget(sub)
        head.addLayout(col)
        head.addStretch(1)
        head.addWidget(self.search)
        head.addWidget(bzip)
        head.addWidget(bopen)
        head.addWidget(bnew)

        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setIconSize(THUMB)
        self.grid.setGridSize(QSize(THUMB.width() + 40, THUMB.height() + 70))
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setMovement(QListWidget.Static)
        self.grid.setWordWrap(True)
        self.grid.setSpacing(8)
        self.grid.itemActivated.connect(lambda it: self.open_project.emit(it.data(Qt.UserRole)))
        self.grid.itemDoubleClicked.connect(lambda it: self.open_project.emit(it.data(Qt.UserRole)))
        self.grid.setContextMenuPolicy(Qt.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._menu)
        self.empty = QLabel("No projects yet. Create one from a template, open a folder of .tex files, or import an Overleaf .zip.")
        self.empty.setObjectName("muted")
        self.empty.setAlignment(Qt.AlignCenter)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 22, 28, 16)
        lay.setSpacing(14)
        lay.addLayout(head)
        lay.addWidget(self.grid, 1)
        lay.addWidget(self.empty)
        lay.addWidget(self.where)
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
        self.grid.clear()
        projects = self.projects()
        for p in projects:
            t = tpl.get_template(p.meta.template or "")
            pm = pdf_thumbnail(p.pdf_path()) if p.pdf_path().is_file() else None
            icon = QIcon(pm or tile(t.colors if t else [], p.name))
            it = QListWidgetItem(icon, f"{p.name}\n{p.meta.engine} · {ago(p.meta.updated)}")
            it.setData(Qt.UserRole, str(p.root))
            it.setToolTip(str(p.root))
            self.grid.addItem(it)
        self.empty.setVisible(not projects)
        self.where.setText(f"Projects folder: {self.settings.projects_dir}")
        self._filter(self.search.text())

    def _filter(self, text: str):
        t = text.lower().strip()
        for i in range(self.grid.count()):
            it = self.grid.item(i)
            it.setHidden(bool(t) and t not in it.text().lower())

    def _menu(self, pos):
        it = self.grid.itemAt(pos)
        if not it:
            return
        root = Path(it.data(Qt.UserRole))
        m = QMenu(self)
        m.addAction("Open", lambda: self.open_project.emit(str(root)))
        m.addAction("Rename…", lambda: self._rename(root))
        m.addAction("Export .zip…", lambda: self._export(root))
        m.addAction("Show in file manager", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(root))))
        m.addSeparator()
        m.addAction("Move to trash", lambda: self._trash(root))
        m.exec(self.grid.viewport().mapToGlobal(pos))

    def _rename(self, root: Path):
        p = Project(root)
        name, ok = QInputDialog.getText(self, "Rename project", "Name:", text=p.name)
        if ok and name.strip():
            p.meta.name = name.strip()
            p.save_meta()
            self.refresh()

    def _export(self, root: Path):
        p = Project(root)
        dest, _ = QFileDialog.getSaveFileName(self, "Export project", str(Path.home() / f"{p.name}.zip"), "Zip archive (*.zip)")
        if dest:
            export_zip(p, dest)

    def _trash(self, root: Path):
        from PySide6.QtCore import QFile

        if QMessageBox.question(self, "Move to trash", f"Move the project folder “{root.name}” to the trash?") != QMessageBox.Yes:
            return
        if not QFile.moveToTrash(str(root)):
            QMessageBox.warning(self, "Move to trash", "The system trash is not available; the folder was left in place.")
        if str(root) in self.settings.recent_projects:
            self.settings.recent_projects.remove(str(root))
            self.settings.save()
        self.refresh()
