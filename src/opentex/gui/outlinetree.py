"""The outline in the sidebar, set like a table of contents: a title, gray dots, its page in the PDF, and its line.

Its second tab grays the titles, and shows the to-dos below them."""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opentex.core.i18n import tr
from opentex.core.palettes import mix
from opentex.core.todos import Todo

from . import motion
from .widgets import FadeLine, Segmented

LINE, PAGE, TODO = Qt.UserRole, Qt.UserRole + 1, Qt.UserRole + 2
STEP, EDGE, GAP, LEAST = 5, 6, 6, 40  # from dot to dot, around a row, beside the dots, and what a title keeps


def where(line: int, page: int | None) -> str:
    said = tr("(ln. {line})", line=line)
    return f"{page} {said}" if page else said


class _Entry(QStyledItemDelegate):
    def paint(self, p, option, index):
        tree = self.parent()
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        title, opt.text = opt.text, ""
        opt.rect.setRight(opt.rect.right() - tree.spare())
        (tree.style() or QApplication.style()).drawControl(QStyle.CE_ItemViewItem, opt, p, tree)  # what is behind it
        fm = QFontMetrics(opt.font)
        row = opt.rect.adjusted(EDGE, 0, -EDGE, 0)
        said = where(index.data(LINE), index.data(PAGE))
        wide = fm.horizontalAdvance(said)
        title = fm.elidedText(title, Qt.ElideRight, max(LEAST, row.width() - wide - 2 * GAP - 2 * STEP))
        p.save()
        p.setClipRect(opt.rect)
        p.setFont(opt.font)
        if index.data(TODO) is None:  # a title, which is gray above to-dos
            p.setPen(QColor(mix(tree.text_colour, tree.colour, tree.gray)))
        else:
            p.setOpacity(tree.gray)
            p.setPen(QColor(tree.text_colour))
        p.drawText(row, Qt.AlignLeft | Qt.AlignVCenter, title)
        p.setPen(QColor(tree.colour))
        p.drawText(row, Qt.AlignRight | Qt.AlignVCenter, said)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(tree.colour))
        x = row.right() - wide - GAP  # counted from the edge, so the dots of all rows are below each other
        x -= (x - row.right()) % STEP
        y = row.center().y() + fm.ascent() / 2 - 1.5
        while x > row.left() + fm.horizontalAdvance(title) + GAP:
            p.drawEllipse(QPointF(x, y), 0.9, 0.9)
            x -= STEP
        p.restore()


class Outline(QTreeWidget):
    go = Signal(int)  # to a line
    asked = Signal(object)  # about a to-do (Todo)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.colour, self.text_colour = "#888888", "#222222"
        self.setObjectName("outline")
        self.setHeaderHidden(True)
        self.setIndentation(14)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setItemDelegate(_Entry(self))
        self._heads: list[tuple[int, int, str, str]] = []
        self._rows: list[tuple] = []  # what is shown
        self._items: list[QTreeWidgetItem] = []  # and its items
        self.todos: list[Todo] = []
        self.with_todos = False
        self.gray = 0.0  # how gray the titles are, on the way from one tab to the other
        self._fade = QVariantAnimation(self, duration=motion.PILL)
        self._fade.valueChanged.connect(self._set_gray)
        self._at = None  # where the mouse was pressed
        self._waits: Todo | None = None  # clicked once, which may become twice
        self._once = QTimer(self, singleShot=True, interval=min(300, QApplication.doubleClickInterval()), timeout=self._ask)
        self.itemClicked.connect(self._clicked)
        self.itemDoubleClicked.connect(self._twice)

    def spare(self) -> int:
        """What a row leaves free on the right: as much as there is to the left of a first-level one."""
        bar = self.verticalScrollBar()
        return max(0, self.indentation() - 1 - (bar.width() if bar.isVisible() else 0))

    def set_colours(self, text: str, gray: str) -> None:
        self.text_colour, self.colour = text, gray
        self.viewport().update()

    def fill(self, heads: list[tuple[int, int, str, str]]) -> None:
        """Of (level, line, title, tooltip)."""
        self._heads = heads
        self._show()

    def set_todos(self, todos: list[Todo]) -> None:
        """Before `fill`."""
        self.todos = todos

    def show_todos(self, on: bool) -> None:
        if on == self.with_todos:
            return
        self.with_todos = on
        self._show()
        self._fade.stop()
        if motion.on() and self.isVisible():
            self._fade.setStartValue(self.gray)
            self._fade.setEndValue(float(on))
            self._fade.start()
        else:
            self._set_gray(on)

    def _set_gray(self, much) -> None:
        self.gray = float(much)
        self.viewport().update()

    def _show(self) -> None:
        rows = [(line, level, title, tip, None) for level, line, title, tip in self._heads]
        if self.with_todos:
            rows += [(t.line, 99, t.text or tr("To-do"), tr("line {n}", n=t.line), t) for t in self.todos]
            rows.sort(key=lambda r: r[0])  # a to-do on the line of a title comes after it
        if [(r[1], r[2], r[4] is None) for r in rows] == [(r[1], r[2], r[4] is None) for r in self._rows]:
            for it, row, was in zip(self._items, rows, self._rows):  # noqa: B905 - Python 3.8
                if row != was:  # further down than before
                    it.setData(0, TODO, row[4])
                    it.setData(0, LINE, row[0])
                    it.setToolTip(0, f"{row[2]} · {row[3]}")
            self._rows = rows
            return
        self.clear()
        self._rows, self._items = rows, []
        stack: list[tuple[int, QTreeWidgetItem]] = []
        top = []
        for line, level, title, tip, todo in rows:
            it = QTreeWidgetItem([title])
            it.setData(0, TODO, todo)
            it.setData(0, LINE, line)
            it.setToolTip(0, f"{title} · {tip}")
            while stack and stack[-1][0] >= level:
                stack.pop()
            if stack:
                stack[-1][1].addChild(it)
            else:
                top.append(it)
            stack.append((level, it))
            self._items.append(it)
        self.addTopLevelItems(top)
        self.expandAll()

    # ── the mouse and the keys ──

    def on_number(self, it: QTreeWidgetItem, at) -> bool:
        """Whether a point is on the page and the line at the end of a row."""
        wide = self.fontMetrics().horizontalAdvance(where(it.data(0, LINE), it.data(0, PAGE)))
        return at.x() >= self.visualItemRect(it).right() - self.spare() - EDGE - wide - GAP

    def mousePressEvent(self, ev):  # noqa: N802
        self._at = ev.position().toPoint()
        super().mousePressEvent(ev)

    def _clicked(self, it: QTreeWidgetItem, _column: int = 0) -> None:
        todo = it.data(0, TODO)
        if todo is None or (self._at is not None and self.on_number(it, self._at)):
            self._once.stop()
            self.go.emit(it.data(0, LINE))
        else:
            self._waits = todo
            self._once.start()

    def _twice(self, it: QTreeWidgetItem, _column: int = 0) -> None:
        self._once.stop()
        self.go.emit(it.data(0, LINE))

    def _ask(self) -> None:
        if self._waits is not None:
            self.asked.emit(self._waits)

    def keyPressEvent(self, ev):  # noqa: N802
        it = self.currentItem()
        if it and ev.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.go.emit(it.data(0, LINE))
        elif it and ev.key() == Qt.Key_Space and it.data(0, TODO) is not None:
            self.asked.emit(it.data(0, TODO))
        else:
            super().keyPressEvent(ev)

    def row_of(self, todo: Todo) -> QTreeWidgetItem | None:
        return next((it for it in self.entries() if it.data(0, TODO) == todo), None)

    def entries(self) -> list[QTreeWidgetItem]:
        return list(self._items)

    def set_pages(self, page_of) -> None:
        """`page_of` gives the page that a line is on, or None."""
        for it in self.entries():
            line = it.data(0, LINE)
            page = page_of(line)
            if page == it.data(0, PAGE) and it.data(0, Qt.AccessibleTextRole):
                if it.data(0, Qt.AccessibleTextRole) == f"{it.text(0)}, {where(line, page)}":
                    continue
            it.setData(0, PAGE, page)
            it.setData(0, Qt.AccessibleTextRole, f"{it.text(0)}, {where(line, page)}")


class OutlinePage(QWidget):
    """The outline below its two tabs, which are between two lines that fade out."""

    turned = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.tree = Outline()
        self.tabs = Segmented([("", tr("CONTENTS")), ("", tr("TO-DOs"))], bare=True)
        self.tabs.setAccessibleName(tr("Outline"))
        self.tabs.changed.connect(self._turn)
        self.lines = [FadeLine(), FadeLine()]
        self.none = QLabel(tr("Write #TODO or #TO-DO in a comment, and what is to be done after it."))
        self.none.setObjectName("muted")
        self.none.setAlignment(Qt.AlignCenter)
        self.none.setWordWrap(True)
        self.none.setContentsMargins(18, 14, 18, 18)
        self.none.hide()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(5)
        for w in (self.lines[0], self.tabs, self.lines[1]):
            lay.addWidget(w, 0, Qt.AlignHCenter if w is self.tabs else Qt.Alignment())
        lay.addWidget(self.tree, 1)
        lay.addWidget(self.none)

    def _turn(self, i: int) -> None:
        self.tree.show_todos(i == 1)
        self.none.setVisible(i == 1 and not self.tree.todos)
        self.turned.emit()

    def set_colours(self, text: str, gray: str) -> None:
        self.tree.set_colours(text, gray)
        for line in self.lines:
            line.colour = gray
            line.update()

    def fill(self, heads: list[tuple[int, int, str, str]], todos: list[Todo]) -> None:
        self.tree.set_todos(todos)
        self.tree.fill(heads)
        self.none.setVisible(self.tabs.index() == 1 and not todos)
