"""The speech bubble's column: comments on passages, and the chat while co-working."""

from __future__ import annotations

import html
import time
from dataclasses import asdict

from PySide6.QtCore import QDate, QLocale, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTextBrowser,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from opentex.core.comments import Comment
from opentex.core.i18n import ntr, tr

from .theme import Colors, mono_family
from .widgets import Check


def when(t: float) -> str:
    then, now = time.localtime(t), time.localtime()
    if then[:3] == now[:3]:
        return time.strftime("%H:%M", then)
    return QLocale().toString(QDate(*then[:3]), tr("d MMM") if then[0] == now[0] else tr("d MMM yyyy"))


def _plain(text: str, name: str = "") -> QLabel:
    """A label that shows `text` as it is: comments may come from somebody else."""
    lab = QLabel()
    lab.setTextFormat(Qt.PlainText)
    lab.setText(text)
    lab.setWordWrap(True)
    lab.setObjectName(name)
    lab.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
    lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lab


def _title(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("sectionTitle")
    return lab


CARDS = 100  # as many more at once


class Card(QFrame):
    clicked = Signal()

    def mouseReleaseEvent(self, ev):  # noqa: N802
        self.clicked.emit()
        super().mouseReleaseEvent(ev)


class NotesPanel(QWidget):
    begin = Signal()  # comment on what is selected
    submitted = Signal(str, bool)  # text, only for me
    replied = Signal(str, str)  # comment, text
    resolved = Signal(str, bool)
    deleted = Signal(str)
    go_to = Signal(str)
    said = Signal(str)

    def __init__(self, colours: Colors, parent=None):
        super().__init__(parent)
        self.c = colours
        self.session = None
        self._replying = ""
        self._active = ""
        self.cards: dict[str, Card] = {}
        self._keys: dict[str, str] = {}  # what they show
        self._dress: Colors | None = None
        self._from, self._to = 0, CARDS  # which of the comments have a card

        self.b_new = QPushButton(tr("Comment on selection"))
        self.b_new.setToolTip(tr("Ctrl+Alt+M. With nothing selected, the comment is about the caret's line."))
        self.b_new.clicked.connect(self.begin)

        # The composer writes new comments and replies.
        self.composer = QFrame()
        self.composer.setObjectName("noteCard")
        cl = QVBoxLayout(self.composer)
        cl.setContentsMargins(10, 10, 10, 10)
        cl.setSpacing(6)
        self.about = _plain("", "muted")
        cl.addWidget(self.about)
        self.text = QPlainTextEdit()
        self.text.setObjectName("plain")
        self.text.setFixedHeight(84)
        self.text.setTabChangesFocus(True)
        cl.addWidget(self.text)
        self.private = Check(tr("Only for me"))
        self.private.setToolTip(tr("Never sent to the people you co-work with, and left out of git"))
        cl.addWidget(self.private)
        row = QHBoxLayout()
        b = QPushButton(tr("Cancel"))
        b.clicked.connect(self.close_composer)
        row.addWidget(b)
        self.b_add = QPushButton(tr("Add"))
        self.b_add.setObjectName("primary")
        self.b_add.setToolTip("Ctrl+Enter")
        self.b_add.clicked.connect(self._submit)
        row.addWidget(self.b_add)
        cl.addLayout(row)
        for keys, do in (("Ctrl+Return", self._submit), ("Ctrl+Enter", self._submit), ("Escape", self.close_composer)):
            QShortcut(QKeySequence(keys), self.composer, do, context=Qt.WidgetWithChildrenShortcut)
        self.composer.hide()

        self.b_resolved = QToolButton()
        self.b_resolved.setCheckable(True)
        self.b_resolved.toggled.connect(lambda _on: self.refresh())
        self.list = QWidget()
        self.list.setObjectName("sidebar")
        self.rows = QVBoxLayout(self.list)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(8)
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.list)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        top = QWidget()
        lay = QVBoxLayout(top)
        lay.setContentsMargins(14, 14, 14, 8)
        lay.setSpacing(8)
        lay.addWidget(self.b_new)
        lay.addWidget(self.composer)
        lay.addWidget(self.scroll, 1)
        lay.addWidget(self.b_resolved)

        self.chat = QWidget()
        lay = QVBoxLayout(self.chat)
        lay.setContentsMargins(14, 8, 14, 14)
        lay.setSpacing(8)
        lay.addWidget(_title(tr("CHAT")))
        self.talk = QTextBrowser()
        self.talk.setOpenLinks(False)
        self.talk.setFrameShape(QTextBrowser.NoFrame)
        lay.addWidget(self.talk, 1)
        self.line = QLineEdit(placeholderText=tr("Message everybody"))
        self.line.setMaxLength(4000)
        self.line.returnPressed.connect(self._say)
        lay.addWidget(self.line)
        self.chat.hide()

        self.split = QSplitter(Qt.Vertical)
        self.split.setHandleWidth(1)
        self.split.setChildrenCollapsible(False)
        self.split.addWidget(top)
        self.split.addWidget(self.chat)
        self.split.setSizes([500, 320])
        out = QVBoxLayout(self)
        out.setContentsMargins(0, 0, 0, 0)
        out.addWidget(self.split)
        # Filled in by the workspace: the comments with their lines, in order, and who may delete one.
        self.entries = lambda: []
        self.may_delete = lambda _c: True

    # ── writing ──

    def compose(self, quote: str, file: str, line: int) -> None:
        self._replying = ""
        self.about.setText(tr("“{quote}”", quote=_short(quote)) if quote else tr("On {file} as a whole", file=file))
        self.b_add.setText(tr("Add"))
        self.private.show()
        self._open_composer()

    def reply_to(self, c: Comment) -> None:
        self._replying = c.id
        self.about.setText(tr("Reply to “{text}”", text=_short(c.text)))
        self.b_add.setText(tr("Reply"))
        self.private.hide()
        self._open_composer()

    def _open_composer(self) -> None:
        self.composer.show()
        self.text.setFocus()

    def close_composer(self) -> None:
        self.text.clear()
        self.private.setChecked(False)
        self._replying = ""
        self.composer.hide()

    def _submit(self) -> None:
        text = self.text.toPlainText().strip()
        if not text:
            return
        replying, private = self._replying, self.private.isChecked()
        self.close_composer()
        if replying:
            self.replied.emit(replying, text)
        else:
            self.submitted.emit(text, private)

    # ── the comments ──

    def set_colors(self, colours: Colors) -> None:
        self.c = colours
        self.refresh()
        self.show_chat()

    def activate(self, comment_id: str) -> None:
        """Mark the card whose passage holds the caret."""
        if comment_id == self._active:
            return
        self._active = comment_id
        if comment_id and comment_id not in self.cards:
            at = next((n for n, (c, _place) in enumerate(self._shown()) if c.id == comment_id), None)
            if at is not None:
                self._from, self._to = max(0, at - 5), at + CARDS
                self.refresh()
        for cid, card in self.cards.items():
            self._frame(card, cid == comment_id)
        if comment_id in self.cards:
            self.scroll.ensureWidgetVisible(self.cards[comment_id])

    def _frame(self, card: Card, on: bool) -> None:
        card.setStyleSheet(f"QFrame#noteCard {{ border: 1px solid {self.c.accent}; }}" if on else "")

    def _shown(self) -> list[tuple[Comment, str]]:
        return [(c, place) for c, place in self.entries() if self.b_resolved.isChecked() or not c.resolved]

    def _further(self, back: bool) -> None:
        if back:
            self._from = max(0, self._from - CARDS)
        else:
            self._to += CARDS
        self.refresh()

    def refresh(self) -> None:
        entries = self.entries()
        done = sum(c.resolved for c, _ in entries)
        self.b_resolved.setVisible(bool(done))
        self.b_resolved.setText(
            tr("Hide resolved ({done})", done=done) if self.b_resolved.isChecked() else tr("Show resolved ({done})", done=done)
        )
        shown = self._shown()
        self._from = min(self._from, max(0, len(shown) - CARDS))
        had, self.cards = self.cards, {}
        keys, self._keys = self._keys, {}
        while self.rows.count():
            w = self.rows.takeAt(0).widget()
            if w and not isinstance(w, Card):
                w.hide()
                w.deleteLater()
        if self._from:
            self.rows.addWidget(self._more(ntr("{n} earlier comment", "{n} earlier comments", self._from), True))
        file = None
        for c, place in shown[self._from : self._to]:
            if c.file != file:
                file = c.file
                self.rows.addWidget(_plain(file, "sectionTitle"))
            # A card that would look the same stays as it is: to make one takes longer than anything else here.
            key = self._keys[c.id] = repr((asdict(c), place, c.id == self._active, self.may_delete(c), when(c.created), [when(r.created) for r in c.replies]))
            same = key == keys.get(c.id) and self._dress == self.c
            card = self.cards[c.id] = had.pop(c.id) if same else self._card(c, place)
            self.rows.addWidget(card)
        self._dress = self.c
        for card in had.values():
            card.hide()
            card.deleteLater()
        if len(shown) > self._to:
            self.rows.addWidget(self._more(ntr("{n} more comment", "{n} more comments", len(shown) - self._to), False))
        if not self.cards:
            note = _plain(tr("Comments stay with the project and never show up in the PDF. Select a passage to begin."), "muted")
            self.rows.addWidget(note)
        self.rows.addStretch(1)

    def _more(self, text: str, back: bool) -> QToolButton:
        b = QToolButton()
        b.setText(text)
        b.setObjectName("noteAction")
        b.clicked.connect(lambda: self._further(back))
        return b

    def _card(self, c: Comment, place: str) -> Card:
        card = Card()
        card.setObjectName("noteCard")
        card.setCursor(Qt.PointingHandCursor)
        card.clicked.connect(lambda: self.go_to.emit(c.id))
        self._frame(card, c.id == self._active)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(5)
        if c.quote:
            quote = _plain(_short(c.quote), "commentQuote")
            quote.setStyleSheet(f"font-family: '{mono_family()}'; font-size: 11px; color: {self.c.muted};")
            if c.lost:
                f = quote.font()
                f.setStrikeOut(True)
                quote.setFont(f)
                quote.setToolTip(tr("This passage was deleted."))
            lay.addWidget(quote)
        lay.addWidget(_plain(c.text))
        where = [w for w in (tr("passage deleted") if c.lost else place if c.quote else tr("whole file"), when(c.created)) if w]
        if c.private:
            where.append(tr("only for me"))
        lay.addWidget(_plain(" • ".join([c.author or "You", *where]), "cardSubtitle"))
        for r in c.replies:
            box = QVBoxLayout()
            box.setContentsMargins(12, 2, 0, 0)
            box.setSpacing(2)
            box.addWidget(_plain(r.text))
            box.addWidget(_plain(f"{r.author or tr('You')} • {when(r.created)}", "cardSubtitle"))
            lay.addLayout(box)
        row = QHBoxLayout()
        row.setSpacing(2)
        actions = [
            (tr("Reply"), lambda: self.reply_to(c)),
            (tr("Reopen") if c.resolved else tr("Resolve"), lambda: self.resolved.emit(c.id, not c.resolved)),
        ]
        if self.may_delete(c):
            actions.append((tr("Delete"), lambda: self.deleted.emit(c.id)))
        for text, do in actions:
            b = QToolButton()
            b.setText(text)
            b.setObjectName("noteAction")
            b.clicked.connect(lambda _=False, do=do: do())
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        return card

    # ── chat ──

    def set_session(self, session) -> None:
        self.session = session
        self.chat.setVisible(session is not None)
        self.line.clear()
        self.show_chat()

    def show_chat(self) -> None:
        if not self.session:
            self.talk.clear()
            return
        rows = []
        for m in self.session.chat:
            name = f"<span style='color:{m.colour or self.c.muted}'>{html.escape(m.name)}</span>"
            text = html.escape(m.text).replace("\n", "<br>")
            rows.append(
                f"<p style='margin:0 0 7px 0'>{name} <span style='color:{self.c.faint}; font-size:10px'>{when(m.when)}</span><br>{text}</p>"
            )
        self.talk.setHtml(
            "".join(rows)
            or tr("<p style='color:{muted}'>Messages are gone when the session ends. A comment stays.</p>", muted=self.c.muted)
        )
        bar = self.talk.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _say(self) -> None:
        text = self.line.text().strip()
        if text:
            self.line.clear()
            self.said.emit(text)


def _short(text: str, limit: int = 120) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"
