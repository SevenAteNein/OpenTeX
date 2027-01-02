"""Help → “Report a problem”: what happened, and what helps to find it. All of it is shown before anything leaves the computer."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QTimer, QUrl, Signal, qVersion
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout

from opentex import APP_NAME
from opentex.core import report
from opentex.core.i18n import language, tr

from .dialogs import TextCheck


class ReportDialog(QDialog):
    _tools = Signal(object)

    def __init__(self, project=None, projects: str = "", parent=None, happened: str = ""):
        super().__init__(parent)
        self.project, self.projects = project, Path(projects) if projects else None
        self.found: dict[str, str] = {}
        self._own = False  # somebody has changed the details by hand
        self.setWindowTitle(tr("Report a problem"))
        self.resize(660, 700)
        name = QLabel(tr("Report a problem"))
        name.setObjectName("h2")
        about = QLabel(tr("Nothing is sent until you do it. The report then opens on GitHub, where you can send it with a GitHub account. <b>Everyone can read it there.</b>"))
        about.setWordWrap(True)
        about.setObjectName("muted")
        self.title = QLineEdit(placeholderText=tr("In a few words: what does not work?"))
        self.title.setAccessibleName(tr("Title"))
        self.title.setMaxLength(160)
        self.happened = QPlainTextEdit(happened)
        self.happened.setPlaceholderText(tr("What did you do, what happened, and what did you expect?"))
        self.happened.setObjectName("plain")
        self.happened.setAccessibleName(tr("What happened"))
        self.happened.setTabChangesFocus(True)
        self.happened.setFixedHeight(120)
        head = QLabel(tr("DETAILS THAT HELP"))
        head.setObjectName("sectionTitle")
        self.system = TextCheck(tr("This computer, and the programs that OpenTeX uses"), True)
        self.about = TextCheck(tr("How the open project is made, without names or text"), project is not None)
        self.about.setVisible(project is not None)
        self.errors = TextCheck(tr("The last errors that OpenTeX has written down"), True)
        self.errors.setVisible(bool(report.last_errors(1)))
        self.details = QPlainTextEdit()
        self.details.setObjectName("plain")
        self.details.setAccessibleName(tr("Details that help"))
        self.details.setTabChangesFocus(True)
        note = QLabel(tr("Folders, names, addresses, and keys are taken out. Read it through: you can change or delete anything."))
        note.setWordWrap(True)
        note.setObjectName("muted")
        self.b_save = QPushButton(tr("Save as a file…"))
        self.b_copy = QPushButton(tr("Copy"))
        self.b_close = QPushButton(tr("Close"))
        self.b_send = QPushButton(tr("Continue on GitHub"))
        self.b_send.setObjectName("primary")
        self.b_send.setDefault(True)
        for b, do in ((self.b_save, self.save), (self.b_copy, self.copy), (self.b_close, self.reject), (self.b_send, self.send)):
            b.clicked.connect(lambda _=False, do=do: do())
        row = QHBoxLayout()
        for b in (self.b_save, self.b_copy):
            row.addWidget(b)
        row.addStretch(1)
        for b in (self.b_close, self.b_send):
            row.addWidget(b)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(10)
        for w in (name, about, self.title, self.happened, head, self.system, self.about, self.errors, self.details, note):
            lay.addWidget(w, 1 if w is self.details else 0)
        lay.addLayout(row)
        for c in (self.system, self.about, self.errors):
            c.box.toggled.connect(self.fill)
        self.details.textChanged.connect(self._changed)
        self._tools.connect(self._has_tools, Qt.QueuedConnection)
        self.fill()
        threading.Thread(target=self._look, name="opentex-report", daemon=True).start()
        self.title.setFocus()

    def _look(self) -> None:
        try:
            self._tools.emit(report.tools())
        except RuntimeError:  # the window is gone
            pass

    def _has_tools(self, found: dict) -> None:
        self.found = found
        if not self._own:
            self.fill()

    def _changed(self) -> None:
        self._own = True

    def _screen(self) -> dict[str, str]:
        s = self.screen() if hasattr(self, "screen") else QGuiApplication.primaryScreen()
        size = f"{s.size().width()} × {s.size().height()}, scale {s.devicePixelRatio():g}" if s else ""
        return {"Qt": f"{qVersion()}, {QGuiApplication.platformName()}", "Screen": size, "Language": language()}

    def fill(self, *_):
        parts = []
        if self.system.isChecked():
            parts += [report.as_text("System", report.system(self._screen())), report.as_text("Programs", self.found or {"…": tr("looking…")})]
        if self.project is not None and self.about.isChecked():
            parts.append(report.as_text("Project", report.about_project(self.project)))
        if self.errors.isChecked() and (said := report.last_errors()):
            parts.append(f"### Errors\n```\n{said}\n```\n")
        self.details.setPlainText(report.scrub("\n".join(parts), self.project.root if self.project is not None else None, self.projects))
        self._own = False

    def text(self) -> str:
        said = self.happened.toPlainText().strip() or "…"
        return f"### What happened\n{said}\n\n{self.details.toPlainText().strip()}\n"

    def _say(self, button: QPushButton, text: str) -> None:
        was = button.text()
        button.setText(text)
        QTimer.singleShot(1600, button, lambda: button.setText(was))

    def copy(self) -> None:
        QGuiApplication.clipboard().setText(self.text())
        self._say(self.b_copy, tr("Copied"))

    def save(self) -> None:
        folder = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        f, _ = QFileDialog.getSaveFileName(self, tr("Save as a file…"), str(Path(folder) / "OpenTeX report.md"), "Markdown (*.md);;Text (*.txt)")
        if f:
            try:
                Path(f).write_text(f"# {self.title.text().strip() or 'OpenTeX'}\n\n{self.text()}", encoding="utf-8")
            except OSError as e:
                QMessageBox.warning(self, APP_NAME, tr("Could not save {name}: {error}", name=Path(f).name, error=e.strerror or e))

    def send(self) -> None:
        address, whole = report.address(self.title.text().strip(), self.text())
        if not whole:
            QGuiApplication.clipboard().setText(self.text())
        QDesktopServices.openUrl(QUrl.fromEncoded(address.encode("ascii")))
        if not whole:
            QMessageBox.information(self, tr("Report a problem"), tr("The report is too long for a link, so it was copied as well. Paste it into the text field on GitHub."))
