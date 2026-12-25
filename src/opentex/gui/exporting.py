"""Exporting: the menu of formats, where to, and the work itself in a thread of its own."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtWidgets import QFileDialog, QLabel, QListWidgetItem, QMessageBox, QVBoxLayout, QWidget

from opentex import APP_NAME
from opentex.core.exports import FORMATS, Exported, compiled, export
from opentex.core.i18n import N, tr
from opentex.core.project import Project
from opentex.core.translate import TranslateError

from .popover import Popover
from .theme import Colors, display_family
from .undo import PointedList
from .widgets import FadeLine

NAMES = {
    "pdf": N("PDF"),
    "svg": N("SVG pictures of the pages"),
    "epub": N("EPUB e-book"),
    "odt": N("ODT (LibreOffice)"),
    "docx": N("DOCX (Word)"),
    "pptx": N("PPTX (PowerPoint)"),
}
assert tuple(NAMES) == FORMATS
ZIP = "zip"  # the project itself


class ExportPopover(Popover):
    """Under the export button: what the document can become."""

    chosen = Signal(str)  # one of FORMATS, or ZIP

    def __init__(self, colours: Colors, parent: QWidget | None = None):
        super().__init__(colours, parent)
        c = colours
        self.title = QLabel(tr("Export as") + "…")
        self.title.setStyleSheet(f"color: {c.text}; font-family: '{display_family()}'; font-size: 14px;")
        self.title.setAlignment(Qt.AlignCenter)
        self.list = PointedList()
        self.list.setAccessibleName(tr("Export as"))
        self.list.setStyleSheet(
            "QListWidget { background: transparent; border: none; outline: none; font-size: 12px; }"
            f"QListWidget::item {{ padding: 5px 12px; border-radius: 6px; color: {c.text}; }}"
            f"QListWidget::item:selected {{ background: {c.pressed}; color: {c.text}; }}"
        )
        for key, name in ((*NAMES.items(), (ZIP, N("The project as .zip")))):
            it = QListWidgetItem(tr(name))
            it.setData(Qt.UserRole, key)
            self.list.addItem(it)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, self.ARROW + 14, 12, 12)
        lay.setSpacing(10)
        lay.addWidget(self.title)
        lay.addWidget(FadeLine(c.muted))
        lay.addWidget(self.list)
        rows = self.list.count()
        self.list.ensurePolished()
        self.list.setFixedSize(QSize(max(220, self.list.sizeHintForColumn(0) + 8), self.list.sizeHintForRow(0) * rows + 2))
        self.list.activated.connect(self._choose)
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
        name = str(Path.home() / f"{ws.project.name}.{fmt}")
        dest, _ = QFileDialog.getSaveFileName(self.window, tr("Export document"), name, f"{tr(NAMES[fmt])} (*.{fmt})")
        if dest:
            self.start(ws.project, Path(dest if dest.lower().endswith("." + fmt) else f"{dest}.{fmt}"), fmt)

    def start(self, project: Project, dest: Path, fmt: str) -> None:
        self.busy = True
        self.window.flash(tr("Exporting {name}…", name=dest.name), 60000)
        threading.Thread(target=self._work, args=(project, dest, fmt), name="opentex-export", daemon=True).start()

    def _work(self, project: Project, dest: Path, fmt: str) -> None:
        try:
            result = export(project, dest, fmt)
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
