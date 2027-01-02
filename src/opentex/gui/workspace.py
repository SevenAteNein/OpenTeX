"""The project workspace: files and outline · editor tabs · PDF · problems and log."""

from __future__ import annotations

import contextlib
import html
import os
import re
import shutil
import threading
import time
from collections import deque
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import (
    QDir,
    QEvent,
    QFile,
    QLocale,
    QModelIndex,
    QObject,
    QPoint,
    QRect,
    QSize,
    QSortFilterProxyModel,
    Qt,
    QThread,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import QColor, QDesktopServices, QFont

from opentex.core.i18n import N, ntr, tr

try:
    from PySide6.QtWidgets import QFileSystemModel
except ImportError:  # moved between modules across Qt 6 releases
    from PySide6.QtGui import QFileSystemModel  # type: ignore
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QTextBrowser,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from opentex.core import autosave, cloud, ot, roles, synctex, textfile
from opentex.core.attendance import Attendance
from opentex.core.comments import Comment, Comments
from opentex.core.compiler import CODE, MAY_RUN, Compiler, CompileResult, earlier_result
from opentex.core.dialects import class_change, context_heads
from opentex.core.follow import Followed, newest_like
from opentex.core.latex import analyze_latex, count_words, lint_latex, parse_bibtex
from opentex.core.logparser import Diagnostic, resolve_project_path
from opentex.core.notstarted import NAMES as PROGRAMS
from opentex.core.progress import Progress
from opentex.core.project import (
    BIB_TOOLS,
    CONTEXT_SUFFIXES,
    FORMATS,
    IGNORED_DIRS,
    SOURCE_SUFFIXES,
    TEX,
    Project,
    copy_of,
    format_of,
    is_text_file,
)
from opentex.core.provenance import Author, Provenance
from opentex.core.settings import LIVE, Settings
from opentex.core.templates import ENGINES
from opentex.core.texmacs_words import count_texmacs
from opentex.core.todos import Todo, find_todos
from opentex.core.translate import FAMILY, NAMES, SYNCED, Outcome, TranslateError, in_format, translate

from . import motion, native, trouble
from .aside import BIG, Aside
from .collab import COLOURS, Session, normal, shareable
from .collab_panel import CollabPanel
from .editor import CodeEditor, FindBar
from .fetch import Fetcher
from .filetree import CAPSULE, FOLDS, ROLES, FileTree, Fork, GeneratedFiles
from .issues import Issues
from .launchreport import launch_report
from .linked import Linked
from .logview import Light, LogView
from .motion import SmoothTabs
from .notes_panel import NotesPanel
from .outlinetree import OutlinePage
from .pdftext import passage, printed
from .pdfview import PdfView
from .popover import SideMenu
from .position import Position
from .post import tell
from .signal_bars import LOST, SignalBadge, said
from .texmacs_page import UNIT, TexmacsPage
from .theme import STRIP, Colors, mono_family
from .throbber import Throbber
from .todobox import TodoBox
from .widgets import Segmented, icon

LINK = "<a href='issues'"  # in a status message
TOOLS = "latexmk|tectonic|pdflatex|xelatex|lualatex|pdftex|xetex|luatex|latex|etex|aleph|context|typst|texmacs|TeXmacs"
ALL_CLEAR = N("The most recent compilation harboured no complications. Isn't that wonderful?")
PEOPLE, NOTES = 3, 4  # co-working's and the comments' places among the sidebar's tabs
IMAGE_EXT = {"png", "jpg", "jpeg", "pdf", "eps", "svg", "gif", "bmp", "tif", "tiff", "webp"}


class _Sources(QSortFilterProxyModel):
    """The project's own files: no hidden folders, nothing a compile made; the open file stands out."""

    def __init__(self, root: Path, parent=None):
        super().__init__(parent)
        self.root = root
        self.generated: set[str] = set()
        self.current: str | None = None
        self.bright, self.dim = QColor("white"), QColor("gray")
        self.role = lambda rel: ""  # one of ROLES

    def _rel(self, source_index) -> str:
        path, root = self.sourceModel().filePath(source_index), str(self.root).replace("\\", "/")
        return path[len(root) if path.startswith(root) else 0 :].lstrip("/")

    def filterAcceptsRow(self, row, parent):  # noqa: N802
        idx = self.sourceModel().index(row, 0, parent)
        name = self.sourceModel().fileName(idx)
        return name not in IGNORED_DIRS and name != ".DS_Store" and self._rel(idx) not in self.generated

    def data(self, index, role=Qt.DisplayRole):
        if role == Qt.DecorationRole:
            return None
        if role == Qt.ForegroundRole:
            return self.bright if self._rel(self.mapToSource(index)) == self.current else self.dim
        if role == FOLDS:
            return self.sourceModel().isDir(self.mapToSource(index))
        if role in (CAPSULE, Qt.ToolTipRole):
            what = self.role(self._rel(self.mapToSource(index)))
            return (what if role == CAPSULE else tr(ROLES[what][1])) if what else None
        return super().data(index, role)

    def set_generated(self, files: set[str]) -> None:
        if files != self.generated:
            self.generated = files
            self.invalidateFilter()


_late: list[tuple] = []  # threads and workers of projects that are closed


class _CompileWorker(QObject):
    spoken = Signal()  # there are lines to take
    finished = Signal(object)

    def __init__(self, project: Project, backend: str | None, permits: set[str], live: bool = False):
        super().__init__()
        # What is half typed may well never end: not much patience with it
        self.compiler = Compiler(
            project, backend=backend, on_output=self._say, permits=permits, live=live, timeout=15 if live else 600
        )
        self._lines: deque[str] = deque()
        self._told = False

    def _say(self, line: str) -> None:
        self._lines.append(line)
        if not self._told:  # not for each line: TeX can write a hundred thousand in a second
            self._told = True
            self.spoken.emit()

    def take(self) -> list[str]:
        self._told = False  # first: a line that comes now is told once more, and not forgotten
        return [self._lines.popleft() for _ in range(len(self._lines))]

    def run(self):
        try:
            res = self.compiler.run()
        except Exception as e:  # noqa: BLE001
            res = CompileResult(False, None, message=tr("Compile failed: {error}", error=e))
        self.finished.emit(res)


class _Translation(QObject):
    """Runs a translation in a thread of its own; `done` arrives in the window's thread."""

    done = Signal(object)  # Outcome or TranslateError

    def start(self, project: Project, fmt: str) -> None:
        threading.Thread(target=self._run, args=(project, fmt), name="opentex-translate", daemon=True).start()

    def _run(self, project: Project, fmt: str) -> None:
        try:
            result = translate(project, fmt)
        except TranslateError as e:
            result = e
        except Exception as e:  # noqa: BLE001
            result = TranslateError(str(e) or type(e).__name__)
        tell(self, "done", result)


MANY_PROBLEMS = 1000  # are listed
MANY_FILES = 400  # from here on, they are counted beside the window
_analysis = lru_cache(maxsize=2)(analyze_latex)  # the outline and the completion ask for the same


def _offers(rel: str, text: str | None) -> dict | None:
    """What a file has for completion; None if its text is not here"""
    if text is None:
        return None
    if rel.lower().endswith(".bib"):
        try:
            return {"keys": [(e.key, (e.fields.get("title", "") or e.type)[:80]) for e in parse_bibtex(text)]}
        except Exception:  # noqa: BLE001
            return {}
    a = _analysis(text)
    return {"labels": [(n, f"{rel}:{l}") for n, l in a.labels], "commands": [n for n, _ in a.commands], "environments": [n for n, _ in a.environments]}


def _heads(text: str) -> list[tuple]:
    return [(o.level, o.line, o.title or f"({o.kind})", tr("{kind} · line {line}", kind=o.kind, line=o.line)) for o in _analysis(text).outline]


def _look(project: Project, generated: set[str]) -> tuple[list[str], int, list[tuple]]:
    """→ the files that are not generated, their size together, and those to be counted, each with (time, size)"""
    files, size, sources = [f for f in project.files() if f not in generated], 0, []
    for rel in files:
        try:
            st = os.stat(os.path.join(project.root, rel))
        except OSError:
            continue
        size += st.st_size
        if not (is_text_file(rel) or rel.endswith(".tm")) or st.st_size > 5_000_000:
            continue
        if rel.endswith((*SOURCE_SUFFIXES, *CONTEXT_SUFFIXES, ".typ", ".tm")) and not in_format(rel, project):
            continue  # the same document in another format
        sources.append((rel, (st.st_mtime_ns, st.st_size)))
    return files, size, sources


def _count(project: Project, rel: str, stamp: tuple) -> tuple[str, tuple | None, roles.Facts | None]:
    """→ the file, (stamp, lines, words), and what its text tells about its part in the document. Nothing but the file if it cannot be read"""
    text = project.glance(rel)
    if text is None:
        return rel, None, None
    preamble = "\\begin{document}" not in text and re.search(r"\\(usepackage|RequirePackage)\b", text)
    n = count_words(text).words if rel.endswith((*SOURCE_SUFFIXES, *CONTEXT_SUFFIXES)) and not preamble else 0
    if rel.endswith(".typ"):
        prose = re.sub(r"//.*|/\*[\s\S]*?(?:\*/|\Z)|\$[^$]*\$|^[^\S\n]*#(?:set|let|show|import|include)\b.*$|[#@<][\w:.-]+>?", " ", text, flags=re.M)
        n = len(re.findall(r"[^\W\d_][\w'’-]*", prose))
    elif rel.endswith(".tm"):
        n = count_texmacs((project.root / rel).read_bytes()).words
    facts = roles.facts(rel, text, n) if rel.lower().endswith(roles.SOURCES) else None
    return rel, (stamp, text.count("\n") + (not text.endswith("\n") and bool(text)), n), facts


class Workspace(QWidget):
    status = Signal(str)
    compiled = Signal(object)
    saved = Signal()
    title_changed = Signal()
    closing = Signal(object)  # this editor
    moved = Signal(object)  # the project's folder, to this path
    layout_changed = Signal(int)
    undo_changed = Signal()
    state_changed = Signal(str)  # of compiling: busy, ok, warning, error
    _copy_failed = Signal(str)
    explain = Signal(object)  # a Diagnostic, by the AI assistant
    not_translated = Signal(str, str)  # format, why

    def __init__(self, project: Project, settings: Settings, colors: Colors, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.project = project
        self._followed: dict[CodeEditor, Followed] = {}  # so that they are found again when somebody renames or moves them
        self._root = Followed(project.root)
        self._missed: set[str] = set()
        self._lost = self._touched = False
        self.settings = settings
        self.colors = colors
        self.editors: dict[str, CodeEditor] = {}
        self.last_result: CompileResult | None = None
        self._reported: CompileResult | None = None  # what the issues are of
        self._syncdata: synctex.SyncTexData | None = None
        self._pdf_count = 0  # how many PDFs were shown
        self._thread: QThread | None = None
        self._worker: _CompileWorker | None = None
        self._pending_compile = False
        self._pending_live = False
        self._live = self._quiet = False  # what is compiling: a run while typing; one nobody asked for
        self._unsettled = False  # such runs have left something to a whole compile
        self._slow = 0  # runs in a row that took too long for it
        self._typing_since = 0.0
        self._settle_timer = QTimer(self, singleShot=True, interval=2500, timeout=lambda: self.compile(quiet=True))
        self._progress = Progress()
        self.prov = Provenance(project)
        self.fetcher = Fetcher(project.root, self)  # of files that are only online
        self.fetcher.arrived.connect(self._have_arrived)
        self.fetcher.failed.connect(self._have_not_arrived)
        self._long_timer = QTimer(self, singleShot=True, interval=10000, timeout=self._say_still)
        self._distrusted = False
        self._awaited: dict[str, int | None] = {}  # files to open once they are here, and the line
        self._compile_then = False
        self._index: dict[str, list] = {}
        self.session: Session | None = None  # co-working
        self.attendance: Attendance | None = None  # what is remembered of when one was there
        self._visit_timer = QTimer(self, interval=60000, timeout=lambda: self.attendance and self.attendance.here())
        self.translation: _Translation | None = None  # while one runs
        self._main_stamp: tuple = ()  # of the main document when it was last compiled
        self._began = 0.0
        self._over = False  # closed: nothing may start any more
        self._layout = 1
        self._totals: dict[str, tuple] = {}  # file → (stamp, lines, words)
        self._said: dict[str, tuple] = {}  # file → (stamp, what it has for completion)
        self.totals = ""  # until they are counted
        self._names: list[str] = []  # the project's files, as they were last listed
        self.aside = Aside(self)

        # ── left: files + outline ──
        self.fs = QFileSystemModel(self)
        self.fs.setRootPath(str(project.root))
        self.fs.setFilter(QDir.AllEntries | QDir.NoDotAndDotDot | QDir.Hidden)
        self.proxy = _Sources(project.root, self)
        self.proxy.setSourceModel(self.fs)
        self._facts: dict[str, roles.Facts] = {}  # what the sources' texts tell about their part in the document
        self._roles: tuple[str, dict[str, str]] = ("", {})  # for this main document
        self.proxy.role = self._role
        self.tree = FileTree()
        self.tree.setModel(self.proxy)
        self.tree.setRootIndex(self.proxy.mapFromSource(self.fs.index(str(project.root))))
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self.tree.activated.connect(self._tree_open)
        self.tree.clicked.connect(self._tree_open)
        self.tree.setDragDropMode(FileTree.DragDrop)
        self.tree.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.fork = Fork()
        self.fork.clicked.connect(lambda: native.reveal(self.project.root))
        self.made = GeneratedFiles()
        self.made.hide()
        self.made.opened.connect(self.open_file)
        self.made.asked.connect(self._made_menu)
        column = QWidget()
        column.setObjectName("sidebar")
        fl = QVBoxLayout(column)
        fl.setContentsMargins(0, 0, 0, 12)
        fl.setSpacing(0)
        fl.addWidget(self.fork)
        inset = QHBoxLayout()
        inset.setContentsMargins(12, 0, 0, 0)
        inset.addWidget(self.tree)
        fl.addLayout(inset)
        fl.addWidget(self.made)
        fl.addStretch(1)
        self.files_page = QScrollArea()
        self.files_page.setWidget(column)
        self.files_page.setWidgetResizable(True)
        self.files_page.setFrameShape(QScrollArea.NoFrame)
        self.files_page.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # The tree is as tall as its rows, so that the generated files follow right below.
        self._fit_timer = QTimer(self, singleShot=True, interval=0, timeout=self._fit_tree)
        for sig in (
            self.proxy.rowsInserted,
            self.proxy.rowsRemoved,
            self.proxy.modelReset,
            self.proxy.layoutChanged,
            self.tree.expanded,
            self.tree.collapsed,
        ):
            sig.connect(lambda *_: self._fit_timer.start())
        self.fs.directoryLoaded.connect(lambda _p: self._fit_timer.start())
        self.fs.setReadOnly(False)

        self.outline_page = OutlinePage()
        self.outline_page.set_colours(colors.text, colors.muted)
        self.outline_page.turned.connect(self._outline_pages)
        self.outline = self.outline_page.tree
        self.outline.go.connect(self._outline_go)
        self.outline.asked.connect(self._open_todo)
        self._todo_box: TodoBox | None = None
        self._todo_drafts: dict[tuple[str, str], str] = {}  # what was typed into a box and not sent

        # Issues (compile problems), in the sidebar as in Texifier: a short
        # report whose entries wrap and link to their source line.
        self.problems = Issues()
        self.problems.setObjectName("problems")
        self.problems.setOpenLinks(False)
        self.problems.setFrameShape(QTextBrowser.NoFrame)
        self.problems.anchorClicked.connect(self._problem_link)
        self._problem_items: list[Diagnostic] = []

        # ── left: sidebar with an icon tab strip ──
        self.side_stack = QStackedWidget()
        # With nothing to report, a note in the middle of the column replaces the report.
        self.all_clear = QLabel(tr(ALL_CLEAR))
        self.all_clear.setObjectName("muted")
        self.all_clear.setAlignment(Qt.AlignCenter)
        self.all_clear.setWordWrap(True)
        self.all_clear.setContentsMargins(18, 18, 18, 18)
        self.issues = QStackedWidget()
        self.issues.addWidget(self.problems)
        self.issues.addWidget(self.all_clear)
        self.collab_panel = CollabPanel(settings)
        self.collab_panel.go_to.connect(self._go_to_peer)
        self.comments = Comments(project)
        self._to_show = ""  # a comment on a document that TeXmacs is still opening
        self.notes_panel = NotesPanel(colors)
        self.notes_panel.entries = self._comment_entries
        self.notes_panel.may_delete = self._may_delete
        self.notes_panel.begin.connect(self.begin_comment)
        self.notes_panel.submitted.connect(self._add_comment)
        self.notes_panel.replied.connect(lambda cid, text: self._comment(Comments.reply(cid, self._my_name(), text)))
        self.notes_panel.resolved.connect(lambda cid, on: self._comment(Comments.resolve(cid, on)))
        self.notes_panel.deleted.connect(self._delete_comment)
        self.notes_panel.go_to.connect(self._go_to_comment)
        self.notes_panel.said.connect(lambda text: self.session and self.session.say(text))
        self._about: tuple[str, int, int, str] | None = None  # what the comment being written is about
        for w in (self.files_page, self.outline_page, self.issues, self.collab_panel, self.notes_panel):
            self.side_stack.addWidget(w)
        self.side_tabs = Segmented(
            [
                ("files", tr("Files")),
                ("outline", tr("Outline")),
                ("warning", tr("Issues")),
                ("people", tr("Co-working")),
                ("bubble", tr("Comments and chat")),
            ]
        )
        self.side_tabs.changed.connect(self._side_page)
        self.signal = SignalBadge(self.side_tabs.buttons[PEOPLE])
        self._cut_off = False  # the last session ended because the connection failed
        self.side_stack.currentChanged.connect(lambda i: i == PEOPLE and self.show_signal(cut_off=False))
        self.side_stack.currentChanged.connect(lambda i: i == NOTES and self.side_tabs.set_news(NOTES, None))
        strip = QWidget()
        strip.setObjectName("sidebarTabs")
        strip.setAttribute(Qt.WA_StyledBackground, True)
        strip.setFixedHeight(STRIP + 1)
        sl = QHBoxLayout(strip)
        sl.setContentsMargins(10, 8, 10, 8)
        sl.addStretch(1)
        sl.addWidget(self.side_tabs)
        sl.addStretch(1)
        self.left = QWidget()
        self.left.setObjectName("sidebar")
        ll = QVBoxLayout(self.left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(0)
        ll.addWidget(strip)
        self.side_title = QLabel()
        self.side_title.setObjectName("sidebarTitle")
        self.side_title.setAlignment(Qt.AlignCenter)
        self.side_stack.currentChanged.connect(self._name_page)
        self._name_page(0)
        self.side_page = QWidget()  # moves as one
        self.side_page.setObjectName("sidebar")
        pl = QVBoxLayout(self.side_page)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(0)
        pl.addWidget(self.side_title)
        pl.addWidget(self.side_stack, 1)
        ll.addWidget(self.side_page, 1)
        self.left.setMinimumWidth(240)

        # ── center: editors ──
        self.tabs = SmoothTabs((7, 7, 0, 7))
        self.tabs.tabBar().around = lambda do: motion.change(self.hsplit, do, self._pages)
        self.tabs.setObjectName("editorTabs")
        self.tabs.setDocumentMode(True)
        self.tabs.setMovable(True)
        self.tabs.tabBar().setObjectName("editorTabBar")
        self.tabs.tabBar().setFixedHeight(STRIP + 1)
        self.tabs.tabBar().setDrawBase(False)
        self._tab_gap = QWidget()  # room for the layout switch
        self._tab_gap.setObjectName("stripFill")
        self._tab_gap.setAttribute(Qt.WA_StyledBackground, True)
        self._tab_gap.setFixedHeight(STRIP + 1)
        self.tabs.setCornerWidget(self._tab_gap, Qt.TopRightCorner)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.findbar = FindBar()
        self.center = QWidget()
        cl = QVBoxLayout(self.center)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(self.tabs, 1)
        cl.addWidget(self.findbar)
        self.findbar.said.connect(lambda text: self.flash(text, 9000))
        self.findbar.found.connect(self._find_in_pdf)

        # ── right: PDF ──
        self._pinch_size = 0.0  # of the source's letters, while two fingers are at it
        self.pdf = PdfView(colors=colors)
        self.pdf.inverse_search.connect(self.inverse_search)
        self.pdf.chosen.connect(self._from_pdf)
        self._pdf_notes_timer = QTimer(self, singleShot=True, interval=250, timeout=self._notes_in_pdf)
        self.pdf.scrolled.connect(lambda: self.linked.pdf_scrolled())
        self.pdf.resettled.connect(lambda: self.scroll_link and self.linked.pdf_to_editor())

        # ── bottom: log panel (hidden until asked for) and the typeset bar ──
        mono = QFont(mono_family())
        self.output = LogView(mono, most=20000)
        self._speaking = QTimer(self, singleShot=True, interval=60, timeout=self._take_output)
        self.rawlog = LogView(mono)
        self._log_size = 0.0  # of their letters, while two fingers are at it
        for log in (self.output, self.rawlog):
            if settings.console_font_size:
                log.set_size(settings.console_font_size)
            log.pinch.zoomed.connect(lambda by, _at: self.zoom_logs(by, False))
            log.pinch.ended.connect(self._logs_zoomed)
            log.pinch.tapped.connect(lambda _at: self.zoom_logs(0))
        self.bottom = SmoothTabs()
        self.bottom.setDocumentMode(True)
        self.bottom.addTab(self.output, tr("Output"))
        self.bottom.addTab(self.rawlog, tr("Raw log"))
        self.bottom.hide()

        self.status_dot = Light()
        self.status_text = QLabel(tr("Ready to compile when you are!"))
        self.status_text.setMinimumWidth(40)  # a long one is cut off, and does not keep the window from getting narrower
        self.status_text.linkActivated.connect(lambda _to: self.show_issues())
        self.b_errors = QToolButton()
        self.b_errors.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.b_errors.clicked.connect(lambda: self.show_issues())
        self.b_warnings = QToolButton()
        self.b_warnings.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.b_warnings.clicked.connect(lambda: self.show_issues())
        self.b_log = QToolButton()
        self.b_log.setCheckable(True)
        self.b_log.setToolTip(tr("Show the compiler's output"))
        self.b_log.toggled.connect(self._show_output)
        self.typeset_bar = QWidget()
        self.typeset_bar.setObjectName("typesetBar")
        tb = QHBoxLayout(self.typeset_bar)
        tb.setContentsMargins(12, 3, 8, 3)
        tb.setSpacing(6)
        tb.addWidget(self.status_dot)
        tb.addWidget(self.status_text, 1)
        self.words_label = QLabel()
        self.words_label.setObjectName("totals")
        tb.addWidget(self.words_label)
        tb.addSpacing(10)
        tb.addWidget(self.b_errors)
        tb.addWidget(self.b_warnings)
        line = QFrame()
        line.setObjectName("quickLine")
        line.setFixedSize(1, 14)
        tb.addWidget(line)
        self.bar_line = line
        self._beside_line = QWidget()
        tb.addWidget(self._beside_line)
        tb.addWidget(self.b_log)

        self.hsplit = QSplitter(Qt.Horizontal)
        self.hsplit.setHandleWidth(1)
        self.hsplit.addWidget(self.left)
        self.hsplit.addWidget(self.center)
        self.hsplit.addWidget(self.pdf)
        self.hsplit.setStretchFactor(0, 0)
        self.hsplit.setStretchFactor(1, 3)
        self.hsplit.setStretchFactor(2, 3)
        self.hsplit.setSizes([244, 633, 613])
        self.vsplit = QSplitter(Qt.Vertical)
        self.vsplit.setHandleWidth(1)
        self.vsplit.addWidget(self.hsplit)
        self.vsplit.addWidget(self.bottom)
        self.vsplit.setSizes([720, 180])
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.vsplit, 1)
        lay.addWidget(self.typeset_bar)
        # Source only · both · both, scrolling together · PDF only; it sits on the divider.
        self.layout_ctl = Segmented(
            [("layout-source", tr("Source only")), ("layout-split", tr("Source and PDF")),
             ("layout-linked", tr("Source and PDF, scrolling together (Ctrl+Alt+L)")), ("layout-editor", tr("PDF only"))],
            self, bare=True,
        )  # fmt: skip
        self.layout_ctl.changed.connect(self.set_layout)
        self._glide, self._chosen = motion.Glide(self.layout_ctl), False
        self._place_timer = QTimer(self, singleShot=True, interval=0, timeout=self._place_switch)
        for w in (self.center, self.pdf):
            w.installEventFilter(self)
        self.scroll_link = bool(settings.scroll_link)
        self.position = Position(self)
        self.layout_ctl.set_index(2 if self.scroll_link else 1)
        self._idle()
        self.apply_colors(colors)

        self._save_timer = QTimer(self, singleShot=True, timeout=self._autosave)
        self._analysis_timer = QTimer(self, singleShot=True, interval=500, timeout=self._refresh_analysis)
        self.linked = Linked(self)

        self._copy_timer = QTimer(self, timeout=self.make_copy)
        self._copying: threading.Thread | None = None
        self._copy_failed.connect(self._say_copy_failed, Qt.QueuedConnection)
        self._time_copies()

        # Co-working: look for changed files, and tell the others where the caret is.
        self._remember_timer = QTimer(self, interval=60000, timeout=lambda: self.session and not self.session.hosting and self.session.remember())
        self._scan_timer = QTimer(self, interval=2000, timeout=lambda: self.session and self.session.scan(set(self.editors)))
        self._presence_timer = QTimer(self, singleShot=True, interval=120, timeout=self._send_presence)
        self._comment_timer = QTimer(self, singleShot=True, interval=800, timeout=self.track_comments)

        self.open_file(project.meta.main)
        self.notes_panel.refresh()
        self.rebuild_index()
        self.refresh_generated()
        self.refresh_totals()
        self._shown_earlier = False
        self._show_earlier()
        if len(self.fetcher):
            self.flash(tr("Downloading the project’s files from the cloud…"), 600000)

    # ───────────────────────────── files that are only online ─────────────────────────────

    def _glance(self, rel: str) -> str | None:
        """The text of a file, or None, and then it is brought if it is only online."""
        text = self.project.glance(rel)
        if text is None:
            self.fetcher.want(rel)
        return text

    def _show_earlier(self) -> None:
        """The PDF of the last time."""
        pdf = self.project.pdf_path()
        if self._shown_earlier or self.last_result or not pdf.is_file():
            return
        away = [p for p in (pdf, self.project.synctex_path(), pdf.with_suffix(".log"), pdf.with_suffix(".blg")) if cloud.away(p)]
        if away:
            for p in away:
                self.fetcher.want(p.relative_to(self.project.root).as_posix())
            return
        self._shown_earlier = True
        self._load_pdf(pdf, self.project.synctex_path())
        log = pdf.with_suffix(".log")
        if log.is_file() and log.stat().st_size > BIG:
            self.aside.run("earlier", lambda: earlier_result(self.project), self._report_earlier)
        else:
            self._report_earlier(earlier_result(self.project))

    def _report_earlier(self, said: CompileResult | None) -> None:
        if said and not self.last_result:
            self._reported = said
            self._fill_problems(said)

    def _have_arrived(self, files: list[str]) -> None:
        if self._over:
            return
        if self.project.undecided and not len(self.fetcher):
            guess = self.project.meta.main
            self._decide()
            if self.project.meta.main != guess and self._awaited.get(guess, 0) is None:
                self._awaited.pop(guess)
        for rel in files:
            if rel in self._awaited:
                self.open_file(rel, self._awaited.pop(rel))
        self.rebuild_index()
        self.refresh_totals()
        self._show_earlier()
        if len(self.fetcher):
            return
        self._show_status(self._status_msg)
        if self._compile_then:
            self.compile()

    def _have_not_arrived(self, files: list[str]) -> None:
        if self._over:
            return
        if self.project.undecided:
            self._decide()
        self._compile_then = False  # those that somebody wants to see still open once they come
        some = ", ".join(files[:3]) + (" …" if len(files) > 3 else "")
        slow = self.fetcher.why in cloud.SLOW
        why = tr("the drive did not answer in time") if slow else os.strerror(self.fetcher.why) if self.fetcher.why > 0 else tr("unknown error")
        self.flash(
            tr("Could not download from the cloud: {files} ({why}). OpenTeX tries again every minute.", files=some, why=why),
            15000 if self.editors else 600000,
        )

    def _decide(self) -> None:
        """Which file is the main document, now that more of them are here."""
        self.project.decide()
        self.refresh_generated()
        self.tree.viewport().update()
        self.title_changed.emit()
        if not self.editors and not cloud.away(self.project.main_path):
            self.open_file(self.project.meta.main)

    # ───────────────────────────── files ─────────────────────────────

    def rel(self, path: Path) -> str:
        return Path(path).resolve().relative_to(self.project.root).as_posix()

    def current_editor(self) -> CodeEditor | None:
        w = self.tabs.currentWidget()
        return w if isinstance(w, CodeEditor) else None

    def current_rel(self) -> str | None:
        ed = self.current_editor()
        page = self.tabs.currentWidget()
        if isinstance(page, TexmacsPage):
            return self.rel(page.path)
        return self.rel(ed.path) if ed and ed.path else None

    def open_file(self, rel: str, line: int | None = None) -> CodeEditor | None:
        path = self.project.root / rel
        if rel in self.editors:
            ed = self.editors[rel]
            self.tabs.setCurrentWidget(ed)
        else:
            if not path.is_file():
                return None
            if cloud.away(path) and (path.suffix == ".tm" or is_text_file(path)) and not (self.session and rel in self.session.texts):
                self._awaited[rel] = line
                self.fetcher.want(rel, now=True)
                self.flash(tr("Downloading {name} from the cloud…", name=path.name), 600000)
                return None
            if path.suffix == ".tm":
                self._show_texmacs(path)
                return None
            if not is_text_file(path):
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
                return None
            ed = CodeEditor(self.colors, path)
            s = self.settings
            ed.apply_settings(s.editor_font, s.editor_font_size, s.word_wrap, s.tab_width, s.auto_close_brackets)
            shared = self.session.texts.get(rel) if self.session else None
            try:
                ed.setPlainText(textfile.read(path, self.project.encoding()) if shared is None else shared)
            except (OSError, ValueError) as e:  # it may not be read, or Qt 5 cannot show its null characters
                ed.deleteLater()
                self.flash(tr("Cannot open {path}:\n{error}", path=rel, error=trouble.words(e)).replace("\n", " "))
                return None
            ed.document().setModified(False)
            ed.document().modificationChanged.connect(lambda _m, e=ed: self._update_tab_title(e))
            ed.textChanged.connect(lambda e=ed: self._on_text_changed(e))
            ed.pinch.zoomed.connect(lambda by, _at: self._pinched(by))
            ed.pinch.ended.connect(self._pinch_ended)
            ed.document().undoAvailable.connect(lambda _on: self.undo_changed.emit())
            ed.document().redoAvailable.connect(lambda _on: self.undo_changed.emit())
            ed.cursor_line_changed.connect(
                lambda l, c: (self.status.emit(tr("Ln {l}, Col {c}", l=l, c=c)), self._presence_timer.start(), self.position.moved())
            )
            ed.context_provider = self._complete
            ed.verticalScrollBar().valueChanged.connect(lambda _v, e=ed: self.linked.editor_scrolled(e))
            self.editors[rel] = ed
            self._follow_file(ed)
            self._add_tab(ed, rel)
            self._apply_diagnostics(ed)
            ed.comment_wanted.connect(self.begin_comment)
            ed.macros = lambda: getattr(self.window(), "macro_entries", list)()
            ed.comment_entered.connect(self.notes_panel.activate)
            ed.text_replaced.connect(lambda e=ed: self._place_comments(e))
            self._place_comments(ed)
        if line:
            QTimer.singleShot(0, ed, lambda: ed.go_to_line(line))
        return ed

    def _add_tab(self, w: QWidget, rel: str) -> None:
        i = self.tabs.addTab(w, Path(rel).name)
        close = QToolButton()
        close.setObjectName("tabClose")
        close.setIcon(icon("close", self.colors.muted, 16))
        close.setIconSize(QSize(16, 16))
        close.setToolTip(tr("Close"))
        close.clicked.connect(lambda _=False: self.close_tab(self.tabs.indexOf(w)))
        self.tabs.tabBar().setTabButton(i, QTabBar.RightSide, close)
        self.tabs.setTabToolTip(i, rel)
        self.tabs.setCurrentIndex(i)

    def _show_texmacs(self, path: Path) -> None:
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, TexmacsPage) and w.path == path:
                self.tabs.setCurrentIndex(i)
                return
        fresh = any(t.get("to") == self.rel(path) and "opened" not in t for t in self.project.meta.translations)
        for t in self.project.meta.translations:
            if t.get("to") == self.rel(path):
                t["opened"] = True
        w = TexmacsPage(path, self.colors, fresh)
        w.failed.connect(lambda why: self.flash(why, 10000))
        w.edited.connect(self._texmacs_edited)
        w.saved.connect(lambda: self._texmacs_saved(path))
        w.exported.connect(self._texmacs_exported)
        w.began.connect(lambda: self._pending_compile and self.compile())
        w.stopped.connect(lambda: self._pending_compile and self.compile())
        w.began.connect(lambda: self._read_texmacs(w))
        w.text_read.connect(lambda: self._texmacs_read(w))
        w.passage.connect(lambda a, b: self._compose_on(self.rel(path), w.text, a, b))
        w.comment_wanted.connect(self.begin_comment)
        w.comment_entered.connect(self.notes_panel.activate)
        self._add_tab(w, self.rel(path))

    def _texmacs_saved(self, path: Path) -> None:
        self.refresh_totals()
        try:
            self.prov.wrote(self.rel(path), textfile.read(path, self.project.encoding()), self._me())
        except OSError:
            pass

    def texmacs_pages(self) -> list[TexmacsPage]:
        return [w for i in range(self.tabs.count()) if isinstance(w := self.tabs.widget(i), TexmacsPage)]

    def _texmacs_edited(self) -> None:
        if self.settings.auto_save_ms:
            self._save_timer.start(max(1500, self.settings.auto_save_ms))
        if self.comments.all:
            self._comment_timer.start()

    def _close_texmacs(self, target: Path) -> list[Path]:
        """Before a file is moved: TeXmacs has to let go of it."""
        gone = [w for w in self.texmacs_pages() if w.path == target or target in w.path.parents]
        for w in gone:
            self.close_tab(self.tabs.indexOf(w))
        return [w.path for w in gone]

    def _show_panes(self) -> None:
        """A TeXmacs document is its own preview: no PDF beside it, and nothing to switch."""
        alone = isinstance(self.tabs.currentWidget(), TexmacsPage)
        self.layout_ctl.setVisible(not alone)
        self.center.setVisible(alone or self._layout != 3)
        self.pdf.setVisible(not alone and self._layout != 0)
        self._place_timer.start()

    def _update_tab_title(self, ed: CodeEditor) -> None:
        i = self.tabs.indexOf(ed)
        if i >= 0:
            self.tabs.setTabText(i, ed.path.name)
            bar = self.tabs.tabBar()
            sign = bar.tabButton(i, QTabBar.LeftSide)
            if not isinstance(sign, Throbber):
                bar.setTabButton(i, QTabBar.LeftSide, sign := Throbber(bar, self.colors.accent))
            sign.colour = self.colors.accent
            sign.turn(ed.document().isModified())
        self.title_changed.emit()

    def close_tab(self, i: int) -> bool:
        ed = self.tabs.widget(i)
        self.closing.emit(ed)
        if isinstance(ed, CodeEditor) and ed.document().isModified():
            self.save_editor(ed)
        if isinstance(ed, TexmacsPage):
            ed.shutdown()
        self.track_comments()
        self.tabs.removeTab(i)
        for k, v in list(self.editors.items()):
            if v is ed:
                del self.editors[k]
        if f := self._followed.pop(ed, None):
            f.let_go()
        ed.deleteLater()
        return True

    def _tab_changed(self, _i):
        self._show_panes()
        ed = self.current_editor()
        self.findbar.attend(ed)
        self.position.moved(own=False)
        self.proxy.current = self.made.current = self.current_rel()
        self.tree.viewport().update()
        self.made.update()
        self._presence_timer.start()
        self._show_carets()
        self._refresh_analysis()
        self.title_changed.emit()

    def is_dirty(self) -> bool:
        return any(e.document().isModified() for e in self.editors.values()) or any(w.modified for w in self.texmacs_pages())

    def save_editor(self, ed: CodeEditor, who: Author | None = None) -> None:
        if not ed.path:
            return
        if not ed.path.exists():
            self.follow()
        if ed not in self.editors.values():  # it was closed meanwhile
            return
        if self._lost:  # the folder is gone, and nobody knows where to
            return
        try:
            ed.path.parent.mkdir(parents=True, exist_ok=True)
            was, letter = textfile.write(ed.path, ed.text(), self.project.encoding())
        except OSError as e:
            self.flash(tr("Could not save {name}: {error}", name=ed.path.name, error=e.strerror or e), 15000)
            return
        if was:
            self.flash(
                tr("{name} is in UTF-8 now: {old} has no “{letter}”. If TeX shows wrong letters, change the option of inputenc to utf8.", name=ed.path.name, old=was, letter=letter),
                20000,
            )
        if f := self._followed.get(ed):
            f.grasp(ed.path)
        self._touched = True
        if self.rel(ed.path) == self.project.meta.main and self.name_from_source():
            self.title_changed.emit()
        ed.document().setModified(False)
        self.prov.wrote(self.rel(ed.path), ed.text(), who or self._me())

    def touched(self) -> bool:
        """Whether something has been written here since the project was opened"""
        return self._touched or self.is_dirty()

    def name_from_source(self) -> bool:
        return self.project.name_from(self._text_of(self.project.meta.main) or "")

    def follow(self) -> bool:
        """Files that somebody has renamed or moved outside of OpenTeX stay open, at their new place. Whether there were any"""
        root = self.project.root
        if not root.is_dir():
            to = self._root.where((Path(self.settings.projects_dir),))
            if to is None:
                if not self._lost:
                    self._lost = True
                    self.flash(tr("The project's folder is gone: {folder}. What is open here is not saved any more.", folder=str(root)), 60000)
                return False
            self._lost = False
            self.project.root = to
            for rel, ed in self.editors.items():
                ed.path = to / rel
            self.moved.emit(to)
            return False
        self._lost = False
        found = False
        for rel, ed in list(self.editors.items()):
            if (root / rel).exists() or rel not in self.editors:
                continue
            f = self._followed.get(ed)
            to = f.where() if f else None
            if to is not None and root not in to.resolve().parents:
                self._left_project(rel, ed, to.resolve())
                found = True
                continue
            new = self.rel(to) if to is not None else newest_like(root, self.project.files(), set(self.editors), rel, ed.text())
            if new is None:
                if rel not in self._missed:
                    self._missed.add(rel)
                    self.flash(tr("{name} was deleted. Its text is still here: change something, and it is saved again.", name=Path(rel).name), 15000)
                continue
            self._is_called(rel, new)
            self.flash(tr("{old} is called {new} now, and stays open.", old=rel, new=new), 8000)
            found = True
        main = self.project.meta.main
        if found or not (root / main).exists():
            self.rebuild_index()
            self.title_changed.emit()
        return found

    def _is_called(self, rel: str, new: str) -> None:
        """An open file has another name within the project."""
        self.track_comments()
        ed = self.editors.pop(rel)
        ed.path = self.project.root / new
        self.editors[new] = ed
        self._follow_file(ed)
        self._missed.discard(rel)
        i = self.tabs.indexOf(ed)
        self.tabs.setTabToolTip(i, new)
        self._update_tab_title(ed)
        if self.session and shareable(rel):
            self.session.move(rel, new)
        self.prov.renamed([(rel, new)], self._me())
        if self.comments.renamed(rel, new):
            self._comments_changed()
        if self.project.meta.main == rel:
            self.set_main(new)

    def _left_project(self, rel: str, ed: CodeEditor, to: Path) -> None:
        """Somebody has moved an open file into another folder."""
        if rel in self._missed:
            return
        self._missed.add(rel)
        box = QMessageBox(QMessageBox.Question, tr("{name} was moved", name=Path(rel).name), tr("“{name}” is in another folder now:\n{folder}", name=to.name, folder=str(to.parent)), parent=self)
        there = box.addButton(tr("Open It There"), QMessageBox.AcceptRole)
        back = box.addButton(tr("Keep a Copy Here"), QMessageBox.ActionRole)
        box.addButton(tr("Close It"), QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is back:
            self._followed.pop(ed, None)
            self._missed.discard(rel)
            self.save_editor(ed)
            self._follow_file(ed)
            return
        text, changed = ed.text(), ed.document().isModified()
        if changed:
            textfile.write(to, text, self.project.encoding())
            ed.document().setModified(False)
        self.close_tab(self.tabs.indexOf(ed))
        if box.clickedButton() is there and hasattr(self.window(), "open_path"):
            QTimer.singleShot(0, self.window(), lambda w=self.window(): w.open_path(str(to)))

    def _follow_file(self, ed: CodeEditor) -> None:
        if ed.path:
            if ed in self._followed:
                self._followed[ed].grasp(ed.path)
            else:
                self._followed[ed] = Followed(ed.path)

    def distrust(self) -> None:
        """Somebody else than the user changes the project: until it is opened again, it must not run commands."""
        self._distrusted = True

    def _me(self) -> Author:
        return Author(self._my_name(), mine=True, person=self.settings.person)

    def _keep_provenance(self) -> None:
        try:
            self.prov.save()
        except OSError as e:
            self.flash(tr("Could not save the provenance: {error}", error=e))

    @property
    def automatic(self) -> bool:
        """Compiling goes by itself."""
        return self.settings.auto_compile or self.settings.live_compile

    def can_be_live(self) -> bool:
        """Whether a compile can keep up with the typing, as far as is known."""
        s = self.settings
        quiet = self._distrusted or not {"scripts", *CODE} & s.permitted(self.project.root)  # those may do anything, and as often as this
        return s.live_compile and self.project.meta.format != "texmacs" and quiet and self._slow < 2

    def options_changed(self) -> None:
        self._slow = 0
        self._tell_options()

    def _tell_options(self) -> None:
        """Hosting: everybody compiles the same document with the same engine."""
        if self.session and self.session.hosting:
            self.session.scan(set(self.editors))  # a new main document has to arrive first
            self.session.tell_options()

    def save_all(self, compile_after: bool | None = None, wait: bool = False, live: bool = False) -> None:
        if not self.project.root.is_dir():
            self.follow()  # if it was moved, another workspace has taken over by now
            if self._over or self._lost:
                return
        saved = False
        for w in self.texmacs_pages():
            w.save(wait)
        for ed in self.editors.values():
            if ed.document().isModified():
                self.save_editor(ed)
                saved = True
        self.track_comments()
        self.project.save_meta()
        self._keep_provenance()
        if saved:
            self.rebuild_index()
            self.saved.emit()
        if compile_after if compile_after is not None else (saved and self.automatic):
            self.compile(live=live)

    def _on_text_changed(self, ed: CodeEditor):
        if self.session and ed.path:
            self.session.local_text(self.rel(ed.path), ed.text())
        self._settle_timer.stop()
        if self.can_be_live():
            now = time.monotonic()
            if not self._save_timer.isActive():
                self._typing_since = now
            # At the next short pause, and every so often for those who make none
            self._save_timer.start(round(min(350, max(0, 1500 - (now - self._typing_since) * 1000))))
        elif self.settings.auto_save_ms or self.automatic:
            self._save_timer.start(self.settings.auto_save_ms or 1500)
        ed = self.current_editor()
        self._analysis_timer.start(2000 if ed and ed.document().characterCount() > BIG else 500)
        if self.comments.all:
            self._comment_timer.start()

    def _autosave(self):
        self.save_all(live=self.can_be_live())

    # ── autosaves: copies in a folder of their own ──

    def _time_copies(self) -> None:
        every = self.settings.autosave_minutes * 60000
        if not every:
            self._copy_timer.stop()
        elif self._copy_timer.interval() != every or not self._copy_timer.isActive():
            self._copy_timer.start(every)

    def make_copy(self) -> None:
        if self._copying and self._copying.is_alive():
            return
        texts = {rel: ed.text() for rel, ed in self.editors.items() if ed.document().isModified()}
        project, settings = self.project, replace(self.settings)

        def work() -> None:
            try:
                autosave.make(project, settings, texts)
            except (OSError, ValueError) as e:
                tell(self, "_copy_failed", str(e))

        self._copying = threading.Thread(target=work, daemon=True)
        self._copying.start()

    def _say_copy_failed(self, why: str) -> None:
        self.flash(tr("The autosave could not be made: {error}", error=why), 8000)

    # ── tree actions ──

    def _tree_path(self, idx: QModelIndex) -> Path:
        return Path(self.fs.filePath(self.proxy.mapToSource(idx)))

    def _tree_open(self, idx: QModelIndex):
        p = self._tree_path(idx)
        if p.is_file():
            self.open_file(self.rel(p))

    def _tree_menu(self, pos):
        idx = self.tree.indexAt(pos)
        target = self._tree_path(idx) if idx.isValid() else self.project.root
        folder = target if target.is_dir() else target.parent
        m = SideMenu(self.tree, self.colors)
        m.addAction(tr("New file…"), lambda: self.new_file(folder))
        m.addAction(tr("New folder…"), lambda: self.new_folder(folder))
        m.addAction(tr("Add files…"), lambda: self.add_files(folder))
        if idx.isValid():
            m.addSeparator()
            if target.is_file() and target.suffix.lower() in (".tex", ".typ", ".tm"):
                m.addAction(tr("Set as main document"), lambda: self.set_main(self.rel(target)))
            m.addAction(tr("Rename…"), lambda: self.rename(target))
            m.addAction(tr("Duplicate"), lambda: self.duplicate(target))
            m.addAction(tr("Show in file manager"), lambda: native.reveal(target))
            m.addSeparator()
            m.addAction(tr("Delete…"), lambda: self.trash(target))
        row = self.tree.line_of(idx).center() if idx.isValid() else pos
        m.show_beside(self._beside(self.tree.viewport(), row.y()))

    def _made_menu(self, rel: str, down: int) -> None:
        m = SideMenu(self.made, self.colors)
        m.addAction(tr("Show in file manager"), lambda: native.reveal(self.project.root / rel))
        m.show_beside(self._beside(self.made, down))

    def _beside(self, w: QWidget, y: int) -> QPoint:
        """On the screen: the edge of the column, `y` down in this part of it."""
        edge = self.files_page.mapToGlobal(QPoint(self.files_page.width() - 6, 0))
        return QPoint(edge.x(), w.mapToGlobal(QPoint(0, y)).y())

    def duplicate(self, target: Path) -> None:
        self.save_all(compile_after=False, wait=True)  # as it is in the window
        new = copy_of(target)
        try:
            shutil.copytree(target, new, symlinks=True) if target.is_dir() else shutil.copy2(target, new)
        except OSError as e:
            QMessageBox.warning(self, tr("Duplicate"), str(e))
            return
        self.prov.added(self._files_in(new), self._me())
        self.rebuild_index()
        self.flash(tr("The copy is called {name}", name=new.name))

    def new_file(self, folder: Path | None = None):
        folder = folder or self.project.root
        name, ok = QInputDialog.getText(self, tr("New file"), tr("File name:"), text="chapter.tex")
        if ok and name.strip():
            p = folder / name.strip()
            if p.exists():
                QMessageBox.warning(self, tr("New file"), tr("{name} already exists.", name=p.name))
                return
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("", encoding="utf-8")
            self.prov.added([self.rel(p)], self._me())
            self.open_file(self.rel(p))

    def new_folder(self, folder: Path | None = None):
        name, ok = QInputDialog.getText(self, tr("New folder"), tr("Folder name:"))
        if ok and name.strip():
            ((folder or self.project.root) / name.strip()).mkdir(parents=True, exist_ok=True)

    def added(self, path: Path) -> None:
        """Somebody has put a file into the project's folder."""
        self.prov.added([self.rel(path)], self._me())
        self.rebuild_index()

    def add_files(self, folder: Path | None = None):
        files, _ = QFileDialog.getOpenFileNames(self, tr("Add files to the project"))
        added = []
        for f in files:
            to = (folder or self.project.root) / Path(f).name
            shutil.copy2(f, to)
            added.append(self.rel(to))
        self.prov.added(added, self._me())
        self.rebuild_index()

    def rename(self, target: Path):
        name, ok = QInputDialog.getText(self, tr("Rename"), tr("New name:"), text=target.name)
        if not ok or not name.strip() or name == target.name:
            return
        new = target.with_name(name.strip())
        if new.exists():
            QMessageBox.warning(self, tr("Rename"), tr("{name} already exists.", name=new.name))
            return
        old_rel, new_rel = self.rel(target), self.rel(new)
        names = [(r, new_rel + r[len(old_rel) :]) for r in self._files_in(target)]
        if self.session and not self.session.hosting and names:
            # A guest's file gets its new name when the host has agreed: everybody then has the same names.
            if not all([self.session.move(r, to) for r, to in names]):
                return
        try:
            self._rename(target, new, self._me())
        except OSError as e:
            QMessageBox.warning(self, tr("Rename"), e.strerror or str(e))
            return
        for r, to in names if self.session else ():
            if self.session.hosting:
                self.session.move(r, to)
            self.session.settled(to)

    def _rename(self, target: Path, new: Path, who: Author) -> None:
        old_rel, new_rel = self.rel(target), self.rel(new)
        self.track_comments()
        reopen = self._close_texmacs(target)
        inside = self._files_in(target)
        for rel in inside:
            if rel in self.editors:
                self.prov.wrote(rel, self.editors[rel].text(), self._me())
        new.parent.mkdir(parents=True, exist_ok=True)
        target.rename(new)
        self.prov.renamed([(rel, new_rel + rel[len(old_rel) :]) for rel in inside], who)
        for rel, ed in list(self.editors.items()):
            if rel == old_rel or rel.startswith(old_rel + "/"):
                nrel = new_rel + rel[len(old_rel) :]
                ed.path = self.project.root / nrel
                self.editors[nrel] = self.editors.pop(rel)
                self._follow_file(ed)
                self._update_tab_title(ed)
        if self.comments.renamed(old_rel, new_rel):
            self._comments_changed()
        if self.project.meta.main == old_rel:
            self.set_main(new_rel)
        for path in reopen:
            self.open_file(self.rel(new / path.relative_to(target)) if path != target else new_rel)
        self.rebuild_index()

    def _peer_moved(self, rel: str, to: str) -> None:
        """Somebody in the session has renamed a file, or the host agrees that we do."""
        old, new = self.project.root / rel, self.project.root / to
        if old.is_file() and not new.exists():
            try:
                self._rename(old, new, self._them())
            except OSError as e:
                self.flash(tr("Could not save {name}: {error}", name=new.name, error=e.strerror or e), 15000)
            with contextlib.suppress(OSError):  # only if nothing else is in it
                old.parent.rmdir() if old.parent != self.project.root else None
        self.session.settled(to)
        if to in self.editors:
            self.session.local_text(to, self.editors[to].text())
        self.title_changed.emit()
        self.flash(tr("{old} is called {new} now, and stays open.", old=rel, new=to) if to in self.editors else tr("{old} is called {new} now.", old=rel, new=to), 8000)

    def _peer_removed(self, rel: str) -> None:
        path = self.project.root / rel
        self._close_all(path)
        if path.is_file():
            self._discard(path)
            self.prov.deleted([rel], self._them())
        self.session.settled(rel)
        self.rebuild_index()
        self.flash(tr("{who} has deleted {name}. It is in the trash.", who=self._them().name, name=rel), 12000)

    def _peer_options(self, info: dict) -> None:
        """What the host compiles, and how"""
        m = self.project.meta
        main = info.get("main")
        if main != m.main and shareable(main) and (self.project.root / main).is_file():
            self.set_main(main)
        for key, field, allowed in (("engine", "engine", ENGINES), ("format", "format", FORMATS), ("bib", "bib_tool", BIB_TOOLS)):
            if info.get(key) in allowed:
                setattr(m, field, info[key])
        self.project.save_meta()
        self.refresh_generated()
        self.title_changed.emit()

    def _discard(self, path: Path) -> None:
        """Into the trash, or where there is none, into a folder of OpenTeX's own: never gone for good"""
        if not QFile.moveToTrash(str(path)):
            place = self.project.meta_dir / "removed"
            place.mkdir(parents=True, exist_ok=True)
            to, n = place / path.name, 2
            while to.exists():
                to, n = place / f"{path.stem}-{n}{path.suffix}", n + 1
            shutil.move(str(path), str(to))

    def _close_all(self, target: Path) -> None:
        """What is open of this file or folder, without saving it again"""
        rel = self.rel(target)
        self._close_texmacs(target)
        for r, ed in list(self.editors.items()):
            if r == rel or r.startswith(rel + "/"):
                ed.document().setModified(False)
                self.close_tab(self.tabs.indexOf(ed))

    def _files_in(self, target: Path) -> list[str]:
        """The file itself, or all in the folder."""
        rel = self.rel(target)
        return [f for f in self.project.files() if f == rel or f.startswith(rel + "/")]

    def trash(self, target: Path):
        rel = self.rel(target)
        if QMessageBox.question(self, tr("Move to trash"), tr("Move “{rel}” to the trash?", rel=rel)) != QMessageBox.Yes:
            return
        gone = self._files_in(target)
        if self.session:
            alone = [self.session.remove(r) for r in gone]
            if alone and not all(alone):
                return  # it goes when the host has agreed
        self._close_all(target)
        if QFile.moveToTrash(str(target)):
            self.prov.deleted(gone, self._me())
        elif self.session:  # the others have let it go: it must not come back
            for r in gone:
                self._discard(self.project.root / r)
            self.prov.deleted(gone, self._me())
        else:
            QMessageBox.warning(self, tr("Move to trash"), tr("The system trash is not available; the file was left in place."))
        self.rebuild_index()

    def set_main(self, rel: str):
        self.project.meta.main = rel
        fmt = self.project.meta.format
        self.project.meta.format = format_of(self.project.root / rel, fmt if fmt in TEX else "latex")
        self.project.undecided = False  # somebody has decided
        self.project.save_meta()
        self.refresh_generated()
        self.tree.viewport().update()
        if self._state == "idle":
            self._idle()
        self.status.emit(tr("Main document: {rel}", rel=rel))
        self.title_changed.emit()
        self._tell_options()

    # ───────────────────────────── analysis ─────────────────────────────

    def rebuild_index(self):
        """Labels, citation keys, and files for completion (whole project)."""
        self._names = self.project.files()
        new, size = [], 0  # what has changed since it was last read
        default = self.project.encoding()
        for rel in self._names:
            if not rel.lower().endswith((".tex", ".bib")):
                continue
            ed = self.editors.get(rel) if rel.lower().endswith(".tex") else None
            if ed:
                stamp, much = (id(ed), ed.steps.version), ed.document().characterCount()
            else:
                try:
                    st = (self.project.root / rel).stat()
                except OSError:
                    continue
                stamp, much = (st.st_mtime_ns, st.st_size, default), st.st_size
            if self._said.get(rel, (None,))[0] != stamp:
                new.append((rel, stamp, ed.text() if ed else None))
                size += much
        if size <= BIG:
            self._have_read([(rel, stamp, _offers(rel, self._glance(rel) if text is None else text)) for rel, stamp, text in new])
            return
        self._list_index()
        project = self.project
        self.aside.run("index", lambda: [(rel, stamp, _offers(rel, project.glance(rel) if text is None else text)) for rel, stamp, text in new], self._have_read)

    def _have_read(self, read: list[tuple]) -> None:
        for rel, stamp, offers in read:
            if offers is None:
                if cloud.away(self.project.root / rel):
                    self.fetcher.want(rel)
            else:
                self._said[rel] = (stamp, offers)
        self._list_index()

    def _list_index(self) -> None:
        labels, keys, cmds, envs = [], [], [], []
        files = self._names
        for gone in self._said.keys() - set(files):
            del self._said[gone]
        for rel in files:
            if rel not in self._said:
                continue
            offers = self._said[rel][1]
            keys += offers.get("keys", ())
            labels += offers.get("labels", ())
            said = tr("defined in {rel}", rel=rel)
            cmds += [(n, said) for n in offers.get("commands", ())]
            envs += [(n, said) for n in offers.get("environments", ())]
        self._index = {
            "label": labels,
            "citation": keys,
            "command": cmds,
            "environment": envs,
            "texfile": [(re.sub(r"\.tex$", "", f), "") for f in files if f.lower().endswith(".tex")],
            "image": [(f, "") for f in files if f.rsplit(".", 1)[-1].lower() in IMAGE_EXT],
            "bibfile": [(f, "") for f in files if f.lower().endswith(".bib")],
        }

    def sources(self) -> tuple[list[tuple[str, str]], list[Path]]:
        """What the project's documents can cite, and the files that say so."""
        return self._index["citation"], [self.project.root / f for f, _ in self._index["bibfile"]]

    def _complete(self, kind: str) -> list[tuple[str, str]]:
        return self._index.get(kind, [])

    def _refresh_analysis(self):
        ed = self.current_editor()
        if ed and ed.document().characterCount() > BIG and not ed.typst and str(ed.path).endswith(".tex") and self.project.meta.format != "context":
            text = ed.text()
            self.aside.run("analysis", lambda: (find_todos(text), _heads(text), lint_latex(text)), lambda said: self._analysed(ed, said))
            return
        self._todos = find_todos(ed.text()) if ed else []
        if ed and ed.typst:
            self._typst_outline(ed.text())
            self._apply_diagnostics(ed)
            return
        text = ed.toPlainText() if ed else ""
        if ed and (str(ed.path).endswith(CONTEXT_SUFFIXES) or (self.project.meta.format == "context" and str(ed.path).endswith(".tex"))):
            self._heads_outline(context_heads(text))
            self._apply_diagnostics(ed)
            return
        if not ed or not str(ed.path).endswith(".tex"):
            self._heads_outline([])
            return
        self._analysed(ed, (self._todos, _heads(text), lint_latex(text)))

    def _analysed(self, ed: CodeEditor, said: tuple) -> None:
        if ed is not self.current_editor():
            return
        self._todos, heads, lint = said
        self._heads_outline(heads)
        # quick lint merged with the last compile's diagnostics
        self._apply_diagnostics(ed, lint=lint)

    def _typst_outline(self, text: str) -> None:
        raw, heads = False, []
        for n, line in enumerate(text.split("\n"), 1):
            raw ^= line.count("```") % 2 == 1
            m = None if raw else re.match(r"\s*(=+)\s+(.+?)(?:\s*<[\w:.-]+>)?\s*$", line)
            if not m:
                continue
            heads.append((len(m[1]), n, m[2]))
        self._heads_outline(heads)

    def _heads_outline(self, heads: list[tuple]) -> None:
        """Of (level, line, title), and what else to say about it."""
        self.outline_page.fill([(h[0], h[1], h[2], h[3] if len(h) > 3 else tr("line {n}", n=h[1])) for h in heads], self._todos)
        self._outline_pages()

    def _outline_pages(self) -> None:
        """Which pages the headings are on, as far as the last compile tells."""
        ed = self.current_editor()
        known = ed and ed.path and self._syncdata and self.pdf.pages
        self.outline.set_pages((lambda line: self.linked.page_of(ed, line)) if known else (lambda _line: None))

    def _outline_go(self, line: int) -> None:
        ed = self.current_editor()
        if ed:
            ed.go_to_line(line)

    def _open_todo(self, todo: Todo) -> None:
        """What people say about a to-do. It is the same comments as in the speech bubble's column."""
        ed, row = self.current_editor(), self.outline.row_of(todo)
        if not ed or not ed.path or not row:
            return
        self.track_comments()
        rel, quote = self.rel(ed.path), ed.text()[todo.start : todo.end]
        box = TodoBox(
            self.colors, todo.text or quote, lambda: self._said_about(rel, quote, todo.start), self._todo_drafts.pop((rel, quote), ""),
            self.outline.visualItemRect(row), self.outline.viewport(),
        )  # fmt: skip
        box.said.connect(lambda text, own: self._comment(Comments.add(rel, todo.start, todo.end, quote, self._my_name(), text, own)))
        box.replied.connect(lambda cid, text: self._comment(Comments.reply(cid, self._my_name(), text)))
        box.resolved.connect(lambda cid, on: self._comment(Comments.resolve(cid, on)))
        box.show_all.connect(lambda cid: (self.show_notes(), self._go_to_comment(cid)))
        box.closed.connect(lambda text: self._todo_closed(rel, quote, text))
        self._todo_box = box
        box.open()

    def _todo_closed(self, rel: str, quote: str, draft: str) -> None:
        self._todo_box = None
        if draft.strip():
            self._todo_drafts[rel, quote] = draft

    def _said_about(self, rel: str, quote: str, start: int) -> list[Comment]:
        """The comments on a to-do, wherever it is by now."""
        text = self._text_of(rel) or ""
        near = [t for t in find_todos(text) if text[t.start : t.end] == quote]
        if not near:
            return []
        todo = min(near, key=lambda t: abs(t.start - start))
        begins = text.rfind("\n", 0, todo.start) + 1  # a comment may be about the whole line
        return [c for c in self.comments.of(rel) if c.quote and begins <= c.start < todo.end and c.end > todo.start]

    # ───────────────────────────── other formats ─────────────────────────────

    def change_format(self, fmt: str) -> None:
        """Continue in another format, with a translation unless the document already exists in it."""
        if self.translation:
            return
        self.save_all(compile_after=False, wait=True)
        self.translation = _Translation(self)
        self.translation.done.connect(lambda result: self._translated(fmt, result))
        self._set_status("busy", tr("Translating to {names}…", names=NAMES[fmt if fmt == "plain" else FAMILY[fmt]]))
        self.translation.start(self.project, fmt)

    def _translated(self, fmt: str, result: Outcome | TranslateError) -> None:
        self.translation.deleteLater()
        self.translation = None
        self._idle()
        if isinstance(result, TranslateError):
            self.not_translated.emit(fmt, str(result))
            return
        self.take_up(result)

    def _idle(self) -> None:
        texmacs = self.project.meta.main.endswith(".tm")
        self._set_status(
            "idle",
            tr("Compiling in TeXmacs begins as soon as you type or toggle a manual refresh.") if texmacs else tr("Ready to compile when you are!"),
        )

    def give_class(self, fmt: str) -> None:
        """Give the document a class of that kind of LaTeX: a step that can be undone."""
        rel = self.project.meta.main
        self.open_file(rel)
        ed = self.editors.get(rel)
        change = ed and class_change(ed.text(), fmt)
        if change:
            ed.replace_range(*change)
            self.save_all(compile_after=False)
            self.compile()

    def take_up(self, new: Outcome) -> None:
        old = self.project.meta.main
        self.project.meta.main, self.project.meta.format = new.main, new.format
        self.project.save_meta()
        if new.main not in self.prov.texts and is_text_file(new.main):
            self.prov.added([new.main], self._me())
        self.open_file(new.main)
        self.rebuild_index()
        self.refresh_generated()
        self.refresh_totals()
        self.title_changed.emit()
        self._tell_options()
        self.compile()
        said = tr("Translated into {main}: read it through.", main=new.main) if new.translated else tr("Back in {main}.", main=new.main)
        if new.lost:
            lost = f" {tr('and')} ".join(new.lost)
            said = tr("Translated into {main}, without {lost}: please look through it.", main=new.main, lost=lost)
        self.flash(said + " " + tr("{old} is unchanged.", old=old), 30000 if new.lost else 12000)

    # ───────────────────────────── compile ─────────────────────────────

    @property
    def compiling(self) -> bool:
        return self._thread is not None

    def compile(self, live: bool = False, quiet: bool = False):
        """`live`: one quick run while someone types. `quiet`: do not bring the problems to the front."""
        if self._over:
            return
        if self.compiling:
            self._pending_live = live and (self._pending_live or not self._pending_compile)
            self._pending_compile = True
            return
        self._compile_then = False
        if not self.project.main_path.is_file():
            self._decide()
        if cloud.away(self.project.main_path):
            self._compile_then = True
            self.fetcher.want(self.project.meta.main, now=True)
            self.flash(tr("Downloading {name} from the cloud…", name=self.project.main_path.name), 600000)
            return
        self._settle_timer.stop()
        self._live, self._quiet = live, live or quiet
        for ed in self.editors.values():
            if ed.document().isModified():
                self.save_editor(ed)
        page = next((w for w in self.texmacs_pages() if w.path == self.project.main_path), None)
        if page and page.engine and not page.engine.over:
            self._compile_texmacs(page)
            return
        self._main_stamp = self._stamp_of_main()
        self.output.show_all("")
        self.status.emit(tr("Compiling…"))
        self._set_status("busy", tr("Compiling…"))
        backend = None if self.project.meta.backend != "auto" else self.settings.backend
        self._thread = QThread(self)
        permits = self.settings.permitted(self.project.root)
        if self.session or self._distrusted:  # others can edit the document: it must not run commands here
            permits -= set(MAY_RUN)
        self._worker = _CompileWorker(self.project, backend, permits, live)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._progress = Progress()
        self.pdf.set_busy(True, self._progress.value)
        self._worker.spoken.connect(self._compile_output)
        self._worker.finished.connect(self._compiled)
        self._worker.finished.connect(self._thread.quit)
        self._thread.finished.connect(self._thread_done)
        self._thread.start()
        self.title_changed.emit()

    def _compile_output(self) -> None:
        if not self._speaking.isActive():
            self._speaking.start()

    def _take_output(self) -> None:
        lines = self._worker.take() if self._worker else []
        for line in lines:
            self._progress.feed(line)
        if lines:
            self.output.add(lines)

    def _compile_texmacs(self, page: TexmacsPage) -> None:
        """The TeXmacs that shows the document makes its PDF, too."""
        self._pending_compile = not page.live
        if page.live:
            page.save()
            self._began = time.monotonic()
            self._set_status("busy", tr("Compiling…"))
            page.export(Compiler(self.project, permits=set()).texmacs_pdf())

    def _texmacs_exported(self, path: str) -> None:
        pdf = Path(path)
        took = time.monotonic() - self._began
        if pdf.is_file():
            self._compiled(
                CompileResult(
                    True,
                    "texmacs",
                    pdf,
                    message=tr("Compiled in {seconds}s with {tool}", seconds=f"{took:.1f}", tool="TeXmacs"),
                    duration=took,
                )
            )
        else:
            why = tr("TeXmacs made no PDF.")
            self._compiled(CompileResult(False, "texmacs", message=why, diagnostics=[Diagnostic("error", why, code="no-pdf")]))

    def _stamp_of_main(self) -> tuple:
        try:
            st = self.project.main_path.stat()
            return self.project.meta.main, st.st_mtime_ns, st.st_size
        except OSError:
            return ()

    def follow_texmacs(self) -> None:
        """Take over what was saved in a TeXmacs of the user's own."""
        for w in self.texmacs_pages():
            if not w.follow_file():
                self.flash(tr("{name} was changed elsewhere, too. What is written here will replace it.", name=w.path.name), 12000)
        if any(w.path == self.project.main_path and not w.engine.over for w in self.texmacs_pages()):
            return
        now = self._stamp_of_main()
        if self.project.meta.format == "texmacs" and now and now != self._main_stamp and self.automatic:
            self.compile()

    def stop_compile(self):
        if self._worker:
            self._worker.compiler.cancel()

    def _thread_done(self):
        self._thread.deleteLater()
        self._thread = None
        self._worker = None
        self.title_changed.emit()
        if self._pending_compile:
            self._pending_compile = False
            self.compile(live=self._pending_live)

    def _compiled(self, res: CompileResult):
        self._take_output()
        self.last_result = self._reported = res
        self.rawlog.show_all(res.log)
        self._fill_problems(res)
        if res.pdf:
            self._load_pdf(res.pdf, res.synctex)
        self.pdf.set_busy(False)
        for ed in self.editors.values():
            self._apply_diagnostics(ed)
        self.refresh_generated()
        self.refresh_totals()
        self.status.emit(res.message)
        state = "error" if (res.errors or not res.pdf) else ("warning" if res.warnings else "ok")
        self._measure(res)
        if self._unsettled and state == "warning":
            state = "busy"  # a whole compile follows, and may well find that all is fine
        self._set_status(state, self._launch_status(res) or res.message)
        if (res.errors or not res.pdf) and not self._quiet:
            self.show_issues()
        self.compiled.emit(res)

    def _measure(self, res: CompileResult) -> None:
        """Can live compiling keep up? And does it have to be followed by a whole one?"""
        if self._live:
            self._slow = self._slow + 1 if res.duration > LIVE else 0
            self._unsettled |= res.unsettled
            if self._unsettled and not self._save_timer.isActive():
                self._settle_timer.start()
        else:
            self._unsettled = False
            if res.ok and res.duration <= LIVE:
                self._slow = 0

    def _load_pdf(self, pdf: Path, syn: Path | None):
        if self.scroll_link:
            # The reload restores the PDF's scroll position: keep the editor where it is,
            # then line the new PDF up with it.
            self.linked.quiet(150)
            QTimer.singleShot(160, self, self.linked.pdf_to_editor)
        self.pdf.load(pdf)
        self._syncdata = None
        self.linked.forget()
        self._pdf_count += 1
        if syn and syn.is_file():
            if syn.stat().st_size > BIG:
                n = self._pdf_count
                self.aside.run("synctex", lambda: synctex.load_synctex(syn), lambda data: n == self._pdf_count and self._have_synced(data))
            else:
                with contextlib.suppress(Exception):
                    self._syncdata = synctex.load_synctex(syn)
        self._outline_pages()
        self.position.forget()
        self.position.moved(own=False)
        self._pdf_notes_timer.start()
        self.findbar.look()

    def _have_synced(self, data: synctex.SyncTexData) -> None:
        self._syncdata = data
        self.linked.forget()
        self._outline_pages()
        self.position.forget()
        self.position.moved(own=False)
        if self.scroll_link:
            self.linked.pdf_to_editor()

    def _fill_problems(self, res: CompileResult):
        import html

        c = self.colors
        tint = {"error": c.error, "warning": c.warning, "badbox": c.muted, "info": c.accent}
        label = {"error": tr("Error"), "warning": tr("Warning"), "badbox": tr("Bad box"), "info": tr("Note")}
        order = {"error": 0, "warning": 1, "info": 2, "badbox": 3}
        self._problem_items = []
        self.problems.set_symbol(c.muted if self.settings.ai_active else "")
        parts = [f"<style>a {{ color: {c.text}; text-decoration: none; }} .loc {{ color: {c.muted}; }}</style>"]
        for d in sorted(res.diagnostics, key=lambda d: order.get(d.severity, 9))[:MANY_PROBLEMS]:
            i = len(self._problem_items)
            self._problem_items.append(d)
            loc = f"{d.file}:{d.line}" if d.file and d.line else (d.file or "")
            if d.code == "no-start":
                parts.append(self.problems.entry(i, launch_report(d.message, f"<span style='color:{c.error}; font-weight:600'>{label['error']}</span>")))
                continue
            msg = html.escape(re.sub(r"^(LaTeX|Package \S+|Class \S+) Warning: ", "", d.message[:2000]))
            entry = (
                f"<p style='margin: 0 0 9px 0'><span style='color:{tint.get(d.severity, c.muted)}; font-weight:600'>"
                f"{label.get(d.severity, '')}</span><br><a href='issue:{i}'>{msg}</a>"
                + (f"<br><span class='loc'>{html.escape(loc)}</span>" if loc else "")
                + "</p>"
            )
            parts.append(self.problems.entry(i, entry))
        if more := len(res.diagnostics) - MANY_PROBLEMS if len(res.diagnostics) > MANY_PROBLEMS else 0:
            parts.append(f"<p style='color:{c.muted}'>{html.escape(tr('and {n} more, which are in the log', n=more))}</p>")
        clear = res.ok and not res.diagnostics
        if res.ok and not clear and all(d.severity == "badbox" for d in res.diagnostics):  # lines a little too full or empty: no complication
            parts.insert(1, f"<p align='center' style='margin: 6px 10px 18px 10px; color:{c.muted}'>{html.escape(tr(ALL_CLEAR))}</p>")
        self.problems.setHtml("".join(parts))
        self.issues.setCurrentWidget(self.all_clear if clear else self.problems)
        self._update_counts(len(res.errors), len(res.warnings))

    def _problem_link(self, url) -> None:
        what, _, i = url.toString().partition(":")
        try:
            d = self._problem_items[int(i)]
        except (ValueError, IndexError):
            return
        if what == "ask":
            self.explain.emit(d)
        elif d.file:
            self.open_file(d.file, d.line)

    def redraw_issues(self) -> None:
        """Again, as the settings are now."""
        if self._reported:
            self._fill_problems(self._reported)

    def text_around(self, rel: str, line: int | None, lines: int = 60) -> str:
        """A part of one of the project's files, numbered; "" if it has none such."""
        if rel in self.editors:
            text = self.editors[rel].text()
        elif rel in self.project.files() and is_text_file(rel):
            text = self._glance(rel) or ""
        else:
            return ""
        every = text.split("\n")
        first = max(0, (line or 1) - 1 - lines)
        return "\n".join(f"{n}: {t[:500]}" for n, t in enumerate(every[first : first + 2 * lines], first + 1))

    def add_to_file(self, rel: str, change, who: Author) -> None:
        """Give a text file of the project `change(its text)`, whether it is open, closed, or not there yet."""
        path = self.project.root / rel
        ed = self.editors.get(rel)
        if ed:
            self.prov.wrote(rel, ed.text(), self._me())
            old, new = ed.text(), change(ed.text())
            a, b = ot.alike(old, new)
            ed.change([(a, len(old) - b, new[a : len(new) - b])])  # only what is new: comments on the rest stay
            self.save_editor(ed, who)
            return
        there = path.is_file()
        text = change(self.project.read_text(rel) if there else "")
        self.project.write_text(rel, text)
        if there:
            self.prov.wrote(rel, text, who)
        else:
            self.prov.added([rel], who)
            self.refresh_totals()

    def _update_counts(self, errors: int, warnings: int) -> None:
        c = self.colors
        self.b_errors.setText(str(errors))
        self.b_errors.setIcon(icon("error", c.error if errors else c.faint, 16))
        self.b_errors.setToolTip(ntr("{n} error", "{n} errors", errors))
        self.b_warnings.setText(str(warnings))
        self.b_warnings.setIcon(icon("warning", c.warning if warnings else c.faint, 16))
        self.b_warnings.setToolTip(ntr("{n} warning", "{n} warnings", warnings))

    def _set_status(self, state: str, text: str) -> None:
        self._state = state
        self.state_changed.emit(state)
        c = self.colors
        col = {"busy": c.warning, "ok": c.success, "warning": c.warning, "error": c.error}.get(state, c.faint)
        self.status_dot.show_state(col, state == "busy")
        self._status_msg = text
        self._show_status(text)
        if state != "busy":
            self._long_timer.stop()
        elif text == tr("Compiling…"):
            self._long_timer.start()

    def _say_still(self) -> None:
        shown = self._shown == self._status_msg  # and not a short message about something else
        self._status_msg = tr("Still compiling…")
        if shown:
            self._show_status(self._status_msg)

    def _launch_status(self, res: CompileResult) -> str:
        if not any(d.code == "no-start" for d in res.diagnostics):
            return ""
        issues = f"{LINK} style='color:{self.colors.accent}'>{html.escape(tr('issues'))}</a>"
        name = PROGRAMS.get(res.backend, "TeX")
        return tr("{name} failed to launch; check the {issues} tab for more information.", name=name, issues=issues)

    def _show_status(self, text: str) -> None:
        if LINK in text:
            self.status_text.setTextFormat(Qt.RichText)
            self.status_text.setText(text)
            self._shown = text
            return
        # The program's name in the message of a finished run
        tool = self.last_result and self._state != "busy" and text == self.last_result.message and re.search(rf"\b({TOOLS})\b", text)
        self.status_text.setTextFormat(Qt.RichText if tool else Qt.PlainText)
        if tool:
            text_of = f"{html.escape(text[: tool.start()])}<span style=\"font-family:'{mono_family()}'\">{tool[0]}</span>{html.escape(text[tool.end() :])}"
        self.status_text.setText(text_of if tool else text)
        self._shown = text

    def flash(self, text: str, ms: int = 5000) -> None:
        """Show a short message in the typeset bar, then return to the compile status."""
        self._show_status(text)
        QTimer.singleShot(ms, self, lambda: self._show_status(self._status_msg) if self._shown == text else None)

    def show_issues(self) -> None:
        self.left.show()
        self.side_tabs.set_index(2)
        self.side_stack.setCurrentIndex(2)

    def set_layout(self, mode: int) -> None:
        """0 = source only, 1 = source and PDF, 2 = the same with linked scrolling, 3 = PDF only."""
        self.layout_ctl.set_index(mode)
        self._chosen = mode != self._layout  # then the switch glides; with the divider, it moves at once
        self._layout = mode
        motion.change(self.hsplit, self._show_panes, self._pages)
        if mode in (1, 2):
            self.set_scroll_link(mode == 2)
        self._place_timer.start()
        self.layout_changed.emit(mode)

    def eventFilter(self, obj, ev):  # noqa: N802
        if ev.type() in (QEvent.Resize, QEvent.Move, QEvent.Show, QEvent.Hide):
            self._place_timer.start()
        return super().eventFilter(obj, ev)

    def _pages(self) -> QRect:
        """The editor and the PDF, without the rows above them."""
        return motion.below(self.hsplit, STRIP + 1, 0 if self.left.isHidden() else self.left.width() + 1)

    def _side_page(self, i: int) -> None:
        step = (i > self.side_stack.currentIndex()) - (i < self.side_stack.currentIndex())
        motion.change(self.side_page, lambda: self.side_stack.setCurrentIndex(i), shift=22 * step, ground=self.colors.sidebar)

    def _name_page(self, i: int) -> None:
        self.side_title.setText(self.side_tabs.items[i][1].upper())
        self.side_title.setProperty("files", i == 0)  # the folder is right below its name
        self.side_title.style().unpolish(self.side_title)
        self.side_title.style().polish(self.side_title)

    def _show_output(self, on: bool) -> None:
        def do():
            self.bottom.setVisible(on)
            self.settle()

        if on == self.bottom.isHidden():
            motion.tray(self.vsplit, self.bottom, do)

    def toggle_sidebar(self) -> None:
        def do():
            self.left.setVisible(self.left.isHidden())
            self.window()._folded = None  # it is now as somebody wants it
            self.settle()

        motion.drawer(self.hsplit, self.left, do, left=True, page=self.fitted_page())

    def fitted_page(self):
        """The page of TeXmacs that is in front, if there is one."""
        w = self.tabs.currentWidget()
        return w.canvas if isinstance(w, TexmacsPage) and w.live and w.canvas.isVisible() else None

    def settle(self) -> None:
        """Everything in its new place now, for the picture of it."""
        self.layout().activate()
        for split in (self.vsplit, self.hsplit):
            split.refresh()
        QApplication.sendPostedEvents(None, QEvent.LayoutRequest)
        if self.pdf.fit_width:
            self.pdf.fit_to_width()
            for _ in range(2):  # its pages, and then what they are on
                QApplication.sendPostedEvents(None, QEvent.LayoutRequest)
        self._place_switch()

    def _place_switch(self) -> None:
        """Centre the layout switch on the divider; at the pane's outer end if there is only one pane."""
        ctl = self.layout_ctl
        ctl.resize(ctl.sizeHint().width(), STRIP)  # as high as the strip: the divider must not show above or below
        w = ctl.width()
        source, pdf = not self.center.isHidden(), not self.pdf.isHidden()
        pane = self.pdf if pdf else self.center
        x = pane.mapTo(self, pane.rect().topLeft()).x()
        top = pane.mapTo(self, pane.rect().topLeft()).y()
        if source and pdf:
            left, before, after = x - w // 2, w // 2 + 8, w // 2 + 4
        elif pdf:
            left, before, after = x + 10, 0, w + 14
        else:
            left, before, after = x + pane.width() - w - 10, w + 18, 0
        self._tab_gap.setFixedWidth(before)
        self.pdf.reserve_left(after)
        self._glide.to(left, top, self._chosen)
        self._chosen = False
        ctl.raise_()

    # ───────────────────────── files column, totals ─────────────────────────

    def _fit_tree(self) -> None:
        self.tree.setFixedHeight(max(1, self.tree.content_height()))

    def refresh_generated(self) -> None:
        made = self.project.generated()
        self.proxy.set_generated(set(made))
        pdf, output = self.project.pdf_path(), ""
        if pdf.is_file():  # shown even where it is kept in .tmp
            output = pdf.relative_to(self.project.root).as_posix()
        elif (beside := Path(self.project.meta.main).with_suffix(".pdf").as_posix()) in made:  # by another program
            output = beside
        self.made.set_files([*([output] if output and output not in made else []), *made], output)
        if self.tree.goes_on != bool(self.made.files):
            self.tree.goes_on = bool(self.made.files)
            self.tree.viewport().update()
        self._fit_timer.start()

    def _centre_line(self) -> None:
        """The line before the last button is in the middle: the counts leave room beside them, two spaces of their font."""
        self.b_warnings.ensurePolished()
        wide = max(0, 2 * self.b_warnings.fontMetrics().horizontalAdvance(" ") - 5)
        self._beside_line.setFixedWidth(wide)
        row = self.typeset_bar.layout()
        row.setContentsMargins(12, 3, wide + 2 * row.spacing(), 3)  # the last button has as much on its right as on its left

    def _role(self, rel: str) -> str:
        """What a file or folder is to the document (core/roles.py)."""
        main = self.project.meta.main
        if self._roles[0] != main:
            self._find_roles()
        return self._roles[1].get(rel, "")

    def _find_roles(self, files: list[str] | None = None) -> None:
        main = self.project.meta.main
        files = files if files is not None else [f for f in self.project.files() if f not in self.proxy.generated]
        self._roles = (main, roles.find(files, main, self._facts.get))

    def refresh_totals(self) -> None:
        """Lines and words of the project's documents, and the size of all its files."""
        self._centre_line()
        project, generated = self.project, set(self.proxy.generated)
        if len(self._names) > MANY_FILES:
            self.aside.run("files", lambda: _look(project, generated), self._have_looked)
        else:
            self._have_looked(_look(project, generated))

    def _have_looked(self, seen: tuple) -> None:
        files, size, sources = seen
        project = self.project
        lines = words = 0
        new = [(rel, stamp) for rel, stamp in sources if self._totals.get(rel, (None,))[0] != stamp]  # since it was last counted
        much = sum(stamp[1] for _, stamp in new)
        if much > BIG:
            self.aside.run("totals", lambda: [_count(project, rel, stamp) for rel, stamp in new], self._take_counts)
        else:
            self._take_counts([_count(project, rel, stamp) for rel, stamp in new])
        for rel, _stamp in sources:
            if rel in self._totals:
                lines += self._totals[rel][1]
                words += self._totals[rel][2]
        self._find_roles(files)
        self.tree.viewport().update()
        amount = f"{size}B" if size < 1024 else f"{size / 1024:.0f}KiB" if size < 1024**2 else f"{size / 1024**2:.1f}MiB"
        number = QLocale().toString
        self.totals = ntr(
            "{lines} lines • {words} words • {size} across {n} file",
            "{lines} lines • {words} words • {size} across {n} files",
            len(files),
            lines=number(lines),
            words=number(words),
            size=f"<span style=\"font-family:'{mono_family()}'\">{amount}</span>",
        )

    def _take_counts(self, counts: list[tuple]) -> None:
        for rel, total, facts in counts:
            if total is None:
                if cloud.away(self.project.root / rel):
                    self.fetcher.want(rel)
                continue
            self._totals[rel] = total
            if facts:
                self._facts[rel] = facts

    # ───────────────────────────── co-working ─────────────────────────────

    def set_session(self, session: Session | None) -> None:
        if self.attendance:
            self.attendance.here()  # until now
            self.attendance = None
            self._visit_timer.stop()
        failed = bool(self.session and self.session.failed)
        if self.session and not self.session.hosting:
            self.session.remember()
        self.session = session
        if session:
            session.measured.connect(self._measured)
            self._attend(session)
        self.collab_panel.set_session(session)
        self.notes_panel.set_session(session)
        if session:
            session.noted.connect(self._peer_comment)
            session.moved.connect(self._peer_moved)
            session.removed.connect(self._peer_removed)
            session.optioned.connect(self._peer_options)
            session.said.connect(self._heard)
            session.reachable.connect(self._measured)
            if session.hosting:
                session.comments = self._comments_to_share
                session.author_of = self._author_of
                session.accept = self._peer_comment
            else:
                self.comments.adopt(session.notes, self._text_of)
                self._comments_changed()
            session.edited.connect(self._remote_edit)
            session.replaced.connect(self._remote_file)
            session.peers_changed.connect(self._peers_changed)
            self._scan_timer.start()
            self._remember_timer.start()
            self._presence_timer.start()
        else:
            self._scan_timer.stop()
            self._remember_timer.stop()
        self.show_signal(cut_off=failed)
        self._show_carets()

    def come_back(self, guest, before) -> None:
        """Into a session whose connection was lost: both sides may have gone on writing."""
        here = lambda rel: self.editors[rel].text() if rel in self.editors else self.project.glance(rel)  # noqa: E731
        gone = guest.gone_since(before, here)
        texts = guest.come_back(self.project, before, here)
        guest.setParent(self)
        for rel, text in texts.items():
            ed = self.editors.get(rel)
            if ed:
                if op := ot.diff(ed.text(), text):
                    ed.apply_operation(op)
                self.save_editor(ed)
            else:
                self.project.write_text(rel, text)
        self.set_session(guest)
        for rel in gone:
            self._close_all(self.project.root / rel)
            self._discard(self.project.root / rel)
        for rel, text in texts.items():
            guest.local_text(rel, text)
            guest.settled(rel)
        self._peer_options(guest.info)
        guest.scan(set(self.editors))
        self.rebuild_index()

    def _measured(self) -> None:
        self.collab_panel.refresh()
        self.show_signal()

    def show_signal(self, cut_off: bool | None = None, joining: bool = False) -> None:
        """How good the connection is, at the Co-working symbol. A failed one shows until somebody looks there or tries again."""
        if cut_off is not None:
            self._cut_off = cut_off
        s, tip = self.session, tr("Co-working")
        if s and s.others:
            ms = s.ping()
            self.signal.show_ping(ms, self.colors)
            if s.hosting and len(s.others) > 1:
                tip = "<br>".join([tip, *(f"{html.escape(p.name)}: {said(p.ms)}" for p in s.others.values())])
            else:
                tip += f" • {said(ms)}"
        elif joining or (s and s.hosting and not s.invitation):
            self.signal.show_building(self.colors)
            tip += " • " + tr("connecting…")
        elif self._cut_off:
            self.signal.show_ping(LOST, self.colors)
            tip += " • " + tr("the connection failed")
        else:
            self.signal.gone()
        self.side_tabs.buttons[PEOPLE].setToolTip(tip)

    def _attend(self, session: Session) -> None:
        """What syncing the provenance needs."""
        session.person = self.settings.who()
        if session.hosting:
            self._note_typing()
            session.share = self.prov.shared_as()
            session.log = self._log_to_share
            session.past = self.prov.offered
        elif session.share:
            self.prov.shared_as(session.share)
            session.adopt = lambda log, later: self.prov.adopt(log, self._me(), shareable, later)
            session.receive = self.prov.receive
        else:
            return
        self.attendance = Attendance(session.share, session.person)
        self.attendance.here()
        self._visit_timer.start()

    def _note_typing(self) -> None:
        for rel, ed in self.editors.items():
            if self.session:
                self.session.local_text(rel, ed.text())
            self.prov.wrote(rel, ed.text(), self._me())

    def _log_to_share(self) -> list[dict]:
        self._note_typing()
        return self.prov.offer(self.session.name, self.session.person, COLOURS[0], shareable)

    def _remote_edit(self, rel: str, op: list) -> None:
        ed = self.editors.get(rel)
        if ed:
            self.prov.wrote(rel, ed.text(), self._me())  # what was typed since the last save
        if not self.prov.operated(rel, op, self._them()):
            self.prov.wrote(rel, self.session.texts[rel], self._them())
        if ed:
            ed.apply_operation(op)
        else:
            self.session.write_text(rel)
            if self.comments.shift(rel, op, self.session.texts[rel]):
                self._save_comments()
                self.notes_panel.refresh()
        self._show_carets()

    def _them(self) -> Author:
        p = self.session.author
        return Author(p.name, colour=p.colour, person=p.person) if p else Author(tr("Somebody"))

    def _remote_file(self, rel: str) -> None:
        ed, text = self.editors.get(rel), self.session.texts.get(rel)
        if text is not None:
            self.prov.wrote(rel, text, self._them())
        if ed and text is not None and ed.text() != text:
            self._take_over(ed, text)
        self.rebuild_index()

    # ───────────────────────────── comments ─────────────────────────────

    def _my_name(self) -> str:
        return self.session.name if self.session else self.settings.collab_name

    def _text_of(self, rel: str) -> str | None:
        """What comments on a file count their places in; None if that is not known now."""
        ed = self.editors.get(rel)
        if ed:
            return ed.text()
        if rel.endswith(".tm"):  # its own text, not the markup in the file: only TeXmacs knows
            page = self._texmacs_page(rel)
            return page.text if page and page.live else None
        text = self.project.glance(rel)
        return None if text is None else normal(text)

    def _place_comment(self, c: Comment) -> None:
        text = self._text_of(c.file)
        if text is None and cloud.away(self.project.root / c.file):
            return  # its places are still those that were written down
        if text is not None or not c.file.endswith(".tm"):  # else once TeXmacs has it open
            self.comments.place(c, text or "")

    def _comment_entries(self) -> list[tuple[Comment, str]]:
        """The comments with where they are, those on the open file first."""
        here, texts, out = self.current_rel(), {}, []
        for c in sorted(self.comments.all.values(), key=lambda c: (c.file != here, c.file, c.start, c.created)):
            if c.file.endswith(".tm"):
                page = self._texmacs_page(c.file)
                n = page.page_of(c.id) if page else None
                out.append((c, tr("page {n}", n=n) if n else ""))
                continue
            if c.file not in texts:
                texts[c.file] = self._text_of(c.file) or ""
            out.append((c, tr("line {line}", line=texts[c.file].count("\n", 0, c.start) + 1)))
        return out

    def _take_over(self, ed: CodeEditor, text: str) -> None:
        """Another text for the same file, from elsewhere. Its comments go along with what they are on: the same word may be close by."""
        rel, new = self.rel(ed.path), text.replace("\r\n", "\n")
        self.track_comments()
        if op := ot.diff(ed.text(), new):
            for c in self.comments.of(rel):
                c.start, c.end = ot.move(c.start, op), ot.move(c.end, op)
        ed.setPlainText(text)  # and they are placed anew

    def _place_comments(self, ed: CodeEditor) -> None:
        """Find the passages in a text that is new to the editor, and highlight them."""
        text = ed.text()
        for c in self.comments.of(self.rel(ed.path)):
            self.comments.place(c, text)
        self._highlight(ed)

    def _highlight(self, ed: CodeEditor) -> None:
        marks = []
        for c in self.comments.of(self.rel(ed.path)):
            if c.quote and c.resolved:
                marks.append((c.id, c.start, c.end, ""))  # followed, not shown
            elif c.quote:
                marks.append((c.id, c.start, c.end, self._tip_of(c)))
        ed.set_marks(marks)

    @staticmethod
    def _tip_of(c: Comment) -> str:
        said = [(c.author, c.text), *((r.author, r.text) for r in c.replies)]
        tip = "".join(
            f"<p style='margin:0 0 4px 0'><b>{html.escape(who or 'You')}</b><br>{html.escape(t[:600])}</p>" for who, t in said[-6:]
        )
        return f"<qt>{tip}</qt>"

    def _texmacs_page(self, rel: str) -> TexmacsPage | None:
        return next((w for w in self.texmacs_pages() if self.rel(w.path) == rel), None)

    def _read_texmacs(self, page: TexmacsPage) -> None:
        """Ask where the passages are now. The answer goes to `_texmacs_read`."""
        if page.spots or self.comments.of(self.rel(page.path)):
            page.read_text()

    def _texmacs_read(self, page: TexmacsPage) -> None:
        """TeXmacs has said what its document says, and where the passages are that it follows."""
        ours = {c.id: c for c in self.comments.of(self.rel(page.path)) if c.quote}
        moved, again = False, page.spots.keys() != ours.keys()
        for cid, c in ours.items():
            if cid in page.spots:
                a, b = page.spots[cid][:2]
                if self.comments.moved(c, a, b, page.text):
                    moved = True
                    again |= a >= b and c.end > c.start  # undo brought the passage back
            else:
                self.comments.place(c, page.text)
                moved = True
        if moved:
            self._save_comments()
        if again:
            page.set_spots([(c.id, c.start, c.end) for c in ours.values()])
            return
        self._show_in_texmacs(page)
        self.notes_panel.refresh()
        if self._to_show in page.spots:
            page.go_to_spot(self._to_show)
            self._to_show = ""

    def _show_in_texmacs(self, page: TexmacsPage) -> None:
        marks = {}
        for cid, (a, b, x0, y0, x1, y1) in page.spots.items():
            c = self.comments.all.get(cid)
            if c and not c.resolved and a < b:
                marks[cid] = ((x0 / UNIT, -y0 / UNIT), (x1 / UNIT, -y1 / UNIT), self._tip_of(c))
        page.canvas.set_marks(marks)

    def track_comments(self) -> None:
        """Take over where the open editors' passages are now."""
        self._comment_timer.stop()
        for page in self.texmacs_pages():
            self._read_texmacs(page)
        moved = False
        for ed in self.editors.values():
            marks = ed.marks()
            if not marks:
                continue
            text, back = ed.text(), False
            for cid, (a, b) in marks.items():
                c = self.comments.all.get(cid)
                if c and self.comments.moved(c, a, b, text):
                    moved = True
                    back |= a >= b and c.end > c.start  # undo brought the passage back
            if back:
                self._highlight(ed)
        if moved:
            self._save_comments()
            self.notes_panel.refresh()

    def _save_comments(self) -> None:
        try:
            self.comments.save()
        except OSError as e:
            self.flash(tr("Could not save the comments: {error}", error=e))

    def _comments_changed(self) -> None:
        self._save_comments()
        self._pdf_notes_timer.start()
        for ed in self.editors.values():
            self._highlight(ed)
        for page in self.texmacs_pages():
            self._show_in_texmacs(page)
            self._read_texmacs(page)
        self.notes_panel.refresh()
        if self._todo_box:
            self._todo_box.refresh()

    def show_notes(self) -> None:
        self.left.show()
        self.side_tabs.set_index(NOTES)
        self.side_stack.setCurrentIndex(NOTES)

    def begin_comment(self) -> None:
        """Write a comment on the selection, else on the caret's line, else (an empty line) on the file."""
        page = self.tabs.currentWidget()
        if isinstance(page, TexmacsPage):
            page.begin_comment()  # goes on in _compose_on
            return
        ed = self.current_editor()
        if not ed or not ed.path:
            return
        text = ed.text()
        a, b = ed.selected_span()
        if a == b:
            a = text.rfind("\n", 0, a) + 1
            b = text.find("\n", a)
            b = len(text) if b < 0 else b
        self._compose_on(self.rel(ed.path), text, a, b)

    def _compose_on(self, rel: str, text: str, a: int, b: int) -> None:
        while a < b and text[a].isspace():
            a += 1
        while a < b and text[b - 1].isspace():
            b -= 1
        self._about = (rel, a, b, text[a:b])
        self.show_notes()
        self.notes_panel.compose(text[a:b], rel, 0)

    def _add_comment(self, text: str, private: bool) -> None:
        if not self._about:
            return
        rel, a, b, quote = self._about
        self._about = None
        self._comment(Comments.add(rel, a, b, quote, self._my_name(), text, private))

    def _comment(self, action: dict) -> None:
        """Carry out this user's change to the comments, and tell the others."""
        self.track_comments()
        known = self.comments.all.get(action.get("id"))
        if not self.comments.apply(action):
            return
        if action["do"] == "add":
            known = self.comments.all[action["c"]["id"]]
            # The text may have changed while the comment was being written.
            self._place_comment(known)
            action["c"].update(start=known.start, end=known.end)
        if self.session and not known.private and shareable(known.file):
            self.session.note(action)
        self._comments_changed()

    def _peer_comment(self, action: dict) -> bool:
        """Carry out somebody else's change. False if it was not in order."""
        self.track_comments()
        known = self.comments.all.get(action.get("id")) if isinstance(action.get("id"), str) else None
        if (known and known.private) or not self.comments.apply(action):
            return False
        if action["do"] == "add":
            c = self.comments.all[action["c"]["id"]]
            c.private = False
            self._place_comment(c)
        self._comments_changed()
        if action["do"] in ("add", "reply") and self.side_stack.currentIndex() != NOTES:
            self.side_tabs.set_news(NOTES, self.colors.accent)
        return True

    def _comments_to_share(self) -> list[dict]:
        self.track_comments()
        return [c for c in self.comments.shareable(self._my_name()) if shareable(c["file"])]

    def _author_of(self, comment_id) -> str | None:
        c = self.comments.all.get(comment_id) if isinstance(comment_id, str) else None
        return c.author if c and not c.private else None

    def _may_delete(self, c: Comment) -> bool:
        return not self.session or self.session.hosting or c.private or c.author == self.session.name

    def _delete_comment(self, comment_id: str) -> None:
        c = self.comments.all.get(comment_id)
        if not c:
            return
        what = (
            tr("Delete this comment and its replies? This cannot be undone.")
            if c.replies
            else tr("Delete this comment? This cannot be undone.")
        )
        if QMessageBox.question(self, tr("Comments"), what) == QMessageBox.Yes:
            self._comment(Comments.delete(comment_id))

    def _go_to_comment(self, comment_id: str) -> None:
        self.track_comments()
        c = self.comments.all.get(comment_id)
        ed = self.open_file(c.file) if c else None
        page = self._texmacs_page(c.file) if c and not ed else None
        if page:
            self.notes_panel.activate(c.id)
            if c.id in page.spots:
                page.go_to_spot(c.id)
            else:
                self._to_show = c.id  # once TeXmacs has it open
        if ed:
            ed.select_span(c.start, c.end)
            self.notes_panel.activate(c.id)

    def _heard(self) -> None:
        self.notes_panel.show_chat()
        m = self.session.chat[-1] if self.session and self.session.chat else None
        if m and m.colour and not (self.side_stack.currentIndex() == NOTES and self.left.isVisible()):
            self.side_tabs.set_news(NOTES, self.colors.accent)
            self.flash(f"{m.name}: {m.text if len(m.text) < 90 else m.text[:89] + '…'}")

    def _peers_changed(self) -> None:
        self._measured()
        self._show_carets()
        self.title_changed.emit()

    def _show_carets(self) -> None:
        here = self.current_rel()
        for rel, ed in self.editors.items():
            peers = self.session.others.values() if self.session and rel == here else ()
            ed.set_carets([(p.pos, p.colour, p.name) for p in peers if p.file == rel])
        self.position.moved(own=False)

    def _send_presence(self) -> None:
        ed = self.current_editor()
        if self.session and ed and ed.path:
            self.session.set_presence(self.rel(ed.path), ed.caret(), ed.current_line())

    def _go_to_peer(self, peer_id: int) -> None:
        p = self.session.others.get(peer_id) if self.session else None
        if p and p.file:
            self.open_file(p.file, p.line)

    def _apply_diagnostics(self, ed: CodeEditor, lint=None):
        rel = self.rel(ed.path) if ed.path else ""
        marks: dict[int, tuple[str, str]] = {}
        for line, msg in lint or []:
            marks[line] = ("warning", msg)
        if self.last_result:
            for d in self.last_result.diagnostics:
                if d.file == rel and d.line and d.severity in ("error", "warning"):
                    if d.line not in marks or d.severity == "error":
                        marks[d.line] = (d.severity, d.message)
        ed.set_diagnostics(marks)

    # ───────────────────────────── SyncTeX ─────────────────────────────

    # ── linked scrolling: the PDF follows the source and the source follows the PDF ──

    LINK_FRACTION = 0.4  # the reading line both sides keep aligned, from the top of each pane

    def set_scroll_link(self, on: bool) -> bool:
        """Turn linked scrolling on or off. Returns whether it is on."""
        self.scroll_link = on
        if on:
            if not self._syncdata:
                tex = FAMILY[self.project.meta.format] in SYNCED
                self.flash(tr("Linked scrolling starts after the first typeset.") if tex else tr("Linked scrolling needs a TeX or Typst document."))
            self.linked.pdf_to_editor()
        else:
            self.linked.stop()
        return on

    def file_at_reading_line(self) -> str | None:
        """The file of the project whose text is at the PDF's reading line."""
        pt = self.pdf.point_at(self.LINK_FRACTION)
        hit = pt and self._syncdata and synctex.inverse(self._syncdata, *pt)
        return resolve_project_path(hit[0], self.project.files()) if hit else None

    def forward_search(self):
        ed = self.current_editor()
        if FAMILY[self.project.meta.format] not in SYNCED:
            self.flash(tr("Only TeX and Typst documents can show their position in the PDF."))
            return
        if not ed or not self._syncdata:
            self.status.emit(tr("Compile first to sync with the PDF."))
            return
        boxes = synctex.forward(self._syncdata, self.rel(ed.path), ed.current_line())
        if boxes:
            self.pdf.show_boxes(boxes)
        else:
            self.status.emit(tr("This line has no position in the PDF."))

    def set_live_position(self, on: bool) -> None:
        """Whether the PDF shows where the cursors are all the time."""
        self.position.set_on(on)
        if on and FAMILY[self.project.meta.format] not in SYNCED:
            self.flash(tr("Only TeX and Typst documents can show their position in the PDF."))
        elif on and not self._syncdata:
            self.flash(tr("The cursor's position shows in the PDF after the first compile."))
        else:
            self.flash(tr("The PDF shows where the cursor is.") if on else tr("The PDF does not follow the cursor any more."), 3000)

    def _spot_in_pdf(self, rel: str, line: int) -> tuple[int, float] | None:
        """Page (from 1) and height of a line of the source"""
        boxes = synctex.forward(self._syncdata, rel, line) if self._syncdata else []
        return (boxes[0].page, boxes[0].y + boxes[0].height / 2) if boxes else None

    def _find_in_pdf(self, passages: list[str], current: bool) -> None:
        """What is searched for in the source shows in the PDF as well."""
        ed = self.current_editor()
        what = list(dict.fromkeys(filter(None, map(printed, passages))))
        near = self._spot_in_pdf(self.rel(ed.path), ed.current_line()) if current and ed and ed.path else None
        self.pdf.find(what, self.findbar.case.isChecked(), near or ((self.pdf.current_page(), 0) if current else None), show=near is not None and self._layout != 0)

    def _from_pdf(self, action: str, said: str) -> None:
        """A comment on, or a highlight of, what is selected in the PDF: both belong to the source"""
        found = None
        for page, x, y in self.pdf.chosen_place()[:1]:
            hit = synctex.inverse(self._syncdata, page, x, y) if self._syncdata else None
            rel = resolve_project_path(hit[0], self.project.files()) if hit else None
            text = self._text_of(rel) if rel else None
            if text:
                found = (rel, text, passage(text, hit[1], said))
        if not found or not found[2]:
            self.flash(tr("This passage could not be found in the source.") if self._syncdata else tr("Compile first to sync with the PDF."))
            return
        rel, text, (a, b) = found
        if action == "comment":
            self.open_file(rel)
            self._compose_on(rel, text, a, b)
        else:
            self._comment(Comments.add(rel, a, b, text[a:b], self._my_name(), "", False))

    def _notes_in_pdf(self) -> None:
        notes = []
        if self._syncdata:
            for c in self.comments.all.values():
                if c.quote and not c.resolved and (text := self._text_of(c.file)) and (what := printed(c.quote)):
                    if spot := self._spot_in_pdf(c.file, text.count("\n", 0, c.start) + 1):
                        notes.append((spot[0], what, self._tip_of(c)))
        self.pdf.set_notes(notes)

    def inverse_search(self, page: int, x: float, y: float):
        if not self._syncdata:
            return
        hit = synctex.inverse(self._syncdata, page, x, y)
        if not hit:
            return
        file, line = hit
        rel = resolve_project_path(file, self.project.files())
        if rel:
            self.open_file(rel, line)

    # ───────────────────────────── misc ─────────────────────────────

    def apply_colors(self, colors: Colors) -> None:
        self.colors = colors
        self.side_tabs.set_colors(colors.muted, colors.text)
        self.layout_ctl.set_colors(colors.muted, colors.text)
        self.proxy.bright, self.proxy.dim = QColor(colors.text), QColor(colors.faint)
        self.tree.colour = self.fork.colour = self.made.colour = colors.faint
        self.made.bright = self.fork.bright = colors.text
        for w in (self.tree.viewport(), self.fork, self.made):
            w.update()
        self.b_log.setIcon(icon("log", colors.muted, 16))
        for log in (self.output, self.rawlog):
            log.set_colour(colors.faint)
        self.outline_page.set_colours(colors.text, colors.muted)
        self.notes_panel.set_colors(colors)
        self.collab_panel.set_colors(colors)
        self.show_signal()
        self.pdf.apply_colors(colors)
        self.position.moved(own=False)
        for w in self.texmacs_pages():
            w.set_colors(colors)
        self._set_status(getattr(self, "_state", "idle"), self._status_msg)
        if self._reported:
            self._fill_problems(self._reported)
        else:
            self._update_counts(0, 0)

    def apply_settings(self, settings: Settings, colors: Colors):
        self.settings = settings
        self._time_copies()
        self.apply_colors(colors)
        for ed in self.editors.values():
            ed.apply_settings(
                settings.editor_font, settings.editor_font_size, settings.word_wrap, settings.tab_width, settings.auto_close_brackets
            )
            ed.set_colors(colors)

    def _pinched(self, by: float) -> None:
        """Letters have whole sizes: what the fingers did adds up until the next one."""
        self._pinch_size = max(8.0, min(32.0, (self._pinch_size or self.settings.editor_font_size) * by))
        size = round(self._pinch_size)
        if size != self.settings.editor_font_size:
            self.settings.editor_font_size = size
            self.set_font_size(size)
            self.flash(tr("Source at {size} pt", size=size), 2000)

    def zoom_logs(self, by: float, whole: bool = True) -> None:
        """The letters of the output and the raw log. `whole`: by a whole point at least; 0 is back to the usual size."""
        usual = max(6.0, QApplication.font().pointSizeF())
        now = self._log_size or self.settings.console_font_size or usual
        size = max(6.0, min(40.0, now * by if by else usual))
        if whole and by:
            size = round(size) if round(size) != round(now) else max(6, min(40, round(now) + (1 if by > 1 else -1)))
        self._log_size = float(size)
        shown = round(self._log_size * 2) / 2
        if shown != self.settings.console_font_size:
            self.settings.console_font_size = 0 if not by else shown
            for log in (self.output, self.rawlog):
                log.set_size(shown)
            self.flash(tr("Console at {size} pt", size=f"{shown:g}"), 2000)
        if whole:
            self._logs_zoomed()

    def _logs_zoomed(self) -> None:
        self._log_size = 0.0
        self.settings.save()

    def _pinch_ended(self) -> None:
        self._pinch_size = 0.0
        self.settings.save()

    def set_font_size(self, points: int) -> None:
        for ed in self.editors.values():
            ed.set_font_size(points)

    def reload_from_disk(self):
        self.prov.scan({rel for rel, ed in self.editors.items() if ed.document().isModified()}, self._me())
        for rel, ed in self.editors.items():
            p = self.project.root / rel
            if f := self._followed.get(ed):
                f.grasp(p)  # another program may have replaced it
            if p.is_file() and not ed.document().isModified():
                text = self.project.glance(rel)
                if text is None:  # taken off this computer again: what is in the editor is the same
                    continue
                if text.replace("\r\n", "\n") != ed.text():
                    cur = ed.textCursor().position()
                    self._take_over(ed, text)
                    ed.document().setModified(False)
                    c = ed.textCursor()
                    c.setPosition(min(cur, len(text)))
                    ed.setTextCursor(c)

    def shutdown(self):
        if self.session:
            self.session.leave(for_now=True)
            self.set_session(None)
        self.save_all(compile_after=False)
        self._over = True
        self.aside.stop()
        for f in (self._root, *self._followed.values()):
            f.let_go()
        self.fetcher.stop()
        self._pending_compile = False
        for timer in self.findChildren(QTimer):  # an autosave that is still due would compile
            timer.stop()
        for w in self.texmacs_pages():
            w.shutdown()
        if self._worker:
            self._worker.compiler.cancel()
        if self._thread:
            self._thread.quit()
            if not self._thread.wait(3000):
                self._leave_running(self._thread, self._worker)

    @staticmethod
    def _leave_running(thread: QThread, worker: _CompileWorker) -> None:
        """A thread that is deleted while it runs takes the app along, so it stays until it is done."""
        for signal in (worker.spoken, worker.finished, thread.finished):
            signal.disconnect()
        thread.setParent(None)
        _late[:] = [(t, w) for t, w in _late if t.isRunning()] + [(thread, worker)]
