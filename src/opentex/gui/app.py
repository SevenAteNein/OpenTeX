"""Main window and application entry point."""

from __future__ import annotations

import html
import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, QFileSystemWatcher, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QCursor, QFontDatabase, QGuiApplication, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMenuBar,
    QMessageBox,
    QSizePolicy,
    QStackedWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from opentex import APP_NAME, __version__
from opentex.core import history
from opentex.core.compiler import resolve_backend
from opentex.core.desktop import DESKTOP_ID, ensure_desktop_entry
from opentex.core.macapp import ensure_app
from opentex.core.palettes import desktop_palette_path
from opentex.core.project import BIB_TOOLS, FORMATS, Project, create_project, unique_dir
from opentex.core.settings import Settings
from opentex.core.templates import ENGINES
from opentex.core.translate import start_empty
from opentex.core.zipio import export_zip, import_zip
from opentex.plugins import Registry, load_plugins

from . import motion, native
from .ai_panel import AIPanel
from .collab import Guest, Host, shareable
from .dashboard import Dashboard, NewProjectDialog
from .dialogs import CommandPalette, HistoryDialog, PaletteEntry, ProjectSettingsDialog, SettingsDialog
from .help import COWORKING, TOPICS, HelpDialog
from .popover import ProjectPopover
from .texmacs_bar import TexmacsBar
from .texmacs_page import TexmacsPage
from .texsetup import TexNotice, has_tex
from .theme import apply_theme, mono_family, set_fonts
from .widgets import FadeLine, icon
from .workspace import Workspace


class TitleBar(QToolBar):
    """Its line is on its very edge, where a toolbar's own layout would leave a gap below."""

    line: QWidget | None = None
    menu: QMenuBar | None = None

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        if self.line:
            self.line.setGeometry(94, self.height() - 1, self.width() - 188, 1)
        if self.menu:  # Windows: beside the window's buttons, there is one row for all of it
            size = self.menu.sizeHint()
            self.menu.setGeometry(6, (self.height() - size.height()) // 2, size.width(), size.height())
            self.menu.raise_()  # the row's own spacers would take its clicks


class TitleText(QWidget):
    """The project and where it is, in the middle of the row. That is the middle of what one sees of the
    letters: the space a font has above and below them is not the same, and differs from font to font."""

    def __init__(self, title: QLabel, subtitle: QLabel, side: int):
        super().__init__()
        self.title, self.subtitle, self.side = title, subtitle, side
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        for label in (title, subtitle):
            label.setParent(self)
            label.setAlignment(Qt.AlignCenter)

    def _heights(self) -> tuple[int, int]:
        return self.title.sizeHint().height(), 0 if self.subtitle.isHidden() else self.subtitle.sizeHint().height()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(2 * self.side + 1, sum(self._heights()))  # not its width: a long path must not widen the window

    minimumSizeHint = sizeHint  # noqa: N815

    def place(self) -> None:
        big, small = self._heights()
        row = self.parentWidget().height() - 1  # without the line below
        a, b = self.title.fontMetrics(), self.subtitle.fontMetrics()
        top = a.ascent() - a.capHeight()
        bottom = big + b.ascent() if small else a.ascent()
        y = round((row - (bottom - top)) / 2 - top) - self.y()
        wide = max(0, self.width() - 2 * self.side)
        self.title.setGeometry(self.side, y, wide, big)
        self.subtitle.setGeometry(self.side, y + big, wide, small)

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self.place()

    def moveEvent(self, ev):  # noqa: N802
        super().moveEvent(ev)
        self.place()

    def event(self, ev) -> bool:
        if ev.type() == QEvent.LayoutRequest:  # another text or font
            self.updateGeometry()
            self.place()
        return super().event(ev)


class MainWindow(QMainWindow):
    _shown = False
    joined = ""  # "cocoa" or "windows": the window's buttons are within the title row

    def __init__(self, settings: Settings, app: QApplication):
        super().__init__()
        self.joined = native.extend(self)
        self.app = app
        self.settings = settings
        if settings.version < 4:
            # Settings saved the system's font by name before 0.4; that now means "automatic".
            if settings.editor_font == QFontDatabase.systemFont(QFontDatabase.FixedFont).family():
                settings.editor_font = ""
            settings.version = 4
        set_fonts(settings.display_font, settings.editor_font)
        self.colors = self._apply_theme()
        self.guest: Guest | None = None  # joining, until the project has arrived
        self.workspace: Workspace | None = None
        motion.enabled = settings.animations
        self.setWindowTitle(APP_NAME)
        self.resize(1440, 900)

        self.stack = QStackedWidget()
        self.dashboard = Dashboard(settings, self.colors)
        self.dashboard.open_project.connect(self.open_project)
        self.dashboard.new_project.connect(self.new_project)
        self.dashboard.import_zip.connect(self.import_zip)
        self.dashboard.open_folder.connect(self.open_folder)
        if self.joined == native.MAC:  # room for the window's buttons
            m = self.dashboard.layout().contentsMargins()
            self.dashboard.layout().setContentsMargins(m.left(), m.top() + native.ROW - 16, m.right(), m.bottom())
        self.stack.addWidget(self.dashboard)
        self.tex = TexNotice()
        self.tex.ready.connect(self._tex_ready)
        self.tex.dismissed.connect(self._tex_dismissed)
        middle = QWidget()
        column = QVBoxLayout(middle)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.stack, 1)
        column.addWidget(self.tex)
        self.setCentralWidget(middle)

        self.watcher = QFileSystemWatcher(self)
        self.watcher.fileChanged.connect(lambda _p: QTimer.singleShot(200, self._external_change))

        self.registry = load_plugins(Registry(), host=self, disabled=settings.disabled_plugins)
        self._build_actions()
        self._build_docks()
        self._status_timer = QTimer(self, interval=1500, timeout=self._update_status_items)
        self._status_timer.start()
        self._watch_theme()
        self.statusBar().hide()
        self._sync_ui()
        if settings.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(settings.window_geometry.encode()))

    # ───────────────────────────── actions ─────────────────────────────

    def _act(self, title, fn, shortcut=None, tip=None) -> QAction:
        a = QAction(title, self)
        a.triggered.connect(fn)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
            a.setShortcutContext(Qt.ApplicationShortcut)
        if tip:
            a.setToolTip(tip)
        self.addAction(a)
        return a

    def _build_actions(self):
        A = self._act
        self.a_new = A("New project…", self.new_project, "Ctrl+Shift+N")
        self.a_open = A("Open folder…", self.open_folder, "Ctrl+O")
        self.a_import = A("Import .zip…", self.import_zip)
        self.a_export = A("Export .zip…", self.export_zip)
        self.a_close = A("Close project", self.close_project, "Ctrl+Shift+W")
        self.a_save = A("Save", lambda: self.ws and self.ws.save_all(), QKeySequence.Save)
        self.a_new_file = A("New file…", lambda: self.ws and self.ws.new_file(), "Ctrl+N")
        self.a_compile = A("Compile", self.toggle_compile, "Ctrl+Return", "Compile (Ctrl+Enter)")
        self.a_compile2 = A("Compile (alt)", self.toggle_compile, "Ctrl+Enter")
        self.a_sync = A("Show position in PDF", lambda: self.ws and self.ws.forward_search(), "Ctrl+Alt+J")
        self.a_link = A("Link PDF and source scrolling", self._toggle_link, "Ctrl+Alt+L")
        self.a_link.setCheckable(True)
        self.a_link.setChecked(self.settings.scroll_link)
        self.a_note = A("Comment on selection", lambda: self.ws and self.ws.begin_comment(), "Ctrl+Alt+M")
        self.a_join = A("Join a co-working session…", self.join_dialog)
        self.a_clean = A("Clean build files", self.clean_build)
        self.a_find = A("Find", lambda: self._find(False), QKeySequence.Find)
        self.a_replace = A("Find and replace", lambda: self._find(True), "Ctrl+H")
        self.a_bold = A("Bold", lambda: self._wrap("\\textbf{", "}"), "Ctrl+B")
        self.a_italic = A("Italic", lambda: self._wrap("\\emph{", "}"), "Ctrl+I")
        self.a_comment = A("Toggle comment", lambda: self.ed and self.ed.toggle_comment(), "Ctrl+/")
        self.a_goto = A("Go to line…", self.go_to_line, "Ctrl+G")
        self.a_complete = A("Trigger completion", lambda: self.ed and self.ed.show_completions(True))
        self.a_palette = A("Command palette…", self.command_palette, "Ctrl+Shift+P")
        self.a_quick = A("Quick open file…", self.quick_open, "Ctrl+P")
        self.a_version = A("Save version…", self.save_version, "Ctrl+Alt+S")
        self.a_history = A("Version history…", self.show_history)
        self.a_options = A("Project options", self.project_options)
        self.a_proj = A("Project settings…", self.project_settings)
        self.a_settings = A("Settings…", self.show_settings, QKeySequence.Preferences)
        self.a_about = A(f"About {APP_NAME}", self.about)
        self.a_quit = A("Quit", self.close, QKeySequence.Quit)
        self.a_toggle_pdf = A("Toggle PDF", lambda: self.ws and self.ws.pdf.setVisible(not self.ws.pdf.isVisible()), "Ctrl+Alt+P")
        self.a_toggle_files = A("Toggle sidebar", lambda: self.ws and self.ws.toggle_sidebar(), "Ctrl+Alt+B")
        self.a_toggle_bottom = A(
            "Toggle problems", lambda: self.ws and self.ws.bottom.setVisible(not self.ws.bottom.isVisible()), "Ctrl+Alt+M"
        )
        self.a_zoom_in = A("Zoom PDF in", lambda: self.ws and self.ws.pdf.set_zoom(self.ws.pdf.zoom * 1.15), "Ctrl+=")
        self.a_zoom_out = A("Zoom PDF out", lambda: self.ws and self.ws.pdf.set_zoom(self.ws.pdf.zoom / 1.15), "Ctrl+-")

        mb = self.menus = QMenuBar() if self.joined == native.WINDOWS else self.menuBar()
        m = mb.addMenu("&File")
        for a in (
            self.a_new,
            self.a_open,
            self.a_import,
            self.a_join,
            None,
            self.a_new_file,
            self.a_save,
            None,
            self.a_export,
            self.a_close,
            None,
            self.a_settings,
            self.a_quit,
        ):
            m.addSeparator() if a is None else m.addAction(a)
        m = mb.addMenu("&Edit")
        for a in (self.a_find, self.a_replace, self.a_goto, None, self.a_bold, self.a_italic, self.a_comment, self.a_complete, None, self.a_note):
            m.addSeparator() if a is None else m.addAction(a)
        m = mb.addMenu("&Project")
        for a in (self.a_compile, self.a_sync, self.a_link, self.a_clean, None, self.a_version, self.a_history, None, self.a_options, self.a_proj):
            m.addSeparator() if a is None else m.addAction(a)
        self.view_menu = mb.addMenu("&View")
        for a in (
            self.a_palette,
            self.a_quick,
            None,
            self.a_toggle_files,
            self.a_toggle_pdf,
            self.a_toggle_bottom,
            None,
            self.a_zoom_in,
            self.a_zoom_out,
        ):
            self.view_menu.addSeparator() if a is None else self.view_menu.addAction(a)
        self.plugin_menu = mb.addMenu("&Tools")
        for cmd in self.registry.commands.values():
            a = self._act(cmd.title, cmd.callback, cmd.shortcut)
            self.plugin_menu.addAction(a)
        m = mb.addMenu("&Help")
        for topic in TOPICS:
            m.addAction(self._act(topic, lambda topic=topic: self.show_help(topic)))
        m.addSeparator()
        m.addAction(self.a_about)

        self._build_toolbar()

    def _build_toolbar(self):
        tb = QToolBar("Toolbar")
        tb.setObjectName("unified")
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setIconSize(QSize(18, 18))
        tb.setMinimumHeight(46)
        tb.setContextMenuPolicy(Qt.PreventContextMenu)
        self.addToolBar(tb)
        self.setUnifiedTitleAndToolBarOnMac(not self.joined)
        self.toolbar = tb
        self._build_titlebar()
        self.a_home = QAction("All Projects", self)
        self.a_home.setToolTip("Back to all projects")
        self.a_home.triggered.connect(self.close_project)
        self.a_toggle_files.setToolTip("Show or hide the sidebar (Ctrl+Alt+B)")
        tb.addAction(self.a_home)
        tb.addAction(self.a_toggle_files)

        def spacer() -> QWidget:
            w = QWidget()
            w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            return w

        self.space_act = tb.addWidget(spacer())
        self.tm_bar = TexmacsBar(self.colors)
        self.tm_act = tb.addWidget(self.tm_bar)
        self.tm_act.setVisible(False)
        self.tm_bar.shown.connect(lambda on: (self.tm_act.setVisible(on), self.space_act.setVisible(not on)))
        self.typeset_btn = QToolButton()
        self.typeset_btn.setObjectName("typeset")
        self.typeset_btn.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.typeset_btn.clicked.connect(self.toggle_compile)
        self.typeset_btn.setToolTip("Compile (Ctrl+Enter)")
        self.typeset_act = tb.addWidget(self.typeset_btn)
        for a in (self.a_sync, self.a_history, self.a_options):
            tb.addAction(a)
        self.tb_sep = tb.addSeparator()
        self.a_ai = self.docks_ai_action = QAction("AI assistant", self)
        self.a_ai.setCheckable(True)
        self.a_ai.setToolTip("AI assistant (Ctrl+Alt+A)")
        tb.addAction(self.a_ai)
        tb.addAction(self.a_palette)
        tb.addAction(self.a_settings)
        self.a_sync.setToolTip("Show the cursor's position in the PDF (Ctrl+Alt+J)")
        self.a_history.setToolTip("Version history")
        self.a_options.setToolTip("Project options: engine, format, citations, permissions")
        self.a_palette.setToolTip("Command palette (Ctrl+Shift+P)")
        self.a_settings.setToolTip("Settings")
        self.apply_icons()

    def _build_titlebar(self):
        """The row above the toolbar: the project, where it is, and who is here."""
        self.insertToolBar(self.toolbar, bar := TitleBar("Title"))
        self.insertToolBarBreak(self.toolbar)
        bar.setObjectName("titlebar")
        bar.setMovable(False)
        bar.setContextMenuPolicy(Qt.PreventContextMenu)
        self.titlebar = bar
        side = native.BUTTONS.get(self.joined, 0)
        if self.joined == native.WINDOWS:
            self.menus.setParent(bar)
            bar.menu = self.menus
            side = max(side, self.menus.sizeHint().width() + 12)
        bar.setProperty("joined", bool(self.joined))
        self.title_label = QLabel(APP_NAME)
        self.title_label.setObjectName("windowTitle")
        self.subtitle_label = QLabel()
        self.subtitle_label.setObjectName("windowSubtitle")
        self.subtitle_label.setTextFormat(Qt.RichText)
        self.title_line = FadeLine()
        bar.addWidget(TitleText(self.title_label, self.subtitle_label, side))
        bar.line = self.title_line
        self.title_line.setParent(bar)

    def apply_icons(self):
        c = self.colors
        for a, name in ((self.a_toggle_files, "sidebar-left"), (self.a_home, "back"), (self.a_sync, "sync"),
                        (self.a_history, "clock"), (self.a_options, "sliders"), (self.a_ai, "sparkles"),
                        (self.a_palette, "command"), (self.a_settings, "tools")):  # fmt: skip
            a.setIcon(icon(name, c.text))
        self.tm_bar.colours = c
        self.title_line.colour = c.muted
        self.title_line.update()
        compiling = bool(self.workspace and self.workspace.compiling)
        self.typeset_btn.setText("Compile!")
        self.typeset_btn.setFixedWidth(self.typeset_btn.sizeHint().width())  # "Stop" must not move what is beside it
        self.typeset_btn.setText("Stop" if compiling else "Compile!")

    def _build_docks(self):
        self.docks: list[QDockWidget] = []
        areas = {"left": Qt.LeftDockWidgetArea, "right": Qt.RightDockWidgetArea, "bottom": Qt.BottomDockWidgetArea}
        ai_dock = QDockWidget("AI assistant", self)
        ai_dock.setObjectName("dock-ai")
        self.ai_panel = AIPanel(self)
        ai_dock.setWidget(self.ai_panel)
        self.addDockWidget(Qt.RightDockWidgetArea, ai_dock)
        ai_dock.hide()
        self.docks.append(ai_dock)
        for panel in self.registry.panels.values():
            d = QDockWidget(panel.title, self)
            d.setObjectName(f"dock-{panel.id}")
            try:
                d.setWidget(panel.factory(d))
            except Exception as e:  # noqa: BLE001
                d.setWidget(QLabel(f"Plugin panel failed: {e}"))
            self.addDockWidget(areas.get(panel.area, Qt.RightDockWidgetArea), d)
            d.hide()
            self.docks.append(d)
        self.view_menu.addSeparator()
        for d in self.docks:
            a = d.toggleViewAction()
            self.view_menu.addAction(a)
        ai = self.docks[0]
        ai.toggleViewAction().setShortcut(QKeySequence("Ctrl+Alt+A"))
        self.a_ai.toggled.connect(lambda on: ai.setVisible(on))
        ai.visibilityChanged.connect(self.a_ai.setChecked)

    # ───────────────────────────── helpers ─────────────────────────────

    def flash(self, text: str, ms: int = 5000) -> None:
        if self.workspace:
            self.workspace.flash(text, ms)
        else:
            self.statusBar().show()
            self.statusBar().showMessage(text, ms)
            QTimer.singleShot(ms + 50, lambda: self.workspace is None and not self.statusBar().currentMessage() and self.statusBar().hide())

    def _apply_theme(self):
        s = self.settings
        follows = s.theme_source == "desktop" or s.appearance == "system"
        if follows:
            native.match_buttons(self.app, None)  # first: the theme asks the system what it is
        colors = apply_theme(self.app, s.theme_source, s.appearance)
        if not follows:
            native.match_buttons(self.app, colors.dark)
        return colors

    def reapply_theme(self) -> None:
        set_fonts(self.settings.display_font, self.settings.editor_font)
        self.colors = self._apply_theme()
        self.dashboard.apply_colors(self.colors)
        if self.workspace:
            self.workspace.apply_settings(self.settings, self.colors)
        self.ai_panel.setStyleSheet("")
        self.apply_icons()

    def _watch_theme(self) -> None:
        """Follow the desktop: light/dark switches and Noctalia's palette file."""
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(lambda *_: self._theme_maybe_changed(system=True))
        self.palette_watcher = QFileSystemWatcher(self)
        f = desktop_palette_path()
        f.parent.mkdir(parents=True, exist_ok=True)
        self.palette_watcher.addPath(str(f.parent))
        if f.exists():
            self.palette_watcher.addPath(str(f))
        self.palette_watcher.directoryChanged.connect(lambda *_: self._theme_maybe_changed())
        self.palette_watcher.fileChanged.connect(lambda *_: self._theme_maybe_changed())
        self._theme_timer = QTimer(self, singleShot=True, interval=250, timeout=self.reapply_theme)

    def _theme_maybe_changed(self, system: bool = False) -> None:
        f = desktop_palette_path()
        if f.exists() and str(f) not in self.palette_watcher.files():
            self.palette_watcher.addPath(str(f))
        if self.settings.theme_source == "desktop" or (system and self.settings.appearance == "system"):
            self._theme_timer.start()

    @property
    def ws(self) -> Workspace | None:
        return self.workspace

    @property
    def ed(self):
        return self.workspace.current_editor() if self.workspace else None

    def _wrap(self, a, b):
        page = self.ws and self.ws.tabs.currentWidget()
        if isinstance(page, TexmacsPage):
            page.act("with", "bold" if "bf" in a else "italic")
        elif self.ed:
            if self.ed.typst:
                a, b = {"\\textbf{": ("*", "*"), "\\emph{": ("_", "_")}.get(a, (a, b))
            self.ed.wrap_selection(a, b)

    def _find(self, replace: bool):
        if self.ws and self.ed:
            self.ws.findbar.open(self.ed, replace)
        elif self.ws and isinstance(self.ws.tabs.currentWidget(), TexmacsPage):
            self.flash("Searching in TeXmacs documents is not possible here yet.")

    def _sync_ui(self):
        has = self.workspace is not None
        for a in (
            self.a_export,
            self.a_close,
            self.a_save,
            self.a_new_file,
            self.a_compile,
            self.a_compile2,
            self.a_sync,
            self.a_link,
            self.a_clean,
            self.a_version,
            self.a_history,
            self.a_proj,
            self.a_options,
            self.a_home,
            self.a_quick,
            self.a_goto,
        ):
            a.setEnabled(has)
        page = has and self.workspace.tabs.currentWidget()
        self.tm_bar.set_page(page if isinstance(page, TexmacsPage) else None)
        self.toolbar.setVisible(has)
        self.titlebar.setVisible(has or self.joined == native.WINDOWS)
        self.menus.setVisible(True)
        if has:
            p = self.workspace.project
            dirty = " — Edited" if self.workspace.is_dirty() else ""
            self.title_label.setText(p.name)
            self.subtitle_label.setText(self._subtitle())
            self.setWindowTitle(f"{p.name}{dirty} — {APP_NAME}")
        else:
            self.title_label.setText(APP_NAME)
            self.subtitle_label.setText("")
            self.setWindowTitle(APP_NAME)
        self.subtitle_label.setVisible(has)
        self.titlebar.setMinimumHeight(native.ROW if has else 0)
        self._place_buttons()
        self.apply_icons()

    def _subtitle(self) -> str:
        root, home = str(self.workspace.project.root), str(Path.home().resolve())
        parts = [html.escape("~" + root[len(home) :] if root.startswith(home) else root)]
        s = self.workspace.session
        if s:
            if not s.address:
                return " • ".join([*parts, "getting an address…"])
            address = f"<span style=\"font-family:'{mono_family()}'; font-size:13px\">opentex://{html.escape(s.address)}</span>"
            parts.append(("broadcasting as host via: " if s.hosting else "joined via: ") + address)
            n = len(s.others)
            parts.append(f"co-working with {n} other{'s' if n != 1 else ''}" if n else "nobody else here yet")
        return " • ".join(parts)

    def _update_status_items(self):
        if not self.workspace:
            return
        self.workspace.refresh_totals()
        texts = [self.workspace.totals]
        for item in self.registry.status_items.values():
            try:
                t = html.escape(item.compute(self.workspace) or "")
            except Exception:  # noqa: BLE001
                t = ""
            if t:
                texts.append(t)
        self.workspace.words_label.setText(" • ".join(texts))

    # ───────────────────────────── projects ─────────────────────────────

    def open_project(self, path: str):
        try:
            project = Project(path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, APP_NAME, f"Cannot open {path}:\n{e}")
            return
        self.close_project(go_home=False)
        project.save_meta()
        self.workspace = Workspace(project, self.settings, self.colors)
        self.workspace.status.connect(lambda m: self.workspace and self.workspace.flash(m))
        self.workspace.title_changed.connect(self._sync_ui)
        self.workspace.layout_changed.connect(self._layout_changed)
        self.workspace.not_translated.connect(self._not_translated)
        self.workspace.compiled.connect(lambda _r: self._watch())  # new files, too
        self.workspace.collab_panel.share.connect(self.share)
        self.workspace.collab_panel.join.connect(self.join)
        self.workspace.collab_panel.leave.connect(self.stop_collab)
        self.workspace.compiled.connect(lambda r: self.registry.emit("compiled", self.workspace, r))
        self.workspace.compiled.connect(lambda r: self.offer_tex(True) if any(d.code == "no-tex" for d in r.diagnostics) else None)
        self.workspace.saved.connect(lambda: self.registry.emit("saved", self.workspace))
        self.stack.addWidget(self.workspace)
        motion.change(self, lambda: (self.stack.setCurrentWidget(self.workspace), self._sync_ui()))
        self.settings.add_recent(str(project.root))
        self.settings.save()
        self._watch()
        self._sync_ui()
        self._update_status_items()
        self.registry.emit("project-opened", self.workspace)
        if resolve_backend(project.meta.backend, project.effective_engine()) is None:
            self.offer_tex()

    def offer_tex(self, asked: bool = False) -> None:
        """To whoever has none. `asked`: they want to compile, or pressed the button."""
        if (asked or not self.settings.tex_declined) and not has_tex():
            self.tex.offer()

    def _tex_ready(self) -> None:
        if self.workspace and not self.workspace.compiling:
            self.workspace.compile()

    def _tex_dismissed(self) -> None:
        self.settings.tex_declined = True
        self.settings.save()

    def close_project(self, go_home: bool = True):
        if not self.workspace:
            return
        self.registry.emit("project-closed", self.workspace)
        self.workspace.shutdown()

        def leave():
            self.stack.removeWidget(self.workspace)
            self.workspace.deleteLater()
            self.workspace = None
            if self.watcher.files():
                self.watcher.removePaths(self.watcher.files())
            if go_home:
                self.dashboard.refresh()
                self.stack.setCurrentWidget(self.dashboard)
            self._sync_ui()

        if go_home:
            motion.change(self, leave)
        else:
            leave()

    def _watch(self):
        if self.watcher.files():
            self.watcher.removePaths(self.watcher.files())
        if self.workspace:
            files = [
                str(self.workspace.project.root / f) for f in self.workspace.project.files() if f.endswith((".tex", ".typ", ".tm", ".bib", ".sty", ".cls"))
            ]
            if files:
                self.watcher.addPaths(files[:500])

    def _external_change(self):
        if self.workspace:
            self.workspace.reload_from_disk()
            self.workspace.follow_texmacs()
            self._watch()

    def new_project(self):
        dlg = NewProjectDialog(self.colors, self)
        if dlg.exec():
            name, template = dlg.result_value()
            try:
                p = create_project(self.settings.projects_dir, name, template)
            except OSError as e:
                QMessageBox.warning(self, APP_NAME, f"Could not create the project:\n{e}")
                return
            self.open_project(str(p.root))
            QTimer.singleShot(300, lambda: self.workspace and self.workspace.compile())

    def open_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Open a folder with LaTeX files", self.settings.projects_dir)
        if d:
            self.open_project(d)

    def import_zip(self):
        f, _ = QFileDialog.getOpenFileName(
            self, "Import a project archive (e.g. Overleaf → Download → Source)", str(Path.home()), "Zip archives (*.zip)"
        )
        if not f:
            return
        try:
            p = import_zip(f, self.settings.projects_dir)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, APP_NAME, f"Could not import {Path(f).name}:\n{e}")
            return
        self.open_project(str(p.root))

    def export_zip(self):
        if not self.workspace:
            return
        p = self.workspace.project
        self.workspace.save_all(compile_after=False)
        dest, _ = QFileDialog.getSaveFileName(self, "Export project", str(Path.home() / f"{p.name}.zip"), "Zip archives (*.zip)")
        if dest:
            export_zip(p, dest)
            self.flash(f"Exported to {dest}", 6000)

    def toggle_compile(self):
        if not self.workspace:
            return
        if self.workspace.compiling:
            self.workspace.stop_compile()
        else:
            self.workspace.compile()
        self._sync_ui()

    def _toggle_link(self, *_):
        on = self.a_link.isChecked()
        if self.workspace:
            self.workspace.set_layout(2 if on else 1)
        self.flash("Scrolling linked: the PDF follows the source." if on else "Scrolling unlinked.", 3000)

    def _layout_changed(self, mode: int):
        if mode in (1, 2):
            self.a_link.setChecked(mode == 2)
            self.settings.scroll_link = mode == 2
            self.settings.save()

    def project_options(self):
        if self.workspace:
            pop = ProjectPopover(self.workspace.project, self.settings, self.colors, self.workspace.session is not None, self)
            pop.changed.connect(self.workspace.refresh_generated)
            pop.changed.connect(self._sync_ui)
            pop.format_wanted.connect(self.change_format)
            pop.format.setEnabled(self.workspace.translation is None)
            pop.show_below(self.toolbar.widgetForAction(self.a_options) or self.toolbar)

    def change_format(self, fmt: str):
        ws = self.workspace
        if not ws or ws.translation:
            return
        if "texmacs" in (fmt, ws.project.meta.format):
            text = (
                "Changing between another TeX format and TeXmacs (or vice versa) will require a short parsing and translation run. "
                "The output may nevertheless come out differently than expected. Are you ready to proceed?"
            )
            if QMessageBox.question(self, "Document format", text) != QMessageBox.Yes:
                return
        ws.change_format(fmt)

    def _not_translated(self, fmt: str, why: str):
        ws = self.workspace
        for pop in self.findChildren(ProjectPopover):  # it shows the format that did not come about
            pop.close()
        text = f"{ws.project.meta.main} could not be translated, and nothing was changed.\n\n{why}"
        if fmt != "typst":
            QMessageBox.warning(self, "Document format", text)
        elif QMessageBox.question(self, "Document format", text + "\n\nStart an empty Typst document beside it instead?") == QMessageBox.Yes:
            ws.take_up(start_empty(ws.project))

    # ───────────────────────────── co-working ─────────────────────────────

    def share(self, address: str):
        ws = self.workspace
        if not ws or ws.session or not address:
            return
        ws.save_all(compile_after=False)
        try:
            session = Host(ws.project, self.settings.collab_name, address, relay=self.settings.collab_relay, parent=ws)
        except OSError as e:
            QMessageBox.warning(self, "Co-working", f"Could not start sharing at {address}:\n{e}")
            return
        session.reachable.connect(self._sharing)
        session.ended.connect(self._hosting_failed)
        ws.set_session(session)
        self._sync_ui()
        if session.invitation:
            self._sharing()
        else:
            self.flash("Getting an address that can be reached from anywhere…", 25000)

    def _sharing(self):
        self._sync_ui()
        self.flash("Sharing. Copy the invitation in the Co-working column and send it to the others.", 8000)

    def _hosting_failed(self, why: str):
        self.stop_collab()
        QMessageBox.warning(self, "Co-working", f"Could not start sharing. {why}\n\nHelp → {COWORKING} may know more.")

    def join_dialog(self):
        from PySide6.QtWidgets import QInputDialog

        text, ok = QInputDialog.getText(self, "Join a co-working session", "Invitation (opentex://…):")
        if ok and text.strip():
            self.join(text.strip())

    def join(self, invitation: str):
        if self.guest:
            return
        try:
            self.guest = Guest(invitation, self.settings.collab_name, relay=self.settings.collab_relay, parent=self)
        except ValueError as e:
            QMessageBox.warning(self, "Co-working", str(e))
            return
        self.guest.ready.connect(self._joined)
        self.guest.ended.connect(self._session_ended)
        self.flash("Joining…", 12000)

    def _joined(self, info: dict):
        guest, self.guest = self.guest, None
        try:
            root = unique_dir(Path(self.settings.projects_dir), f"{info.get('project') or 'Project'} - shared")
            root.mkdir(parents=True)
            project = Project(root)
            m = project.meta
            m.name = str(info.get("project") or m.name)[:120]
            guest.settle(project)
            main = info.get("main")
            if main in guest.texts or (shareable(main) and (root / main).is_file()):
                m.main = main
            for key, field, allowed in (("engine", "engine", ENGINES), ("format", "format", FORMATS), ("bib", "bib_tool", BIB_TOOLS)):
                if info.get(key) in allowed:
                    setattr(m, field, info[key])
            project.save_meta()
        except OSError as e:
            guest.leave()
            QMessageBox.warning(self, "Co-working", f"Could not store the shared project:\n{e}")
            return
        self.open_project(str(root))
        guest.project = self.workspace.project
        guest.setParent(self.workspace)
        self.workspace.set_session(guest)
        self._sync_ui()
        QTimer.singleShot(300, self.workspace, self.workspace.compile)

    def _session_ended(self, why: str):
        self.guest = None
        if self.workspace and self.workspace.session and not self.workspace.session.hosting:
            self.workspace.set_session(None)
            self._sync_ui()
            self.flash(f"Co-working ended. {why} Your copy of the project stays.", 12000)
        else:
            QMessageBox.information(self, "Co-working", f"Could not join. {why}\n\nHelp → {COWORKING} may know more.")

    def stop_collab(self):
        ws = self.workspace
        if ws and ws.session:
            ws.session.leave()
            ws.set_session(None)
            self._sync_ui()

    def clean_build(self):
        if self.workspace:
            self.workspace.project.clean_build()
            self.workspace.pdf.clear()
            self.flash("Build files removed.", 4000)

    def go_to_line(self):
        from PySide6.QtWidgets import QInputDialog

        if self.ed:
            n, ok = QInputDialog.getInt(self, "Go to line", "Line:", self.ed.current_line(), 1, self.ed.blockCount())
            if ok:
                self.ed.go_to_line(n)

    def save_version(self):
        from PySide6.QtWidgets import QInputDialog

        if not self.workspace:
            return
        label, ok = QInputDialog.getText(self, "Save version", "Label (optional):")
        if ok:
            self.workspace.save_all(compile_after=False)
            v = history.save_version(self.workspace.project, label)
            self.flash(f"Saved version {v.label or v.id}", 5000)

    def show_history(self):
        if not self.workspace:
            return
        dlg = HistoryDialog(self.workspace.project, lambda: self.workspace.save_all(compile_after=False), self)
        dlg.exec()
        if dlg.restored:
            for ed in self.workspace.editors.values():
                ed.document().setModified(False)
            self.workspace.reload_from_disk()
            self.workspace.rebuild_index()

    def project_settings(self):
        if not self.workspace:
            return
        dlg = ProjectSettingsDialog(self.workspace.project, self)
        if dlg.exec():
            dlg.apply()
            self._sync_ui()

    def show_settings(self):
        dlg = SettingsDialog(self.settings, self.registry.plugins, self)
        if dlg.exec():
            dlg.apply()
            motion.enabled = self.settings.animations
            self.reapply_theme()
            if self.workspace:
                self.workspace.apply_settings(self.settings, self.colors)
            self.dashboard.refresh()

    def command_palette(self):
        entries = []
        seen = set()
        for a in self.actions():
            if a.isEnabled() and a.text() and a.text() not in seen and "(alt)" not in a.text():
                seen.add(a.text())
                entries.append(PaletteEntry(a.text().replace("&", ""), a.shortcut().toString(QKeySequence.NativeText), a.trigger))
        for d in self.docks:
            entries.append(PaletteEntry(f"Show panel: {d.windowTitle()}", "", lambda d=d: (d.show(), d.raise_())))
        CommandPalette(entries, self).exec()

    def quick_open(self):
        if not self.workspace:
            return
        files = self.workspace.project.files()
        entries = [PaletteEntry(f, "", lambda f=f: self.workspace.open_file(f)) for f in files]
        dlg = CommandPalette(entries, self)
        dlg.query.setPlaceholderText("Open a file…")
        dlg.exec()

    def show_help(self, topic: str):
        dlg = HelpDialog(topic, self.colors, self)
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.show()

    def about(self):
        QMessageBox.about(
            self,
            f"About {APP_NAME}",
            f"<h3>{APP_NAME} {__version__}</h3><p>A local-first, free and open-source LaTeX studio for Linux, macOS and Windows.</p>"
            "<p>Licensed under the GNU Affero General Public License v3.0 by Anton-August Macklin<br>"
            "Repository accessible online at <a href='https://github.com/SevenAteNein/OpenTeX'>https://github.com/SevenAteNein/OpenTeX</a></p>",
        )

    # The title row is the window's own: it moves with it, and the system's buttons sit in it.

    def _place_buttons(self) -> None:
        if self.joined == native.MAC:
            row = self.titlebar.height() if self.workspace else native.ROW
            native.place_buttons(self, row)

    def showEvent(self, ev):  # noqa: N802
        super().showEvent(ev)
        if self.joined == native.WINDOWS and not self._shown:
            self._shown = True
            native.only_buttons(self)
        self._place_buttons()

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self._place_buttons()

    def changeEvent(self, ev):  # noqa: N802
        super().changeEvent(ev)
        if self.joined and ev.type() in (QEvent.WindowStateChange, QEvent.ActivationChange, QEvent.WindowTitleChange):
            QTimer.singleShot(0, self._place_buttons)

    def nativeEvent(self, kind, message):  # noqa: N802
        if self.joined == native.WINDOWS and native.asks_what_is_here(message):
            if self.menus.isVisible() and self.menus.rect().contains(self.menus.mapFromGlobal(QCursor.pos())):
                return True, 1  # HTCLIENT: the menus are ours to click; the rest of the row moves the window
        return super().nativeEvent(kind, message)

    def _in_title_row(self, ev) -> bool:
        high = self.titlebar.height() if self.titlebar.isVisible() else native.ROW
        return bool(self.joined) and ev.button() == Qt.LeftButton and ev.position().y() < high

    def mousePressEvent(self, ev):  # noqa: N802
        if self._in_title_row(ev):
            self.windowHandle().startSystemMove()
        else:
            super().mousePressEvent(ev)

    def mouseDoubleClickEvent(self, ev):  # noqa: N802
        if self._in_title_row(ev):
            self.showNormal() if self.isMaximized() else self.showMaximized()
        else:
            super().mouseDoubleClickEvent(ev)

    def closeEvent(self, ev):  # noqa: N802
        self.tex.shutdown()
        if self.workspace:
            self.workspace.shutdown()
        self.settings.window_geometry = bytes(self.saveGeometry().toBase64()).decode()
        self.settings.save()
        super().closeEvent(ev)


def run(argv: list[str] | None = None, open_path: str | None = None) -> int:
    argv = sys.argv if argv is None else argv
    # Name the process "opentex" (X11's WM_CLASS) rather than the interpreter's,
    # and give Wayland the app ID that docks match against opentex.desktop.
    argv = ["opentex", *argv[1:]]
    QApplication.setApplicationName(APP_NAME)
    QApplication.setApplicationDisplayName(APP_NAME)
    QApplication.setOrganizationName(APP_NAME)
    QApplication.setApplicationVersion(__version__)
    QGuiApplication.setDesktopFileName(DESKTOP_ID)
    ensure_desktop_entry()
    ensure_app()
    native.name_app(APP_NAME)
    app = QApplication.instance() or QApplication(argv)
    icon = Path(__file__).resolve().parent.parent / "data" / "icon.svg"
    if icon.is_file():
        app.setWindowIcon(QIcon(str(icon)))
    settings = Settings.load()
    win = MainWindow(settings, app)
    win.show()
    QTimer.singleShot(0, lambda: native.name_in_dock(APP_NAME))
    QTimer.singleShot(300, win.offer_tex)
    if open_path:
        p = Path(open_path)
        if p.is_file() and p.suffix.lower() == ".zip":
            QTimer.singleShot(0, lambda: win.open_project(str(import_zip(p, settings.projects_dir).root)))
        elif p.is_file():
            QTimer.singleShot(0, lambda: (win.open_project(str(p.parent)), win.workspace and win.workspace.open_file(p.name)))
        else:
            QTimer.singleShot(0, lambda: win.open_project(str(p)))
    return app.exec()
