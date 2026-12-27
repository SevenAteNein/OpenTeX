"""The column at the right edge of the window: the settings, or the command palette."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QToolButton, QVBoxLayout, QWidget

from opentex.core.i18n import tr

from .theme import STRIP
from .widgets import icon


class Head(QWidget):
    """What is above a column at the edge of the window: its title in the middle, and a button that closes it."""

    closing = Signal()

    def __init__(self, title: str, colours, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebarTabs")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(STRIP + 1)
        self.title = QLabel()
        self.title.setObjectName("sidebarTitle")
        self.b_close = QToolButton()
        self.b_close.setToolTip(tr("Close"))
        self.b_close.setIconSize(QSize(18, 18))
        self.b_close.clicked.connect(self.closing)
        row = QGridLayout(self)  # in one cell: the title is in the middle whatever is beside it
        row.setContentsMargins(10, 0, 10, 0)
        row.addWidget(self.title, 0, 0, Qt.AlignCenter)
        row.addWidget(self.b_close, 0, 0, Qt.AlignRight | Qt.AlignVCenter)
        self.say(title)
        self.set_colors(colours)

    def sizeHint(self) -> QSize:  # noqa: N802
        """A dock asks for this, and not for the fixed height."""
        return QSize(super().sizeHint().width(), STRIP + 1)

    minimumSizeHint = sizeHint  # noqa: N815

    def say(self, title: str) -> None:
        self.title.setText(title.upper())

    def set_colors(self, colours) -> None:
        self.b_close.setIcon(icon("close", colours.muted))


class SidePanel(QWidget):
    """One page at a time, with its title and a button that closes it."""

    closing = Signal()  # the button, or Esc

    def __init__(self, colours, parent=None):
        super().__init__(parent)
        self.setObjectName("sidePanel")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.page: QWidget | None = None
        self.head = Head("", colours)
        self.head.closing.connect(self.closing)
        self.title, self.b_close = self.head.title, self.head.b_close
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(0)
        self.lay.addWidget(self.head)

    def set_colors(self, colours) -> None:
        self.head.set_colors(colours)

    def take(self) -> QWidget | None:
        """Let go of the page, which may go on elsewhere."""
        page, self.page = self.page, None
        if page:
            self.lay.removeWidget(page)
            page.hide()
            page.setParent(None)
        return page

    def put(self, page: QWidget, title: str) -> None:
        self.take()
        self.page = page
        self.head.say(title)
        self.lay.addWidget(page, 1)
        self.setMinimumWidth(max(320, page.minimumSizeHint().width()))
        page.show()

    def keyPressEvent(self, ev):  # noqa: N802
        if ev.key() == Qt.Key_Escape:
            self.closing.emit()
        else:
            super().keyPressEvent(ev)


@dataclass
class PaletteEntry:
    title: str
    shortcut: str
    run: Callable[[], object]


class CommandPalette(QWidget):
    """A list to choose from by typing."""

    chosen = Signal(object)  # PaletteEntry

    def __init__(self, entries: list[PaletteEntry], hint: str, colours):
        super().__init__()
        self.c = colours
        self.entries = sorted(entries, key=lambda e: e.title.lower())
        self.query = QLineEdit(placeholderText=hint)
        self.list = QListWidget()
        self.list.setObjectName("palette")
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)
        lay.addWidget(self.query)
        lay.addWidget(self.list, 1)
        self.query.textChanged.connect(self._fill)
        self.query.returnPressed.connect(self._run)
        self.list.itemClicked.connect(lambda _: self._run())
        self.query.installEventFilter(self)
        self.setFocusProxy(self.query)
        self._fill("")

    def eventFilter(self, obj, ev):  # noqa: N802
        if obj is self.query and ev.type() == QEvent.KeyPress and ev.key() in (Qt.Key_Down, Qt.Key_Up):
            r = self.list.currentRow() + (1 if ev.key() == Qt.Key_Down else -1)
            self.list.setCurrentRow(max(0, min(self.list.count() - 1, r)))
            return True
        return super().eventFilter(obj, ev)

    def _fill(self, q: str) -> None:
        self.list.clear()
        words = q.lower().split()
        for e in self.entries:
            if all(w in e.title.lower() for w in words):
                it = QListWidgetItem()
                it.setData(Qt.UserRole, e)
                it.setData(Qt.AccessibleTextRole, e.title)
                self.list.addItem(it)
                row = QWidget()
                row.setAttribute(Qt.WA_TransparentForMouseEvents)
                lay = QHBoxLayout(row)
                lay.setContentsMargins(8, 5, 8, 5)
                name = QLabel(e.title)
                name.setMinimumWidth(40)
                lay.addWidget(name, 1)
                if e.shortcut:
                    keys = QLabel(e.shortcut)
                    keys.setObjectName("muted")
                    lay.addWidget(keys)
                it.setSizeHint(QSize(100, row.sizeHint().height()))
                self.list.setItemWidget(it, row)
        self.list.setCurrentRow(0)

    def _run(self) -> None:
        it = self.list.currentItem()
        if it:
            self.chosen.emit(it.data(Qt.UserRole))
