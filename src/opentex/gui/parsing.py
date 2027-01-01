"""“Parse a file”: choosing it, what goes on meanwhile, and what is to be looked at afterwards."""

from __future__ import annotations

import html
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton, QVBoxLayout, QWidget

from opentex import APP_NAME
from opentex.core.i18n import tr
from opentex.core.parse import SUFFIXES, Parsed, ParseError, parse

from . import sheet
from .theme import Colors


class _Gone(Exception):
    """Somebody has cancelled."""


class Parser(QObject):
    done = Signal(object)  # the Parsed
    _step = Signal(str, float)
    _over = Signal(object)

    def __init__(self, window: QWidget, colours: Colors, projects_dir: str):
        super().__init__(window)
        self.window, self.colours, self.projects = window, colours, projects_dir
        self._stop = False
        self.box: QDialog | None = None
        self._step.connect(self._show, Qt.QueuedConnection)
        self._over.connect(self._end, Qt.QueuedConnection)

    def ask(self) -> None:
        known = " ".join(f"*{s}" for s in SUFFIXES)
        f, _ = QFileDialog.getOpenFileName(
            self.window, tr("Parse a file"), str(Path.home()),
            f"{tr('Documents')} ({known});;PDF (*.pdf);;Word (*.docx *.doc *.docm *.dotx *.dot);;OpenDocument (*.odt *.ott *.fodt);;{tr('All files')} (*)",
        )  # fmt: skip
        if f:
            self.run(Path(f))

    def run(self, file: Path) -> None:
        box = self.box = QDialog(self.window)
        box.setWindowTitle(tr("Parse a file"))
        box.setObjectName("parsing")
        title = QLabel(tr("Reading {name}", name=file.name))
        title.setObjectName("h2")
        title.setWordWrap(True)
        self.what = QLabel(" ")
        self.what.setObjectName("muted")
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        stop = QPushButton(tr("Cancel"))
        stop.clicked.connect(box.reject)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(stop)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(24, 20, 24, 16)
        lay.setSpacing(12)
        for w in (title, self.what, self.bar):
            lay.addWidget(w)
        lay.addLayout(row)
        box.resize(460, box.sizeHint().height())
        self._stop, self.result = False, None
        threading.Thread(target=self._work, args=(file,), name="opentex-parse", daemon=True).start()
        sheet.run(box, self.window, self.colours.border)
        self.box = None
        if self.result is None:
            self._stop = True  # it ends at its next step, and takes along what it has made
        elif isinstance(self.result, Parsed):
            self.done.emit(self.result)
        else:
            QMessageBox.warning(self.window, APP_NAME, tr("Could not parse {name}:\n{error}", name=file.name, error=self.result))

    def _work(self, file: Path) -> None:
        def seen(what: str, share: float) -> None:
            if self._stop:
                raise _Gone
            self._say(what, share)

        try:
            out: object = parse(file, self.projects, seen)
        except _Gone:
            return
        except ParseError as e:
            out = str(e)
        except Exception as e:  # noqa: BLE001 - a strange file must not take the app along
            out = f"{type(e).__name__}: {e}"
        try:
            self._over.emit(out)
        except RuntimeError:  # the window is gone
            pass

    def _say(self, what: str, share: float) -> None:
        try:
            self._step.emit(what, share)
        except RuntimeError:
            raise _Gone from None

    def _show(self, what: str, share: float) -> None:
        if self.box:
            self.what.setText(what or " ")
            self.bar.setValue(round(1000 * share))

    def _end(self, out: object) -> None:
        if self.box and not self._stop:
            self.result = out
            self.box.accept()


def report(window: QWidget, made: Parsed) -> None:
    """What could not be read for certain"""
    if not made.notes:
        return
    items = "".join(f"<li>{html.escape(n)}</li>" for n in made.notes[:12])
    box = QMessageBox(QMessageBox.Information, APP_NAME, tr("The file is a LaTeX project now. Please look at this:"), QMessageBox.Ok, window)
    box.setInformativeText(f"<ul style='margin-left:-20px'>{items}</ul>")
    box.exec()
