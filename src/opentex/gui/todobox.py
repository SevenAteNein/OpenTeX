"""What people say about a to-do: the comments on its passage, which are those in the speech bubble's column."""

from __future__ import annotations

from PySide6.QtCore import QRect, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPlainTextEdit, QPushButton, QScrollArea, QToolButton, QVBoxLayout, QWidget

from opentex.core.comments import Comment
from opentex.core.i18n import tr

from .notes_panel import _plain, _short, when
from .popover import Popover
from .theme import Colors
from .widgets import Check

WIDE, HIGH = 300, 240


class TodoBox(Popover):
    """Points at the to-do's row from below. A first comment is about the to-do; the next ones reply to it."""

    said = Signal(str, bool)  # a first comment, only for me
    replied = Signal(str, str)  # comment, text
    resolved = Signal(str, bool)
    show_all = Signal(str)  # in the column
    closed = Signal(str)  # with what was typed and not sent

    def __init__(self, colours: Colors, text: str, comments, draft: str, row: QRect, parent: QWidget):
        """`comments` gives those there are now; `row` is where the to-do is in `parent`."""
        super().__init__(colours, parent)
        self._comments = comments
        self._row = QWidget(parent)  # what the popover points at
        self._row.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._row.setGeometry(row)
        self._row.show()
        self.destroyed.connect(self._row.deleteLater)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        lay.addWidget(_plain(_short(text)))
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea, QWidget#said { background: transparent; }")
        lay.addWidget(self.scroll)
        self.text = QPlainTextEdit(draft)
        self.text.setObjectName("plain")
        self.text.setFixedSize(WIDE - 28, 64)  # its width is that of the box
        self.text.setTabChangesFocus(True)
        lay.addWidget(self.text)
        self.private = Check(tr("Only for me"))
        self.private.setToolTip(tr("Never sent to the people you co-work with, and left out of git"))
        lay.addWidget(self.private)
        foot = QHBoxLayout()
        self.b_all = QToolButton()
        self.b_all.setObjectName("noteAction")
        self.b_all.setText(tr("Comments and chat"))
        self.b_all.clicked.connect(self._show_all)
        foot.addWidget(self.b_all)
        foot.addStretch(1)
        self.b_add = QPushButton()
        self.b_add.setObjectName("primary")
        self.b_add.setToolTip("Ctrl+Enter")
        self.b_add.clicked.connect(self._submit)
        foot.addWidget(self.b_add)
        lay.addLayout(foot)
        for keys in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(QKeySequence(keys), self, self._submit)
        self.refresh()
        self.text.setFocus()

    def open(self) -> None:
        self.show_at(self._row)

    def refresh(self) -> None:
        """Again, after somebody has said or changed something."""
        self.now: list[Comment] = self._comments()
        inner = QWidget()
        inner.setObjectName("said")
        rows = QVBoxLayout(inner)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(6)
        for c in self.now:
            rows.addWidget(self._entry(c))
        self.scroll.setWidget(inner)
        for w in inner.findChildren(QWidget):
            w.ensurePolished()  # its font decides on its height
        wide = WIDE - 28
        high = rows.heightForWidth(wide) if self.now else 0
        if high > HIGH:  # room for the scroll bar
            high = rows.heightForWidth(wide - 14)
            rows.setContentsMargins(0, 0, 14, 0)
        inner.setMinimumHeight(high)
        self.scroll.setFixedHeight(min(HIGH, high))
        self.scroll.setVisible(bool(self.now))
        self.private.setVisible(not self.now)
        self.b_all.setVisible(bool(self.now))
        self.b_add.setText(tr("Reply") if self.now else tr("Comment"))
        self.text.setPlaceholderText(tr("Reply") if self.now else tr("Comment on this to-do"))
        if self.isVisible():
            self.settle()
        QTimer.singleShot(0, self, self._to_the_end)

    def _to_the_end(self) -> None:
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _entry(self, c: Comment) -> QFrame:
        card = QFrame()
        card.setObjectName("noteCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(3)
        parts = [c.author or tr("You"), when(c.created), *([tr("only for me")] if c.private else []), *([tr("resolved")] if c.resolved else [])]
        lay.addWidget(_plain(c.text))
        lay.addWidget(_plain(" • ".join(parts), "cardSubtitle"))
        for r in c.replies:
            box = QVBoxLayout()
            box.setContentsMargins(12, 2, 0, 0)
            box.setSpacing(2)
            box.addWidget(_plain(r.text))
            box.addWidget(_plain(f"{r.author or tr('You')} • {when(r.created)}", "cardSubtitle"))
            lay.addLayout(box)
        b = QToolButton()
        b.setObjectName("noteAction")
        b.setText(tr("Reopen") if c.resolved else tr("Resolve"))
        b.clicked.connect(lambda: self.resolved.emit(c.id, not c.resolved))
        lay.addWidget(b, 0, Qt.AlignLeft)
        return card

    def _submit(self) -> None:
        text = self.text.toPlainText().strip()
        if not text:
            return
        self.text.clear()
        if self.now:
            self.replied.emit(self.now[-1].id, text)
        else:
            self.said.emit(text, self.private.isChecked())

    def hideEvent(self, ev):  # noqa: N802
        self.closed.emit(self.text.toPlainText())
        super().hideEvent(ev)

    def _show_all(self) -> None:
        cid = self.now[-1].id
        self.close()
        self.show_all.emit(cid)
