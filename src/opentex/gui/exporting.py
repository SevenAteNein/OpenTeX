"""Exporting: the menu of formats, where to, and the work itself in a thread of its own."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QListWidgetItem, QMessageBox, QVBoxLayout, QWidget

from opentex import APP_NAME
from opentex.core.exports import FORMATS, SUFFIXES, Exported, compiled, export
from opentex.core.i18n import N, tr
from opentex.core.project import Project
from opentex.core.translate import TranslateError
from opentex.core.zipio import ARCHIVES, export_archive

from .popover import Popover
from .theme import Colors, display_family
from .undo import PointedList
from .widgets import FadeLine

NAMES = {
    "pdf": N("PDF"),
    "svg": N("SVG (images)"),
    "epub": N("EPUB e-book"),
    "odt": N("ODT (LibreOffice)"),
    "docx": N("DOCX (Word)"),
    "pptx": N("PPTX (PowerPoint)"),
    "html": N("HTML (HTML5)"),
    "xhtml": N("XHTML"),
    "xml": N("XML (JATS)"),
    "yaml": N("YAML"),
    "mathml": N("MathML of the formulas"),
    "asciimath": N("ASCIIMath of the formulas"),
    "opendocument": N("OpenDocument (.fodt)"),
    "docbook": N("DocBook"),
    "tei": N("TEI"),
}
assert tuple(NAMES) == FORMATS
PACKED = {"zip": "ZIP", "tar": "TAR", "tar.gz": "TAR.GZ (gzip)", "tar.bz2": "TAR.BZ2 (bzip2)", "tar.xz": "TAR.XZ (xz)"}  # the project itself
assert tuple(PACKED) == tuple(ARCHIVES)
FORMULAS = ("mathml", "asciimath")  # those of FORMATS that leave out everything but formulas


class _Column(PointedList):
    """One of the lists that stand side by side: only one of them has a lit entry."""

    def __init__(self, entries: dict[str, str], name: str, colours: Colors):
        super().__init__()
        self.columns: list[_Column] = [self]  # from left to right
        self.setAccessibleName(name)
        self.setStyleSheet(
            "QListWidget { background: transparent; border: none; outline: none; font-size: 12px; }"
            f"QListWidget::item {{ padding: 5px 12px; border-radius: 6px; color: {colours.text}; }}"
            f"QListWidget::item:selected {{ background: {colours.pressed}; color: {colours.text}; }}"
        )
        for key, text in entries.items():
            it = QListWidgetItem(text)
            it.setData(Qt.UserRole, key)
            self.addItem(it)
        self.ensurePolished()
        self.setFixedSize(QSize(max(170, self.sizeHintForColumn(0) + 8), self.sizeHintForRow(0) * self.count() + 2))
        self.currentRowChanged.connect(self._lit)

    def _lit(self, row: int) -> None:
        if row >= 0:
            for other in self.columns:
                if other is not self:
                    other.clearSelection()
                    other.setCurrentRow(-1)
            self.setFocus()

    def keyPressEvent(self, ev):  # noqa: N802
        if ev.key() in (Qt.Key_Left, Qt.Key_Right):
            to = self.columns.index(self) + (1 if ev.key() == Qt.Key_Right else -1)
            if 0 <= to < len(self.columns):
                self.columns[to].setCurrentRow(min(max(self.currentRow(), 0), self.columns[to].count() - 1))
        else:
            super().keyPressEvent(ev)


class ExportPopover(Popover):
    """Under the export button: what the document can become."""

    chosen = Signal(str)  # one of FORMATS or ARCHIVES

    def __init__(self, colours: Colors, parent: QWidget | None = None):
        super().__init__(colours, parent)
        c = colours
        self.title = QLabel(tr("Export as") + "…")
        self.title.setStyleSheet(f"color: {c.text}; font-family: '{display_family()}'; font-size: 14px;")
        self.title.setAlignment(Qt.AlignCenter)
        self.list = _Column({k: tr(n) for k, n in NAMES.items() if k not in FORMULAS}, tr("DOCUMENTATION"), c)
        self.packed = _Column(PACKED, tr("ARCHIVAL FORMATS"), c)
        self.formulas = _Column({k: tr(NAMES[k]) for k in FORMULAS}, tr("FORMULAIC TRANSLATIONS"), c)
        self.note = QLabel(tr("These will only produce exports of formulæ without any plain-text, given the constraints of each respective format."))
        self.note.setWordWrap(True)
        self.note.setStyleSheet(f"color: {c.muted}; font-size: 10px; padding: 4px 12px 0 12px;")
        in_order = [self.list, self.packed, self.formulas]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, self.ARROW + 14, 12, 12)
        lay.setSpacing(10)
        lay.addWidget(self.title)
        lay.addWidget(FadeLine(c.muted))
        columns = QHBoxLayout()
        columns.setSpacing(8)
        for each in in_order:
            each.columns = in_order
            head = QLabel(each.accessibleName())
            head.setStyleSheet(f"color: {c.muted}; font-size: 10px; font-weight: 600; letter-spacing: 1px; padding: 0 11px 0 12px;")
            col = QVBoxLayout()
            col.setSpacing(4)
            col.addWidget(head)
            col.addWidget(each)
            if each is self.formulas:
                self.note.setFixedWidth(max(each.width(), head.sizeHint().width()))
                col.addWidget(self.note)
            col.addStretch(1)
            columns.addLayout(col)
            each.activated.connect(self._choose)
        lay.addLayout(columns)
        self.setFocusProxy(self.list)

    def _choose(self, index) -> None:
        self.close()
        self.chosen.emit(index.data(Qt.UserRole))

    def show_below(self, button: QWidget) -> None:
        super().show_below(button)
        self.list.setFocus()


class Exporter(QObject):
    _done = Signal(object, str)  # Exported or TranslateError, and what it was to be

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.busy = False
        self._done.connect(self._finished)

    def ask(self, fmt: str) -> None:
        ws = self.window.workspace
        if not ws or self.busy:
            return
        ws.save_all(compile_after=False, wait=True)
        try:
            if fmt in ("pdf", "svg"):
                compiled(ws.project)  # rather now than after a name was thought of
        except TranslateError as e:
            QMessageBox.information(self.window, APP_NAME, str(e))
            return
        ending, said = (fmt, PACKED[fmt]) if fmt in PACKED else (SUFFIXES[fmt], tr(NAMES[fmt]))
        name = str(Path.home() / f"{ws.project.name}.{ending}")
        dest, _ = QFileDialog.getSaveFileName(self.window, tr("Export project") if fmt in PACKED else tr("Export document"), name, f"{said} (*.{ending})")
        if dest:
            self.start(ws.project, Path(dest if dest.lower().endswith("." + ending) else f"{dest}.{ending}"), fmt)

    def start(self, project: Project, dest: Path, fmt: str) -> None:
        self.busy = True
        self.window.flash(tr("Exporting {name}…", name=dest.name), 60000)
        threading.Thread(target=self._work, args=(project, dest, fmt), name="opentex-export", daemon=True).start()

    def _work(self, project: Project, dest: Path, fmt: str) -> None:
        try:
            result = Exported(export_archive(project, dest, fmt)) if fmt in PACKED else export(project, dest, fmt)
        except TranslateError as e:
            result = e
        except Exception as e:  # noqa: BLE001
            result = TranslateError(str(e) or type(e).__name__)
        try:
            self._done.emit(result, dest.name)
        except RuntimeError:  # the window was closed meanwhile
            pass

    def _finished(self, result: Exported | TranslateError, name: str) -> None:
        self.busy = False
        if isinstance(result, TranslateError):
            self.window.flash("", 1)
            QMessageBox.warning(self.window, APP_NAME, tr("Could not export {name}:\n{error}", name=name, error=result))
        elif result.lost:
            lost = f" {tr('and')} ".join(result.lost)
            self.window.flash(tr("Exported to {dest}, without {lost}: please look through it.", dest=result.path, lost=lost), 30000)
        else:
            self.window.flash(tr("Exported to {dest}", dest=result.path), 8000)
