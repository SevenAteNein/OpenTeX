"""The outline in the sidebar, set like a table of contents: a title, gray dots, its page in the PDF, and its line."""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import QApplication, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QTreeWidget, QTreeWidgetItem

from opentex.core.i18n import tr

LINE, PAGE = Qt.UserRole, Qt.UserRole + 1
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
    def __init__(self, parent=None):
        super().__init__(parent)
        self.colour, self.text_colour = "#888888", "#222222"
        self.setObjectName("outline")
        self.setHeaderHidden(True)
        self.setIndentation(14)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setItemDelegate(_Entry(self))

    def spare(self) -> int:
        """What a row leaves free on the right: as much as there is to the left of a first-level one."""
        bar = self.verticalScrollBar()
        return max(0, self.indentation() - 1 - (bar.width() if bar.isVisible() else 0))

    def set_colours(self, text: str, gray: str) -> None:
        self.text_colour, self.colour = text, gray
        self.viewport().update()

    def fill(self, heads: list[tuple[int, int, str, str]]) -> None:
        """Of (level, line, title, tooltip)."""
        self.clear()
        stack: list[tuple[int, QTreeWidgetItem]] = []
        for level, line, title, tip in heads:
            it = QTreeWidgetItem([title])
            it.setData(0, LINE, line)
            it.setToolTip(0, f"{title} · {tip}")
            while stack and stack[-1][0] >= level:
                stack.pop()
            if stack:
                stack[-1][1].addChild(it)
            else:
                self.addTopLevelItem(it)
            stack.append((level, it))
        self.expandAll()

    def entries(self) -> list[QTreeWidgetItem]:
        out, todo = [], [self.topLevelItem(i) for i in range(self.topLevelItemCount())]
        while todo:
            it = todo.pop(0)
            out.append(it)
            todo[:0] = [it.child(i) for i in range(it.childCount())]
        return out

    def set_pages(self, page_of) -> None:
        """`page_of` gives the page that a line is on, or None."""
        for it in self.entries():
            line = it.data(0, LINE)
            page = page_of(line)
            it.setData(0, PAGE, page)
            it.setData(0, Qt.AccessibleTextRole, f"{it.text(0)}, {where(line, page)}")
