"""The Co-working column: share this project, join somebody else's, see who is here."""

from __future__ import annotations

import html

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QGuiApplication, QTextDocument
from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit, QPushButton, QStackedWidget, QTextBrowser, QVBoxLayout, QWidget

from opentex.core.i18n import tr
from opentex.core.settings import Settings

from .collab import addresses
from .signal_bars import LOST, SIZE, bars, picture, said
from .theme import Colors, mono_family
from .widgets import Dropdown


def _title(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("sectionTitle")
    return lab


def _note(text: str = "") -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("muted")
    lab.setWordWrap(True)
    return lab


class CollabPanel(QWidget):
    share = Signal(str)  # address
    share_again = Signal()  # with the last invitation
    join = Signal(str)  # invitation
    leave = Signal()
    go_to = Signal(int)  # peer id

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.session = None
        idle = QWidget()
        lay = QVBoxLayout(idle)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(8)
        lay.addWidget(_title(tr("YOUR NAME")))
        self.name = QLineEdit(settings.collab_name, placeholderText=tr("Shown to the others"))
        self.name.setMaxLength(40)
        self.name.editingFinished.connect(self._save_name)
        lay.addWidget(self.name)
        lay.addSpacing(8)
        lay.addWidget(_title(tr("SHARE THIS PROJECT")))
        self.b_again = QPushButton(tr("Continue the last session"))
        self.b_again.setObjectName("primary")
        self.b_again.clicked.connect(lambda: (self._save_name(), self.share_again.emit()))
        self.again_note = _note(tr("The invitation that you gave out counts again. Who was there comes back by itself."))
        for w in (self.b_again, self.again_note):
            w.hide()
            lay.addWidget(w)
        self.address = Dropdown()
        self.address.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        lay.addWidget(self.address)
        self.b_share = QPushButton(tr("Start co-working"))
        self.b_share.setObjectName("primary")
        self.b_share.clicked.connect(lambda: (self._save_name(), self.share.emit(self.address.currentData() or "")))
        lay.addWidget(self.b_share)
        lay.addWidget(_note(tr("Whoever has the invitation can read and change every file of the project while you share it.")))
        lay.addSpacing(8)
        lay.addWidget(_title(tr("JOIN A LIVE CO-WORKING SESSION")))
        self.invitation = QLineEdit(placeholderText="opentex://…")
        self.invitation.setAccessibleName(tr("Invitation address"))
        self.invitation.returnPressed.connect(self._join)
        lay.addWidget(self.invitation)
        said = tr("The invitation address, with or without opentex:// at the start.")
        lay.addWidget(_note(said.replace("opentex://", f"<span style=\"font-family:'{mono_family()}'\">opentex://</span>")))
        b = QPushButton(tr("Join"))
        b.clicked.connect(self._join)
        lay.addWidget(b)
        lay.addStretch(1)

        live = QWidget()
        lay = QVBoxLayout(live)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(8)
        self.state = _note()
        self.state.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.state)
        self.b_copy = QPushButton(tr("Copy invitation"))
        self.b_copy.setObjectName("primary")
        self.b_copy.clicked.connect(self._copy)
        lay.addWidget(self.b_copy)
        lay.addWidget(_title(tr("HERE NOW")))
        self.people = QTextBrowser()
        self.people.setOpenLinks(False)
        self.people.setFrameShape(QTextBrowser.NoFrame)
        self.people.anchorClicked.connect(lambda u: self.go_to.emit(int(u.toString().split(":")[1])))
        lay.addWidget(self.people, 1)
        self.b_leave = QPushButton()
        self.b_leave.clicked.connect(self.leave)
        lay.addWidget(self.b_leave)

        self.pages = QStackedWidget()
        self.pages.addWidget(idle)
        self.pages.addWidget(live)
        out = QVBoxLayout(self)
        out.setContentsMargins(0, 0, 0, 0)
        out.addWidget(self.pages)
        self._page = ""
        self.colours: Colors | None = None
        self._routes = QTimer(
            self, interval=3000, timeout=lambda: self.isVisible() and self.refresh()
        )  # a relayed connection may become direct
        self.refresh_addresses()

    def showEvent(self, ev):  # noqa: N802
        self.refresh_addresses()
        super().showEvent(ev)

    def offer_again(self, there: bool) -> None:
        for w in (self.b_again, self.again_note):
            w.setVisible(there)
        self.b_share.setObjectName("" if there else "primary")
        self.b_share.style().unpolish(self.b_share)
        self.b_share.style().polish(self.b_share)
        self.b_share.setText(tr("Start anew") if there else tr("Start co-working"))

    def refresh_addresses(self) -> None:
        now = self.address.currentData()
        self.address.clear()
        for a, what in addresses():
            self.address.addItem(what, a)
        self.address.setCurrentIndex(max(0, self.address.findData(now)))
        self.b_share.setEnabled(self.address.count() > 0)
        if not self.address.count():
            self.address.addItem(tr("No network"), "")

    def _save_name(self) -> None:
        self.settings.collab_name = self.name.text().strip()
        self.settings.save()

    def _join(self) -> None:
        if self.invitation.text().strip():
            self._save_name()
            self.join.emit(self.invitation.text().strip())

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.session.invitation)
        self.b_copy.setText(tr("Copied"))

    def set_session(self, session) -> None:
        self.session = session
        self.pages.setCurrentIndex(1 if session else 0)
        if session:
            self.b_copy.setText(tr("Copy invitation"))
            self.b_copy.setVisible(session.hosting)
            self.b_leave.setText(tr("Stop co-working") if session.hosting else tr("Leave"))
            self.refresh()
            self._routes.start()
        else:
            self._routes.stop()

    def set_colors(self, colours: Colors) -> None:
        self.colours = colours
        for ms in (None, LOST, 0, 300, 1000):  # one for each number of bars
            self.people.document().addResource(QTextDocument.ImageResource, QUrl(f"signal:{bars(ms)}"), picture(ms, colours))
        if self._page:
            self.people.setHtml(self._page)

    def refresh(self) -> None:
        if not self.session:
            return
        s = self.session
        if not s.hosting:
            state = tr("Joined {address}. You keep your copy when you leave.", address=s.address)
        elif not s.invitation:
            state = tr("Getting an address…")
        elif s.node:
            state = tr("Anyone with the invitation can join, from anywhere.")
        else:
            state = tr("Sharing at {address}", address=s.address)
        self.state.setText(state)
        self.b_copy.setEnabled(not s.hosting or bool(s.invitation))
        rows = []
        for p in self.session.others.values():
            place = tr("{file}, line {line}", file=html.escape(p.file), line=p.line) if p.file else tr("no file open")
            how = {"direct": tr("connected directly"), "relayed": tr("connected through a relay")}.get(self.session.route(p.id))
            how = how if self.session.hosting or p.id == 0 else ""  # guests are connected to the host only
            known = p.ms is not None
            how = " • ".join(x for x in (how, said(p.ms) if known else "") if x)
            if how:
                place += f"<br><span style='font-size:11px'>{how}</span>"
            sign = f"&nbsp; <img src='signal:{bars(p.ms)}' width='{SIZE.width()}' height='{SIZE.height()}'>" if known else ""
            rows.append(
                f"<p style='margin:0 0 8px 0'><a href='peer:{p.id}' style='text-decoration:none; color:{p.colour}'>● {html.escape(p.name)}</a>{sign}"
                f"<br>{place}</p>"
            )
        page = "".join(rows) or tr("<p>Nobody else yet.</p>")
        if page != self._page:
            self._page = page
            self.people.setHtml(page)
