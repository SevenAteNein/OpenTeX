"""“Parse a file”: choosing it, what goes on meanwhile, and what is to be looked at afterwards."""

from __future__ import annotations

import html
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton, QVBoxLayout, QWidget

from opentex import APP_NAME
from opentex.core import ocr
from opentex.core.i18n import language, ntr, tr
from opentex.core.parse import SUFFIXES, NeedsOcr, Parsed, ParseError, parse

from . import sheet
from .theme import Colors
from .widgets import Dropdown


class _Gone(Exception):
    """Somebody has cancelled."""


class OcrDialog(QDialog):
    """In which language scanned pages are. `languages` is the answer: empty if they are to be left out"""

    def __init__(self, name: str, pages: int, total: int, parent=None):
        super().__init__(parent)
        self.languages: list[str] = []
        self.setWindowTitle(tr("Recognize the text"))
        title = QLabel(tr("Recognize the text"))
        title.setObjectName("h2")
        said = tr("“{name}” is a scan: its pages are pictures.", name=name) if pages == total else ntr("{n} page of “{name}” is only a picture.", "{n} pages of “{name}” are only pictures.", pages, name=name)
        about = QLabel(said + " " + tr("OpenTeX can read the text in them, on this computer. In which language is it?"))
        about.setWordWrap(True)
        own = ocr.OF_LOCALE.get(language().split("_")[0], "eng")
        names = sorted(ocr.LANGUAGES, key=lambda x: (x not in (own, "eng"), x == "eng" and own != "eng", ocr.LANGUAGES[x][0].lower()))
        self.first, self.second = Dropdown(), Dropdown()
        self.first.setAccessibleName(tr("Language"))
        self.second.setAccessibleName(tr("Another language in it"))
        self.second.addItem(tr("No other language"), "")
        for x in names:
            for box in (self.first, self.second):
                box.addItem(ocr.LANGUAGES[x][0], x)
        self.second.setCurrentIndex(max(0, self.second.findData("eng")) if own != "eng" else 0)
        self.note = QLabel()
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        go = QPushButton(tr("Recognize"))
        go.setObjectName("primary")
        go.setDefault(True)
        go.clicked.connect(self._go)
        skip = QPushButton(tr("Leave these pages out"))
        skip.setVisible(pages < total)
        skip.clicked.connect(self.accept)
        stop = QPushButton(tr("Cancel"))
        stop.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(skip)
        row.addStretch(1)
        row.addWidget(stop)
        row.addWidget(go)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 16)
        lay.setSpacing(12)
        for w in (title, about, self.first, self.second, self.note):
            lay.addWidget(w)
        lay.addSpacing(4)
        lay.addLayout(row)
        self.pages = pages
        for box in (self.first, self.second):
            box.currentIndexChanged.connect(self._tell)
        self._tell()
        self.resize(480, self.sizeHint().height())

    def _chosen(self) -> list[str]:
        return [x for x in dict.fromkeys((self.first.currentData(), self.second.currentData())) if x]

    def _tell(self, *_):
        need = ocr.missing(self._chosen())
        about = [tr("It takes a few seconds per page. Compare the result with the original: no recognition is without mistakes.")]
        if need:
            about.append(tr("{size} MB are downloaded once for it, from the Tesseract project.", size=max(1, round(need / 1e6))))
        self.note.setText(" ".join(about))

    def _go(self) -> None:
        self.languages = self._chosen()
        self.accept()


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

    def run(self, file: Path, languages: list[str] | None = None) -> None:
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
        threading.Thread(target=self._work, args=(file, languages), name="opentex-parse", daemon=True).start()
        sheet.run(box, self.window, self.colours.border)
        self.box = None
        if self.result is None:
            self._stop = True  # it ends at its next step, and takes along what it has made
        elif isinstance(self.result, Parsed):
            self.done.emit(self.result)
        elif isinstance(self.result, NeedsOcr):
            if not ocr.engine():
                QMessageBox.warning(self.window, APP_NAME, tr("Could not parse {name}:\n{error}", name=file.name, error=f"{self.result} {tr('Nothing that recognizes text is installed here: neither PyMuPDF nor Tesseract.')}"))
                return
            box = OcrDialog(file.name, self.result.pages, self.result.total, self.window)
            if sheet.run(box, self.window, self.colours.border):
                self.run(file, box.languages)
            box.deleteLater()
        else:
            QMessageBox.warning(self.window, APP_NAME, tr("Could not parse {name}:\n{error}", name=file.name, error=self.result))

    def _work(self, file: Path, languages: list[str] | None) -> None:
        def seen(what: str, share: float) -> None:
            if self._stop:
                raise _Gone
            self._say(what, share)

        try:
            out: object = parse(file, self.projects, seen, languages=languages)
        except _Gone:
            return
        except NeedsOcr as e:
            out = e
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
