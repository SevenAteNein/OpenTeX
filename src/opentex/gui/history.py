"""Version history and provenance: the popover under the clock."""

from __future__ import annotations

import difflib
import html
import re
import shutil
import tempfile
import threading
import time
import zlib
from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import QObject, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontDatabase, QPainter, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextOption
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from opentex.core import history, provenance
from opentex.core.attendance import Attendance, missed
from opentex.core.compiler import Compiler
from opentex.core.i18n import ntr, tr
from opentex.core.progress import Progress
from opentex.core.provenance import Entry, Provenance

from .bracket import Brackets, Span
from .cogs import Cogs
from .collab import COLOURS
from .dialogs import PageTabs
from .editor import plain_copy, unbroken
from .pdfview import Mark, PdfView, differences
from .popover import Popover
from .widgets import Segmented, icon

MAX_LINES = 4000  # of a diff that is shown
RX_PART = re.compile(r"\w+|\s+|[^\w\s]")


# ───────────────────────────── a diff in the source ─────────────────────────────


class DiffView(QPlainTextEdit):
    """A unified diff in colours, with the words that changed standing out."""

    def __init__(self, colours):
        super().__init__(readOnly=True)
        self.c = colours
        self.setObjectName("plain")
        self.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))

    def createMimeDataFromSelection(self):  # noqa: N802
        self._copied = plain_copy(self)
        return self._copied

    def show_diff(self, text: str, empty: str) -> None:
        self.clear()  # before the mode changes, or what was there would be laid out once more
        self.setWordWrapMode(QTextOption.WrapAnywhere if unbroken(text) else QTextOption.WrapAtWordBoundaryOrAnywhere)
        if not text:
            self.setPlainText(empty)
            return
        lines = text.split("\n")
        if lines[-1] == "":
            lines.pop()
        cut, lines = len(lines) > MAX_LINES, lines[:MAX_LINES]
        self.setUndoRedoEnabled(False)
        cur = QTextCursor(self.document())
        cur.beginEditBlock()
        i, in_hunk = 0, False
        while i < len(lines):
            line = lines[i]
            if line.startswith("--- ") and i + 1 < len(lines) and lines[i + 1].startswith("+++ "):
                in_hunk = False
            if line.startswith("@@"):
                in_hunk = True
            if not in_hunk or line[:1] not in "+-" or not line:
                kind = "head" if not in_hunk else "at" if line.startswith("@@") else ""
                self._line(cur, [(line, False)], kind)
                i += 1
                continue
            old, new = [], []
            while i < len(lines) and lines[i].startswith("-") and not lines[i].startswith("--- "):
                old.append(lines[i][1:])
                i += 1
            while i < len(lines) and lines[i].startswith("+"):
                new.append(lines[i][1:])
                i += 1
            if not old and not new:  # a line that only looks like a file's name
                old.append(line[1:])
                i += 1
            pairs = [self._words(a, b) for a, b in zip(old, new, strict=False)] if len(old) == len(new) else None
            for k, a in enumerate(old):
                self._line(cur, pairs[k][0] if pairs else [(a, False)], "-")
            for k, b in enumerate(new):
                self._line(cur, pairs[k][1] if pairs else [(b, False)], "+")
        if cut:
            self._line(cur, [("…", False)], "at")
        cur.endEditBlock()
        self.moveCursor(QTextCursor.Start)

    @staticmethod
    def _words(a: str, b: str) -> tuple[list, list]:
        x, y = RX_PART.findall(a), RX_PART.findall(b)
        match = difflib.SequenceMatcher(None, x, y, autojunk=False)
        if len(x) * len(y) > 4_000_000 or match.ratio() < 0.3:
            return [(a, False)], [(b, False)]
        left, right = [], []
        for kind, i1, i2, j1, j2 in match.get_opcodes():
            left.append(("".join(x[i1:i2]), kind != "equal"))
            right.append(("".join(y[j1:j2]), kind != "equal"))
        return left, right

    def _line(self, cur: QTextCursor, parts: list[tuple[str, bool]], kind: str) -> None:
        tint = {"-": self.c.error, "+": self.c.success}.get(kind)
        block, plain, strong = QTextBlockFormat(), QTextCharFormat(), QTextCharFormat()
        plain.setForeground(QColor({"at": self.c.accent, "head": self.c.muted}.get(kind, self.c.text)))
        strong.setForeground(QColor(self.c.text))
        if tint:
            soft, deep = QColor(tint), QColor(tint)
            soft.setAlpha(34)
            deep.setAlpha(110)
            block.setBackground(soft)
            strong.setBackground(deep)
        if self.document().characterCount() > 1:
            cur.insertBlock(block, plain)
        else:
            cur.setBlockFormat(block)
        if tint:
            cur.insertText(kind + " ", plain)
        elif not kind:
            cur.insertText(" ", plain)
        for text, changed in parts:
            cur.insertText(text, strong if changed else plain)


# ───────────────────────────── a diff as compiled ─────────────────────────────


class _Pair(QObject):
    """Compiles two states of a project in a thread of its own, away from the project."""

    done = Signal(object)  # ((pdf | None, message), (pdf | None, message))

    def __init__(self, prov: Provenance, states: tuple[dict, dict], parent=None):
        super().__init__(parent)
        self.prov, self.states = prov, states
        self.progress = [Progress(), None]
        self._compiler: Compiler | None = None
        self._stopped = False

    def start(self) -> None:
        """Once someone listens: a state without a document is done at once."""
        threading.Thread(target=self._run, name="opentex-diff", daemon=True).start()

    def value(self) -> float:
        first, second = self.progress
        return first.value() / 2 if second is None else 0.5 + second.value() / 2

    def stop(self) -> None:
        self._stopped = True
        if self._compiler:
            self._compiler.cancel()

    def _run(self) -> None:
        out = []
        for i, state in enumerate(self.states):
            if self._stopped:
                return
            self.progress[i] = progress = Progress()
            out.append(self._compile(state, progress))
        try:
            if not self._stopped:
                self.done.emit(tuple(out))
        except RuntimeError:  # the popover was closed meanwhile
            pass

    def _compile(self, state: dict, progress: Progress) -> tuple[bytes | None, str]:
        folder = Path(tempfile.mkdtemp(prefix="opentex-diff-"))
        try:
            project = self.prov.materialise(state, folder)
            if not project.main_path.is_file():
                return None, tr("There was no document to compile then.")
            # Without permits: showing an old state must not run what it may contain.
            self._compiler = Compiler(project, on_output=progress.feed, permits=set())
            if self._stopped:
                return None, ""
            res = self._compiler.run()
            return (res.pdf.read_bytes(), "") if res.pdf else (None, res.message)
        except Exception as e:  # noqa: BLE001 - a full disk, a file that is gone
            return None, str(e) or type(e).__name__
        finally:
            shutil.rmtree(folder, ignore_errors=True)


class CompiledDiff(QStackedWidget):
    """Two PDFs side by side: what is gone is marked in the left one, what is new in the right one."""

    KEPT: OrderedDict = OrderedDict()  # what was compiled for the last few entries

    def __init__(self, colours):
        super().__init__()
        self.c = colours
        self.cogs = Cogs(colours)
        self.addWidget(self.cogs)
        both = QWidget()
        row = QHBoxLayout(both)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.views, self.notes = [], []
        for title in (tr("BEFORE"), tr("AFTER")):
            column = QVBoxLayout()
            column.setSpacing(4)
            head = QLabel(title)
            head.setObjectName("sectionTitle")
            head.setAlignment(Qt.AlignCenter)
            view = PdfView(colors=colours)
            view.first = None  # the first change in it, until that has been scrolled to
            view.resettled.connect(self._to_first)
            note = QLabel()
            note.setObjectName("muted")
            note.setAlignment(Qt.AlignCenter)
            note.setWordWrap(True)
            column.addWidget(head)
            column.addWidget(view, 1)
            column.addWidget(note, 1)
            row.addLayout(column, 1)
            self.views.append(view)
            self.notes.append(note)
        self.same = QLabel(tr("The two look the same: this change does not show in the PDF."))
        self.same.setObjectName("muted")
        self.same.setAlignment(Qt.AlignCenter)
        self.same.setWordWrap(True)
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.same)
        lay.addWidget(both, 1)
        self.addWidget(page)
        self._pair: _Pair | None = None

    def show_entry(self, prov: Provenance, entry: Entry) -> None:
        self.stop()
        key = (str(prov.p.root), entry.id, str(entry.files))
        if key in self.KEPT:
            self._show(self.KEPT[key])
            return
        self.setCurrentWidget(self.cogs)
        self._pair = pair = _Pair(prov, (prov.state(entry, False), prov.state(entry, True)), self)
        self.cogs.done, self.cogs.value = 0.0, pair.value
        pair.done.connect(lambda got: self._compiled(pair, key, got))
        pair.start()

    def _compiled(self, pair: _Pair, key: tuple, got) -> None:
        if pair is not self._pair:
            return
        self._pair = None
        self.KEPT[key] = got
        while len(self.KEPT) > 6:
            self.KEPT.popitem(last=False)
        self._show(got)

    def _show(self, got) -> None:
        for view, note, (pdf, why) in zip(self.views, self.notes, got, strict=True):
            view.clear()
            shown = pdf is not None and view.show_data(pdf)
            view.setVisible(shown)
            note.setVisible(not shown)
            note.setText(tr("This state could not be compiled.") + (f"\n\n{why}" if why else ""))
        self.setCurrentIndex(1)
        self.same.hide()
        if all(v.pages for v in self.views):
            changed = differences(self.views[0].renderer, self.views[1].renderer)
            for view, places, colour in zip(self.views, changed, (self.c.error, self.c.success), strict=True):
                view.set_marks([Mark(page, rect, colour) for page, rect in places])
                view.first = places[0] if places else None
            same = not any(changed) and got[0][0] is not None
            self.same.setVisible(same and self._equal())

    def _equal(self) -> bool:
        a, b = (v.renderer for v in self.views)
        return a.page_count == b.page_count and all(a.render(i, 0.7) == b.render(i, 0.7) for i in range(min(a.page_count, 30)))

    def _to_first(self) -> None:
        """Once the pages have their size: to the first change. Both, if only one has it."""
        places = [v.first for v in self.views]
        for view, own in zip(self.views, places, strict=True):
            place = own or next((p for p in places if p), None)
            if place and view.pages:
                view.scroll_to_point(min(place[0], len(view.pages)), place[1].top(), 0.4)
            view.first = None

    def stop(self) -> None:
        if self._pair:
            self._pair.stop()
            self._pair = None


# ───────────────────────────── the two pages ─────────────────────────────


def _when(t: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t))


class VersionsPage(QWidget):
    restored = Signal(str)  # the version's name

    def __init__(self, project, before: callable, colours):
        super().__init__()
        self.p, self.before = project, before
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.diff = DiffView(colours)
        split = QSplitter()
        split.addWidget(self.list)
        split.addWidget(self.diff)
        split.setStretchFactor(1, 1)
        split.setSizes([250, 650])
        self.label = QLineEdit(placeholderText=tr("Name of the version (optional)"))
        self.label.setMaxLength(60)
        self.label.returnPressed.connect(self.save)
        self.b_save = QPushButton(tr("Save version"))
        self.b_save.clicked.connect(self.save)
        self.b_restore = QPushButton(tr("Restore this version"))
        self.b_restore.clicked.connect(lambda: self._ask(True))
        # The question stays in here: another window would close the popover.
        self.question = QWidget()
        q = QHBoxLayout(self.question)
        q.setContentsMargins(0, 0, 0, 0)
        text = QLabel(
            tr("Replace the current sources with this version?\nThe current state is saved as a version first, so you can undo this.")
        )
        text.setWordWrap(True)
        self.b_yes = QPushButton(tr("Restore"))
        self.b_yes.setObjectName("primary")
        self.b_yes.clicked.connect(self.restore)
        no = QPushButton(tr("Cancel"))
        no.clicked.connect(lambda: self._ask(False))
        q.addWidget(text, 1)
        q.addWidget(no)
        q.addWidget(self.b_yes)
        self.actions_row = QWidget()
        row = QHBoxLayout(self.actions_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.label, 1)
        row.addWidget(self.b_save)
        row.addSpacing(24)
        row.addWidget(self.b_restore)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(split, 1)
        lay.addWidget(self.actions_row)
        lay.addWidget(self.question)
        self.question.hide()
        self.list.currentRowChanged.connect(self._show)
        self.load()

    def load(self) -> None:
        self.list.clear()
        self.versions = history.list_versions(self.p)
        for v in self.versions:
            label = v.label or tr("Unnamed version")
            self.list.addItem(QListWidgetItem(tr("{label}\n{when} · {files} files", label=label, when=_when(v.created), files=v.files)))
        self.b_restore.setEnabled(bool(self.versions))
        if self.versions:
            self.list.setCurrentRow(0)
        else:
            self.diff.show_diff("", tr("No saved versions yet. Use “Save version…” (Ctrl+Alt+S) to keep a snapshot of the sources."))

    def _show(self, row: int) -> None:
        self._ask(False)
        if 0 <= row < len(self.versions):
            self.diff.show_diff(history.diff_version(self.p, self.versions[row]), tr("No differences from the current sources."))

    def _ask(self, on: bool) -> None:
        self.question.setVisible(on)
        self.actions_row.setVisible(not on)

    def save(self) -> None:
        self.before()
        history.save_version(self.p, self.label.text())
        self.label.clear()
        self.load()

    def restore(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self.versions):
            v = self.versions[row]
            self.before()
            history.restore_version(self.p, v)
            self.restored.emit(v.label or _when(v.created))
            self.load()
        self._ask(False)


def colour_of(entry: Entry, colours) -> str:
    if entry.action == provenance.OUTSIDE:
        return colours.faint
    if entry.mine:
        return colours.accent
    return entry.colour or COLOURS[zlib.crc32(entry.who.encode()) % len(COLOURS)]


def said(entry: Entry) -> tuple[str, str]:
    """Who, and what they did."""
    who = entry.who or tr("You")
    names = [name for name, _a, _b in entry.files]
    what = names[0] if len(names) == 1 else ntr("{n} file", "{n} files", len(names))
    if entry.action == provenance.OUTSIDE:
        return tr("Outside OpenTeX"), tr("{file} was changed by another program", file=what)
    if entry.action == provenance.RENAMED:
        old = next((n for n, a, b in entry.files if b is None), "?")
        new = next((n for n, a, b in entry.files if a is None), "?")
        return who, tr("Renamed {old} to {new}", old=old, new=new)
    texts = {
        provenance.EDITED: tr("Edited {file}", file=what),
        provenance.CREATED: tr("Added {file}", file=what),
        provenance.DELETED: tr("Deleted {file}", file=what),
        provenance.RESTORED: tr("Restored the version “{version}”", version=entry.note),
    }
    return who, texts[entry.action]


class _Rows(QStyledItemDelegate):
    """Name, action, time; and a line in the colour of whoever it was."""

    EXTRA = Qt.UserRole + 1  # height beyond the usual

    def __init__(self, colours, parent=None):
        super().__init__(parent)
        self.c = colours

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(120, self.high(option.fontMetrics) + (index.data(self.EXTRA) or 0))

    @staticmethod
    def high(fm) -> int:
        return 3 * fm.height() + 14

    def paint(self, p: QPainter, option, index) -> None:
        e: Entry = index.data(Qt.UserRole)
        r = option.rect.adjusted(1, 1, -1, -1)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        if option.state & QStyle.State_Selected:
            p.setBrush(QColor(self.c.accent_soft))
            p.drawRoundedRect(r, 7, 7)
        elif option.state & QStyle.State_MouseOver:
            p.setBrush(QColor(self.c.hover))
            p.drawRoundedRect(r, 7, 7)
        p.setBrush(QColor(colour_of(e, self.c)))
        p.drawRoundedRect(QRect(r.left() + 7, r.top() + 7, 3, r.height() - 14), 1.5, 1.5)
        who, what = said(e)
        fm, high = option.fontMetrics, option.fontMetrics.height()
        row = QRect(r.left() + 18, r.top() + (r.height() - 3 * high) // 2, r.width() - 26, high)
        bold = option.font
        normal = type(bold)(bold)
        bold.setBold(True)
        size = f"+{e.added} −{e.removed}" if e.action in (provenance.EDITED, provenance.OUTSIDE) else ""
        for font, colour, text, extra in (
            (bold, self.c.text, who, ""),
            (normal, self.c.text, what, ""),
            (normal, self.c.muted, _when(e.ended), size),
        ):
            p.setFont(font)
            p.setPen(QColor(colour))
            p.drawText(row, Qt.AlignLeft | Qt.AlignVCenter, fm.elidedText(text, Qt.ElideMiddle, row.width() - 4))
            p.drawText(row, Qt.AlignRight | Qt.AlignVCenter, extra)
            row.translate(0, high)
        p.restore()


class ProvenancePage(QWidget):
    def __init__(self, prov: Provenance, colours, ws=None):
        super().__init__()
        self.prov, self.c, self.ws = prov, colours, ws
        self.session = None  # the one whose signals come here
        self.entries: list[Entry] = []
        self.list = QListWidget()
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setItemDelegate(_Rows(colours, self.list))
        self.list.setMouseTracking(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.brackets = Brackets(self.list, colours)
        self.b_sync = QPushButton(icon("refresh", colours.text, 16), tr("Sync"))
        self.b_sync.setToolTip(tr("Gives everybody who is connected the same provenance, with what each of you did"))
        self.b_sync.clicked.connect(self.sync)
        self.sync_note = QLabel()
        self.sync_note.setObjectName("muted")
        self.sync_note.setWordWrap(True)
        bar = QHBoxLayout()
        bar.setContentsMargins(8, 8, 8, 0)
        bar.addWidget(self.b_sync)
        bar.addWidget(self.sync_note, 1)
        self.sync_bar = QWidget()
        under = QVBoxLayout(self.sync_bar)
        under.setContentsMargins(0, 0, 0, 0)
        under.setSpacing(8)
        under.addLayout(bar)
        line = QFrame()  # what is scrolled goes beneath the syncing
        line.setObjectName("barLine")
        line.setFixedHeight(1)
        under.addWidget(line)
        self._late = QTimer(self, singleShot=True, interval=15000, timeout=lambda: self._synced(False))
        self.switch = Segmented([("", tr("In the source")), ("", tr("As compiled"))])
        self.switch.changed.connect(lambda _i: self._show())
        self.about = QLabel()
        self.about.setObjectName("muted")
        self.source = DiffView(colours)
        self.compiled = CompiledDiff(colours)
        self.views = QStackedWidget()
        self.views.addWidget(self.source)
        self.views.addWidget(self.compiled)
        head = QHBoxLayout()
        head.setContentsMargins(8, 0, 0, 0)
        head.addWidget(self.about, 1)
        head.addWidget(self.switch)
        self.head = QWidget()
        self.head.setLayout(head)
        right = QWidget()
        column = QVBoxLayout(right)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        column.addWidget(self.head)
        column.addWidget(self.views, 1)
        split = QSplitter()
        both = QHBoxLayout()
        both.setSpacing(2)
        both.setContentsMargins(5, 5, 5, 5)
        both.addWidget(self.brackets)
        both.addWidget(self.list, 1)
        left = QFrame()
        left.setObjectName("card")
        side = QVBoxLayout(left)
        side.setContentsMargins(1, 1, 1, 1)
        side.setSpacing(0)
        side.addWidget(self.sync_bar)
        side.addLayout(both, 1)
        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        split.setSizes([290, 640])
        split.setObjectName("apart")
        split.setHandleWidth(HistoryPopover.SIDE)  # as far from each other as the text is from the popover's edge
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.addWidget(split)
        self.head.hide()  # until there is an entry to look at
        self.list.currentRowChanged.connect(lambda _r: self._show())
        self.fill()
        self._connection()

    def fill(self) -> None:
        """All entries afresh; the one that was selected stays so."""
        old, at = self.entry(), self.list.verticalScrollBar().value()
        self.entries = self.prov.list()
        self.list.blockSignals(True)
        self.list.clear()
        for e in self.entries:
            it = QListWidgetItem()
            it.setData(Qt.UserRole, e)
            it.setData(Qt.AccessibleTextRole, ", ".join((*said(e), _when(e.ended))))
            files = "".join(f"<br>{html.escape(name)}" for name, _a, _b in e.files[:12])
            it.setToolTip(
                f"<qt><b>{html.escape(said(e)[1])}</b>{files if len(e.files) > 1 else ''}<br>{_when(e.began)} – {_when(e.ended)}</qt>"
            )
            self.list.addItem(it)
        self._bracket()
        row = next((i for i, e in enumerate(self.entries) if old and e.id == old.id), -1)
        self.list.setCurrentRow(row)
        self.list.blockSignals(False)
        self.list.verticalScrollBar().setValue(at)
        if row >= 0:
            self._show()
            return
        self.head.hide()
        self.compiled.stop()
        self.views.setCurrentIndex(0)
        self.source.show_diff(
            "",
            tr("Select an entry to see what it changed.")
            if self.entries
            else tr("Nothing yet. From now on, this lists who wrote, added, renamed, or deleted what in this project."),
        )

    def _bracket(self) -> None:
        visits = Attendance(self.prov.share, self.ws.settings.person).visits() if self.ws and self.prov.share else []
        spans = [Span(*found) for found in missed(self.entries, visits)]
        high = _Rows.high(self.list.fontMetrics())
        self.brackets.set_spans(spans, high)
        for s in spans:
            extra = self.brackets.stretch(s.last - s.first + 1, high)
            for i in range(s.first, s.last + 1):
                it = self.list.item(i)
                it.setData(_Rows.EXTRA, extra)
                it.setData(Qt.AccessibleTextRole, f"{it.data(Qt.AccessibleTextRole)}, {s.text}")

    # ── syncing ──

    def _connection(self) -> None:
        """The button is there while somebody is connected."""
        now = self.ws.session if self.ws else None
        if now is not self.session:
            self.session = now
            if now:
                now.peers_changed.connect(self._connection)
                now.ended.connect(self._connection, Qt.QueuedConnection)
                now.synced.connect(self._synced)
        self.sync_bar.setVisible(bool(now and now.others))
        if not now or self._late.isActive():
            return
        able = bool(now.share) and (not now.hosting or any(p.person for p in now.others.values()))
        self.b_sync.setEnabled(able)
        if not able:
            self.sync_note.setText(tr("The other side needs a newer OpenTeX for this."))
        elif not self.sync_note.text() or not self.sync_note.property("result"):
            self.sync_note.setText(tr("with {names}", names=", ".join(p.name for p in now.others.values())))

    def sync(self) -> None:
        if self.session:
            self.b_sync.setEnabled(False)
            self.sync_note.setText(tr("Syncing…"))
            self._late.start()
            self.session.sync()

    def _synced(self, good: bool = True) -> None:
        self._late.stop()
        self.b_sync.setEnabled(True)
        self.sync_note.setProperty("result", True)
        self.sync_note.setText(tr("Synced at {time}", time=time.strftime("%H:%M")) if good else tr("The other side did not answer."))
        if good:
            self.fill()

    def entry(self) -> Entry | None:
        row = self.list.currentRow()
        return self.entries[row] if 0 <= row < len(self.entries) else None

    def source_diff(self, e: Entry) -> str:
        out = []
        for name, a, b in e.files:
            if provenance.OTHER in (a, b):
                out.append(tr("{file} is not a text.", file=name) + "\n")
                continue
            if e.action == provenance.RENAMED:
                continue
            old, new = self.prov.text(a), self.prov.text(b)
            if (a and old is None) or (b and new is None):
                out.append(tr("The text of {file} is lost.", file=name) + "\n")
                continue
            lines = difflib.unified_diff((old or "").split("\n"), (new or "").split("\n"), name, name, lineterm="")
            out += [f"{line}\n" for line in lines]
        return "".join(out)

    def _show(self) -> None:
        e = self.entry()
        if e is None:
            return
        self.head.show()
        self.about.setText(" · ".join(said(e)))
        self.views.setCurrentIndex(self.switch.index())
        if self.switch.index() == 0:
            self.compiled.stop()
            self.source.show_diff(self.source_diff(e), tr("The text itself did not change."))
        else:
            self.compiled.show_entry(self.prov, e)


class HistoryPopover(Popover):
    WIDE, HIGH, SIDE = 1120, 700, 16

    def __init__(self, project, prov: Provenance, before: callable, colours, parent=None, ws=None):
        super().__init__(colours, parent)
        self.setAccessibleName(tr("Version history and provenance"))
        self.tabs = PageTabs(colours)
        self.versions = VersionsPage(project, before, colours)
        self.provenance = ProvenancePage(prov, colours, ws)
        self.tabs.addTab(self.versions, tr("Version history"))
        self.tabs.addTab(self.provenance, tr("Provenance"))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(self.SIDE, self.ARROW + 10, self.SIDE, self.SIDE)
        lay.addWidget(self.tabs)
        room = parent.size() if parent else QSize(self.WIDE, self.HIGH)
        self.setFixedSize(max(620, min(self.WIDE, room.width() - 24)), max(400, min(self.HIGH, room.height() - 130)))

    def closeEvent(self, ev):  # noqa: N802
        self.provenance.compiled.stop()
        super().closeEvent(ev)
