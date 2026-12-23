"""The project workspace: files and outline · editor tabs · PDF · problems and log."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QDir, QModelIndex, QObject, QSize, QSortFilterProxyModel, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFontDatabase

try:
    from PySide6.QtWidgets import QFileSystemModel
except ImportError:  # moved between modules across Qt 6 releases
    from PySide6.QtGui import QFileSystemModel  # type: ignore
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QTabWidget,
    QTextBrowser,
    QToolButton,
    QTreeView,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opentex.core import synctex
from opentex.core.compiler import Compiler, CompileResult
from opentex.core.latex import analyze_latex, lint_latex, parse_bibtex
from opentex.core.logparser import resolve_project_path
from opentex.core.project import IGNORED_DIRS, Project, is_text_file
from opentex.core.settings import Settings

from .editor import CodeEditor, FindBar
from .pdfview import PdfView
from .theme import Colors
from .widgets import Segmented, icon

ALL_CLEAR = "The most recent compilation harboured no complications. Isn't that wonderful?"
IMAGE_EXT = {"png", "jpg", "jpeg", "pdf", "eps", "svg", "gif", "bmp", "tif", "tiff", "webp"}


class _HideMeta(QSortFilterProxyModel):
    def filterAcceptsRow(self, row, parent):  # noqa: N802
        idx = self.sourceModel().index(row, 0, parent)
        return self.sourceModel().fileName(idx) not in IGNORED_DIRS and self.sourceModel().fileName(idx) != ".DS_Store"


class _CompileWorker(QObject):
    output = Signal(str)
    finished = Signal(object)

    def __init__(self, project: Project, backend: str | None):
        super().__init__()
        self.compiler = Compiler(project, backend=backend, on_output=self.output.emit)

    def run(self):
        try:
            res = self.compiler.run()
        except Exception as e:  # noqa: BLE001
            res = CompileResult(False, None, message=f"Compile failed: {e}")
        self.finished.emit(res)


class Workspace(QWidget):
    status = Signal(str)
    compiled = Signal(object)
    saved = Signal()
    title_changed = Signal()

    def __init__(self, project: Project, settings: Settings, colors: Colors, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.project = project
        self.settings = settings
        self.colors = colors
        self.editors: dict[str, CodeEditor] = {}
        self.last_result: CompileResult | None = None
        self._syncdata: synctex.SyncTexData | None = None
        self._thread: QThread | None = None
        self._worker: _CompileWorker | None = None
        self._pending_compile = False
        self._index: dict[str, list] = {}

        # ── left: files + outline ──
        self.fs = QFileSystemModel(self)
        self.fs.setRootPath(str(project.root))
        self.fs.setFilter(QDir.AllEntries | QDir.NoDotAndDotDot | QDir.Hidden)
        self.proxy = _HideMeta(self)
        self.proxy.setSourceModel(self.fs)
        self.tree = QTreeView()
        self.tree.setModel(self.proxy)
        self.tree.setRootIndex(self.proxy.mapFromSource(self.fs.index(str(project.root))))
        for col in (1, 2, 3):
            self.tree.hideColumn(col)
        self.tree.header().hide()
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self.tree.activated.connect(self._tree_open)
        self.tree.doubleClicked.connect(self._tree_open)
        self.tree.setDragDropMode(QTreeView.DragDrop)
        self.fs.setReadOnly(False)

        self.outline = QTreeWidget()
        self.outline.setHeaderHidden(True)
        self.outline.itemActivated.connect(self._outline_go)
        self.outline.itemClicked.connect(self._outline_go)

        # Issues (compile problems), in the sidebar as in Texifier: a short
        # report whose entries wrap and link to their source line.
        self.problems = QTextBrowser()
        self.problems.setOpenLinks(False)
        self.problems.setFrameShape(QTextBrowser.NoFrame)
        self.problems.anchorClicked.connect(self._problem_link)
        self._problem_targets: list[tuple[str | None, int | None]] = []

        # ── left: sidebar with an icon tab strip ──
        self.side_stack = QStackedWidget()
        # With nothing to report, a note in the middle of the column replaces the report.
        self.all_clear = QLabel(ALL_CLEAR)
        self.all_clear.setObjectName("muted")
        self.all_clear.setAlignment(Qt.AlignCenter)
        self.all_clear.setWordWrap(True)
        self.all_clear.setContentsMargins(18, 18, 18, 18)
        self.issues = QStackedWidget()
        self.issues.addWidget(self.problems)
        self.issues.addWidget(self.all_clear)
        for w in (self.tree, self.outline, self.issues):
            self.side_stack.addWidget(w)
        self.side_tabs = Segmented([("files", "Files"), ("outline", "Outline"), ("warning", "Issues")])
        self.side_tabs.changed.connect(self.side_stack.setCurrentIndex)
        strip = QWidget()
        strip.setObjectName("sidebarTabs")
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
        ll.addWidget(self.side_stack, 1)
        self.left.setMinimumWidth(190)

        # ── center: editors ──
        self.tabs = QTabWidget()
        self.tabs.setObjectName("editorTabs")
        self.tabs.setDocumentMode(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.findbar = FindBar()
        self.center = QWidget()
        cl = QVBoxLayout(self.center)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(self.tabs, 1)
        cl.addWidget(self.findbar)

        # ── right: PDF ──
        self.pdf = PdfView(colors=colors)
        self.pdf.inverse_search.connect(self.inverse_search)
        self.pdf.scrolled.connect(self._pdf_scrolled)

        # ── bottom: log panel (hidden until asked for) and the typeset bar ──
        self.output = QPlainTextEdit(readOnly=True)
        self.output.setObjectName("plain")
        self.output.setMaximumBlockCount(20000)
        self.output.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.rawlog = QPlainTextEdit(readOnly=True)
        self.rawlog.setObjectName("plain")
        self.rawlog.setLineWrapMode(QPlainTextEdit.NoWrap)
        mono = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        self.output.setFont(mono)
        self.rawlog.setFont(mono)
        self.bottom = QTabWidget()
        self.bottom.setDocumentMode(True)
        self.bottom.addTab(self.output, "Output")
        self.bottom.addTab(self.rawlog, "Raw log")
        self.bottom.hide()

        self.status_dot = QLabel()
        self.status_text = QLabel("Ready")
        self.b_errors = QToolButton()
        self.b_errors.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.b_errors.clicked.connect(lambda: self.show_issues())
        self.b_warnings = QToolButton()
        self.b_warnings.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.b_warnings.clicked.connect(lambda: self.show_issues())
        self.b_log = QToolButton()
        self.b_log.setCheckable(True)
        self.b_log.setToolTip("Show the typesetting log")
        self.b_log.toggled.connect(self.bottom.setVisible)
        self.typeset_bar = QWidget()
        self.typeset_bar.setObjectName("typesetBar")
        tb = QHBoxLayout(self.typeset_bar)
        tb.setContentsMargins(12, 3, 8, 3)
        tb.setSpacing(6)
        tb.addWidget(self.status_dot)
        tb.addWidget(self.status_text, 1)
        self.words_label = QLabel()
        tb.addWidget(self.words_label)
        tb.addSpacing(8)
        tb.addWidget(self.b_errors)
        tb.addWidget(self.b_warnings)
        tb.addWidget(self.b_log)

        self.hsplit = QSplitter(Qt.Horizontal)
        self.hsplit.setHandleWidth(1)
        self.hsplit.addWidget(self.left)
        self.hsplit.addWidget(self.center)
        self.hsplit.addWidget(self.pdf)
        self.hsplit.setStretchFactor(0, 0)
        self.hsplit.setStretchFactor(1, 3)
        self.hsplit.setStretchFactor(2, 3)
        self.hsplit.setSizes([230, 640, 620])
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
        self._set_status("idle", "Ready")
        self.apply_colors(colors)

        self._save_timer = QTimer(self, singleShot=True, timeout=self._autosave)
        self._analysis_timer = QTimer(self, singleShot=True, interval=500, timeout=self._refresh_analysis)
        # Linked scrolling: which side is being followed, and short debounce timers.
        self.scroll_link = bool(getattr(settings, "scroll_link", False))
        self._follower: str | None = None  # "pdf" or "editor" while it is being scrolled for the other side
        self._follow_reset = QTimer(self, singleShot=True, interval=180, timeout=self._end_follow)
        self._editor_sync = QTimer(self, singleShot=True, interval=30, timeout=self._sync_pdf_to_editor)
        self._pdf_sync = QTimer(self, singleShot=True, interval=30, timeout=self._sync_editor_to_pdf)

        self.open_file(project.meta.main)
        self.rebuild_index()
        if project.pdf_path().is_file():
            self._load_pdf(project.pdf_path(), project.synctex_path())

    # ───────────────────────────── files ─────────────────────────────

    def rel(self, path: Path) -> str:
        return Path(path).resolve().relative_to(self.project.root).as_posix()

    def current_editor(self) -> CodeEditor | None:
        w = self.tabs.currentWidget()
        return w if isinstance(w, CodeEditor) else None

    def current_rel(self) -> str | None:
        ed = self.current_editor()
        return self.rel(ed.path) if ed and ed.path else None

    def open_file(self, rel: str, line: int | None = None) -> CodeEditor | None:
        path = self.project.root / rel
        if rel in self.editors:
            ed = self.editors[rel]
            self.tabs.setCurrentWidget(ed)
        else:
            if not path.is_file():
                return None
            if not is_text_file(path):
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
                return None
            ed = CodeEditor(self.colors, path)
            s = self.settings
            ed.apply_settings(s.editor_font, s.editor_font_size, s.word_wrap, s.tab_width, s.auto_close_brackets)
            ed.setPlainText(path.read_text(encoding="utf-8", errors="replace"))
            ed.document().setModified(False)
            ed.document().modificationChanged.connect(lambda _m, e=ed: self._update_tab_title(e))
            ed.textChanged.connect(self._on_text_changed)
            ed.cursor_line_changed.connect(lambda l, c: self.status.emit(f"Ln {l}, Col {c}"))
            ed.context_provider = self._complete
            ed.verticalScrollBar().valueChanged.connect(lambda _v, e=ed: self._editor_scrolled(e))
            self.editors[rel] = ed
            i = self.tabs.addTab(ed, Path(rel).name)
            close = QToolButton()
            close.setObjectName("tabClose")
            close.setIcon(icon("close", self.colors.muted, 12))
            close.setIconSize(QSize(12, 12))
            close.setToolTip("Close")
            close.clicked.connect(lambda _=False, e=ed: self.close_tab(self.tabs.indexOf(e)))
            self.tabs.tabBar().setTabButton(i, QTabBar.RightSide, close)
            self.tabs.setTabToolTip(i, rel)
            self.tabs.setCurrentIndex(i)
            self._apply_diagnostics(ed)
        if line:
            QTimer.singleShot(0, lambda: ed.go_to_line(line))
        return ed

    def _update_tab_title(self, ed: CodeEditor) -> None:
        i = self.tabs.indexOf(ed)
        if i >= 0:
            self.tabs.setTabText(i, ("● " if ed.document().isModified() else "") + ed.path.name)
        self.title_changed.emit()

    def close_tab(self, i: int) -> bool:
        ed = self.tabs.widget(i)
        if isinstance(ed, CodeEditor) and ed.document().isModified():
            self.save_editor(ed)
        self.tabs.removeTab(i)
        for k, v in list(self.editors.items()):
            if v is ed:
                del self.editors[k]
        ed.deleteLater()
        return True

    def _tab_changed(self, _i):
        ed = self.current_editor()
        if ed:
            self.findbar.editor = ed
        self._refresh_analysis()
        self.title_changed.emit()

    def is_dirty(self) -> bool:
        return any(e.document().isModified() for e in self.editors.values())

    def save_editor(self, ed: CodeEditor) -> None:
        if not ed.path:
            return
        ed.path.write_text(ed.toPlainText(), encoding="utf-8", newline="")
        ed.document().setModified(False)

    def save_all(self, compile_after: bool | None = None) -> None:
        saved = False
        for ed in self.editors.values():
            if ed.document().isModified():
                self.save_editor(ed)
                saved = True
        self.project.save_meta()
        if saved:
            self.rebuild_index()
            self.saved.emit()
        if compile_after if compile_after is not None else (saved and self.settings.auto_compile):
            self.compile()

    def _on_text_changed(self):
        if self.settings.auto_save_ms:
            self._save_timer.start(self.settings.auto_save_ms)
        self._analysis_timer.start()

    def _autosave(self):
        self.save_all()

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
        m = QMenu(self)
        m.addAction("New file…", lambda: self.new_file(folder))
        m.addAction("New folder…", lambda: self.new_folder(folder))
        m.addAction("Add files…", lambda: self.add_files(folder))
        if idx.isValid():
            m.addSeparator()
            if target.is_file() and target.suffix.lower() == ".tex":
                m.addAction("Set as main document", lambda: self.set_main(self.rel(target)))
            m.addAction("Rename…", lambda: self.rename(target))
            m.addAction("Move to trash", lambda: self.trash(target))
            m.addAction("Show in file manager", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.parent))))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def new_file(self, folder: Path | None = None):
        folder = folder or self.project.root
        name, ok = QInputDialog.getText(self, "New file", "File name:", text="chapter.tex")
        if ok and name.strip():
            p = folder / name.strip()
            if p.exists():
                QMessageBox.warning(self, "New file", f"{p.name} already exists.")
                return
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("", encoding="utf-8")
            self.open_file(self.rel(p))

    def new_folder(self, folder: Path | None = None):
        name, ok = QInputDialog.getText(self, "New folder", "Folder name:")
        if ok and name.strip():
            ((folder or self.project.root) / name.strip()).mkdir(parents=True, exist_ok=True)

    def add_files(self, folder: Path | None = None):
        import shutil

        files, _ = QFileDialog.getOpenFileNames(self, "Add files to the project")
        for f in files:
            shutil.copy2(f, (folder or self.project.root) / Path(f).name)
        self.rebuild_index()

    def rename(self, target: Path):
        name, ok = QInputDialog.getText(self, "Rename", "New name:", text=target.name)
        if not ok or not name.strip() or name == target.name:
            return
        new = target.with_name(name.strip())
        if new.exists():
            QMessageBox.warning(self, "Rename", f"{new.name} already exists.")
            return
        old_rel = self.rel(target)
        target.rename(new)
        for rel, ed in list(self.editors.items()):
            if rel == old_rel or rel.startswith(old_rel + "/"):
                nrel = self.rel(new) + rel[len(old_rel) :]
                ed.path = self.project.root / nrel
                self.editors[nrel] = self.editors.pop(rel)
                self._update_tab_title(ed)
        if self.project.meta.main == old_rel:
            self.set_main(self.rel(new))
        self.rebuild_index()

    def trash(self, target: Path):
        rel = self.rel(target)
        if QMessageBox.question(self, "Move to trash", f"Move “{rel}” to the trash?") != QMessageBox.Yes:
            return
        from PySide6.QtCore import QFile

        for r, ed in list(self.editors.items()):
            if r == rel or r.startswith(rel + "/"):
                ed.document().setModified(False)
                self.close_tab(self.tabs.indexOf(ed))
        if not QFile.moveToTrash(str(target)):
            QMessageBox.warning(self, "Move to trash", "The system trash is not available; the file was left in place.")
        self.rebuild_index()

    def set_main(self, rel: str):
        self.project.meta.main = rel
        self.project.save_meta()
        self.status.emit(f"Main document: {rel}")
        self.title_changed.emit()

    # ───────────────────────────── analysis ─────────────────────────────

    def rebuild_index(self):
        """Labels, citation keys and files for completion (whole project)."""
        labels, keys, cmds, envs = [], [], [], []
        files = self.project.files()
        for rel in files:
            low = rel.lower()
            if low.endswith(".tex"):
                text = self.editors[rel].toPlainText() if rel in self.editors else self.project.read_text(rel)
                a = analyze_latex(text)
                labels += [(n, f"{rel}:{l}") for n, l in a.labels]
                cmds += [(n, f"defined in {rel}") for n, _ in a.commands]
                envs += [(n, f"defined in {rel}") for n, _ in a.environments]
            elif low.endswith(".bib"):
                try:
                    for e in parse_bibtex(self.project.read_text(rel)):
                        keys.append((e.key, (e.fields.get("title", "") or e.type)[:80]))
                except Exception:  # noqa: BLE001
                    pass
        self._index = {
            "label": labels,
            "citation": keys,
            "command": cmds,
            "environment": envs,
            "texfile": [(re.sub(r"\.tex$", "", f), "") for f in files if f.lower().endswith(".tex")],
            "image": [(f, "") for f in files if f.rsplit(".", 1)[-1].lower() in IMAGE_EXT],
            "bibfile": [(f, "") for f in files if f.lower().endswith(".bib")],
        }

    def _complete(self, kind: str) -> list[tuple[str, str]]:
        return self._index.get(kind, [])

    def _refresh_analysis(self):
        ed = self.current_editor()
        self.outline.clear()
        if not ed or not str(ed.path).endswith(".tex"):
            return
        text = ed.toPlainText()
        a = analyze_latex(text)
        stack: list[tuple[int, QTreeWidgetItem]] = []
        for o in a.outline:
            it = QTreeWidgetItem([o.title or f"({o.kind})"])
            it.setData(0, Qt.UserRole, o.line)
            it.setToolTip(0, f"{o.kind} · line {o.line}")
            while stack and stack[-1][0] >= o.level:
                stack.pop()
            if stack:
                stack[-1][1].addChild(it)
            else:
                self.outline.addTopLevelItem(it)
            stack.append((o.level, it))
        self.outline.expandAll()
        # quick lint merged with the last compile's diagnostics
        self._apply_diagnostics(ed, lint=lint_latex(text))

    def _outline_go(self, item: QTreeWidgetItem):
        ed = self.current_editor()
        if ed:
            ed.go_to_line(item.data(0, Qt.UserRole))

    # ───────────────────────────── compile ─────────────────────────────

    @property
    def compiling(self) -> bool:
        return self._thread is not None

    def compile(self):
        if self.compiling:
            self._pending_compile = True
            return
        for ed in self.editors.values():
            if ed.document().isModified():
                self.save_editor(ed)
        self.output.clear()
        self.status.emit("Compiling…")
        self._set_status("busy", "Typesetting…")
        backend = None if self.project.meta.backend != "auto" else self.settings.backend
        self._thread = QThread(self)
        self._worker = _CompileWorker(self.project, backend)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.output.connect(self.output.appendPlainText)
        self._worker.finished.connect(self._compiled)
        self._worker.finished.connect(self._thread.quit)
        self._thread.finished.connect(self._thread_done)
        self._thread.start()
        self.title_changed.emit()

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
            self.compile()

    def _compiled(self, res: CompileResult):
        self.last_result = res
        self.rawlog.setPlainText(res.log)
        self._fill_problems(res)
        if res.pdf:
            self._load_pdf(res.pdf, res.synctex)
        for ed in self.editors.values():
            self._apply_diagnostics(ed)
        self.status.emit(res.message)
        state = "error" if (res.errors or not res.pdf) else ("warning" if res.warnings else "ok")
        self._set_status(state, res.message)
        if res.errors or not res.pdf:
            self.show_issues()
        self.compiled.emit(res)

    def _load_pdf(self, pdf: Path, syn: Path | None):
        if self.scroll_link:
            # The reload restores the PDF's scroll position: keep the editor where it is,
            # then line the new PDF up with it.
            self._follower = "editor"
            self._follow_reset.start(400)
            QTimer.singleShot(150, self._sync_pdf_to_editor)
        self.pdf.load(pdf)
        self._syncdata = None
        if syn and syn.is_file():
            try:
                self._syncdata = synctex.load_synctex(syn)
            except Exception:  # noqa: BLE001
                self._syncdata = None

    def _fill_problems(self, res: CompileResult):
        import html

        c = self.colors
        tint = {"error": c.error, "warning": c.warning, "badbox": c.muted, "info": c.accent}
        label = {"error": "Error", "warning": "Warning", "badbox": "Bad box", "info": "Note"}
        order = {"error": 0, "warning": 1, "info": 2, "badbox": 3}
        self._problem_targets = []
        parts = [f"<style>a {{ color: {c.text}; text-decoration: none; }} .loc {{ color: {c.muted}; }}</style>"]
        for d in sorted(res.diagnostics, key=lambda d: order.get(d.severity, 9)):
            i = len(self._problem_targets)
            self._problem_targets.append((d.file, d.line))
            loc = f"{d.file}:{d.line}" if d.file and d.line else (d.file or "")
            msg = html.escape(re.sub(r"^(LaTeX|Package \S+|Class \S+) Warning: ", "", d.message))
            parts.append(
                f"<p style='margin: 0 0 9px 0'><span style='color:{tint.get(d.severity, c.muted)}; font-weight:600'>"
                f"{label.get(d.severity, '')}</span><br><a href='issue:{i}'>{msg}</a>"
                + (f"<br><span class='loc'>{html.escape(loc)}</span>" if loc else "")
                + "</p>"
            )
        self.problems.setHtml("".join(parts))
        clear = res.ok and not res.diagnostics
        self.issues.setCurrentWidget(self.all_clear if clear else self.problems)
        self._update_counts(len(res.errors), len(res.warnings))

    def _problem_link(self, url) -> None:
        try:
            file, line = self._problem_targets[int(url.toString().split(":", 1)[1])]
        except (ValueError, IndexError):
            return
        if file:
            self.open_file(file, line)

    def _update_counts(self, errors: int, warnings: int) -> None:
        c = self.colors
        self.b_errors.setText(str(errors))
        self.b_errors.setIcon(icon("warning", c.error if errors else c.faint, 14))
        self.b_errors.setToolTip(f"{errors} error{'s' if errors != 1 else ''}")
        self.b_warnings.setText(str(warnings))
        self.b_warnings.setIcon(icon("warning", c.warning if warnings else c.faint, 14))
        self.b_warnings.setToolTip(f"{warnings} warning{'s' if warnings != 1 else ''}")

    def _set_status(self, state: str, text: str) -> None:
        self._state = state
        c = self.colors
        col = {"busy": c.accent, "ok": c.success, "warning": c.warning, "error": c.error}.get(state, c.faint)
        self.status_dot.setPixmap(icon("circle-fill", col, 14).pixmap(14, 14))
        self._status_msg = text
        self.status_text.setText(text)

    def flash(self, text: str, ms: int = 5000) -> None:
        """Show a short message in the typeset bar, then return to the compile status."""
        self.status_text.setText(text)
        QTimer.singleShot(ms, lambda: self.status_text.setText(self._status_msg) if self.status_text.text() == text else None)

    def show_issues(self) -> None:
        self.left.show()
        self.side_tabs.set_index(2)
        self.side_stack.setCurrentIndex(2)

    def set_layout(self, mode: int) -> None:
        """0 = editor only, 1 = editor and PDF, 2 = PDF only."""
        self.center.setVisible(mode != 2)
        self.pdf.setVisible(mode != 0)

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
                self.flash("Linked scrolling starts after the first typeset.")
            self._sync_pdf_to_editor()
        return on

    def _editor_scrolled(self, ed: CodeEditor) -> None:
        if self.scroll_link and ed is self.current_editor() and self._follower != "editor":
            self._editor_sync.start()

    def _pdf_scrolled(self) -> None:
        if self.scroll_link and self._follower != "pdf":
            self._pdf_sync.start()

    def _follow(self, who: str) -> None:
        self._follower = who
        self._follow_reset.start()

    def _end_follow(self) -> None:
        self._follower = None

    def _sync_pdf_to_editor(self) -> None:
        """Scroll the PDF to the source line at the editor's reading line."""
        ed = self.current_editor()
        if not ed or not ed.path or not self._syncdata or self.pdf.isHidden():
            return
        line = ed.line_at_fraction(self.LINK_FRACTION)
        boxes = synctex.forward(self._syncdata, self.rel(ed.path), line)
        if not boxes:
            return
        here = self.pdf.point_at(self.LINK_FRACTION)
        # A line can appear on several pages (headers, repeated material): stay nearest the current page.
        b = min(boxes, key=lambda b: abs(b.page - here[0]) if here else 0)
        self._follow("pdf")
        self.pdf.scroll_to_point(b.page, b.y + b.height / 2, self.LINK_FRACTION)

    def _sync_editor_to_pdf(self) -> None:
        """Scroll the source to what the PDF shows at its reading line."""
        if not self._syncdata or self.center.isHidden():
            return
        pt = self.pdf.point_at(self.LINK_FRACTION)
        if not pt:
            return
        hit = synctex.inverse(self._syncdata, *pt)
        if not hit:
            return
        rel = resolve_project_path(hit[0], self.project.files())
        if not rel:
            return
        self._follow("editor")
        ed = self.current_editor()
        if not ed or not ed.path or self.rel(ed.path) != rel:
            ed = self.open_file(rel)  # the PDF scrolled into another file (\input, \include)
            self._follow("editor")
        if ed:
            ed.scroll_line_to_fraction(hit[1], self.LINK_FRACTION)

    def forward_search(self):
        ed = self.current_editor()
        if not ed or not self._syncdata:
            self.status.emit("Compile first to sync with the PDF.")
            return
        boxes = synctex.forward(self._syncdata, self.rel(ed.path), ed.current_line())
        if boxes:
            self.pdf.show_boxes(boxes)
        else:
            self.status.emit("This line has no position in the PDF.")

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
        self.b_log.setIcon(icon("log", colors.muted, 16))
        self.pdf.apply_colors(colors)
        self._set_status(getattr(self, "_state", "idle"), self.status_text.text())
        if self.last_result:
            self._fill_problems(self.last_result)
        else:
            self._update_counts(0, 0)

    def apply_settings(self, settings: Settings, colors: Colors):
        self.settings = settings
        self.apply_colors(colors)
        for ed in self.editors.values():
            ed.apply_settings(
                settings.editor_font, settings.editor_font_size, settings.word_wrap, settings.tab_width, settings.auto_close_brackets
            )
            ed.set_colors(colors)

    def reload_from_disk(self):
        for rel, ed in self.editors.items():
            p = self.project.root / rel
            if p.is_file() and not ed.document().isModified():
                text = p.read_text(encoding="utf-8", errors="replace")
                if text != ed.toPlainText():
                    cur = ed.textCursor().position()
                    ed.setPlainText(text)
                    ed.document().setModified(False)
                    c = ed.textCursor()
                    c.setPosition(min(cur, len(text)))
                    ed.setTextCursor(c)

    def shutdown(self):
        self.save_all(compile_after=False)
        if self._worker:
            self._worker.compiler.cancel()
        if self._thread:
            self._thread.quit()
            self._thread.wait(3000)
