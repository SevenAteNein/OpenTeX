"""Undo and redo as buttons. Held down, they show what there is to undo or redo, and any of it can be jumped to."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QTextCursor, QTextDocument
from PySide6.QtWidgets import QListWidget, QListWidgetItem, QToolButton, QVBoxLayout, QWidget

from opentex.core import ot
from opentex.core.i18n import tr

from .popover import Popover
from .theme import Colors

KEPT = 200  # characters of each side of a change


@dataclass
class Step:
    at: int  # the document's undo steps once this is done
    start: int
    removed: str
    added: str
    line: int

    def label(self) -> str:
        old, new = _short(self.removed), _short(self.added)
        if old and new:
            return tr("Replaced “{old}” with “{new}”", old=old, new=new)
        return tr("Deleted “{text}”", text=old) if old else tr("Added “{text}”", text=new)


def _differ(old: str, new: str, start: int) -> tuple[str, str, int]:
    """Without what both begin and end with, but in whole words."""
    most = min(len(old), len(new))
    a, b = ot.alike(old, new)
    if a + b < most:  # one thing in place of another
        while a and old[a - 1].isalnum():
            a -= 1
        while b and old[len(old) - b].isalnum():
            b -= 1
    return old[a : len(old) - b], new[a : len(new) - b], start + a


def _short(text: str, most: int = 32) -> str:
    text = " ".join(text.replace("\u2029", " ↵ ").replace("\n", " ↵ ").split()) or ("␣" if text else "")
    return text if len(text) <= most else text[: most - 1].rstrip() + "…"


class Steps(QObject):
    """What was done to a document. Qt counts the steps, but does not say what they were."""

    changed = Signal()

    def __init__(self, document: QTextDocument):
        super().__init__(document)
        self.doc = document
        self.all: list[Step] = []
        self._new = False
        self.version = 0  # another one after each change of the text, not of its colours
        self.forget()
        document.undoCommandAdded.connect(self._added)
        document.contentsChange.connect(self._change)

    def forget(self) -> None:
        self.all, self._new = [], False
        self._was, self._at = self.doc.toRawText(), self.doc.availableUndoSteps()
        self._simple = len(self._was) == self.doc.characterCount() - 1
        self.version += 1
        self.changed.emit()

    def _added(self) -> None:
        self._new = True

    def _part(self, text: str, start: int, count: int, simple: bool) -> str:
        """`simple`: nothing in the text counts as two for Qt"""
        if simple:
            return text[start : start + count]
        units = text.encode("utf-16-le", "surrogatepass")  # Qt counts in these
        return units[2 * start : 2 * (start + count)].decode("utf-16-le", "ignore")

    def _now(self, start: int, removed: int, added: int) -> str:
        """The text, without taking all of a large one out of the document for each letter"""
        was, size = self._was, self.doc.characterCount() - 1
        if size > 100_000 and len(was) + added - removed == size and start + max(added, removed) <= min(size, len(was)):
            c = QTextCursor(self.doc)
            c.setPosition(start)
            c.setPosition(start + added, QTextCursor.KeepAnchor)
            new = c.selectedText() if added else ""
            if len(new) == added:  # otherwise there is something that Qt counts as two
                return was[:start] + new + was[start + removed :]
        return self.doc.toRawText()

    def _change(self, start: int, removed: int, added: int) -> None:
        now, at = self._now(start, removed, added), self.doc.availableUndoSteps()
        simple = len(now) == self.doc.characterCount() - 1
        if now != self._was:
            self.version += 1
        merged = not self._new and at == self._at and self.all and self.all[-1].at == at
        if self._new or merged:
            old, new = self._part(self._was, start, removed, self._simple), self._part(now, start, added, simple)
            old, new, start = _differ(old, new, start)
            if merged:
                self._merge(self.all[-1], start, old, new)
            else:
                self.all = [s for s in self.all if s.at <= self._at]
                line = self.doc.findBlock(start).blockNumber() + 1
                self.all.append(Step(at, start, old[:KEPT], new[:KEPT], line))
        self._new = False
        self._was, self._at, self._simple = now, at, simple
        self.changed.emit()

    @staticmethod
    def _merge(s: Step, start: int, old: str, new: str) -> None:
        if new and not old:
            s.added = (s.added + new)[:KEPT]
        elif old and not new and not s.added:  # backwards, or forwards
            s.removed = (old + s.removed if start < s.start else s.removed + old)[:KEPT]
            s.start = min(s.start, start)

    # ── what the buttons show ──

    def undoable(self) -> list[Step]:
        """The latest first."""
        return [s for s in reversed(self.all) if s.at <= self._at]

    def redoable(self) -> list[Step]:
        """What comes next first."""
        return [s for s in self.all if s.at > self._at]


class HoldButton(QToolButton):
    """`clicked` as ever; `held` when it stays pressed, or for a right click."""

    held = Signal()

    def __init__(self, tip: str):
        super().__init__()
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self.setFocusPolicy(Qt.NoFocus)
        self._timer = QTimer(self, singleShot=True, interval=380, timeout=self._hold)
        self._was_held = False

    def _hold(self) -> None:
        self._was_held = True
        self.setDown(False)
        self.held.emit()

    def mousePressEvent(self, ev):  # noqa: N802
        self._was_held = False
        super().mousePressEvent(ev)
        if ev.button() == Qt.LeftButton:
            self._timer.start()

    def mouseReleaseEvent(self, ev):  # noqa: N802
        self._timer.stop()
        if self._was_held:
            self._was_held = False
            self.setDown(False)
            ev.accept()
            return
        super().mouseReleaseEvent(ev)

    def contextMenuEvent(self, ev):  # noqa: N802
        self._timer.stop()
        if self.isEnabled():
            self._hold()
            self._was_held = False
        ev.accept()


class PointedList(QListWidget):
    """The entry under the pointer lights up, and a click or Return chooses it."""

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.setTextElideMode(Qt.ElideRight)

    def mouseMoveEvent(self, ev):  # noqa: N802
        i = self.indexAt(ev.position().toPoint())
        if i.isValid():
            self.setCurrentRow(i.row())

    def mousePressEvent(self, ev):  # noqa: N802
        ev.accept()

    def mouseReleaseEvent(self, ev):  # noqa: N802
        i = self.indexAt(ev.position().toPoint())
        if i.isValid():
            self.activated.emit(i)

    def keyPressEvent(self, ev):  # noqa: N802
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter):
            if self.currentRow() >= 0:
                self.activated.emit(self.currentIndex())
        elif ev.key() in (Qt.Key_Down, Qt.Key_Up):
            self.setCurrentRow(max(0, min(self.count() - 1, self.currentRow() + (1 if ev.key() == Qt.Key_Down else -1))))
        else:
            super().keyPressEvent(ev)


class _List(PointedList):
    """Everything down to the pointer lights up, for all of that is undone together."""

    def __init__(self):
        super().__init__()
        self.setSelectionMode(QListWidget.MultiSelection)
        self.currentRowChanged.connect(self._light)

    def _light(self, row: int) -> None:
        for i in range(self.count()):
            self.item(i).setSelected(i <= row)


class StepsPopover(Popover):
    WIDE, ROWS = 300, 8
    chosen = Signal(int)  # how many

    def __init__(self, steps: list[Step], colours: Colors, title: str, parent: QWidget | None = None):
        super().__init__(colours, parent)
        c = colours
        self.list = _List()
        self.list.setAccessibleName(title)
        self.list.setStyleSheet(
            "QListWidget { background: transparent; border: none; outline: none; font-size: 12px; }"
            f"QListWidget::item {{ padding: 4px 8px; border-radius: 0; color: {c.text}; }}"
            f"QListWidget::item:selected {{ background: {c.pressed}; color: {c.text}; }}"
        )
        for s in steps:
            it = QListWidgetItem(s.label())
            it.setToolTip(tr("Line {n}", n=s.line))
            it.setForeground(QColor(c.text))
            self.list.addItem(it)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, self.ARROW + 8, 8, 8)
        lay.addWidget(self.list)
        self.list.setFixedSize(QSize(self.WIDE, max(20, self.list.sizeHintForRow(0)) * min(self.ROWS, len(steps)) + 2))
        self.list.activated.connect(self._choose)
        self.setFocusProxy(self.list)

    def _choose(self, index) -> None:
        n = index.row() + 1
        self.close()
        self.chosen.emit(n)

    def show_below(self, button: QWidget) -> None:
        super().show_below(button)
        self.list.setFocus()
        self.list.setCurrentRow(0)
