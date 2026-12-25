"""Where the cursors are, shown in the PDF as they move: one's own, and those of the others in a co-working session.

SyncTeX knows lines only. Within a line, the word at the cursor is looked for among the words the PDF has there."""

from __future__ import annotations

import difflib
import re
import unicodedata

from PySide6.QtCore import QObject, QRectF, QTimer

from opentex.core import synctex
from opentex.core.i18n import tr
from opentex.core.translate import FAMILY, SYNCED

from .linked import Glide
from .pdfview import Mark

RX_WORD = re.compile(r"\\[A-Za-z@]+\*?|[^\W_]+")
RX_TYPST = re.compile(r"[#@][^\W\d][\w.:-]*|<[\w.:-]+>|[^\W_]+")
NEAR = 4  # words; what is further away than this from the cursor says nothing about it


def plain(word: str) -> str:
    return unicodedata.normalize("NFKC", word).lower()


def source_words(line: str, typst: bool = False) -> list[tuple[int, str]]:
    """The words of a line of source and where they begin, without commands and comments."""
    if typst:
        end = re.search(r"(?<![:\\])//", line)
        words = RX_TYPST.finditer(line[: end.start()] if end else line)
        return [(m.start(), plain(m[0])) for m in words if m[0][0] not in "#@<"]
    end = re.search(r"(?<!\\)%", line)
    line = line[: end.start()] if end else line
    return [(m.start(), plain(m[0])) for m in RX_WORD.finditer(line) if not m[0].startswith("\\")]


def find_word(line: str, column: int, printed: list[str], typst: bool = False) -> int | None:
    """Which of the printed words is at `column` (0-based) of the source line."""
    words = source_words(line, typst)
    if not words or not printed:
        return None
    here = max((i for i, (start, _w) in enumerate(words) if start <= column), default=0)
    match = difflib.SequenceMatcher(None, [w for _s, w in words], printed, autojunk=False)
    pairs = [(b.a + k, b.b + k) for b in match.get_matching_blocks() for k in range(b.size)]
    best = min(pairs, key=lambda p: abs(p[0] - here), default=None)
    return best[1] if best and abs(best[0] - here) <= NEAR else None


class Position(QObject):
    def __init__(self, ws):
        super().__init__(ws)
        self.ws = ws
        self.on = bool(ws.settings.live_position)
        self._glide = Glide(self)
        self._timer = QTimer(self, singleShot=True, interval=30, timeout=self.show)
        self._follow = False
        self.forget()

    def forget(self) -> None:
        """There is another PDF."""
        self._words: dict[int, list[tuple[QRectF, str]]] = {}
        self._boxes: dict[tuple[str, int], list] = {}

    def set_on(self, on: bool) -> None:
        self.on = on
        self._follow = True
        self.show()

    def moved(self, own: bool = True) -> None:
        if self.on:
            self._follow |= own
            self._timer.start()

    def show(self) -> None:
        ws = self.ws
        follow, self._follow = self._follow, False
        if not self.on or not ws._syncdata or not ws.pdf.pages or FAMILY[ws.project.meta.format] not in SYNCED:
            ws.pdf.set_marks([])
            return
        marks: list[Mark] = []
        if ws.session:
            for p in ws.session.others.values():
                text = ws.session.texts.get(p.file)
                if text is not None:
                    begin = text.rfind("\n", 0, p.pos) + 1
                    line = text[begin:].split("\n", 1)[0]
                    marks += self._place(p.file, text.count("\n", 0, begin) + 1, line, p.pos - begin, p.colour, p.name)
        ed = ws.current_editor()
        if ed and ed.path:
            cur = ed.textCursor()
            name = ws._my_name() or tr("You")
            mine = self._place(ws.rel(ed.path), cur.blockNumber() + 1, cur.block().text(), cur.positionInBlock(), ws.colors.accent, name)
            marks += mine
            if follow and mine and not ws.scroll_link:
                to = ws.pdf.scroll_to_show(next((m for m in mine if m.strong), mine[0]))
                if to is not None:
                    self._glide.to(ws.pdf.scroll.verticalScrollBar(), to)
        ws.pdf.set_marks(marks)

    def _place(self, rel: str, number: int, line: str, column: int, colour: str, name: str) -> list[Mark]:
        key = (rel, number)
        if key not in self._boxes:
            self._boxes[key] = synctex.forward(self.ws._syncdata, rel, number)
        boxes = [b for b in self._boxes[key] if 1 <= b.page <= len(self.ws.pdf.pages)]
        places = [(b.page, QRectF(b.x, b.y, max(b.width, 4), max(b.height, 6))) for b in boxes]
        printed = []
        for page, place in places:
            room = place.adjusted(-2, -3, 2, 3)
            printed += [(page, r, w) for r, w in self._on_page(page) if room.contains(r.center())]
        at = find_word(line, column, [w for _p, _r, w in printed], rel.endswith(".typ"))
        marks = []
        if at is not None:
            page, word, _w = printed[at]
            places = [(p, r) for p, r in places if p == page and r.adjusted(-2, -3, 2, 3).contains(word.center())]
            marks = [Mark(page, word, colour, name)]
        return [Mark(p, r, colour, name, strong=False) for p, r in places] + marks

    def _on_page(self, page: int) -> list[tuple[QRectF, str]]:
        if page not in self._words:
            out = self._words[page] = []
            for x0, y0, x1, y1, word in self.ws.pdf.renderer.words(page - 1):
                rect = QRectF(x0, y0, x1 - x0, y1 - y0)
                out += [(rect, w) for _s, w in source_words(plain(word).replace("%", " "))]
        return self._words[page]
