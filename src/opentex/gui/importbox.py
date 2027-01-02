"""The import button of the New Project window, and the field for a link to Overleaf that comes out from beneath it."""

from __future__ import annotations

import threading

from PySide6.QtCore import QEasingCurve, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from opentex.core import overleaf
from opentex.core.i18n import tr

from . import motion
from .theme import Colors
from .widgets import Menu, icon

GALLERY = "https://www.overleaf.com/latex/templates"


def trouble(e: Exception) -> str:
    what = getattr(e, "what", "offline")
    return {
        "link": tr("This is not a link to a template on Overleaf. It looks like overleaf.com/latex/templates/…/…"),
        "gone": tr("Overleaf has no template at this link."),
        "empty": tr("Overleaf does not show the source of this template."),
    }.get(what) or tr("Overleaf could not be reached: {error}", error=e)


class _Drawer(QWidget):
    """Slides its content down from its upper edge."""

    def __init__(self, inside: QWidget):
        super().__init__()
        self.inside = inside
        inside.setParent(self)
        self.open = False
        self._move = QVariantAnimation(self, duration=190)
        self._move.setEasingCurve(QEasingCurve.OutCubic)
        self._move.valueChanged.connect(lambda h: self._to(int(h)))
        self.setFixedHeight(0)
        self.hide()

    def full(self) -> int:
        lay = self.inside.layout()
        lay.invalidate()
        return lay.totalHeightForWidth(self.width()) if lay.hasHeightForWidth() else lay.totalSizeHint().height()

    def _to(self, height: int) -> None:
        self.setFixedHeight(height)
        self.setVisible(height > 0)
        self._place()

    def _place(self) -> None:
        full = max(self.full(), 1)
        self.inside.setGeometry(0, self.height() - full, self.width(), full)

    def slide(self, open_: bool) -> None:
        self.open = open_
        self._move.stop()
        target = self.full() if open_ else 0
        if not motion.on() or not self.window().isVisible():
            self._to(target)
            return
        self._move.setStartValue(self.height())
        self._move.setEndValue(target)
        self._move.start()

    def fit(self) -> None:
        """After its content has changed."""
        if self.open:
            self.slide(True)

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self._place()


class ImportBox(QWidget):
    folder_wanted = Signal()
    found = Signal(object)  # an overleaf.Found
    _came = Signal(int, object)

    def __init__(self, colours: Colors, parent=None):
        super().__init__(parent)
        self.c = colours
        self._turn = 0
        self.b_folder = QPushButton(tr("Import a custom template"))
        self.b_folder.setObjectName("splitMain")
        self.b_folder.setAutoDefault(False)
        self.b_folder.clicked.connect(self.folder_wanted)
        self.b_more = QToolButton()
        self.b_more.setObjectName("splitMore")
        self.b_more.setIcon(icon("chevron-down", colours.on_accent, 13))
        self.b_more.setToolTip(tr("Other ways to import"))
        self.b_more.setAccessibleName(tr("Other ways to import"))
        self.b_more.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.b_more.setPopupMode(QToolButton.InstantPopup)
        self.menu = Menu(self.b_more)
        self.menu.addAction(tr("Import an Overleaf template"), self.ask)
        self.b_more.setMenu(self.menu)
        row = QHBoxLayout()
        row.setSpacing(0)
        row.addWidget(self.b_folder, 1)
        row.addWidget(self.b_more)

        inside = QWidget()
        self.link = QLineEdit(placeholderText=tr("Link to an Overleaf template"))
        self.link.setAccessibleName(tr("Link to an Overleaf template"))
        self.link.setMaxLength(500)
        self.go = self.link.addAction(icon("import", colours.accent, 15), QLineEdit.TrailingPosition)
        self.go.setToolTip(tr("Import"))
        self.go.triggered.connect(self.fetch)
        self.link.returnPressed.connect(self.fetch)
        self.note = QLabel()
        self.note.setObjectName("smallNote")
        self.note.setWordWrap(True)
        self.note.setOpenExternalLinks(True)
        lay = QVBoxLayout(inside)
        lay.setContentsMargins(0, 7, 0, 0)
        lay.setSpacing(5)
        lay.addWidget(self.link)
        lay.addWidget(self.note)
        self.drawer = _Drawer(inside)

        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setSpacing(0)
        whole.addLayout(row)
        whole.addWidget(self.drawer)
        self._came.connect(self._answer, Qt.QueuedConnection)
        self._say("")

    def _say(self, text: str) -> None:
        self.note.setText(text or f"<a href='{GALLERY}'>{tr('Browse Overleaf’s templates')}</a>")
        self.drawer.fit()

    def ask(self) -> None:
        if self.drawer.open and self.drawer.height():
            self.drawer.slide(False)
            return
        self._say("")
        self.drawer.slide(True)
        QTimer.singleShot(0, self, self.link.setFocus)

    def fetch(self) -> None:
        if not self.link.text().strip() or not self.link.isEnabled():
            return
        try:
            url = overleaf.address(self.link.text())
        except overleaf.OverleafError as e:
            self._say(trouble(e))
            return
        self.link.setEnabled(False)
        self._say(tr("Asking Overleaf…"))
        self._turn += 1
        threading.Thread(target=self._get, args=(self._turn, url), daemon=True).start()

    def _get(self, turn: int, url: str) -> None:
        try:
            out = overleaf.get(url)
        except Exception as e:  # noqa: BLE001 — a page that is not what it was must not leave the field waiting
            out = e
        try:
            self._came.emit(turn, out)
        except RuntimeError:  # the window is gone
            pass

    def _answer(self, turn: int, out) -> None:
        if turn != self._turn:
            return
        self.link.setEnabled(True)
        if isinstance(out, Exception):
            self._say(trouble(out))
            self.link.setFocus()
            return
        self._say("")
        self.found.emit(out)

    def done(self) -> None:
        self.link.clear()
        self.drawer.slide(False)

    def paintEvent(self, _ev):  # noqa: N802 — nothing of its own; the style must not fill it
        QPainter(self).end()
