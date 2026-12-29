"""For whoever has no TeX yet: a line at the foot of the window that sets up TinyTeX."""

from __future__ import annotations

import sys
import threading

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

from opentex.core import tinytex
from opentex.core.compiler import resolve_backend
from opentex.core.i18n import tr


def has_tex() -> bool:
    return resolve_backend("auto", "pdflatex") is not None


class TexNotice(QFrame):
    ready = Signal()
    dismissed = Signal()
    _said = Signal(str, float)
    _done = Signal(str)  # why it failed, or nothing

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("texNotice")
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setOpenExternalLinks(True)
        self.why = QLabel()  # small and gray below it, while it works
        self.why.setObjectName("texWhy")
        self.why.setWordWrap(True)
        small = self.why.font()
        small.setPointSizeF(small.pointSizeF() * 0.86)
        self.why.setFont(small)
        self.why.hide()
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedSize(180, 6)
        self.go = QPushButton(tr("Set Up TeX"))
        self.go.setObjectName("primary")
        self.go.clicked.connect(self.start)
        self.no = QPushButton(tr("Not Now"))
        self.no.clicked.connect(self._dismiss)
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 9, 18, 9)
        row.setSpacing(12)
        column = QVBoxLayout()
        column.setSpacing(2)
        column.addWidget(self.text)
        column.addWidget(self.why)
        row.addLayout(column, 1)
        for w in (self.bar, self.no, self.go):
            row.addWidget(w, 0, Qt.AlignVCenter)
        self._said.connect(self._say, Qt.QueuedConnection)
        self._done.connect(self._finish, Qt.QueuedConnection)
        self.hide()

    @property
    def working(self) -> bool:
        return self._thread is not None

    def offer(self, why: str = "") -> None:
        """Ask, or begin at once if this app came with a TeX."""
        if self.working:
            return
        if tinytex.bundle() and not why:
            self.start()
            return
        a = tinytex.asset()
        can = bool(a or tinytex.bundle())
        if why:
            said = why
        elif can:
            said = tr(
                "<b>OpenTeX needs TeX to turn your documents into PDFs, and there is none on this computer yet.</b><br>It "
                "can set up TinyTeX for you: a download of {size} MB, only for your user account.",
                size=a["size"] >> 20,
            )
        else:
            said = tr(
                "<b>OpenTeX needs TeX to turn your documents into PDFs, and there is none on this computer yet.</b><br>"
                'How to install it: <a href="https://github.com/SevenAteNein/OpenTeX#how-to-install">the README</a>.'
            )
        self.text.setText(said)
        self.go.setText(tr("Try Again") if why else tr("Set Up TeX"))
        self.go.setVisible(can)
        self.no.setText(tr("Not Now"))
        self.no.show()
        self.bar.hide()
        self.why.hide()
        self.show()

    def start(self) -> None:
        if self.working:
            return
        self._stop.clear()
        self.go.hide()
        self.no.setText(tr("Cancel"))
        self.bar.setRange(0, 0)
        self.bar.show()
        self.text.setText(tr("Setting up TeX…"))
        self.why.setText(
            tr(
                "Because your {computer} doesn't appear to have TeX already installed, OpenTeX is setting it up for you. "
                "You'll be able to compile only after it's done.",
                computer={"darwin": "Mac", "win32": "PC"}.get(sys.platform) or tr("computer"),
            )
        )
        self.why.show()
        self.show()
        self._thread = threading.Thread(target=self._work, daemon=True)
        self._thread.start()

    def _work(self) -> None:
        why = ""
        try:
            tinytex.install(self._said.emit, self._stop.is_set)
        except tinytex.TinyTexError as e:
            why = str(e)
        except Exception as e:  # noqa: BLE001
            why = tr("TeX could not be set up: {error}", error=e)
        try:
            self._done.emit(why)
        except RuntimeError:  # the window is gone
            pass

    def _say(self, what: str, how_far: float) -> None:
        if not self.working or self._stop.is_set():
            return
        self.text.setText(what + "…")
        self.bar.setRange(0, 0 if how_far < 0 else 1000)
        if how_far >= 0:
            self.bar.setValue(round(how_far * 1000))

    def _finish(self, why: str) -> None:
        self._thread = None
        if self._stop.is_set():
            self.offer(tr("TeX was not set up. OpenTeX needs it to make PDFs."))
        elif why:
            self.offer(why)
        else:
            self.bar.hide()
            self.why.hide()
            self.no.hide()
            self.text.setText(tr("<b>TeX is ready.</b> Packages that a document needs in addition are fetched by themselves."))
            QTimer.singleShot(7000, self.hide)
            self.ready.emit()

    def _dismiss(self) -> None:
        if self.working:
            self._stop.set()
            self.text.setText(tr("Stopping…"))
        else:
            self.hide()
            self.dismissed.emit()

    def shutdown(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(5)
