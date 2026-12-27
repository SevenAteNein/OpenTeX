"""The report in the Issues tab, with the AI assistant's symbol at the end of each entry once the assistant is active."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QUrl
from PySide6.QtGui import QTextDocument
from PySide6.QtWidgets import QTextBrowser

from opentex.core.i18n import tr

from .bubble import RIGHT
from .widgets import icon

SYMBOL = QUrl("opentex:sparkles")
SIZE = 16


class Issues(QTextBrowser):
    tip_side = RIGHT

    def __init__(self):
        super().__init__()
        self._colour = ""

    def set_symbol(self, colour: str) -> None:
        """"" is none."""
        self._colour = colour

    def loadResource(self, kind, url):  # noqa: N802
        if url == SYMBOL and self._colour:
            return icon("sparkles", self._colour, SIZE, 3.0).pixmap(SIZE * 3, SIZE * 3).toImage()
        return super().loadResource(kind, url)

    def setHtml(self, text: str) -> None:  # noqa: N802
        if self._colour:  # another colour: the document would keep the old one
            self.document().addResource(QTextDocument.ImageResource, SYMBOL, self.loadResource(QTextDocument.ImageResource, SYMBOL))
        super().setHtml(text)

    def entry(self, i: int, text: str) -> str:
        if not self._colour:
            return text
        symbol = f"<a href='ask:{i}'><img src='{SYMBOL.toString()}' width='{SIZE}' height='{SIZE}'></a>"
        return (
            f"<table width='100%' cellspacing='0' cellpadding='0'><tr><td style='padding-bottom: 9px'>{text}</td>"
            f"<td width='{SIZE + 6}' align='right' valign='bottom' style='padding-bottom: 9px'>{symbol}</td></tr></table>"
        )

    def symbol_at(self, at: QPoint) -> QRect:
        """The place of the symbol there, or an empty one."""
        if not self.anchorAt(at).startswith("ask:"):
            return QRect()
        cur = self.cursorForPosition(at)
        for n in (cur.position(), cur.position() - 1):  # it is nearer to one of the symbol's sides
            if n >= 0 and self.document().characterAt(n) in ("\ufffc", 0xFFFC):
                cur.setPosition(n)
                before = self.cursorRect(cur)
                return QRect(before.left(), before.bottom() - SIZE - 1, SIZE, SIZE + 2) | QRect(at, at)
        return QRect(at, at)

    def tip_at(self, at: QPoint) -> tuple[str, QRect]:
        where = self.symbol_at(at)
        return (tr("Ask for an explanation from your AI Assistant?") if where.isValid() else ""), where
