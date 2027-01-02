"""LaTeX source editor: highlighting, line numbers, completion, snippets, find/replace."""

from __future__ import annotations

import bisect
import html
import re
import time
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QMimeData, QPoint, QRect, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QDesktopServices,
    QFont,
    QFontDatabase,
    QFontMetrics,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QShortcut,
    QStandardItem,
    QStandardItemModel,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextOption,
)
from PySide6.QtWidgets import (
    QApplication,
    QCompleter,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QTextEdit,
    QToolButton,
    QWidget,
)

from opentex.core import latex_data, packages
from opentex.core.i18n import ntr, tr
from opentex.core.latex import VERBATIM_ENVIRONMENTS

from .bounce import bounce
from .bubble import SHADE
from .completion import PAD, CompletionList
from .pinch import Pinch
from .shade import Shades
from .theme import Colors, mono_family
from .undo import Steps

# ───────────────────────────── highlighting ─────────────────────────────

_ST_NORMAL, _ST_DISPLAY_MATH, _ST_VERBATIM = 0, 1, 2


def _fmt(color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
    f = QTextCharFormat()
    f.setForeground(QColor(color))
    if bold:
        f.setFontWeight(QFont.Bold)
    if italic:
        f.setFontItalic(True)
    return f


def _units(text: str) -> int:
    """How long Qt thinks a text is: it counts in UTF-16."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


LONGEST = 20_000  # characters of a line that get colours
MOST = 3000  # colours in one line: Qt goes through all of them for each row on the screen
UNDERLINED = 1000  # characters of a line with a mistake: a wave takes long to paint
RUN = 20_000  # characters without a space: Qt looks for a place to break such a line for minutes
NARROW = 90  # pixels that the text needs beside the line numbers
SEVERAL = 300  # from so many marks on, only those near to what is in view are drawn


def unbroken(text: str) -> bool:
    """Whether there is a very long run without a space, such as a picture that is written as text"""
    return any(len(line) > RUN and max(map(len, line.split()), default=0) > RUN for line in text.split("\n"))


class Gradual(QSyntaxHighlighter):
    """Colours for documents of any length. Qt would do all of it at once, and the window would wait: here, a long document gets
    them bit by bit, what is in view first."""

    MANY_LINES, MANY_CHARACTERS = 2000, 200_000
    AT_ONCE = 0.03  # seconds
    SLICE = 0.008

    def __init__(self, doc: QTextDocument, colors: Colors):
        super().__init__(doc)
        self._reached: QTextCursor | None = None  # the first line that has not had its turn, if there is one
        self._began = self._last = 0.0
        self._skips = False
        self._only = False
        self._more = QTimer(self, singleShot=True, interval=6, timeout=self._go_on)
        self.set_colors(colors)

    def highlightBlock(self, text: str) -> None:  # noqa: N802
        now = time.perf_counter()
        first = now - self._last > 0.002  # Qt asks for one line after the other
        if first:
            self._began, self._skips = now, False
        self._last = now
        if not first and self._skips:
            return
        if not first and self._only:
            return
        if self._reached is not None and not first and self.currentBlock().position() > self._reached.position():
            self._skips = True
            return
        if now - self._began > self.AT_ONCE and self._large():
            self._reach(self.currentBlock())
            self._skips = True
            return
        self._given = 0
        self.colour(text)
        self._last = time.perf_counter()

    def colour(self, text: str) -> None:
        raise NotImplementedError

    def setFormat(self, start: int, count: int, how) -> None:  # noqa: N802
        self._given += 1
        if self._given <= MOST:
            super().setFormat(start, count, how)

    def _large(self) -> bool:
        d = self.document()
        return d.blockCount() > self.MANY_LINES or d.characterCount() > self.MANY_CHARACTERS

    def _reach(self, block) -> None:
        if self._reached is None or block.position() < self._reached.position():
            self._reached = QTextCursor(block)
        self._more.start()

    def waiting(self) -> bool:
        """Whether there is still something without its colours"""
        return self._reached is not None

    def _one(self, block) -> None:
        self._last = 0.0
        self.rehighlightBlock(block)

    def _go_on(self) -> None:
        if self._reached is None or self.document() is None:
            return
        doc, until = self.document(), time.perf_counter() + self.SLICE
        was = doc.blockSignals(True)  # nobody has written anything
        try:
            block = self._reached.block()
            while block.isValid() and time.perf_counter() < until:
                self._reached.setPosition(block.position())
                self._one(block)
                block = block.next()
        finally:
            doc.blockSignals(was)
        if block.isValid():
            self._reached.setPosition(block.position())
            self._more.start()
        else:
            self._reached = None

    def see(self, first, last: int) -> None:
        """Colour the lines in view from the block `first` to the number `last`, though it is not their turn yet."""
        if self._reached is None or first.blockNumber() + 200 < last:
            return
        doc, block = self.document(), first
        was = doc.blockSignals(True)
        self._only = True
        try:
            while block.isValid() and block.blockNumber() <= last:
                if block.userState() == -1 and block.position() >= self._reached.position():
                    self._one(block)
                block = block.next()
        finally:
            self._only = False
            doc.blockSignals(was)


class LatexHighlighter(Gradual):
    RX_CMD = re.compile(r"\\(?:[A-Za-z@]+\*?|.)")
    RX_ENV = re.compile(r"\\(begin|end)\s*\{([^}]*)\}")
    RX_INLINE_MATH = re.compile(r"(?<!\\)\$(?:\\.|[^$\\])+?(?<!\\)\$|\\\((?:.*?)\\\)")
    RX_SECTION = re.compile(r"\\(?:part|chapter|section|subsection|subsubsection|paragraph|frametitle)\*?\s*(?:\[[^\]]*\])?\s*\{[^}]*\}")
    RX_BRACE = re.compile(r"[{}\[\]]")
    RX_NUMBER = re.compile(r"(?<![\w\\])-?\d+(?:\.\d+)?(?:pt|em|ex|cm|mm|in|bp|sp|pc|dd|cc|mu)?\b")

    def set_colors(self, c: Colors) -> None:
        self.f_cmd = _fmt(c.command)
        self.f_env = _fmt(c.environment)
        self.f_math = _fmt(c.math)
        self.f_comment = _fmt(c.comment)
        self.f_brace = _fmt(c.brace)
        self.f_number = _fmt(c.number)
        self.f_section = _fmt(c.text, bold=True)
        self.f_verbatim = _fmt(c.argument)
        self.rehighlight()

    def colour(self, text: str) -> None:
        prev = self.previousBlockState()
        start = 0
        state = _ST_NORMAL
        if prev == _ST_VERBATIM:
            m = re.search(r"\\end\{(" + "|".join(re.escape(e) for e in VERBATIM_ENVIRONMENTS) + r")\}", text)
            if not m:
                self.setFormat(0, len(text), self.f_verbatim)
                self.setCurrentBlockState(_ST_VERBATIM)
                return
            self.setFormat(0, m.start(), self.f_verbatim)
            start = m.start()
        elif prev == _ST_DISPLAY_MATH:
            m = re.search(
                r"(?<!\\)\\\]|(?<!\\)\$\$|\\end\{(?:equation|align|gather|multline|eqnarray|displaymath|flalign|alignat)\*?\}", text
            )
            if not m:
                self.setFormat(0, len(text), self.f_math)
                self.setCurrentBlockState(_ST_DISPLAY_MATH)
                return
            self.setFormat(0, m.end(), self.f_math)
            start = m.end()

        if len(text) - start > LONGEST:
            text = text[: start + LONGEST]
        body = text[start:]
        # Comment position (unescaped %).
        cpos = len(text)
        for m in re.finditer(r"(?<!\\)(?:\\\\)*%", body):
            cpos = start + m.end() - 1
            break
        code = text[start:cpos]

        for m in self.RX_NUMBER.finditer(code):
            self.setFormat(start + m.start(), m.end() - m.start(), self.f_number)
        for m in self.RX_BRACE.finditer(code):
            self.setFormat(start + m.start(), 1, self.f_brace)
        for m in self.RX_CMD.finditer(code):
            self.setFormat(start + m.start(), m.end() - m.start(), self.f_cmd)
        for m in self.RX_SECTION.finditer(code):
            self.setFormat(start + m.start(), m.end() - m.start(), self.f_section)
        for m in self.RX_ENV.finditer(code):
            self.setFormat(start + m.start(2), len(m.group(2)), self.f_env)
        for m in self.RX_INLINE_MATH.finditer(code):
            self.setFormat(start + m.start(), m.end() - m.start(), self.f_math)

        # Multi-line constructs opened on this line.
        mv = re.search(r"\\begin\{(" + "|".join(re.escape(e) for e in VERBATIM_ENVIRONMENTS) + r")\}", code)
        if mv and "\\end{" + mv.group(1) + "}" not in code[mv.end() :]:
            self.setFormat(start + mv.end(), cpos - start - mv.end(), self.f_verbatim)
            state = _ST_VERBATIM
        else:
            openers = list(
                re.finditer(
                    r"(?<!\\)\\\[|(?<!\\)\$\$|\\begin\{(?:equation|align|gather|multline|eqnarray|displaymath|flalign|alignat)\*?\}", code
                )
            )
            md = openers[-1] if openers else None
            if md is not None:
                tail = code[md.end() :]
                if not re.search(
                    r"(?<!\\)\\\]|(?<!\\)\$\$|\\end\{(?:equation|align|gather|multline|eqnarray|displaymath|flalign|alignat)\*?\}", tail
                ):
                    self.setFormat(start + md.end(), len(tail), self.f_math)
                    state = _ST_DISPLAY_MATH
                else:
                    close = re.search(
                        r"(?<!\\)\\\]|(?<!\\)\$\$|\\end\{(?:equation|align|gather|multline|eqnarray|displaymath|flalign|alignat)\*?\}", tail
                    )
                    self.setFormat(start + md.end(), close.start(), self.f_math)
        if cpos < len(text):
            self.setFormat(cpos, len(text) - cpos, self.f_comment)
        self.setCurrentBlockState(state)


class TypstHighlighter(Gradual):
    RX = re.compile(
        r"(?P<comment>//.*)|(?P<open>/\*)|(?P<raw>`[^`]*`)|(?P<string>\"(?:\\.|[^\"\\])*\")|(?P<math>(?<!\\)\$(?:\\.|[^$\\])*\$)"
        r"|(?P<code>#[A-Za-z_][\w.-]*)|(?P<ref>@[\w:.-]*\w|<[\w:.-]+>)|(?P<number>(?<!\w)\d+(?:\.\d+)?(?:pt|em|cm|mm|in|fr|deg|%)?)|(?P<brace>[{}\[\]])"
    )

    def set_colors(self, c: Colors) -> None:
        self.formats = {
            "comment": _fmt(c.comment), "raw": _fmt(c.argument), "string": _fmt(c.argument), "math": _fmt(c.math), "code": _fmt(c.command),
            "ref": _fmt(c.environment), "number": _fmt(c.number), "brace": _fmt(c.brace),
        }  # fmt: skip
        self.f_heading = _fmt(c.text, bold=True)
        self.rehighlight()

    def colour(self, text: str) -> None:
        i = 0
        if self.previousBlockState() == 1:  # inside /* … */
            end = text.find("*/")
            i = len(text) if end < 0 else end + 2
            self.setFormat(0, i, self.formats["comment"])
            if end < 0:
                self.setCurrentBlockState(1)
                return
        self.setCurrentBlockState(0)
        text = text[: i + LONGEST]
        if re.match(r"\s*=+ ", text[i:]):
            self.setFormat(i, len(text) - i, self.f_heading)
        while m := self.RX.search(text, i):
            kind, i = m.lastgroup, m.end()
            if kind == "comment" and text[max(0, m.start() - 1) : m.start()] == ":":  # https://
                continue
            if kind == "open":
                end = text.find("*/", i)
                i = len(text) if end < 0 else end + 2
                self.setFormat(m.start(), i - m.start(), self.formats["comment"])
                if end < 0:
                    self.setCurrentBlockState(1)
                continue
            self.setFormat(m.start(), i - m.start(), self.formats[kind])


# ───────────────────────────── line numbers ─────────────────────────────


class _Gutter(QWidget):
    def __init__(self, editor: "CodeEditor"):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.editor.gutter_width(), 0)

    def paintEvent(self, ev):  # noqa: N802
        self.editor.paint_gutter(ev)

    def mousePressEvent(self, ev):  # noqa: N802
        cur = self.editor.cursorForPosition(ev.position().toPoint() if hasattr(ev, "position") else ev.pos())
        cur.movePosition(QTextCursor.StartOfBlock)
        cur.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
        self.editor.setTextCursor(cur)


# ───────────────────────────── editor ─────────────────────────────

_PAIRS = {"{": "}", "[": "]", "(": ")", "$": "$"}
ROLE_INSERT = Qt.UserRole + 1
ROLE_KIND = Qt.UserRole + 2


def plain_copy(ed: QPlainTextEdit) -> QMimeData:
    """What is selected, as the text it is. Qt would make a web page and an OpenDocument file of it as well: with a long text, that takes
    as long as a minute."""
    data = QMimeData()
    data.setText(ed.textCursor().selectedText().replace("\u2029", "\n").replace("\u2028", "\n"))
    return data


class CodeEditor(QPlainTextEdit):
    """A QPlainTextEdit tuned for LaTeX."""

    cursor_line_changed = Signal(int, int)  # line, column (1-based)

    comment_wanted = Signal()
    comment_entered = Signal(str)  # the comment whose passage holds the caret, or ""
    text_replaced = Signal()  # setPlainText: marks are gone

    def __init__(self, colors: Colors, path: Path | None = None, parent=None):
        super().__init__(parent)
        self.path = path
        self.colors = colors
        self.auto_close = True
        self.tab_width = 2
        self.picked: list[QTextCursor] = []  # selected with Ctrl before the one that is selected now
        self.hits: list[tuple[int, int]] = []  # what is searched for, in Qt's positions
        self.macros: Callable[[], list] | None = None  # the actions for the context menu
        self.diagnostics: dict[int, tuple[str, str]] = {}  # line → (severity, message)
        self.carets: list[tuple[int, str, str]] = []  # (position, colour, name) of the people co-working
        self.context_provider: Callable[[str], list[tuple[str, str]]] | None = None
        self.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.setFrameShape(QPlainTextEdit.NoFrame)
        font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        font.setPointSize(13)
        self.setFont(font)
        self.typst = path is not None and path.suffix == ".typ"
        self._seeing = False
        self.highlighter = (TypstHighlighter if self.typst else LatexHighlighter)(self.document(), colors)
        # Commented passages: comment → (start, end, tool tip). The cursors move along with every edit.
        self.shades = Shades(self)
        self.steps = Steps(self.document())
        self.document().contentsChange.connect(self._added)
        self._marks: dict[str, tuple[QTextCursor, QTextCursor, str]] = {}
        self._entered = ""
        self.gutter = _Gutter(self)
        self.pinch = Pinch(self)
        self.blockCountChanged.connect(self._update_gutter_width)
        self.updateRequest.connect(self._update_gutter)
        self._moved = QTimer(self, singleShot=True, interval=0, timeout=self._tint)
        self.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.cursorPositionChanged.connect(self._on_cursor)
        self._update_gutter_width()
        self._setup_completer()
        self._on_cursor()

    # ── appearance ──

    def apply_settings(self, family: str, size: int, wrap: bool, tab_width: int, auto_close: bool) -> None:
        f = QFont(family or mono_family())
        f.setStyleHint(QFont.Monospace)
        f.setPointSize(size)
        self.setFont(f)
        self.setLineWrapMode(QPlainTextEdit.WidgetWidth if wrap else QPlainTextEdit.NoWrap)
        self.tab_width = tab_width
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * tab_width)
        self.auto_close = auto_close
        self._update_gutter_width()

    def set_font_size(self, points: int) -> None:
        """Bigger or smaller letters; the line in view at the top stays there."""
        top = self.firstVisibleBlock()
        f = self.font()
        f.setPointSize(points)
        self.setFont(f)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * self.tab_width)
        self._update_gutter_width()
        self.verticalScrollBar().setValue(top.firstLineNumber())

    def set_colors(self, c: Colors) -> None:
        self.colors = c
        if hasattr(self, "completer"):
            self.completer.popup().set_colors(c)
        self.highlighter.set_colors(c)
        self._on_cursor()

    def gutter_width(self) -> int:
        digits = max(3, len(str(self.blockCount())))
        wide = 20 + QFontMetrics(self._number_font()).horizontalAdvance("9") * digits
        return wide if self.width() - wide >= NARROW else 0  # the text comes before its numbers

    def _number_font(self) -> QFont:
        f = QFont(QApplication.font())
        f.setPointSizeF(self.font().pointSizeF())
        return f

    def _update_gutter_width(self, *_):
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)

    def _update_gutter(self, rect, dy):
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())

    def resizeEvent(self, ev):  # noqa: N802
        if self.viewportMargins().left() != self.gutter_width():
            self._update_gutter_width()
        super().resizeEvent(ev)
        cr = self.contentsRect()
        self.gutter.setGeometry(QRect(cr.left(), cr.top(), self.gutter_width(), cr.height()))

    def paint_gutter(self, ev) -> None:
        p = QPainter(self.gutter)
        c = self.colors
        p.fillRect(ev.rect(), QColor(c.surface))
        block = self.firstVisibleBlock()
        num = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        cur = self.textCursor().blockNumber()
        fh = self.fontMetrics().height()
        p.setFont(self._number_font())
        while block.isValid() and top <= ev.rect().bottom():
            if block.isVisible() and bottom >= ev.rect().top():
                diag = self.diagnostics.get(num + 1)
                if diag:
                    col = QColor(c.error if diag[0] == "error" else c.warning)
                    p.setBrush(col)
                    p.setPen(Qt.NoPen)
                    p.drawEllipse(3, top + fh // 2 - 3, 6, 6)
                # Numbers fade with their distance from the caret's line.
                p.setPen(QColor(c.text if num == cur else c.muted))
                p.setOpacity({0: 1.0, 1: 0.7, 2: 0.5}.get(abs(num - cur), 0.3))
                p.drawText(0, top, self.gutter.width() - 8, fh, Qt.AlignRight, str(num + 1))
                p.setOpacity(1.0)
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            num += 1

    def _on_cursor(self) -> None:
        self._tint()
        self.gutter.update()
        tc = self.textCursor()
        self.cursor_line_changed.emit(tc.blockNumber() + 1, tc.positionInBlock() + 1)

    def _tint(self) -> None:
        """Mistakes, hits, comments, and brackets"""
        sels = []
        doc = self.document()
        marks = self.diagnostics.items()
        if len(marks) > SEVERAL:
            top = self.firstVisibleBlock().blockNumber() + 1
            marks = [(n, m) for n, m in marks if top - 60 <= n <= top + 200]
        for line, (sev, _msg) in marks:
            block = doc.findBlockByNumber(line - 1)
            if not block.isValid():
                continue
            s = QTextEdit.ExtraSelection()
            s.format.setUnderlineStyle(QTextCharFormat.WaveUnderline)
            s.format.setUnderlineColor(QColor(self.colors.error if sev == "error" else self.colors.warning))
            cur = QTextCursor(block)
            text = block.text()[:UNDERLINED]
            lead = len(text) - len(text.lstrip())
            cur.setPosition(block.position() + lead)
            cur.setPosition(block.position() + len(text), QTextCursor.KeepAnchor)
            s.cursor = cur
            sels.append(s)
        sels.extend(self._tinted())
        sels.extend(self._mark_selections())
        sels.extend(self._bracket_match())
        self.setExtraSelections(sels)

    def _scrolled(self, _v: int = 0) -> None:
        if max(len(self.diagnostics), len(self.hits)) > SEVERAL:
            self._moved.start()  # Qt may be in the middle of a change of the text, and would crash

    def _see(self) -> None:
        self._seeing = False
        first = self.firstVisibleBlock()
        line = max(1.0, self.blockBoundingRect(first).height() / max(1, first.lineCount()))
        self.highlighter.see(first, first.blockNumber() + min(150, int(self.viewport().height() / line) + 1))

    def _bracket_match(self) -> list:
        doc = self.document()
        pos = self.textCursor().position()
        pairs = {"{": ("}", 1), "}": ("{", -1), "[": ("]", 1), "]": ("[", -1)}
        for p in (pos, pos - 1):
            ch = doc.characterAt(p)
            if ch in pairs:
                other, step = pairs[ch]
                depth, q = 0, p
                limit = 20000
                while 0 <= q < doc.characterCount() and limit:
                    c2 = doc.characterAt(q)
                    if c2 == ch:
                        depth += 1
                    elif c2 == other:
                        depth -= 1
                        if depth == 0:
                            out = []
                            for at in (p, q):
                                s = QTextEdit.ExtraSelection()
                                s.format.setBackground(QColor(self.colors.border))
                                cur = QTextCursor(doc)
                                cur.setPosition(at)
                                cur.setPosition(at + 1, QTextCursor.KeepAnchor)
                                s.cursor = cur
                                out.append(s)
                            return out
                    q += step
                    limit -= 1
                return []
        return []

    def set_diagnostics(self, diags: dict[int, tuple[str, str]]) -> None:
        self.diagnostics = diags
        self._on_cursor()
        self.gutter.update()

    def event(self, ev):
        if ev.type() == ev.Type.ToolTip:
            cur = self.cursorForPosition(ev.pos() - self.viewport().pos())
            d = self.diagnostics.get(cur.blockNumber() + 1)
            word = self._word_at(cur)
            tip = None
            mark = self._mark_at(cur.position())
            if mark:
                tip = self._marks[mark][2]
            elif d:
                tip = d[1]
            elif word:
                cmd = latex_data.get_command(word)
                if cmd and (cmd.detail or cmd.symbol):
                    tip = f"\\{cmd.name}  {cmd.symbol or ''}\n{cmd.detail or ''}" + (
                        tr("\nPackage: {package}", package=cmd.package) if cmd.package else ""
                    )
            if tip:
                from PySide6.QtWidgets import QToolTip

                QToolTip.showText(ev.globalPos(), tip, self)
            else:
                from PySide6.QtWidgets import QToolTip

                QToolTip.hideText()
            return True
        return super().event(ev)

    @staticmethod
    def _word_at(cur: QTextCursor) -> str:
        text = cur.block().text()
        i = cur.positionInBlock()
        j = i
        while i > 0 and (text[i - 1].isalpha() or text[i - 1] == "@"):
            i -= 1
        while j < len(text) and text[j].isalpha():
            j += 1
        if i > 0 and text[i - 1] == "\\":
            return text[i:j]
        return ""

    # ── comments ──

    def setPlainText(self, text: str) -> None:  # noqa: N802
        if run := unbroken(text):
            self.setWordWrapMode(QTextOption.WrapAnywhere)
        super().setPlainText(text)
        if not run:  # only now, or what was there before would be laid out once more
            self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.steps.forget()
        self._marks = {}
        self.text_replaced.emit()

    def _ready_for(self, text: str) -> None:
        """Before it comes into the document: Qt lays it out at once, and with the usual way to break lines that takes minutes."""
        if len(text) > RUN and self.wordWrapMode() != QTextOption.WrapAnywhere and unbroken(text):
            self.setWordWrapMode(QTextOption.WrapAnywhere)

    def _ready_to_lose(self, breaks: bool = False) -> None:
        """Before what is selected goes, or a line is broken in two"""
        cur = self.textCursor()
        a, b = cur.selectionStart(), cur.selectionEnd()
        if b - a > RUN or breaks and cur.block().length() > RUN:
            self._loosen(a, b)

    def _lose_much(self) -> bool:
        """Take out what is selected if that would hold up the window: Qt joins the line in which it begins with each of the others, one
        after the other. So the whole lines go first."""
        cur = self.textCursor()
        a, b = cur.selectionStart(), cur.selectionEnd()
        doc = self.document()
        first = doc.findBlock(a)
        if self.isReadOnly() or first.length() <= RUN or doc.findBlock(b).blockNumber() - first.blockNumber() < 500:
            return False
        self._loosen(a, b)
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        for start, end in ((first.position() + first.length(), b), (a, first.position() + first.length())):
            edit.setPosition(start)
            edit.setPosition(end, QTextCursor.KeepAnchor)
            edit.removeSelectedText()
        edit.endEditBlock()
        self.setTextCursor(edit)
        return True

    def _lose_picked(self) -> None:
        edit = QTextCursor(self.document())
        edit.beginEditBlock()
        for c in reversed(self.passages()):
            c.removeSelectedText()
        edit.endEditBlock()
        self._unpick()

    def cut(self) -> None:
        if self.picked and not self.isReadOnly():
            self.copy()
            self._lose_picked()
        elif self.textCursor().hasSelection() and not self.isReadOnly():
            self.copy()
            if not self._lose_much():
                self._ready_to_lose()
                self.textCursor().removeSelectedText()

    def createMimeDataFromSelection(self):  # noqa: N802
        self._copied = plain_copy(self)  # who asks for it must not lose it
        return self._copied

    def insertFromMimeData(self, source) -> None:  # noqa: N802
        self._lose_much()
        self._ready_to_lose()
        self._ready_for(source.text())
        super().insertFromMimeData(source)

    def insertPlainText(self, text: str) -> None:  # noqa: N802
        self._lose_much()
        self._ready_to_lose()
        self._ready_for(text)
        super().insertPlainText(text)

    def _added(self, start: int, _removed: int, added: int) -> None:
        """A long run without a space may have been pasted."""
        if added > RUN and self.wordWrapMode() != QTextOption.WrapAnywhere and unbroken(self.text()):
            QTimer.singleShot(0, self, lambda: self.setWordWrapMode(QTextOption.WrapAnywhere))

    def _qt_positions(self, text: str, positions: list[int]) -> list[int]:
        """Code points to Qt's UTF-16 units."""
        if self.document().characterCount() - 1 == len(text):
            return positions
        return [len(text[:n].encode("utf-16-le", "surrogatepass")) // 2 for n in positions]

    def _code_points(self, positions: list[int]) -> list[int]:
        raw = self.document().toRawText()
        if self.document().characterCount() - 1 == len(raw):
            return positions
        units = raw.encode("utf-16-le", "surrogatepass")
        return [len(units[: 2 * n].decode("utf-16-le", "replace")) for n in positions]

    def set_marks(self, marks: list[tuple[str, int, int, str]]) -> None:
        """Highlight commented passages: (comment, start, end, tool tip), positions in code points."""
        at = self._qt_positions(self.text(), [n for _, a, b, _ in marks for n in (a, b)])
        last = self.document().characterCount() - 1
        self._marks = {}
        for i, (cid, _, _, tip) in enumerate(marks):
            pair = []
            for n in at[2 * i : 2 * i + 2]:
                cur = QTextCursor(self.document())
                cur.setPosition(min(n, last))
                pair.append(cur)
            pair[1].setKeepPositionOnInsert(True)  # typing right behind the passage does not extend it
            self._marks[cid] = (*pair, tip)
        self._on_cursor()

    def marks(self) -> dict[str, tuple[int, int]]:
        """Where the passages are now, in code points."""
        at = self._code_points([c.position() for a, b, _ in self._marks.values() for c in (a, b)])
        return {cid: (at[2 * i], at[2 * i + 1]) for i, cid in enumerate(self._marks)}

    def selected_span(self) -> tuple[int, int]:
        cur = self.textCursor()
        a, b = self._code_points([cur.selectionStart(), cur.selectionEnd()])
        return a, b

    def select_span(self, start: int, end: int) -> None:
        a, b = self._qt_positions(self.text(), [start, end])
        last = self.document().characterCount() - 1
        cur = QTextCursor(self.document())
        cur.setPosition(min(a, last))
        cur.setPosition(min(b, last), QTextCursor.KeepAnchor)
        self.setTextCursor(cur)
        self.centerCursor()
        self.setFocus()

    def _mark_at(self, pos: int) -> str:
        """The innermost commented passage around a Qt position."""
        around = [
            (b.position() - a.position(), cid) for cid, (a, b, tip) in self._marks.items() if tip and a.position() <= pos < b.position()
        ]
        return min(around)[1] if around else ""

    def _mark_selections(self) -> list:
        entered = self._mark_at(self.textCursor().position())
        sels = []
        for cid, (a, b, tip) in self._marks.items():
            if tip and a.position() < b.position():
                s = QTextEdit.ExtraSelection()
                tint = QColor(self.colors.accent)
                tint.setAlpha(110 if cid == entered else 55)
                s.format.setBackground(tint)
                s.cursor = QTextCursor(self.document())
                s.cursor.setPosition(a.position())
                s.cursor.setPosition(b.position(), QTextCursor.KeepAnchor)
                sels.append(s)
        if entered != self._entered:
            self._entered = entered
            self.comment_entered.emit(entered)
        return sels

    def contextMenuEvent(self, ev):  # noqa: N802
        menu = self.createStandardContextMenu(ev.pos())
        if self.picked:  # Qt's own Copy knows only the last passage
            old = next((a for a in menu.actions() if a.objectName() == "edit-copy"), None)
            if old:
                new = QAction(old.icon(), old.text(), menu, triggered=lambda: self.copy())
                menu.insertAction(old, new)
                menu.removeAction(old)
        menu.addSeparator()
        if self.macros:
            own = self.macros()
            menu.addActions(own[:4])  # bold, italic, and so on
            if own[4:]:
                more = menu.addMenu(tr("Macros"))
                more.addActions(own[4:])
            menu.addSeparator()
        menu.addAction(tr("Comment…"), self.comment_wanted.emit)
        found = self._package_at(ev.pos())
        if found:
            page = found[0].page
            menu.addAction(tr("Open “{package}” on CTAN", package=found[0].name), lambda: QDesktopServices.openUrl(QUrl(page)))
        menu.exec(ev.globalPos())
        menu.deleteLater()

    # ── co-working ──

    def back(self, steps: int = 1) -> None:
        """Undo so many steps."""
        for _ in range(steps):
            self.undo()
        self.ensureCursorVisible()

    def forth(self, steps: int = 1) -> None:
        for _ in range(steps):
            self.redo()
        self.ensureCursorVisible()

    def text(self) -> str:
        """The document as it is: toPlainText() would turn no-break spaces into spaces."""
        return self.document().toRawText().replace("\u2029", "\n")

    def caret(self) -> int:
        """The caret's position in code points (Qt counts UTF-16 units)."""
        n = self.textCursor().position()
        raw = self.document().toRawText().encode("utf-16-le", "surrogatepass")[: 2 * n]
        return len(raw.decode("utf-16-le", "replace"))

    def apply_operation(self, op: list) -> None:
        """Carry out somebody else's edit (core/ot.py), leaving this caret where it belongs."""
        units = lambda s: len(s.encode("utf-16-le", "surrogatepass")) // 2  # noqa: E731
        for step in op:
            if isinstance(step, str):
                self._ready_for(step)
        text, i, pos = self.text(), 0, 0
        cur = QTextCursor(self.document())
        cur.beginEditBlock()
        for step in op:
            if isinstance(step, str):
                cur.setPosition(pos)
                cur.insertText(step)
                pos += units(step)
            elif step > 0:
                pos += units(text[i : i + step])
                i += step
            else:
                cur.setPosition(pos)
                cur.setPosition(pos + units(text[i : i - step]), QTextCursor.KeepAnchor)
                cur.removeSelectedText()
                i -= step
        cur.endEditBlock()

    def set_carets(self, carets: list[tuple[int, str, str]]) -> None:
        """Show other people's carets; positions in code points."""
        if not carets and not self.carets:
            return
        text = self.text()
        self.carets = [(len(text[:n].encode("utf-16-le", "surrogatepass")) // 2, colour, name) for n, colour, name in carets]
        self.viewport().update()

    def _caret_place(self, pos: int) -> QRect:
        cur = QTextCursor(self.document())
        cur.setPosition(min(pos, self.document().characterCount() - 1))
        return self.cursorRect(cur)

    def tip_at(self, at: QPoint) -> tuple[str, QRect]:
        """Whose caret is at a point of the viewport."""
        for pos, _colour, name in self.carets:
            r = self._caret_place(pos)
            place = QRect(r.left() - 5, r.top() - 6, 12, r.height() + 8)
            if place.contains(at):
                return name, place
        return self._package_tip(at)

    def _package_at(self, at: QPoint) -> tuple[packages.Package, QTextCursor, int, int] | None:
        """The package or class whose name is there, if a line loads it and CTAN knows it."""
        cur = self.cursorForPosition(at)
        found = packages.loaded_at(cur.block().text(), cur.positionInBlock()) if "{" in cur.block().text() else None
        if not found or (self.path and any((self.path.parent / f"{found[0]}{end}").is_file() for end in (".sty", ".cls"))):
            return None  # a file of the project's own is not what CTAN describes
        p = packages.find(found[0])
        return (p, cur, found[1], found[2]) if p else None

    def _package_tip(self, at: QPoint) -> tuple[str, QRect]:
        found = self._package_at(at)
        if not found or found[1].blockNumber() + 1 in self.diagnostics or self._mark_at(found[1].position()):
            return "", QRect()  # a problem or a comment on this line comes first
        p, cur, start, end = found
        cur.setPosition(cur.block().position() + start)
        place = self.cursorRect(cur)
        cur.setPosition(cur.block().position() + end)
        last = self.cursorRect(cur)
        place = QRect(last.left() - 40, last.top(), 40, last.height()) if last.top() != place.top() else place.united(last)
        if not place.adjusted(-3, -2, 3, 2).contains(at):
            return "", QRect()
        words = f"<b>{html.escape(p.name)}</b> · {html.escape(p.caption)}<br>{html.escape(p.text)}"
        where = tr("From CTAN. Right-click to open its page there.")
        return f"<qt>{words}<br><span style='color:{self.colors.muted}'>{where}</span></qt>", place

    def paintEvent(self, ev):  # noqa: N802
        if self.highlighter.waiting() and not self._seeing:
            self._seeing = True
            QTimer.singleShot(0, self, self._see)
        super().paintEvent(ev)
        if not self.carets:
            return
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        for pos, colour, _name in self.carets:
            r = self._caret_place(pos)
            if self.viewport().rect().intersects(r):
                p.fillRect(QRect(r.left(), r.top(), 2, r.height()), QColor(colour))
                p.setBrush(QColor(colour))
                p.drawRoundedRect(QRect(r.left() - 3, r.top() - 4, 8, 6), 2, 2)

    # ── navigation ──

    def go_to_line(self, line: int, column: int = 1) -> None:
        block = self.document().findBlockByNumber(max(0, line - 1))
        cur = QTextCursor(block)
        cur.movePosition(QTextCursor.Right, n=max(0, min(column - 1, block.length() - 1)))
        self.setTextCursor(cur)
        self.centerCursor()
        self.setFocus()

    def line_at_fraction(self, fraction: float) -> int:
        """The (1-based) line shown at `fraction` of the viewport's height."""
        cur = self.cursorForPosition(QPoint(4, int(self.viewport().height() * fraction)))
        return cur.blockNumber() + 1

    def position_at_fraction(self, fraction: float) -> float:
        """The same, 0-based and with how far into the line it is."""
        y = self.viewport().height() * fraction
        block = self.cursorForPosition(QPoint(4, int(y))).block()
        r = self.blockBoundingGeometry(block).translated(self.contentOffset())
        return block.blockNumber() + max(0.0, min(1.0, (y - r.top()) / max(1.0, r.height())))

    def scroll_value_for(self, position: float, fraction: float) -> float:
        """Where the scroll bar has to be for `position` to be at `fraction` of the viewport's height."""
        block = self.document().findBlockByNumber(max(0, min(self.blockCount() - 1, int(position))))
        lines = max(1, block.lineCount())
        first = block.firstLineNumber() if block.firstLineNumber() >= 0 else block.blockNumber()
        visible = self.viewport().height() / max(1, self.fontMetrics().lineSpacing())
        return first + (position - block.blockNumber()) * lines - visible * fraction

    def scroll_line_to_fraction(self, line: int, fraction: float) -> None:
        """Scroll so that `line` sits at `fraction` of the viewport's height."""
        block = self.document().findBlockByNumber(max(0, line - 1))
        if not block.isValid():
            return
        # The scroll bar counts visual lines, so wrapped lines count too.
        first = block.firstLineNumber()
        if first < 0:
            first = block.blockNumber()
        visible = self.viewport().height() / max(1, self.fontMetrics().lineSpacing())
        bar = self.verticalScrollBar()
        bar.setValue(int(max(bar.minimum(), min(bar.maximum(), first - visible * fraction))))

    def current_line(self) -> int:
        return self.textCursor().blockNumber() + 1

    # ── editing commands ──

    # ── several passages at once ──

    def passages(self) -> list[QTextCursor]:
        """All that is selected, from the beginning to the end of the file"""
        cur = self.textCursor()
        its = [c for c in self.picked if c.hasSelection() and (c.selectionEnd() <= cur.selectionStart() or c.selectionStart() >= cur.selectionEnd())]
        return sorted([*its, *([cur] if cur.hasSelection() else [])], key=lambda c: c.selectionStart())

    def _unpick(self) -> None:
        if self.picked:
            self.picked = []
            self._on_cursor()

    def mousePressEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.LeftButton:
            if ev.modifiers() & Qt.ControlModifier:  # what is selected stays so, beside what is selected next
                self.picked = self.passages()
                plain = QMouseEvent(ev.type(), ev.position(), ev.globalPosition(), ev.button(), ev.buttons(), ev.modifiers() & ~Qt.ControlModifier)
                super().mousePressEvent(plain)
                self._on_cursor()
                return
            self._unpick()
        super().mousePressEvent(ev)

    def copy(self) -> None:
        """As plain text that belongs to Qt: Windows asks for it again when the app, and Python with it, is ending."""
        if not self.picked:
            return super().copy()
        QApplication.clipboard().setText("\n".join(c.selectedText().replace("\u2029", "\n") for c in self.passages()))

    def set_hits(self, spans: list[tuple[int, int]]) -> None:
        """What is searched for, in code points"""
        text, units, last = self.text(), 0, 0
        simple = len(text) == self.document().characterCount() - 1  # nothing counts as two for Qt
        out = list(spans) if simple else []
        for a, b in () if simple else spans[:3000]:
            units += _units(text[last:a])
            wide = _units(text[a:b])
            out.append((units, units + wide))
            units, last = units + wide, b
        if out != self.hits:
            self.hits = out
            self._on_cursor()

    def bounce_selection(self) -> None:
        cur = self.textCursor()
        a, b = QTextCursor(cur), QTextCursor(cur)
        a.setPosition(cur.selectionStart())
        b.setPosition(cur.selectionEnd())
        place = self.cursorRect(a)
        end = self.cursorRect(b)
        place.setRight(end.left() if end.top() == place.top() else self.viewport().width() - 8)
        bounce(self.viewport(), place, "#ffcf33")

    def _tinted(self) -> list:
        out = []
        found, chosen = QColor("#ffcf33"), QColor(self.palette().highlight().color())
        found.setAlpha(70)
        hits = self.hits
        if len(hits) > SEVERAL:
            at = self.firstVisibleBlock().position()
            hits = hits[bisect.bisect_left(hits, (at - 2000, 0)) :][:SEVERAL]
        spans = [(a, b, found) for a, b in hits] + [(c.selectionStart(), c.selectionEnd(), chosen) for c in self.picked]
        for a, b, colour in spans:
            s = QTextEdit.ExtraSelection()
            s.format.setBackground(colour)
            s.cursor = QTextCursor(self.document())
            s.cursor.setPosition(min(a, self.document().characterCount() - 1))
            s.cursor.setPosition(min(b, self.document().characterCount() - 1), QTextCursor.KeepAnchor)
            out.append(s)
        return out

    def wrap_selection(self, before: str, after: str) -> None:
        """Around what is selected; if that is several passages, around each of them, as one step to undo"""
        its = self.passages()
        if len(its) > 1:
            edit = QTextCursor(self.document())
            edit.beginEditBlock()
            for c in reversed(its):
                self._put_around(c, before, after)
            edit.endEditBlock()
            self._unpick()
            return
        cur = self.textCursor() if not its else its[0]
        empty = not cur.hasSelection()
        cur.beginEditBlock()
        self._put_around(cur, before, after)
        cur.endEditBlock()
        if empty:
            cur.setPosition(cur.position() - _units(after))
        self.setTextCursor(cur)

    @staticmethod
    def _put_around(cur: QTextCursor, before: str, after: str) -> None:
        """What is between them stays in the document, and with it the comments on it."""
        start, end = cur.selectionStart(), cur.selectionEnd()
        cur.setPosition(end)
        cur.insertText(after)
        cur.setPosition(start)
        cur.insertText(before)
        cur.setPosition(end + _units(before) + _units(after))

    def insert_beside(self, at: int, text: str) -> None:
        """Insert elsewhere in the file as part of the last step, with the cursor staying where it is."""
        cur = QTextCursor(self.document())
        cur.joinPreviousEditBlock()
        cur.setPosition(_units(self.text()[:at]))
        cur.insertText(text)
        cur.endEditBlock()

    def change(self, edits: list[tuple[int, int, str]]) -> None:
        """Several places at once, as one step to undo. The cursor stays where it is."""
        have = self.text()
        simple = len(have) == self.document().characterCount() - 1  # nothing counts as two for Qt
        own = self.textCursor()
        kept = sorted({own.position(), own.anchor(), *(c.position() for a, b, _ in self._marks.values() for c in (a, b))})
        places, at, units = [], 0, 0
        before, after, longer = [], [], [0]  # where each of them begins and ends now, and how much longer the text is then
        for a, b, new in sorted(edits):
            units += a - at if simple else _units(have[at:a])
            wide = b - a if simple else _units(have[a:b])
            # Qt takes its time for each change, so neighbors become one, unless the caret or a comment begins or ends there.
            k = bisect.bisect_left(kept, places[-1][0]) if places and len(edits) > SEVERAL else 0
            if places and len(edits) > SEVERAL and (k == len(kept) or kept[k] > units + wide):
                places[-1][1] = units + wide
                places[-1][2] += [have[at:a], new]
            else:
                places.append([units, units + wide, [new]])
            before.append(units)
            after.append(units + wide)
            longer.append(longer[-1] + _units(new) - wide)
            at, units = b, units + wide

        def moved(p: int, end: bool) -> int:
            k = bisect.bisect_right(after, p)
            if k < len(before) and before[k] < p:  # within one: all of the new words belong to the comment
                return after[k] + longer[k + 1] if end else before[k] + longer[k]
            return p + longer[k]

        marks = [(c, moved(c.position(), n == 1)) for a, b, _ in self._marks.values() for n, c in enumerate((a, b))]
        cur = QTextCursor(self.document())
        if len(edits) > SEVERAL:
            self._loosen(places[0][0], places[-1][1])
        cur.beginEditBlock()
        for a, b, new in reversed(places):
            cur.setPosition(a)
            cur.setPosition(b, QTextCursor.KeepAnchor)
            cur.insertText("".join(new))
        cur.endEditBlock()
        for c, p in marks:  # Qt would leave out new words where a comment begins or ends
            c.setPosition(p)

    def _loosen(self, start: int, end: int) -> None:
        """Forget how the longest lines from here to there are laid out, before much of them changes: Qt would go through all of it
        once for each of their pieces, and a line can have a hundred thousand. They are laid out anew when they are drawn."""
        block = self.document().findBlock(start)
        while block.isValid() and block.position() <= end:
            if block.length() > RUN:
                block.clearLayout()
            block = block.next()

    def replace_range(self, start: int, end: int, text: str) -> None:
        """Offsets are of the text in Python's characters; Qt counts in UTF-16."""
        at = _units(self.text()[:start]) + _units(text)
        self._ready_for(text)
        self.change([(start, end, text)])  # comments on it stay
        cur = self.textCursor()
        cur.setPosition(at)
        self.setTextCursor(cur)

    def toggle_comment(self) -> None:
        cur = self.textCursor()
        doc = self.document()
        start = doc.findBlock(cur.selectionStart()).blockNumber()
        end_block = doc.findBlock(cur.selectionEnd())
        end = end_block.blockNumber()
        if cur.hasSelection() and cur.selectionEnd() == end_block.position() and end > start:
            end -= 1
        blocks = [doc.findBlockByNumber(i) for i in range(start, end + 1)]
        sign = "//" if self.typst else "%"
        all_commented = all(b.text().lstrip().startswith(sign) or not b.text().strip() for b in blocks)
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        for b in blocks:
            t = b.text()
            if all_commented:
                m = re.match(rf"^(\s*){sign} ?", t)
                if m:
                    c = QTextCursor(b)
                    c.setPosition(b.position() + len(m.group(1)))
                    c.setPosition(b.position() + m.end(), QTextCursor.KeepAnchor)
                    c.removeSelectedText()
            elif t.strip():
                lead = len(t) - len(t.lstrip())
                c = QTextCursor(b)
                c.setPosition(b.position() + lead)
                c.insertText(sign + " ")
        edit.endEditBlock()

    def insert_snippet(self, snippet: str, replace_prefix: int = 0) -> None:
        text, s, e = latex_data.expand_snippet(snippet)
        cur = self.textCursor()
        cur.beginEditBlock()
        if replace_prefix:
            cur.movePosition(QTextCursor.Left, QTextCursor.KeepAnchor, replace_prefix)
        indent = re.match(r"\s*", cur.block().text()).group(0)
        text = text.replace("\n", "\n" + indent)
        # Placeholder offsets shift by the inserted indentation.
        s += text[:s].count("\n") * len(indent) if "\n" in text[:s] else 0
        e = s + (e - s if "\n" not in text[s:e] else len(text[s:e]))
        pos = cur.selectionStart()
        cur.insertText(text)
        cur.endEditBlock()
        cur.setPosition(pos + s)
        cur.setPosition(pos + e, QTextCursor.KeepAnchor)
        self.setTextCursor(cur)

    # ── completion ──

    def _setup_completer(self) -> None:
        self.cmodel = QStandardItemModel(self)
        self.completer = QCompleter(self.cmodel, self)
        self.completer.setWidget(self)
        self.completer.setPopup(popup := CompletionList(self.colors))
        popup.dress()  # Qt has just given it a delegate of its own
        self.completer.setCompletionMode(QCompleter.PopupCompletion)
        self.completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.completer.setFilterMode(Qt.MatchStartsWith)
        self.completer.setMaxVisibleItems(12)
        self.completer.activated.connect(self._insert_completion)
        self._ckind = ""
        self._cprefix = ""

    def _context(self) -> tuple[str, str] | None:
        """(kind, prefix) for the text before the cursor, or None."""
        if self.typst:
            return None
        cur = self.textCursor()
        n = cur.positionInBlock()
        line = cur.block().text()[max(0, n - 2000) : n]
        m = re.search(r"\\(begin|end)\s*\{([^}]*)$", line)
        if m:
            return "environment", m.group(2)
        m = re.search(r"\\(?:[a-zA-Z]*ref|labelcref|nameref)\*?\{(?:[^}]*,)?([^},]*)$", line)
        if m:
            return "label", m.group(1)
        m = re.search(r"\\[a-zA-Z]*cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{(?:[^}]*,)?\s*([^},]*)$", line)
        if m:
            return "citation", m.group(1)
        m = re.search(r"\\(?:includegraphics|includepdf)\*?(?:\[[^\]]*\])?\{([^}]*)$", line)
        if m:
            return "image", m.group(1)
        m = re.search(r"\\(?:input|include|subfile|includeonly)\{([^}]*)$", line)
        if m:
            return "texfile", m.group(1)
        m = re.search(r"\\(?:addbibresource|bibliography)\{([^}]*)$", line)
        if m:
            return "bibfile", m.group(1)
        m = re.search(r"\\(?:usepackage|RequirePackage)(?:\[[^\]]*\])?\{(?:[^}]*,)?\s*([^},]*)$", line)
        if m:
            return "package", m.group(1)
        m = re.search(r"\\([A-Za-z@]*)$", line)
        if m:
            return "command", m.group(1)
        return None

    def _items_for(self, kind: str) -> list[tuple[str, str, str]]:
        """(display, insert, detail)."""
        if kind == "command":
            items = [(c.name, c.snippet or c.name, (c.symbol + "  " if c.symbol else "") + (c.detail or "")) for c in latex_data.commands()]
            if self.context_provider:
                items += [(n, n, d) for n, d in self.context_provider("command")]
            return items
        if kind == "environment":
            items = [(e.name, e.name, e.detail or "") for e in latex_data.environments()]
            if self.context_provider:
                items += [(n, n, d) for n, d in self.context_provider("environment")]
            return items
        if kind == "package":
            return [(n, n, d) for n, d in latex_data.packages()]
        if self.context_provider:
            return [(n, n, d) for n, d in self.context_provider(kind)]
        return []

    def show_completions(self, explicit: bool = False) -> None:
        ctx = self._context()
        if not ctx:
            self.completer.popup().hide()
            return
        kind, prefix = ctx
        if kind == "command" and not prefix and not explicit:
            self.completer.popup().hide()
            return
        if kind != self._ckind:
            self.cmodel.clear()
            seen = set()
            rows = []
            for disp, ins, detail in self._items_for(kind):
                if disp in seen:
                    continue
                seen.add(disp)
                it = QStandardItem(disp if not detail else f"{disp}")
                it.setData(ins, ROLE_INSERT)
                it.setData(kind, ROLE_KIND)
                it.setToolTip(detail)
                rows.append(it)
            self.cmodel.invisibleRootItem().appendRows(rows)
            self._ckind = kind
        self._cprefix = prefix
        self.completer.setCompletionPrefix(prefix)
        if self.completer.completionCount() == 0 or (
            self.completer.completionCount() == 1 and self.completer.currentCompletion() == prefix and not explicit
        ):
            self.completer.popup().hide()
            return
        self.completer.popup().setCurrentIndex(self.completer.completionModel().index(0, 0))
        rect = self.cursorRect()
        popup = self.completer.popup()
        popup.typed = prefix
        rect.setWidth(popup.wanted(self.completer.completionModel()))
        rect.translate(-PAD - 6 - SHADE - self.fontMetrics().horizontalAdvance(prefix), 4)  # the names stand below what is written
        rect.translate(self.viewportMargins().left(), 0)
        self.completer.complete(rect)

    def _insert_completion(self, text: str) -> None:
        idx = self.completer.popup().currentIndex()
        insert = idx.data(ROLE_INSERT) if idx.isValid() else text
        kind = self._ckind
        n = len(self._cprefix)
        if kind == "command":
            self.insert_snippet(insert or text, replace_prefix=n)
        elif kind == "environment":
            cur = self.textCursor()
            line = cur.block().text()[: cur.positionInBlock()]
            is_begin = bool(re.search(r"\\begin\s*\{[^}]*$", line))
            env = latex_data.environments()
            info = next((e for e in env if e.name == text), None)
            # Swallow an already present closing brace.
            after = cur.block().text()[cur.positionInBlock() :]
            if after.startswith("}"):
                cur.deleteChar()
                self.setTextCursor(cur)
            if is_begin:
                body = (info.snippet if info and info.snippet else "${1}") if info else "${1}"
                args = info.args if info and info.args else ""
                self.insert_snippet(f"{text}}}{args}\n\t{body}\n\\end{{{text}}}".replace("\t", " " * self.tab_width), replace_prefix=n)
            else:
                self.insert_snippet(text + "}", replace_prefix=n)
        else:
            cur = self.textCursor()
            cur.movePosition(QTextCursor.Left, QTextCursor.KeepAnchor, n)
            cur.insertText(insert)
            self.setTextCursor(cur)
        self._ckind = ""

    # ── keys ──

    def keyPressEvent(self, ev):  # noqa: N802
        popup = self.completer.popup()
        if popup.isVisible() and ev.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Tab, Qt.Key_Escape, Qt.Key_Backtab):
            # QCompleter handles these keys itself (and emits `activated`).
            ev.ignore()
            return
        if ev.matches(QKeySequence.Cut):
            return self.cut()
        key, text, mods = ev.key(), ev.text(), ev.modifiers()
        if text or key in (Qt.Key_Backspace, Qt.Key_Delete):
            gone = key in (Qt.Key_Backspace, Qt.Key_Delete)
            if not self.picked and (gone or text.isprintable() and not mods & (Qt.ControlModifier | Qt.MetaModifier)) and self._lose_much() and gone:
                return
            self._ready_to_lose(key in (Qt.Key_Return, Qt.Key_Enter))
        if self.picked and key not in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta):
            if key in (Qt.Key_Backspace, Qt.Key_Delete):
                return self._lose_picked()
            if ev.matches(QKeySequence.Copy):
                return self.copy()
            if not mods & Qt.ControlModifier:
                self._unpick()

        if key == Qt.Key_Space and mods & Qt.ControlModifier:
            self._ckind = ""
            self.show_completions(explicit=True)
            return
        if key == Qt.Key_Tab and not mods:
            cur = self.textCursor()
            if cur.hasSelection():
                self._indent(True)
            else:
                cur.insertText(" " * self.tab_width)
            return
        if key == Qt.Key_Backtab:
            self._indent(False)
            return
        if key in (Qt.Key_Return, Qt.Key_Enter) and not mods & (Qt.ControlModifier | Qt.MetaModifier):
            cur = self.textCursor()
            line = cur.block().text()
            indent = re.match(r"\s*", line).group(0)
            before = line[: cur.positionInBlock()][-2000:]
            m = re.search(r"\\begin\{([^}]+)\}(?:\[[^\]]*\]|\{[^}]*\})*\s*$", before)
            rest_doc = self.toPlainText()[cur.position() :]
            if m and not cur.hasSelection():
                env = m.group(1)
                closes = rest_doc.count(f"\\end{{{env}}}")
                opens = rest_doc.count(f"\\begin{{{env}}}")
                cur.beginEditBlock()
                cur.insertText("\n" + indent + " " * self.tab_width)
                if closes <= opens:
                    pos = cur.position()
                    cur.insertText("\n" + indent + f"\\end{{{env}}}")
                    cur.setPosition(pos)
                cur.endEditBlock()
                self.setTextCursor(cur)
                return
            extra = " " * self.tab_width if before.rstrip().endswith("{") else ""
            cur.insertText("\n" + indent + extra)
            self.setTextCursor(cur)
            return
        if self.auto_close and text in _PAIRS and not mods & Qt.ControlModifier:
            cur = self.textCursor()
            prev = cur.block().text()[cur.positionInBlock() - 1 : cur.positionInBlock()]
            nxt = cur.block().text()[cur.positionInBlock() : cur.positionInBlock() + 1]
            if text == "$" and nxt == "$" and not cur.hasSelection():
                cur.movePosition(QTextCursor.Right)
                self.setTextCursor(cur)
                return
            if cur.hasSelection() or prev != "\\" and (not nxt or nxt in " )]}$,.;:\t"):  # what is selected goes between them, always
                cur.beginEditBlock()
                self._put_around(cur, text, _PAIRS[text])
                cur.endEditBlock()
                cur.movePosition(QTextCursor.Left)
                self.setTextCursor(cur)
                self._maybe_complete(text)
                return
        if self.auto_close and text and text in ")]}":  # Shift alone has no text, which is "in" everything
            cur = self.textCursor()
            nxt = cur.block().text()[cur.positionInBlock() : cur.positionInBlock() + 1]
            if nxt == text:
                cur.movePosition(QTextCursor.Right)
                self.setTextCursor(cur)
                return
        if key == Qt.Key_Backspace and self.auto_close and not self.textCursor().hasSelection():
            cur = self.textCursor()
            t = cur.block().text()
            p = cur.positionInBlock()
            if 0 < p < len(t) and _PAIRS.get(t[p - 1]) == t[p]:
                cur.movePosition(QTextCursor.Right)
                cur.movePosition(QTextCursor.Left, QTextCursor.KeepAnchor, 2)
                cur.removeSelectedText()
                return
        super().keyPressEvent(ev)
        self._maybe_complete(text)

    def _maybe_complete(self, text: str) -> None:
        if text and (text.isalnum() or text in "\\{,@:-_/"):
            if text in "\\{,":
                self._ckind = ""
            self.show_completions()
        elif self.completer.popup().isVisible():
            self.show_completions()

    def _indent(self, forward: bool) -> None:
        cur = self.textCursor()
        doc = self.document()
        a = doc.findBlock(cur.selectionStart()).blockNumber()
        b = doc.findBlock(cur.selectionEnd()).blockNumber()
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        for i in range(a, b + 1):
            blk = doc.findBlockByNumber(i)
            c = QTextCursor(blk)
            if forward:
                c.insertText(" " * self.tab_width)
            else:
                t = blk.text()
                n = min(self.tab_width, len(t) - len(t.lstrip(" ")))
                c.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, n)
                c.removeSelectedText()
        edit.endEditBlock()


# ───────────────────────────── find / replace ─────────────────────────────


class FindBar(QWidget):
    found = Signal(object, bool)  # the passages (texts), and whether the current one has just been gone to
    said = Signal(str)  # for the status line
    _watched: CodeEditor | None = None  # whose hits are shown

    def __init__(self, parent=None):
        super().__init__(parent)
        self.editor: CodeEditor | None = None
        self.spans: list[tuple[int, int]] = []
        self._looked: tuple = ()  # for what, and in which state of which text
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        self.find = QLineEdit(placeholderText=tr("Find"))
        self.replace = QLineEdit(placeholderText=tr("Replace"))
        for field in (self.find, self.replace):
            field.setMinimumWidth(84)
        self.count = QLabel()
        self.count.setObjectName("muted")
        self.count.setMinimumWidth(56)
        self.count.setAlignment(Qt.AlignCenter)
        self.case = QToolButton(text="Aa", checkable=True)
        self.case.setToolTip(tr("Match case"))
        self.regex = QToolButton(text=".*", checkable=True)
        self.regex.setToolTip(tr("Regular expression"))
        lay.addWidget(self.find, 2)
        lay.addWidget(self.count)
        lay.addWidget(self.replace, 2)
        lay.addWidget(self.case)
        lay.addWidget(self.regex)
        for label, fn in (
            ("↑", lambda: self.next(back=True)),
            ("↓", self.next),
            (tr("Replace"), self.replace_one),
            (tr("All"), self.replace_all),
            ("✕", self.close_bar),
        ):
            b = QToolButton(text=label)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            lay.addWidget(b)
        self.find.returnPressed.connect(self.next)
        self.replace.returnPressed.connect(self.replace_one)
        self._soon = QTimer(self, singleShot=True, interval=160, timeout=self.look)
        self.find.textChanged.connect(lambda _t: self._soon.start())
        self.case.toggled.connect(lambda _on: self.look())
        self.regex.toggled.connect(lambda _on: self.look())
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self.close_bar)
        self.hide()

    def close_bar(self):
        self.hide()
        if self.editor:
            self.editor.setFocus()

    def hideEvent(self, ev):  # noqa: N802
        super().hideEvent(ev)
        if not self.isVisible():
            self._watch(None)
            self.found.emit([], False)

    def _watch(self, editor: CodeEditor | None) -> None:
        """Whose hits are shown"""
        if self._watched is editor:
            return
        if self._watched:
            try:
                self._watched.textChanged.disconnect(self._soon.start)
                self._watched.set_hits([])
            except (RuntimeError, TypeError):  # it was closed
                pass
        self._watched, self._looked = editor, ()
        if editor:
            editor.textChanged.connect(self._soon.start)

    def attend(self, editor: CodeEditor | None) -> None:
        """Another file is in front, or none."""
        if editor is None:
            self.hide()
        self._watch(editor if self.isVisible() else None)
        self.editor = editor
        if self.isVisible():
            self.look()

    def open(self, editor: CodeEditor, replace: bool = False) -> None:
        self._watch(editor)
        self.editor = editor
        sel = editor.textCursor().selectedText()
        if sel and "\u2029" not in sel:
            self.find.setText(sel)
        self.replace.setVisible(True)
        self.show()
        (self.replace if replace and self.find.text() else self.find).setFocus()
        self.find.selectAll()
        self.look()

    def _pattern(self) -> re.Pattern | None:
        what = self.find.text()
        try:
            return re.compile(what if self.regex.isChecked() else re.escape(what), re.M | (0 if self.case.isChecked() else re.I)) if what else None
        except re.error:
            return None

    def look(self, shown: bool = False) -> None:
        """All places, in the source and in the PDF"""
        ed = self.editor
        if not ed or not self.isVisible():
            return
        text, pat = ed.text(), self._pattern()
        now = (ed, ed.steps.version, pat)
        if now != self._looked:
            self._looked = now
            self.spans = [m.span() for m in pat.finditer(text) if m.end() > m.start()] if pat else []
            ed.set_hits(self.spans)
        a, b = ed.selected_span()
        at = self.spans.index((a, b)) if (a, b) in self.spans else -1
        self.count.setText("" if not pat else tr("{n} of {total}", n=at + 1, total=len(self.spans)) if at >= 0 else str(len(self.spans)))
        said = dict.fromkeys([text[a:b]] if at >= 0 else [])
        said.update(dict.fromkeys(text[x:y] for x, y in self.spans[:400]))
        self.found.emit(list(said)[:60], shown and at >= 0)

    def next(self, back: bool = False) -> bool:
        ed = self.editor
        if not ed or not self._pattern():
            return False
        self._soon.stop()
        self.look()
        if not self.spans:
            return False
        a, b = ed.selected_span()
        if back:
            to = next((s for s in reversed(self.spans) if s[0] < a), self.spans[-1])
        else:
            to = next((s for s in self.spans if s[0] >= b and s != (a, b)), self.spans[0])
        had = QApplication.focusWidget()
        ed.select_span(*to)
        if had and self.isAncestorOf(had):
            had.setFocus()  # so that Enter goes to the next one
        ed.bounce_selection()
        self.look(True)
        return True

    def _new(self, m: re.Match) -> str:
        if not self.regex.isChecked():
            return self.replace.text()
        return m.expand(self.replace.text())

    def _say(self, n: int) -> None:
        mono = lambda s: f"<span style=\"font-family:'{mono_family()}'\">{html.escape(s if len(s) < 60 else s[:59] + '…')}</span>"  # noqa: E731
        self.said.emit(ntr("Replaced {n} instance of {old} with {new}", "Replaced {n} instances of {old} with {new}", n, old=mono(self.find.text()), new=mono(self.replace.text())))

    def replace_one(self) -> None:
        ed, pat = self.editor, self._pattern()
        if not ed or not pat:
            return
        a, b = ed.selected_span()
        m = next((m for m in pat.finditer(ed.text()) if m.span() == (a, b)), None) if b > a else None
        if m:
            try:
                ed.replace_range(a, b, self._new(m))
            except (re.error, IndexError) as e:
                self.said.emit(html.escape(str(e)))
                return
        self.next()

    def replace_all(self) -> None:
        ed, pat = self.editor, self._pattern()
        if not ed or not pat:
            return
        try:
            edits = [(*m.span(), self._new(m)) for m in pat.finditer(ed.text()) if m.end() > m.start()]
        except (re.error, IndexError) as e:
            self.said.emit(html.escape(str(e)))
            return
        if edits:
            ed.change(edits)
        self._say(len(edits))
        self.look()
