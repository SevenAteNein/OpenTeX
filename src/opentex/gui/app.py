"""Main window and application entry point."""

from __future__ import annotations

import html
import os
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, QFileSystemWatcher, QPoint, QRect, QSize, QStandardPaths, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QCursor, QDesktopServices, QFontDatabase, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMenuBar,
    QMessageBox,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QStyle,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from opentex import APP_NAME, __version__
from opentex.core import access, cloud, history, opening, pandoc, relaunch, sessions, templates
from opentex.core.compiler import resolve_backend, which
from opentex.core.desktop import DESKTOP_ID, colour_icon, ensure_desktop_entry
from opentex.core.dialects import AROUND, lacks_package, load_package, preamble_end, with_class
from opentex.core.i18n import ntr, tr
from opentex.core.macapp import ensure_app
from opentex.core.palettes import desktop_palette_path
from opentex.core.project import BIB_TOOLS, FORMATS, META_DIR, OTHER_FORMATS, Project, create_project, unique_dir
from opentex.core.settings import Settings
from opentex.core.templates import ENGINES
from opentex.core.translate import start_empty
from opentex.core.winassoc import ensure_registered
from opentex.core.zipio import import_zip
from opentex.plugins import Registry, load_plugins

from . import language, motion, native, shade, sheet, trouble
from .accent import app_icon, icon_svg
from .ai_panel import AIPanel
from .assets import AssetWizard
from .autostatus import AutoStatus
from .bubble import Tips
from .collab import Guest, Host, Then, shareable
from .dashboard import Dashboard
from .dialogs import AboutDialog, ProjectSettingsDialog, SettingsDialog, SettingsForm
from .editor import CodeEditor
from .exporting import FORMULAS, PACKED, Exporter, ExportPopover
from .exporting import NAMES as EXPORTS
from .formula import FormulaEditor
from .gallery import NewProjectDialog, import_folder
from .help import COWORKING, FEEDBACK, REPOSITORY, TOPICS, WEBLATE, HelpDialog
from .history import HistoryPopover
from .macros import MacroDialog, MacrosDialog, as_macro
from .mcp import McpHost
from .parsing import Parser, report
from .popover import ProjectPopover
from .sidepanel import CommandPalette, Head, PaletteEntry, SidePanel
from .texmacs_bar import TexmacsBar
from .texmacs_page import TexmacsPage
from .texsetup import TexNotice, has_tex
from .theme import apply_theme, mono_family, set_fonts
from .tour import Tour
from .undo import HoldButton, StepsPopover
from .updates import Updater
from .widgets import FadeLine, Menu, icon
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
    """The project and where it is, in the middle of the row. A double click on its name changes it. That is the middle of what one sees of the
    letters: the space a font has above and below them is not the same, and differs from font to font."""

    changed = Signal(str)

    def __init__(self, title: QLabel, subtitle: QLabel, side: int):
        super().__init__()
        self.can_change = lambda: False
        self.title, self.subtitle, self.side = title, subtitle, side
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        for label in (title, subtitle):
            label.setParent(self)
            label.setAlignment(Qt.AlignCenter)
        title.installEventFilter(self)
        self.field = QLineEdit(self)  # in the place of the title while it is changed
        self.field.setObjectName("titleField")
        self.field.setAlignment(Qt.AlignCenter)
        self.field.setMaxLength(200)
        self.field.hide()
        self.field.editingFinished.connect(self._done)
        self.field.installEventFilter(self)

    def _at(self, at: QPoint) -> bool:
        """Whether the title's own words are there, and not only its row"""
        wide = self.title.fontMetrics().horizontalAdvance(self.title.text())
        return abs(at.x() - self.title.width() / 2) < wide / 2 + 8

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        if obj is self.title and self.can_change():
            if ev.type() == QEvent.MouseButtonPress and self._at(ev.position().toPoint()) and ev.button() == Qt.LeftButton:
                return True  # else a double click would first begin to move the window
            if ev.type() == QEvent.MouseButtonDblClick and self._at(ev.position().toPoint()):
                self.begin()
                return True
        elif obj is self.field and ev.type() == QEvent.KeyPress and ev.key() == Qt.Key_Escape:
            self.field.setText(self.title.text())
            self._done()
            return True
        return super().eventFilter(obj, ev)

    def begin(self) -> None:
        g = self.title.geometry()
        wide = min(g.width(), max(260, self.title.fontMetrics().horizontalAdvance(self.title.text()) + 60))
        self.field.setFont(self.title.font())
        self.field.setText(self.title.text())
        self.field.setGeometry(g.center().x() - wide // 2, g.top() - 2, wide, g.height() + 2)  # the path below it stays in view
        self.field.show()
        self.field.raise_()
        self.field.setFocus()
        self.field.selectAll()

    def _done(self) -> None:
        if self.field.isHidden():
            return
        self.field.hide()
        name = self.field.text().strip()
        if name and name != self.title.text():
            self.changed.emit(name)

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


class _Pages(QStackedWidget):
    """Only as wide as the page on show needs to be, and not as the widest."""

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        page = self.currentWidget()
        return page.minimumSizeHint() if page else super().minimumSizeHint()


FOLLOW = QSize(28, 20)  # binoculars and a cursor side by side: wider than the other icons


class MainWindow(QMainWindow):
    _shown = False
    _back: tuple | None = None  # the session that was lost, whose workspace it was, and how often we have tried to come back
    _folded: Workspace | None = None  # whose sidebar is hidden for want of room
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
        if settings.version < 5:  # until 0.9, the title's font was the menus' too, and the editor's was the whole interface's
            settings.second_font, settings.mono_font, settings.version = settings.display_font, settings.editor_font, 5
        self._use_fonts()
        self.colors = self._apply_theme()
        self.mcp = McpHost(self)
        self.guest: Guest | None = None  # joining, until the project has arrived
        self.workspace: Workspace | None = None
        motion.enabled = settings.animations
        shade.apply(settings.scroll_shadows, self.colors.dark)
        self.setWindowTitle(APP_NAME)
        self.resize(1440, 900)
        if settings.mcp_server:
            self.mcp.follow()

        self.touring: Tour | None = None
        self.stack = _Pages()
        self.dashboard = Dashboard(settings, self.colors)
        self.dashboard.open_project.connect(self.open_project)
        self.dashboard.new_project.connect(self.new_project)
        self.dashboard.join_session.connect(self.join_dialog)
        self.dashboard.import_zip.connect(self.import_zip)
        self.dashboard.open_folder.connect(self.open_folder)
        self.dashboard.parse_file.connect(self.parse_file)
        self.dashboard.welcomed.connect(lambda level: level and self.tour(level))
        shared = app.findChild(Updater, options=Qt.FindDirectChildrenOnly)
        self.updates = shared if shared and shared.settings is settings else Updater(settings, self)
        self.dashboard.updates.follow(self.updates)
        self.dashboard.updates.settings_wanted.connect(self.show_settings)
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
        self.side = SidePanel(self.colors)
        self.side.hide()
        self.side.closing.connect(self._close_side)
        self.form: SettingsForm | None = None  # the settings, while they are open
        self.settings_window: SettingsDialog | None = None
        self.split = QSplitter(Qt.Horizontal)
        self.split.setHandleWidth(1)
        self.split.addWidget(self.stack)
        self.split.addWidget(self.side)
        self.split.setStretchFactor(0, 1)
        self.split.setStretchFactor(1, 0)
        self.split.setCollapsible(1, False)
        column.addWidget(self.split, 1)
        column.addWidget(self.tex)
        self.setCentralWidget(middle)

        self.watcher = QFileSystemWatcher(self)
        self.watcher.fileChanged.connect(lambda _p: QTimer.singleShot(200, self._external_change))
        self.watcher.directoryChanged.connect(lambda _p: QTimer.singleShot(250, self._files_moved))

        self.registry = load_plugins(Registry(), host=self, disabled=settings.disabled_plugins)
        self._icons_in = ""  # the colour they have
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
        self._macro_actions: list[QAction] = []
        self.formula_window: FormulaEditor | None = None
        self.asset_window: AssetWizard | None = None
        self.a_new = A(tr("New project…"), self.new_project, "Ctrl+Shift+N")
        self.a_open = A(tr("Open folder…"), self.open_folder, "Ctrl+O")
        self.a_import = A(tr("Import .zip…"), self.import_zip)
        self.a_parse = A(tr("Parse a file…"), self.parse_file)
        self.a_export = A(tr("Export .zip…"), lambda: self.exporter.ask("zip"))
        self.exporter = Exporter(self)
        self.a_exports = [
            A(tr("Export as {format}…", format=tr(name)), lambda _=False, fmt=fmt: self.exporter.ask(fmt)) for fmt, name in EXPORTS.items()
        ]
        self.a_close = A(tr("Close project"), self.close_project, "Ctrl+Shift+W")
        self.a_save = A(tr("Save"), self.save, QKeySequence.Save)
        self.a_as_template = A(tr("Save as a custom template…"), self.save_as_template)
        self.a_new_file = A(tr("New file…"), lambda: self.ws and self.ws.new_file(), "Ctrl+N")
        self.a_compile = A(tr("Compile"), self.toggle_compile, "Ctrl+Return", tr("Compile (Ctrl+Enter)"))
        self.a_compile2 = A("Compile (alt)", self.toggle_compile, "Ctrl+Enter")
        self.a_sync = A(tr("Show position in PDF"), lambda: self.ws and self.ws.forward_search(), "Ctrl+Alt+J")
        self.a_follow = A(tr("Follow the cursor in the PDF"), self._toggle_follow, "Ctrl+Alt+K")
        self.a_follow.setCheckable(True)
        self.a_follow.setChecked(self.settings.live_position)
        self.a_link = A(tr("Link PDF and source scrolling"), self._toggle_link, "Ctrl+Alt+L")
        self.a_link.setCheckable(True)
        self.a_link.setChecked(self.settings.scroll_link)
        self.a_note = A(tr("Comment on selection"), lambda: self.ws and self.ws.begin_comment(), "Ctrl+Alt+M")
        self.a_join = A(tr("Join a live co-working session…"), self.join_dialog)
        self.a_clean = A(tr("Clean build files"), self.clean_build)
        self.a_edits = []
        for what, title, keys in (
            ("undo", tr("Undo"), QKeySequence.Undo), ("redo", tr("Redo"), QKeySequence.Redo), ("cut", tr("Cut"), QKeySequence.Cut),
            ("copy", tr("Copy"), QKeySequence.Copy), ("paste", tr("Paste"), QKeySequence.Paste),
            ("selectAll", tr("Select all"), QKeySequence.SelectAll),
        ):  # fmt: skip
            a = A(title, lambda _=False, what=what: self.edit(what), keys)
            a.setShortcutContext(Qt.WindowShortcut)  # a field that takes these keys itself goes first
            self.a_edits.append(a)
        self.a_find = A(tr("Find"), lambda: self._find(False), QKeySequence.Find)
        self.a_replace = A(tr("Find and replace"), lambda: self._find(True), "Ctrl+H")
        self.a_bold = A(tr("Bold"), lambda: self.style_text("bold"), "Ctrl+B")
        self.a_italic = A(tr("Italic"), lambda: self.style_text("italic"), "Ctrl+I")
        self.a_underline = A(tr("Underline"), lambda: self.style_text("underline"), "Ctrl+U")
        self.a_strike = A(tr("Strikethrough"), lambda: self.style_text("strike"), "Ctrl+Shift+X")
        self.a_add_macro = A(tr("Add a custom macro"), self.add_macro)
        self.a_macros = A(tr("Remove or change a custom macro"), self.change_macros)
        self.a_formula = A(tr("Formula editor…"), self.formula, "Ctrl+Alt+F")
        self.a_assets = A(tr("Asset wizard…"), self.assets, "Ctrl+Alt+G")
        self.a_comment = A(tr("Toggle comment"), lambda: self.ed and self.ed.toggle_comment(), "Ctrl+/")
        self.a_goto = A(tr("Go to line…"), self.go_to_line, "Ctrl+G")
        self.a_complete = A(tr("Trigger completion"), lambda: self.ed and self.ed.show_completions(True))
        self.a_palette = A(tr("Command palette…"), self.command_palette, "Ctrl+Shift+P")
        self.a_quick = A(tr("Quick open file…"), self.quick_open, "Ctrl+P")
        self.a_version = A(tr("Save version…"), self.save_version, "Ctrl+Alt+S")
        self.a_history = A(tr("Version history and provenance"), self.show_history)
        self.a_options = A(tr("Project options"), self.project_options)
        self.a_proj = A(tr("Project settings…"), self.project_settings)
        self.a_settings = A(tr("Settings…"), self.show_settings, QKeySequence.Preferences)
        self.a_about = A(tr("About {app_name}", app_name=APP_NAME), self.about)
        self.a_quit = A(tr("Quit"), self.close, QKeySequence.Quit)
        self.a_toggle_pdf = A(tr("Toggle PDF"), lambda: self.ws and self.ws.pdf.setVisible(not self.ws.pdf.isVisible()), "Ctrl+Alt+P")
        self.a_toggle_files = A(tr("Toggle sidebar"), lambda: self.ws and self.ws.toggle_sidebar(), "Ctrl+Alt+B")
        self.a_toggle_bottom = A(
            tr("Toggle problems"), lambda: self.ws and self.ws.bottom.setVisible(not self.ws.bottom.isVisible()), "Ctrl+Alt+O"
        )
        self.a_source_in = A(tr("Zoom source in"), lambda: self._zoom_source(1), "Ctrl+Alt+=")
        self.a_source_out = A(tr("Zoom source out"), lambda: self._zoom_source(-1), "Ctrl+Alt+-")
        self.a_zoom_in = A(tr("Zoom PDF or console in"), lambda: self._zoom(1.15), "Ctrl+=")
        self.a_zoom_out = A(tr("Zoom PDF or console out"), lambda: self._zoom(1 / 1.15), "Ctrl+-")

        mb = self.menus = QMenuBar() if self.joined == native.WINDOWS else self.menuBar()

        def top(title: str) -> QMenu:
            m = Menu(title, mb)
            mb.addMenu(m)
            return m

        m = top(tr("&File"))
        for a in (
            self.a_new,
            self.a_open,
            self.a_import,
            self.a_parse,
            self.a_join,
            None,
            self.a_new_file,
            self.a_save,
            self.a_as_template,
            None,
            self.a_close,
            None,
            self.a_settings,
            self.a_quit,
        ):
            m.addSeparator() if a is None else m.addAction(a)
        self.export_menu = self._exports_menu(Menu(tr("Export as"), m))
        m.insertMenu(self.a_close, self.export_menu)
        m = self.edit_menu = top(tr("&Edit"))
        m.aboutToShow.connect(self._fill_edit)
        self._from_texmacs: list[QAction] = []
        for a in (
            *self.a_edits[:2],
            None,
            *self.a_edits[2:],
            None,
            self.a_find,
            self.a_replace,
            self.a_goto,
            None,
            self.a_formula,
            self.a_assets,
            self.a_comment,
            self.a_complete,
            None,
            self.a_note,
        ):
            m.addSeparator() if a is None else m.addAction(a)
        self.a_edits_end = m.actions()[m.actions().index(self.a_edits[-1]) + 1]
        m = top(tr("&Project"))
        for a in (
            self.a_compile,
            self.a_sync,
            self.a_follow,
            self.a_link,
            self.a_clean,
            None,
            self.a_version,
            self.a_history,
            None,
            self.a_options,
            self.a_proj,
        ):
            m.addSeparator() if a is None else m.addAction(a)
        self.view_menu = top(tr("&View"))
        for a in (
            self.a_palette,
            self.a_quick,
            None,
            self.a_toggle_files,
            self.a_toggle_pdf,
            self.a_toggle_bottom,
            None,
            self.a_source_in,
            self.a_source_out,
            self.a_zoom_in,
            self.a_zoom_out,
        ):
            self.view_menu.addSeparator() if a is None else self.view_menu.addAction(a)
        self.plugin_menu = top(tr("&Tools"))
        for cmd in self.registry.commands.values():
            a = self._act(cmd.title, cmd.callback, cmd.shortcut)
            self.plugin_menu.addAction(a)
        self.macro_menu = top(tr("&Macros"))
        self._fill_macros()
        self.help_menu = m = top(tr("&Help"))
        m.aboutToShow.connect(lambda: native.drop_apples_feedback(m.title().replace("&", "")))
        self.a_report = self._act(tr("Report a problem…"), self.report_problem)
        self.a_feedback = self._act(tr("Send {app_name} feedback…", app_name=APP_NAME), lambda: self._visit(FEEDBACK))
        self.a_github = self._act(tr("Visit the GitHub repository"), lambda: self._visit(REPOSITORY))
        self.a_weblate = self._act(tr("Help translate and localize {app_name} on Weblate", app_name=APP_NAME), lambda: self._visit(WEBLATE))
        for a in (self.a_report, self.a_feedback, self.a_github, self.a_weblate):
            m.addAction(a)
        m.addSeparator()
        self.a_tour = self._act(tr("Guided walkthrough…"), lambda: self.tour())
        m.addAction(self.a_tour)
        for topic in TOPICS:
            m.addAction(self._act(tr(topic), lambda _=False, topic=topic: self.show_help(topic)))
        m.addSeparator()
        m.addAction(self.a_about)

        self._build_toolbar()

    def _build_toolbar(self):
        tb = QToolBar(tr("Toolbar"))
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
        self.a_home = QAction(tr("All Projects"), self)
        self.a_home.setToolTip(tr("Back to all projects"))
        self.a_home.triggered.connect(lambda: self.close_project())  # not with its “checked”
        self.a_toggle_files.setToolTip(tr("Show or hide the sidebar (Ctrl+Alt+B)"))
        tb.addAction(self.a_home)
        tb.addAction(self.a_toggle_files)
        tb.addSeparator()
        self.b_undo = HoldButton(tr("Undo (Ctrl+Z). Hold it down for the history."))
        self.b_redo = HoldButton(tr("Redo (Ctrl+Shift+Z). Hold it down for the history."))
        for b, way in ((self.b_undo, -1), (self.b_redo, 1)):
            b.clicked.connect(lambda _=False, way=way: self._step(way))
            b.held.connect(lambda way=way: self._show_steps(way))
            tb.addWidget(b)
        self.sigma_sep = tb.addSeparator()
        self.b_formula = QToolButton()
        self.b_formula.setFocusPolicy(Qt.NoFocus)
        self.b_formula.setAccessibleName(tr("Formula editor"))
        self.b_formula.clicked.connect(self.formula)
        self.formula_act = tb.addWidget(self.b_formula)
        self.b_assets = QToolButton()
        self.b_assets.setFocusPolicy(Qt.NoFocus)
        self.b_assets.setAccessibleName(tr("Asset wizard"))
        self.b_assets.clicked.connect(self.assets)
        self.assets_act = tb.addWidget(self.b_assets)

        def spacer() -> QWidget:
            w = QWidget()
            w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            return w

        self.space_act = tb.addWidget(spacer())
        self.tm_bar = TexmacsBar(self.colors)
        self.tm_bar.sources = lambda: self.workspace.sources() if self.workspace else ([], [])
        self.tm_act = tb.addWidget(self.tm_bar)
        self.tm_act.setVisible(False)
        self.tm_bar.shown.connect(self._make_way)
        self.typeset_btn = QToolButton()
        self.typeset_btn.setObjectName("typeset")
        self.typeset_btn.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.typeset_btn.clicked.connect(self.toggle_compile)
        self.typeset_act = tb.addWidget(self.typeset_btn)
        self.auto_status = AutoStatus(self.colors)
        self.auto_status.clicked.connect(self._auto_clicked)
        self.auto_act = tb.addWidget(self.auto_status)
        self.auto_act.setVisible(False)
        self.a_share = QAction(tr("Export"), self)
        self.a_share.triggered.connect(self._show_exports)
        room = QWidget()  # right in the toolbar, the button would get the size of the other icons
        lay = QHBoxLayout(room)
        lay.setContentsMargins(0, 0, 0, 0)
        self.b_follow = QToolButton()
        self.b_follow.setDefaultAction(self.a_follow)
        self.b_follow.setIconSize(FOLLOW)
        lay.addWidget(self.b_follow)
        tb.addWidget(room)
        for a in (self.a_history, self.a_options, self.a_share):
            tb.addAction(a)
        self.tb_sep = tb.addSeparator()
        self.a_ai = self.docks_ai_action = QAction(tr("AI assistant"), self)
        self.a_ai.setCheckable(True)
        self.a_ai.setToolTip(tr("AI assistant (Ctrl+Alt+A)"))
        tb.addAction(self.a_ai)
        tb.addAction(self.a_palette)
        self.a_settings_side = QAction(tr("Settings"), self)
        self.a_settings_side.triggered.connect(self.toggle_settings)
        tb.addAction(self.a_settings_side)
        edge = QWidget()  # as much room as beside the Compile button; Qt leaves 4 + 1 by itself
        edge.setFixedWidth(4)
        tb.addWidget(edge)
        self.a_follow.setToolTip(tr("Show the cursor's position in the PDF as it moves (Ctrl+Alt+K)"))
        self.a_history.setToolTip(tr("Version history and provenance"))
        self.a_options.setToolTip(tr("Project options: engine, format, citations, permissions"))
        self.a_share.setToolTip(tr("Export: PDF, SVG, DOCX, HTML, XML, and more, or an archive"))
        self.a_palette.setToolTip(tr("Command palette (Ctrl+Shift+P)"))
        self.a_settings_side.setToolTip(tr("Settings"))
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
        text = self.title_text = TitleText(self.title_label, self.subtitle_label, side)
        text.can_change = lambda: self.workspace is not None
        text.changed.connect(self.rename_project)
        bar.addWidget(text)
        bar.line = self.title_line
        self.title_line.setParent(bar)

    def apply_icons(self):
        c = self.colors
        if self._icons_in != c.text:  # this is called for each change of the title, too
            self._icons_in = c.text
            self._draw_icons(c)
        self.side.set_colors(c)
        self.tm_bar.set_colors(c)
        self.title_line.colour = c.muted
        self.title_line.update()
        compiling = bool(self.workspace and self.workspace.compiling)
        page = self.tm_bar.page is not None
        go = tr("Refresh!") if page else tr("Compile!")
        self.typeset_btn.setText(go)
        self.typeset_btn.setFixedWidth(self.typeset_btn.sizeHint().width())  # "Stop" must not move what is beside it
        self.typeset_btn.setText(tr("Stop") if compiling else go)
        self.typeset_btn.setToolTip(
            tr("Update the references, contents, and bibliography, and make the PDF (Ctrl+Enter)") if page else tr("Compile (Ctrl+Enter)")
        )
        self._show_automatic()

    def _draw_icons(self, c) -> None:
        for a, name in ((self.a_toggle_files, "sidebar-left"), (self.a_home, "back"), (self.a_history, "clock"),
                        (self.a_options, "sliders"), (self.a_share, "export"), (self.a_ai, "sparkles"),
                        (self.a_palette, "command"), (self.a_settings_side, "tools")):  # fmt: skip
            a.setIcon(icon(name, c.text))
        self.a_follow.setIcon(icon("follow", c.text, FOLLOW))
        for a, name in ((self.a_feedback, "feedback"), (self.a_github, "github"), (self.a_weblate, "weblate")):
            logo = icon(name, c.text, 16)
            logo.setIsMask(True)  # macOS draws it in the colour of its menus
            a.setIcon(logo)
            a.setIconVisibleInMenu(True)
        for b, name in ((self.b_undo, "undo"), (self.b_redo, "redo"), (self.b_formula, "sigma"), (self.b_assets, "assets")):
            b.setIcon(icon(name, c.text))

    def _show_automatic(self) -> None:
        """What compiles by itself needs no button, but says how it goes. Where there is no room, a dot does."""
        auto = bool(self.workspace and self.workspace.automatic) and not self.tm_act.isVisible()  # there it updates more than the PDF
        self.typeset_act.setVisible(not auto)
        self.auto_act.setVisible(auto)
        self.auto_status.refresh(self.colors, self.width() < 860)

    def _make_way(self, texmacs: bool) -> None:
        self.tm_act.setVisible(texmacs)
        self.space_act.setVisible(not texmacs)
        self.formula_act.setVisible(not texmacs)  # the page has a button of its own for formulas
        self.assets_act.setVisible(not texmacs)
        self._show_automatic()

    def _auto_clicked(self) -> None:
        if self.workspace and not self.workspace.compiling and self.auto_status.state in ("warning", "error"):
            self.workspace.show_issues()
        else:
            self.toggle_compile()

    # ── undo and redo ──

    def _step(self, way: int, steps: int = 1) -> None:
        w = self.workspace.tabs.currentWidget() if self.workspace else None
        if isinstance(w, TexmacsPage):
            w.do("undo" if way < 0 else "redo")
        elif self.ed:
            self.ed.back(steps) if way < 0 else self.ed.forth(steps)
            self.ed.setFocus()

    def _show_steps(self, way: int) -> None:
        if not self.ed:
            return
        steps = self.ed.steps.undoable() if way < 0 else self.ed.steps.redoable()
        if steps:
            pop = StepsPopover(steps, self.colors, tr("Undo") if way < 0 else tr("Redo"), self)
            pop.chosen.connect(lambda n: self._step(way, n))
            pop.show_below(self.b_undo if way < 0 else self.b_redo)

    def _show_undo(self) -> None:
        w = self.workspace.tabs.currentWidget() if self.workspace else None
        doc = w.document() if isinstance(w, CodeEditor) else None
        page = isinstance(w, TexmacsPage)  # its engine knows, and does nothing if there is nothing
        self.b_undo.setEnabled(page or bool(doc and doc.isUndoAvailable()))
        self.b_redo.setEnabled(page or bool(doc and doc.isRedoAvailable()))
        self.b_formula.setEnabled(bool(doc))
        self.a_formula.setEnabled(bool(doc))
        known = bool(doc) and self._dialect(w) in ("latex", "typst")
        self.b_assets.setEnabled(known)
        self.a_assets.setEnabled(known)
        self.b_assets.setToolTip(
            tr("Asset wizard: figures, tables, and ornaments (Ctrl+Alt+G)")
            if known or not self.workspace
            else tr("The Asset wizard works in LaTeX and Typst documents: open such a file first.")
        )
        typst = bool(doc) and self._dialect(w) == "typst"
        self.b_formula.setToolTip(
            tr("Formula editor: build a formula and see its Typst (Ctrl+Alt+F)")
            if typst
            else tr("Formula editor: build a formula and see its TeX (Ctrl+Alt+F)")
            if doc or not self.workspace
            else tr("The formula editor writes TeX and Typst: open such a file first.")
        )
        for a in (self.a_bold, self.a_italic, self.a_underline, self.a_strike):
            a.setEnabled(page or bool(doc))
        for a in self._macro_actions:
            a.setEnabled(bool(doc))

    def _build_docks(self):
        self.docks: list[QDockWidget] = []
        areas = {"left": Qt.LeftDockWidgetArea, "right": Qt.RightDockWidgetArea, "bottom": Qt.BottomDockWidgetArea}
        ai_dock = QDockWidget(tr("AI assistant"), self)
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
                d.setWidget(QLabel(tr("Plugin panel failed: {error}", error=e)))
            self.addDockWidget(areas.get(panel.area, Qt.RightDockWidgetArea), d)
            d.hide()
            self.docks.append(d)
        self.view_menu.addSeparator()
        for d in self.docks:
            a = self.a_ai if d is ai_dock else QAction(d.windowTitle(), self, checkable=True)
            a.toggled.connect(lambda on, d=d: self._slide_dock(d, on))
            d.visibilityChanged.connect(a.setChecked)
            head = Head(d.windowTitle(), self.colors)  # it can still be dragged by it
            head.closing.connect(lambda a=a: a.setChecked(False))
            d.setTitleBarWidget(head)
            self.view_menu.addAction(a)
        self.a_ai.setShortcut(QKeySequence("Ctrl+Alt+A"))

    def activate_ai(self) -> None:
        """The assistant works: offer it beside every issue."""
        self.settings.ai_active = True
        self.settings.save()
        if self.workspace:
            self.workspace.redraw_issues()

    def explain_issue(self, d) -> None:
        self.a_ai.setChecked(True)
        self.ai_panel.explain_issue(d)

    ROOM = 900  # what the sidebar, the editor, and the PDF need together, before two columns stand to the right of them

    def _slide_dock(self, dock: QDockWidget, on: bool) -> None:
        """Like the sidebar and the command palette, which are no docks."""
        if on != dock.isHidden():
            return
        try:
            side = self.dockWidgetArea(dock)
        except RuntimeError:  # the window itself is going, and takes its docks along
            return
        if on and not dock.isFloating() and not self.side.isHidden() and side == Qt.RightDockWidgetArea:
            if self.stack.width() - dock.sizeHint().width() < self.ROOM:
                self._close_side()
        beside = [d for d in self.docks if d is not dock and d.isVisible() and not d.isFloating()]

        def do():
            if on and not dock.isFloating():  # before it comes, or the window would have to grow for it
                self._fold_sidebar(max(dock.width(), dock.sizeHint().width()))
                if self.workspace:
                    self.workspace.settle()
            dock.setVisible(on)
            QApplication.sendPostedEvents(None, QEvent.LayoutRequest)
            self._fold_sidebar()
            for _ in range(3):  # each may make the next necessary
                QApplication.sendPostedEvents(None, QEvent.LayoutRequest)
            if self.workspace:
                self.workspace.settle()

        def room() -> QRect:
            both = self.centralWidget().geometry()
            return both if dock.isHidden() else both.united(dock.geometry())

        if dock.isFloating() or beside or side not in (Qt.LeftDockWidgetArea, Qt.RightDockWidgetArea):
            do()  # it shares its place with others, or is a window
            return
        page = self.workspace.fitted_page() if self.workspace and self.workspace.isVisible() else None
        line = self.style().pixelMetric(QStyle.PM_DockWidgetSeparatorExtent, None, self)
        motion.drawer(self, dock, do, left=side == Qt.LeftDockWidgetArea, page=page, rect=room, line=line)

    # ───────────────────────────── helpers ─────────────────────────────

    def flash(self, text: str, ms: int = 5000) -> None:
        if self.workspace:
            self.workspace.flash(text, ms)
        else:
            self.statusBar().show()
            self.statusBar().showMessage(text, ms)
            QTimer.singleShot(ms + 50, lambda: self.workspace is None and not self.statusBar().currentMessage() and self.statusBar().hide())

    _icon_of = ""  # the accent that the icon goes with

    def _apply_theme(self):
        s = self.settings
        follows = s.theme_source == "desktop" or s.appearance == "system"
        if follows:
            native.match_buttons(self.app, None)  # first: the theme asks the system what it is
        colors = apply_theme(self.app, s.theme_source, s.appearance, s.accent)
        tips = self.app.findChild(Tips) or Tips(self.app, colors)
        tips.colours = colors
        if not follows:
            native.match_buttons(self.app, colors.dark)
        if s.accent != self._icon_of:
            self._icon_of = s.accent
            self.app.setWindowIcon(app_icon(s.accent))
            colour_icon(icon_svg(s.accent))
        return colors

    def _use_fonts(self) -> None:
        s = self.settings
        set_fonts(s.display_font, s.ui_font, s.second_font, s.mono_font)

    def reapply_theme(self) -> None:
        self._use_fonts()
        self.colors = self._apply_theme()
        shade.apply(self.settings.scroll_shadows, self.colors.dark)
        self.dashboard.apply_colors(self.colors)
        if self.workspace:
            self.workspace.apply_settings(self.settings, self.colors)
        self.ai_panel.setStyleSheet("")
        for d in self.docks:
            d.titleBarWidget().set_colors(self.colors)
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

    # ── macros ──

    def _dialect(self, ed: CodeEditor) -> str:
        """Which commands a file wants: a key of dialects.AROUND."""
        fmt = self.workspace.project.meta.format
        suffix = ed.path.suffix if ed.path else ""
        if suffix in OTHER_FORMATS:
            return OTHER_FORMATS[suffix]
        return fmt if fmt in ("plain", "context") else "latex"

    def edit(self, what: str) -> None:
        """Undo, copy, and so on, where the cursor is."""
        w = QApplication.focusWidget()
        page = self.ws and self.ws.tabs.currentWidget()
        if isinstance(page, TexmacsPage) and w in (None, page.canvas, self):
            page.canvas.do("all" if what == "selectAll" else what)
        elif what in ("undo", "redo") and w in (None, self.ed, self):
            self._step(-1 if what == "undo" else 1)
        else:
            do = getattr(w if w not in (None, self) else self.ed, what, None)
            if callable(do):
                do()

    def _fill_edit(self) -> None:
        """With a TeXmacs document in front, what only its own Edit menu has is here, too."""
        for a in self._from_texmacs:
            self.edit_menu.removeAction(a)
            (a.menu() or a).deleteLater()
        page = self.ws and self.ws.tabs.currentWidget()
        self._from_texmacs = page.edit_entries(self.edit_menu) if isinstance(page, TexmacsPage) else []
        self.edit_menu.insertActions(self.a_edits_end, self._from_texmacs)

    def style_text(self, style: str) -> None:
        page = self.ws and self.ws.tabs.currentWidget()
        if isinstance(page, TexmacsPage):
            page.act("with", style)
            return
        ed = self.ed
        if not ed:
            return
        kind = self._dialect(ed)
        ed.wrap_selection(*AROUND.get(kind, AROUND["latex"])[style])
        if style == "strike" and kind == "latex":
            self.need_packages(ed, ["ulem"])

    def need_packages(self, ed: CodeEditor, names: list[str]) -> None:
        """Load packages where this file has the preamble; else say that they are wanted."""
        ws = self.workspace
        texts = [ws.editors[f].text() if f in ws.editors else ws.project.glance(f) or "" for f in ws.project.files() if f.endswith((".tex", ".sty", ".cls"))]
        names = [n for n in names if lacks_package(texts, n)]
        if not names:
            return
        lines = [load_package(n) for n in names]
        at = preamble_end(ed.text())
        if at < 0:
            what = " ".join(f"<tt>{line}</tt>" for line in lines)
            self.flash(tr("This needs something in the preamble: {lines}", lines=what), 15000)
            return
        ed.insert_beside(at, "".join(line + "\n" for line in lines))
        self.flash(tr("Added to the preamble: {packages}", packages=", ".join(names)), 8000)

    def _shortcuts(self, macros: list[dict]) -> dict[str, str]:
        """What is taken already, by which command."""
        ours = {a.shortcut().toString(QKeySequence.PortableText): a.text().replace("&", "") for a in self.actions() if a not in self._macro_actions}
        return {k: name for k, name in {**ours, **{m["shortcut"]: m["name"] for m in macros}}.items() if k}

    def _fill_macros(self) -> None:
        for a in self._macro_actions:
            self.removeAction(a)
            a.deleteLater()
        self.macro_menu.clear()
        self._macro_actions = []
        for a in (self.a_bold, self.a_italic, self.a_underline, self.a_strike):
            self.macro_menu.addAction(a)
        for m in filter(None, map(as_macro, self.settings.macros)):
            a = self._act(m["name"].replace("&", "&&"), lambda _=False, m=m: self.ed and self.ed.wrap_selection(m["before"], m["after"]), m["shortcut"])
            self._macro_actions.append(a)
            self.macro_menu.addAction(a)
        self.macro_menu.addSeparator()
        self.macro_menu.addAction(self.a_add_macro)
        self.macro_menu.addAction(self.a_macros)
        self.a_macros.setEnabled(bool(self._macro_actions))

    def macro_entries(self) -> list[QAction]:
        """For the editor's context menu"""
        return [self.a_bold, self.a_italic, self.a_underline, self.a_strike, *self._macro_actions]

    def _keep_macros(self, macros: list[dict]) -> None:
        self.settings.macros = macros
        self.settings.save()
        self._fill_macros()
        self._show_undo()

    def add_macro(self) -> None:
        macros = list(filter(None, map(as_macro, self.settings.macros)))
        dialog = MacroDialog(self._shortcuts(macros), None, self)
        if dialog.exec():
            self._keep_macros([*macros, dialog.value()])

    def change_macros(self) -> None:
        macros = list(filter(None, map(as_macro, self.settings.macros)))
        if macros:
            dialog = MacrosDialog(macros, self._shortcuts, self)
            dialog.exec()
            if dialog.macros != macros:
                self._keep_macros(dialog.macros)

    # ── formulas ──

    def formula(self) -> None:
        """Open the formula at the cursor, or begin a new one."""
        ed = self.ed
        if not ed:
            return
        if self.formula_window and self.formula_window.isVisible():
            self.formula_window.raise_()
            self.formula_window.activateWindow()
            return
        if self.formula_window:
            self.formula_window.deleteLater()
        self.formula_window = FormulaEditor(ed, self._dialect(ed), self.colors, self, self.settings)
        if self.b_formula.isVisible():
            self.formula_window.attach(self.b_formula)
        else:
            self.formula_window.show()

    def _let_go(self, ed=None) -> None:
        """This file is being closed, or all are: nobody can change it any more."""
        if self.asset_window and (ed is None or self.asset_window.target is ed):
            self.asset_window.close()
            self.asset_window.deleteLater()
            self.asset_window = None
        if self.formula_window and (ed is None or self.formula_window.target is ed):
            if ed is None or self.formula_window.isHidden():
                self.formula_window.close()
                self.formula_window.deleteLater()
                self.formula_window = None
            else:
                self.formula_window.target = None  # the formula is not lost: another file can have it

    def assets(self) -> None:
        """Figures, tables, and ornaments: the one at the cursor, or a new one"""
        ed = self.ed
        if not ed or self._dialect(ed) not in ("latex", "typst"):
            return
        if self.asset_window and self.asset_window.isVisible():
            self.asset_window.raise_()
            self.asset_window.activateWindow()
            return
        if self.asset_window:
            self.asset_window.deleteLater()
        self.asset_window = AssetWizard(ed, self.workspace, self.colors, self, self._dialect(ed))
        if self.b_assets.isVisible():
            self.asset_window.attach(self.b_assets)
        else:
            self.asset_window.show()

    def _zoom(self, by: float) -> None:
        """The console if the cursor is in it, else the PDF."""
        ws = self.workspace
        if ws and QApplication.focusWidget() in (ws.output, ws.rawlog):
            ws.zoom_logs(by)
        elif ws:
            ws.pdf.set_zoom(ws.pdf.zoom * by)

    def _zoom_source(self, by: int) -> None:
        size = max(8, min(32, self.settings.editor_font_size + by))
        self.settings.editor_font_size = size
        self.settings.save()
        if self.workspace:
            self.workspace.set_font_size(size)
            self.flash(tr("Source at {size} pt", size=size), 2000)

    def _find(self, replace: bool):
        if self.ws and self.ed:
            self.ws.findbar.open(self.ed, replace)
        elif self.ws and isinstance(self.ws.tabs.currentWidget(), TexmacsPage):
            self.flash(tr("Searching in TeXmacs documents is not possible here yet."))

    def _sync_ui(self):
        has = self.workspace is not None
        for a in (
            *self.a_exports,
            self.a_share,
            self.a_export,
            self.a_close,
            self.a_save,
            self.a_as_template,
            self.a_new_file,
            self.a_compile,
            self.a_compile2,
            self.a_sync,
            self.a_follow,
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
        self.export_menu.setEnabled(has)
        for a in self.a_edits:
            a.setEnabled(has)
        page = has and self.workspace.tabs.currentWidget()
        self.tm_bar.set_page(page if isinstance(page, TexmacsPage) else None)
        self.toolbar.setVisible(has)
        self.titlebar.setVisible(has or self.joined == native.WINDOWS)
        self.menus.setVisible(True)
        if has:
            p = self.workspace.project
            dirty = self.workspace.is_dirty()
            self.title_label.setText(p.name)
            self.subtitle_label.setText(self._subtitle())
            self.setWindowTitle(title_of(p.name, dirty))
        else:
            self.title_label.setText(APP_NAME)
            self.subtitle_label.setText("")
            self.setWindowTitle(APP_NAME)
        self.subtitle_label.setVisible(has)
        self.titlebar.setMinimumHeight(native.ROW if has else 0)
        self._place_buttons()
        self.apply_icons()
        self._show_undo()

    def _subtitle(self) -> str:
        root, home = str(self.workspace.project.root), str(Path.home().resolve())
        parts = [html.escape("~" + root[len(home) :] if root.startswith(home) else root)]
        s = self.workspace.session
        if s:
            if not s.address:
                return " • ".join([*parts, tr("getting an address…")])
            address = f"<span style=\"font-family:'{mono_family()}'; font-size:13px\">opentex://{html.escape(s.address)}</span>"
            parts.append(
                tr("broadcasting as host via: {address}", address=address) if s.hosting else tr("joined via: {address}", address=address)
            )
            n = len(s.others)
            parts.append(ntr("co-working with {n} other", "co-working with {n} others", n) if n else tr("nobody else here yet"))
        return " • ".join(parts)

    def _update_status_items(self):
        if not self.workspace:
            return
        self.workspace.refresh_totals()
        texts = [self.workspace.totals] if self.workspace.totals else []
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
        folder = self._reachable(Path(path))
        if folder is None:
            return
        try:
            if (folder / META_DIR).is_dir():  # comments and history: they must not pass for lost because they are only online
                cloud.bring(p for p in (folder / META_DIR).iterdir() if p.is_file())
            project = Project(folder)
            project.save_meta()
        except (OSError, ValueError) as e:
            self._cannot_open(path, e)
            return
        self.close_project(go_home=False)
        QApplication.setOverrideCursor(Qt.WaitCursor)  # a folder on another computer can take its time
        try:
            self._show_project(project)
        except Exception as e:  # noqa: BLE001 - whatever it is, it must not look as if nothing had happened
            trouble.note(*sys.exc_info())
            QApplication.restoreOverrideCursor()
            self._give_up()
            self._cannot_open(path, e)
            return
        QApplication.restoreOverrideCursor()
        if resolve_backend(project.meta.backend, project.effective_engine()) is None:
            self.offer_tex()

    def _cannot_open(self, path: str, e: Exception) -> None:
        QMessageBox.warning(self, APP_NAME, tr("Cannot open {path}:\n{error}", path=path, error=trouble.words(e)))

    def _give_up(self) -> None:
        """Back to the projects, when one could not be shown."""
        broken, self.workspace = self.workspace, None
        if broken:
            self.stack.removeWidget(broken)
            broken.deleteLater()
        self.stack.setCurrentWidget(self.dashboard)
        self._sync_ui()

    def _show_project(self, project: Project) -> None:
        self.workspace = Workspace(project, self.settings, self.colors)
        self.workspace.status.connect(lambda m: self.workspace and self.workspace.flash(m))
        self.workspace.title_changed.connect(self._sync_ui)
        self.workspace.moved.connect(self._moved)
        self.workspace.closing.connect(self._let_go)
        self.workspace.layout_changed.connect(self._layout_changed)
        self.workspace.undo_changed.connect(self._show_undo)
        self.auto_status.set_state("ok")
        self.workspace.state_changed.connect(self.auto_status.set_state)
        self.workspace.explain.connect(self.explain_issue)
        self.workspace.not_translated.connect(self._not_translated)
        self.workspace.compiled.connect(lambda _r: self._watch())  # new files, too
        self.workspace.collab_panel.share.connect(self.share)
        self.workspace.collab_panel.share_again.connect(self.share_again)
        self.workspace.collab_panel.join.connect(self.join)
        if sessions.hosted(project.root):
            self.workspace.collab_panel.offer_again(True)
            self.flash(tr("This project was shared when it was last open. “Continue the last session” in the Co-working column lets the others back in."), 15000)
        self.workspace.collab_panel.leave.connect(self.stop_collab)
        self.workspace.compiled.connect(lambda r: self.registry.emit("compiled", self.workspace, r))
        self.workspace.compiled.connect(lambda r: self.offer_tex(True) if any(d.code == "no-tex" for d in r.diagnostics) else None)
        self.workspace.saved.connect(lambda: self.registry.emit("saved", self.workspace))
        self.stack.addWidget(self.workspace)
        motion.change(self, lambda: (self.stack.setCurrentWidget(self.workspace), self._sync_ui()))
        self.settings.add_recent(str(project.root))
        self.settings.welcomed = True
        self.settings.save()
        self._watch()
        self._sync_ui()
        self._update_status_items()
        self.registry.emit("project-opened", self.workspace)

    def _reachable(self, folder: Path) -> Path | None:
        """The folder, if OpenTeX may work in it, or a copy where it may. Says what is in the way."""
        while found := access.trouble(folder):
            kind, error = found
            box = QMessageBox(QMessageBox.Warning, APP_NAME, "", parent=self)
            go = settings = None
            if kind == "closed":
                box.setText(tr("OpenTeX may not look into “{name}”.", name=folder.name or str(folder)))
                words = tr("Your system does not let OpenTeX read this folder.")
                if sys.platform == "darwin":
                    words = tr(
                        "macOS does not let OpenTeX read this folder. Allow it in System Settings, under Privacy & Security → Files & Folders, "
                        "then try again. macOS remembers it."
                    )
                    settings = box.addButton(tr("Open System Settings"), QMessageBox.ActionRole)
            else:
                box.setText(tr("OpenTeX cannot save anything in “{name}”.", name=folder.name or str(folder)))
                words = tr("The folder or its drive is read-only.")
                if access.size(folder) <= access.LARGEST:
                    words += " " + tr("OpenTeX can copy the folder to your projects and open the copy. The original stays as it is.")
                    go = box.addButton(tr("Copy to My Projects"), QMessageBox.AcceptRole)
            again = box.addButton(tr("Try Again"), QMessageBox.ActionRole)
            box.addButton(QMessageBox.Cancel)
            box.setDefaultButton(go or again)
            box.setInformativeText(f"{words}\n\n{folder}\n{error.strerror or error}")
            box.exec()
            pressed = box.clickedButton()
            if settings and pressed is settings:
                QDesktopServices.openUrl(QUrl(access.SETTINGS))
            elif go and pressed is go:
                try:
                    return access.copy(folder, Path(self.settings.projects_dir))
                except OSError as e:  # shutil's own is one, too
                    QMessageBox.warning(self, APP_NAME, tr("Could not copy {name}:\n{error}", name=folder.name, error=e))
                    return None
            elif pressed is not again:
                return None
        return folder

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

    def rename_project(self, name: str) -> None:
        if self.workspace:
            self.workspace.project.rename(name)
            self._sync_ui()

    def save(self) -> None:
        if self.workspace:
            self.ask_name()
            self.workspace.save_all()

    def ask_name(self) -> None:
        """Once, before something is saved for good in a project that nobody has given a name yet"""
        ws = self.workspace
        meta = ws.project.meta
        if meta.named != "template" or not ws.touched():
            return
        ws.name_from_source()
        box = QInputDialog(self)
        box.setWindowTitle(tr("Name of the document"))
        box.setLabelText(tr("What is this document to be called?"))
        box.setTextValue(meta.name)
        box.setOkButtonText(tr("Save"))
        box.setCancelButtonText(tr("Not now"))
        box.resize(440, box.sizeHint().height())
        if sheet.run(box, self, self.colors.border):
            ws.project.rename(box.textValue())
        else:
            meta.named = "folder"  # the title in the source still gives it one, and nobody is asked again
            ws.project.save_meta()
        self._sync_ui()

    def _moved(self, to: Path) -> None:
        """The project's folder is elsewhere now: go on there, with the same files open."""
        ws = self.workspace
        rels = [ws.rel(w.path) for i in range(ws.tabs.count()) if (w := ws.tabs.widget(i)).path]
        front, ed = ws.current_rel(), ws.current_editor()
        line = ed.current_line() if ed else None
        old = str(ws.project.root)
        self.settings.recent_projects = [r for r in self.settings.recent_projects if r != old]
        self.open_project(str(to))
        if self.workspace and self.workspace is not ws:
            for rel in rels:
                self.workspace.open_file(rel)
            if front:
                self.workspace.open_file(front, line)
            self.flash(tr("The project was moved, and OpenTeX follows it: {folder}", folder=str(to)), 9000)

    def close_project(self, go_home: bool = True):
        if not self.workspace:
            return
        self.ask_name()
        if not self.workspace:
            return
        self._let_go()
        self.registry.emit("project-closed", self.workspace)
        self.workspace.shutdown()

        def leave():
            self.stack.removeWidget(self.workspace)
            self.workspace.deleteLater()
            self.workspace = None
            if old := [*self.watcher.files(), *self.watcher.directories()]:
                self.watcher.removePaths(old)
            if go_home:
                self.dashboard.refresh()
                self.stack.setCurrentWidget(self.dashboard)
            self._sync_ui()

        if go_home:
            motion.leave(self, leave)
        else:
            leave()

    def _watch(self):
        if old := [*self.watcher.files(), *self.watcher.directories()]:
            self.watcher.removePaths(old)
        if self.workspace:
            files = [
                str(self.workspace.project.root / f)
                for f in self.workspace.project.files()
                if f.endswith((".tex", ".typ", ".tm", ".bib", ".sty", ".cls"))
            ]
            if files:
                self.watcher.addPaths(files[:500])
            folders = {str(Path(f).parent) for f in files[:500]} | {str(self.workspace.project.root), str(self.workspace.project.root.parent)}
            self.watcher.addPaths(sorted(folders)[:200])

    def _files_moved(self):
        if self.workspace and self.workspace.follow():
            self._watch()

    def _external_change(self):
        if self.workspace:
            self.workspace.follow()
        if self.workspace:
            self.workspace.reload_from_disk()
            self.workspace.follow_texmacs()
            self._watch()

    def new_project(self):
        dlg = NewProjectDialog(self.colors, self)
        if sheet.run(dlg, self, self.colors.border):
            name, template = dlg.result_value()
            try:
                p = create_project(self.settings.projects_dir, name, template, dlg.was_named())
            except OSError as e:
                QMessageBox.warning(self, APP_NAME, tr("Could not create the project:\n{error}", error=e))
                return
            self.open_project(str(p.root))
            if dlg.format:  # was chosen knowingly: no question. It compiles afterwards.
                QTimer.singleShot(300, lambda: self.workspace and self.workspace.change_format(dlg.format))
            else:
                QTimer.singleShot(300, lambda: self.workspace and self.workspace.compile())

    def tour(self, level: str = "") -> None:
        """The guided walkthrough. Without a `level`, it asks how much somebody wants to be told."""
        if self.touring and not self.touring.over:
            return
        if self.workspace and self.workspace.session:
            self.flash(tr("The walkthrough opens a project of its own. Stop co-working first."), 8000)
            return
        self._close_side()
        self.touring = Tour(self, level)

    def save_as_template(self):
        if not self.workspace:
            return
        p = self.workspace.project
        self.workspace.save_all(compile_after=False, wait=True)
        source = templates.get_template(p.meta.template or "")
        t = import_folder(p.root, self, tr("Save as a custom template"), p.name, source.categories if source else [])
        if t:
            self.flash(tr("“{name}” is now among your custom templates.", name=t.name), 6000)

    def open_path(self, path: str) -> None:
        """What somebody opens with OpenTeX: a project's folder, a file of one, a single file, or a .zip."""
        p = Path(path)
        try:
            if p.is_file() and p.suffix.lower() == ".zip":
                self.open_project(str(import_zip(p, self.settings.projects_dir).root))
            elif p.is_file() and p.suffix.lower() in (".pdf", ".docx", ".doc", ".odt", ".rtf", ".epub"):
                self.parse_file(str(p))
            elif p.is_file():
                self._open_single(p)
            else:
                self.open_project(str(p))
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, APP_NAME, tr("Cannot open {path}:\n{error}", path=path, error=e))
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def _open_single(self, file: Path) -> None:
        places = (QStandardPaths.HomeLocation, QStandardPaths.DesktopLocation, QStandardPaths.DownloadLocation,
                  QStandardPaths.DocumentsLocation, QStandardPaths.TempLocation)  # fmt: skip
        common = [Path(d) for place in places if (d := QStandardPaths.writableLocation(place))]
        if opening.home_of(file) is None and opening.is_crowded(file.parent, common):
            box = QMessageBox(QMessageBox.Question, APP_NAME, tr("Give “{name}” a project of its own?", name=file.name), parent=self)
            box.setInformativeText(
                tr(
                    "OpenTeX works with folders, and “{folder}” holds more than this document. It can copy the file into a new project; "
                    "the original stays as it is. Pictures and other files that belong to it are not copied.",
                    folder=file.parent.name or str(file.parent),
                )
            )
            copy = box.addButton(tr("Copy into a New Project"), QMessageBox.AcceptRole)
            box.addButton(QMessageBox.Cancel)
            box.setDefaultButton(copy)
            box.exec()
            if box.clickedButton() is not copy:
                return
            root, name = opening.copy_into_project(file, self.settings.projects_dir)
        else:
            root, name = opening.settle(file)
        if not (self.workspace and self.workspace.project.root == root):
            self.open_project(str(root))
        if self.workspace:
            self.workspace.open_file(name)

    def open_folder(self):
        d = QFileDialog.getExistingDirectory(self, tr("Open a folder with LaTeX files"), self.settings.projects_dir)
        if d:
            self.open_project(d)

    def import_zip(self):
        f, _ = QFileDialog.getOpenFileName(
            self, tr("Import a project archive (e.g. Overleaf → Download → Source)"), str(Path.home()), tr("Zip archives (*.zip)")
        )
        if not f:
            return
        try:
            p = import_zip(f, self.settings.projects_dir)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, APP_NAME, tr("Could not import {name}:\n{error}", name=Path(f).name, error=e))
            return
        self.open_project(str(p.root))

    def parse_file(self, path: str = "") -> None:
        """A PDF, a Word file, or another document as a new project"""
        p = Parser(self, self.colors, self.settings.projects_dir)
        p.done.connect(self._parsed)
        p.run(Path(path)) if path else p.ask()

    def _parsed(self, made) -> None:
        self.open_project(str(made.root))
        if self.workspace:
            QTimer.singleShot(300, lambda: self.workspace and self.workspace.compile())
        QTimer.singleShot(600, lambda: report(self, made))

    def _show_exports(self) -> None:
        pop = ExportPopover(self.colors, self)
        pop.chosen.connect(lambda fmt: QTimer.singleShot(0, self, lambda: self.exporter.ask(fmt)))  # its dialog closes the popover
        pop.show_below(self.toolbar.widgetForAction(self.a_share) or self.toolbar)

    def _exports_menu(self, menu: QMenu) -> QMenu:
        """The formats without “Export as”, which the button and the menu's title say already."""
        documents = {fmt: tr(name) for fmt, name in EXPORTS.items() if fmt not in FORMULAS}
        for group in (documents, PACKED, {fmt: tr(EXPORTS[fmt]) for fmt in FORMULAS}):
            menu.addSeparator()  # one at the very top is not shown
            for fmt, name in group.items():
                menu.addAction(name + "…", lambda fmt=fmt: self.exporter.ask(fmt))
        return menu

    def toggle_compile(self):
        if not self.workspace:
            return
        if self.workspace.compiling:
            self.workspace.stop_compile()
        else:
            page = self.tm_bar.page
            if page:
                page.act("update")
            self.workspace.compile()
        self._sync_ui()

    def _toggle_link(self, *_):
        on = self.a_link.isChecked()
        if self.workspace:
            self.workspace.set_layout(2 if on else 1)
        self.flash(tr("Scrolling linked: the PDF follows the source.") if on else tr("Scrolling unlinked."), 3000)

    def _toggle_follow(self, *_):
        self.settings.live_position = self.a_follow.isChecked()
        self.settings.save()
        if self.workspace:
            self.workspace.set_live_position(self.settings.live_position)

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
            pop.changed.connect(self.workspace.options_changed)
            # Later: a question closes the popover, which then must not be in the middle of telling us.
            pop.format_wanted.connect(self.change_format, Qt.QueuedConnection)
            pop.class_wanted.connect(self._offer_class, Qt.QueuedConnection)
            pop.format.setEnabled(self.workspace.translation is None)
            pop.show_below(self.toolbar.widgetForAction(self.a_options) or self.toolbar)

    def change_format(self, fmt: str):
        ws = self.workspace
        if not ws or ws.translation:
            return
        if "texmacs" in (fmt, ws.project.meta.format):
            text = tr(
                "Changing between another TeX format and TeXmacs (or vice versa) will require a short parsing and translation run. "
                "The output may nevertheless come out differently than expected. Are you ready to proceed?"
            )
            if QMessageBox.question(self, tr("Document format"), text) != QMessageBox.Yes:
                return
        ws.change_format(fmt)

    def _offer_class(self, fmt: str) -> None:
        """Another kind of LaTeX is mostly another document class."""
        ws = self.workspace
        main = ws.project.meta.main
        text = ws.editors[main].text() if main in ws.editors else ws.project.glance(main) or ""
        change = with_class(text, fmt)
        if not change:
            return
        for pop in self.findChildren(ProjectPopover):
            pop.close()
        QTimer.singleShot(30, self, lambda: self._ask_class(fmt, text, change))  # once it is really gone: Qt 5 crashes otherwise

    def _ask_class(self, fmt: str, text: str, change: tuple) -> None:
        ws = self.workspace
        if not ws:
            return
        old, new = " ".join(text[change[0] : change[1]].split()), change[2]
        say = tr("The document begins with {old}. Change that to {new}?", old=f"<tt>{html.escape(old)}</tt>", new=f"<tt>{html.escape(new)}</tt>")
        note = tr("You can undo it. The title and the authors may need other commands in the new class.")
        if QMessageBox.question(self, tr("Document format"), f"<qt>{say}<br><br>{note}</qt>") == QMessageBox.Yes:
            ws.give_class(fmt)

    def _not_translated(self, fmt: str, why: str):
        ws = self.workspace
        for pop in self.findChildren(ProjectPopover):  # it shows the format that did not come about
            pop.close()
        text = tr("{main} could not be translated, and nothing was changed.\n\n{why}", main=ws.project.meta.main, why=why)
        name = {"typst": "Typst", "context": "ConTeXt"}.get(fmt)
        if not name:
            QMessageBox.warning(self, tr("Document format"), text)
        elif (
            QMessageBox.question(self, tr("Document format"), text + "\n\n" + tr("Start an empty {name} document beside it instead?", name=name))
            == QMessageBox.Yes
        ):
            ws.take_up(start_empty(ws.project, fmt))

    # ───────────────────────────── co-working ─────────────────────────────

    def share_again(self):
        """With the invitation that the others have already"""
        ws = self.workspace
        before = sessions.hosted(ws.project.root) if ws else {}
        if before:
            self.share(str(before.get("address", "")), before)

    def share(self, address: str, before: dict | None = None):
        ws = self.workspace
        if not ws or ws.session or not address:
            return
        ws.save_all(compile_after=False)
        try:
            session = Host(ws.project, self.settings.collab_name, address, relay=self.settings.collab_relay, parent=ws, before=before)
        except OSError as e:
            QMessageBox.warning(self, tr("Co-working"), tr("Could not start sharing at {address}:\n{error}", address=address, error=e))
            return
        session.reachable.connect(self._sharing)
        session.ended.connect(self._hosting_failed)
        ws.set_session(session)
        self._sync_ui()
        if session.invitation:
            self._sharing()
        else:
            self.flash(tr("Getting an address that can be reached from anywhere…"), 25000)

    def _sharing(self):
        self._sync_ui()
        if self.workspace and self.workspace.session and self.workspace.session.again:
            self.flash(tr("Sharing again: the invitation that the others have works as before."), 8000)
            return
        self.flash(tr("Sharing. Copy the invitation in the Co-working column and send it to the others."), 8000)

    def _hosting_failed(self, why: str):
        self.stop_collab()
        if self.workspace:
            self.workspace.show_signal(cut_off=True)
        QMessageBox.warning(
            self,
            tr("Co-working"),
            tr("Could not start sharing. {why}\n\nHelp → {coworking} may know more.", why=why, coworking=tr(COWORKING)),
        )

    def join_dialog(self):
        text, ok = QInputDialog.getText(self, tr("Join a live co-working session"), tr("Invitation address, with or without opentex:// at the start:"))
        if ok and text.strip():
            self.join(text.strip())

    def join(self, invitation: str):
        if self.guest:
            return
        try:
            self.guest = Guest(
                invitation, self.settings.collab_name, relay=self.settings.collab_relay, parent=self, person=self.settings.who()
            )
        except ValueError as e:
            QMessageBox.warning(self, tr("Co-working"), str(e))
            return
        if known := sessions.joined(self.guest.code):
            self.guest.seat = known[1] or self.guest.seat
        self.guest.ready.connect(self._joined)
        self.guest.ended.connect(self._session_ended)
        self.flash(tr("Joining…"), 12000)
        if self.workspace:
            self.workspace.show_signal(cut_off=False, joining=True)

    WAITS = (2, 4, 8, 15, 30, 30, 60, 60, 120, 120, 300)  # seconds before each attempt to come back; then every five minutes,
    MOST_TRIES = 150  # for half a day

    def _lost_host(self, before: Guest) -> None:
        """The connection broke. What is typed meanwhile stays here, and goes to the others when it is back."""
        self._back = (before, self.workspace, 0)
        self._sync_ui()
        self.workspace.show_signal(cut_off=False, joining=True)
        self.flash(
            tr("The host has closed the project for now. Go on writing: OpenTeX comes back as soon as it is open again, and puts your changes together with those of the others.")
            if before.later
            else tr("The connection is lost. Go on writing: OpenTeX tries to come back, and puts your changes together with those of the others."),
            30000,
        )
        QTimer.singleShot(round(1000 * self.WAITS[0]), self, lambda: self._come_back(before))

    def _come_back(self, before: Guest) -> None:
        if not self._back or self._back[0] is not before:
            return
        _, ws, n = self._back
        if self.workspace is not ws or ws.session or self.guest:
            self._back = None
            return
        self._back = (before, ws, n + 1)
        guest = Guest(before.invitation, self.settings.collab_name, relay=self.settings.collab_relay, parent=self, person=self.settings.who())
        guest.seat = before.seat

        def failed(why: str) -> None:
            if not self._back or self._back[0] is not before or ws.session:
                return
            guest.deleteLater()
            tries = self._back[2]
            if guest._refused or tries >= self.MOST_TRIES:  # the host has ended it, or nobody is there
                self._back = None
                ws.show_signal(cut_off=True)
                self.flash(tr("Co-working ended. {why} Your copy of the project stays.", why=why), 12000)
            else:
                if tries == len(self.WAITS):
                    ws.show_signal(cut_off=True)  # it goes on trying, but nobody should wait for it
                QTimer.singleShot(round(1000 * self.WAITS[min(tries, len(self.WAITS) - 1)]), self, lambda: self._come_back(before))

        def joined(_info: dict) -> None:
            if not self._back or self._back[0] is not before or self.workspace is not ws:
                guest.leave()
                return
            self._back = None
            guest.ended.disconnect(failed)
            guest.ended.connect(self._session_ended)
            ws.come_back(guest, before)
            self._sync_ui()
            self.flash(tr("The connection is back, and everybody has all changes."), 9000)

        guest.ended.connect(failed)
        guest.ready.connect(joined)

    def _joined(self, info: dict):
        guest, self.guest = self.guest, None
        self._back = None
        if known := sessions.joined(guest.code):  # we were there before: the same copy goes on
            self.open_project(str(known[0]))
            ws = self.workspace
            if ws and ws.project.root == known[0].resolve() or ws and ws.project.root == known[0]:
                guest.ended.connect(self._session_ended)
                ws.come_back(guest, guest.last_time(ws.project.history_dir) or Then())
                self._sync_ui()
                self.flash(tr("You are back in your copy of the project, and everybody has all changes."), 9000)
                QTimer.singleShot(300, ws, ws.compile)
                return
        try:
            root = unique_dir(Path(self.settings.projects_dir), tr("{project} - shared", project=info.get("project") or tr("Project")))
            root.mkdir(parents=True)
            project = Project(root)
            m = project.meta
            m.name = str(info.get("project") or m.name)[:120]
            main = info.get("main")
            if main in guest.texts:
                m.main = main  # known before the files are written: it says what encoding they are in
            guest.settle(project)
            if shareable(main) and (root / main).is_file():
                m.main = main
            for key, field, allowed in (("engine", "engine", ENGINES), ("format", "format", FORMATS), ("bib", "bib_tool", BIB_TOOLS)):
                if info.get(key) in allowed:
                    setattr(m, field, info[key])
            project.save_meta()
        except OSError as e:
            guest.leave()
            if self.workspace:
                self.workspace.show_signal()
            QMessageBox.warning(self, tr("Co-working"), tr("Could not store the shared project:\n{error}", error=e))
            return
        self.open_project(str(root))
        guest.project = self.workspace.project
        guest.setParent(self.workspace)
        self.workspace.set_session(guest)
        self._sync_ui()
        QTimer.singleShot(300, self.workspace, self.workspace.compile)

    def _session_ended(self, why: str):
        failed = self.guest is not None and self.guest.failed
        self.guest = None
        if self.workspace and self.workspace.session and not self.workspace.session.hosting:
            before = self.workspace.session
            self.workspace.set_session(None)
            if before.failed:
                self._lost_host(before)
                return
            self._sync_ui()
            self.flash(tr("Co-working ended. {why} Your copy of the project stays.", why=why), 12000)
        else:
            if self.workspace:
                self.workspace.show_signal(cut_off=failed and not self.workspace.session)
            QMessageBox.information(
                self, tr("Co-working"), tr("Could not join. {why}\n\nHelp → {coworking} may know more.", why=why, coworking=tr(COWORKING))
            )

    def stop_collab(self):
        ws = self.workspace
        if self._back:  # no more attempts
            self._back = None
            ws.show_signal()
        if ws and ws.session:
            hosting = ws.session.hosting
            ws.session.leave()
            ws.set_session(None)
            if hosting:
                ws.collab_panel.offer_again(False)
            self._sync_ui()

    def clean_build(self):
        if self.workspace:
            self.workspace.project.clean_build()
            self.workspace.pdf.clear()
            self.flash(tr("Build files removed."), 4000)

    def go_to_line(self):
        if self.ed:
            n, ok = QInputDialog.getInt(self, tr("Go to line"), tr("Line:"), self.ed.current_line(), 1, self.ed.blockCount())
            if ok:
                self.ed.go_to_line(n)

    def save_version(self):
        if not self.workspace:
            return
        label, ok = QInputDialog.getText(self, tr("Save version"), tr("Label (optional):"))
        if ok:
            self.workspace.save_all(compile_after=False)
            v = history.save_version(self.workspace.project, label)
            self.flash(tr("Saved version {version}", version=v.label or v.id), 5000)

    def show_history(self):
        ws = self.workspace
        if not ws:
            return
        ws.save_all(compile_after=False)
        pop = HistoryPopover(ws.project, ws.prov, lambda: ws.save_all(compile_after=False), self.colors, self, ws)
        pop.versions.restored.connect(self._restored)
        pop.show_below(self.toolbar.widgetForAction(self.a_history) or self.toolbar)

    def _restored(self, version: str):
        ws = self.workspace
        ws.prov.restored(version, ws._me())
        for ed in ws.editors.values():
            ed.document().setModified(False)
        ws.reload_from_disk()
        ws.rebuild_index()
        self._watch()

    def project_settings(self):
        if not self.workspace:
            return
        dlg = ProjectSettingsDialog(self.workspace.project, self)
        if dlg.exec():
            dlg.apply()
            self._sync_ui()

    # The settings are open once: in a window (macOS, from the menu) or in the column at the edge. What has been
    # entered in one goes along to the other.

    def _settings_form(self) -> SettingsForm:
        if self.form is None:
            self.form = SettingsForm(self.settings, self.registry.plugins, self)
            self.form.accepted.connect(lambda: self._settings_done(True))
            self.form.rejected.connect(lambda: self._settings_done(False))
        return self.form

    def show_settings(self, *_):
        if sys.platform != "darwin":
            self._open_side(self._settings_form, tr("Settings"))
            return
        if self.settings_window is None:
            if self.side.page is not None and self.side.page is self.form:
                self._slide_side(lambda: (self.side.take(), self.side.hide()))
            self.settings_window = SettingsDialog(self._settings_form(), self)
            self.settings_window.rejected.connect(lambda: self._settings_done(False))
        self.settings_window.show()
        self.settings_window.raise_()
        self.settings_window.activateWindow()

    def toggle_settings(self, *_):
        """The button in the toolbar."""
        if self.side.page is not None and self.side.page is self.form:
            self._settings_done(False)
        else:
            self._open_side(self._settings_form, tr("Settings"))

    def _settings_done(self, accepted: bool) -> None:
        form, self.form = self.form, None
        if form is None:
            return
        if accepted:
            before = self.settings.language
            form.apply()
        if self.side.page is form:
            self._close_side()
        self._drop_settings()
        form.deleteLater()
        if not accepted:
            return
        if self.settings.language != before and self.can_reopen():
            QTimer.singleShot(0, self.reopen)  # not from within the click on a button of this window
            return
        motion.enabled = self.settings.animations
        self.reapply_theme()
        if self.workspace:
            self.workspace.apply_settings(self.settings, self.colors)
        self.dashboard.refresh()

    def _drop_settings(self) -> None:
        window, self.settings_window = self.settings_window, None
        if window:
            window.hide()
            window.deleteLater()

    # ── the column at the right edge ──

    def _open_side(self, page, title: str) -> None:
        """`page()` makes what it shows from now on."""
        if self.side.isHidden() and self.stack.width() - 380 < self.ROOM:
            for dock in self.docks:
                if dock.isVisible() and not dock.isFloating() and self.dockWidgetArea(dock) == Qt.RightDockWidgetArea:
                    dock.hide()
        old = self.side.take() if not self.side.isHidden() else None
        if old is not None and old is not self.form:
            old.deleteLater()
        new = page()
        if new is self.form:
            if self.settings_window:
                new.setParent(None)
                self._drop_settings()
            new.set_narrow(True)
        elif self.form is not None and self.settings_window is None:  # something else takes the settings' place
            form, self.form = self.form, None
            form.deleteLater()
        self.side.put(new, title)
        if self.side.isHidden():
            self._slide_side(self.side.show)
        new.setFocus()

    def _close_side(self) -> None:
        if self.side.isHidden():
            return
        if self.side.page is not None and self.side.page is self.form:
            self._settings_done(False)
            return
        self._slide_side(self.side.hide)
        page = self.side.take()
        if page:
            page.deleteLater()
        if self.ed:
            self.ed.setFocus()

    def _fold_sidebar(self, coming: int = 0) -> None:
        """In a small window, the sidebar makes room for what opens at the right edge, and comes back after it."""
        ws = self.workspace
        beside = coming or not self.side.isHidden() or any(d.isVisible() and not d.isFloating() for d in self.docks)
        if ws and beside and not ws.left.isHidden() and self.stack.width() - coming < self.ROOM - 100:
            ws.left.hide()
            self._folded = ws
        elif not beside:
            if ws and self._folded is ws:
                ws.left.show()
            self._folded = None

    def _slide_side(self, do) -> None:
        def change():
            do()
            if not self.side.isHidden():
                wide = max(self.side.minimumWidth(), 380)
                self.split.setSizes([max(1, self.split.width() - wide - 1), wide])
            QApplication.sendPostedEvents(None, QEvent.LayoutRequest)
            self._fold_sidebar()
            if self.workspace:
                self.workspace.settle()

        page = self.workspace.fitted_page() if self.workspace and self.workspace.isVisible() else None
        motion.drawer(self.split, self.side, change, left=False, page=page)

    def can_reopen(self) -> bool:
        """Whether another window can take over now, without cutting anything off."""
        return not (self.guest or self.tex.working or (self.workspace and (self.workspace.session or self.workspace.translation)))

    def reopen(self) -> MainWindow:
        """The same project and place in a new window, built in the language that is set now."""
        project, place = None, None
        if self.workspace:
            self.workspace.save_all(compile_after=False, wait=True)
            project = str(self.workspace.project.root)
            ed = self.workspace.current_editor()
            place = (self.workspace.current_rel(), ed.textCursor().blockNumber() + 1 if ed else None)
        self.settings.window_geometry = bytes(self.saveGeometry().toBase64()).decode()
        language.apply(self.settings.language)
        self.mcp.stop()  # so that the new window gets the same address
        new = MainWindow(self.settings, self.app)
        self.app.opentex_window = new  # keeps it
        new.show()
        self.close()  # only now: without any window the program would end
        self.deleteLater()
        if project:
            new.open_project(project)
            if place[0]:
                new.workspace.open_file(*place)
        return new

    def command_palette(self):
        entries = []
        seen = set()
        for a in self.actions():
            if a.isEnabled() and a.text() and a.text() not in seen and "(alt)" not in a.text():
                seen.add(a.text())
                entries.append(PaletteEntry(a.text().replace("&", ""), a.shortcut().toString(QKeySequence.NativeText), a.trigger))
        for d in self.docks:
            entries.append(
                PaletteEntry(tr("Show panel: {windowtitle}", windowtitle=d.windowTitle()), "", lambda d=d: (self._slide_dock(d, True), d.raise_()))
            )
        self._show_palette("commands", entries, tr("Command palette"), tr("Type a command…"))

    def _show_palette(self, kind: str, entries: list[PaletteEntry], title: str, hint: str) -> None:
        if isinstance(self.side.page, CommandPalette) and self.side.page.kind == kind:
            self._close_side()
            return
        page = CommandPalette(entries, hint, self.colors)
        page.kind = kind
        page.chosen.connect(self._run_entry)
        self._open_side(lambda: page, title)

    def _run_entry(self, entry: PaletteEntry) -> None:
        self._close_side()
        QTimer.singleShot(0, self, entry.run)  # it may ask something, and the palette, which is still telling us, would be gone then

    def quick_open(self):
        if not self.workspace:
            return
        files = self.workspace.project.files()
        entries = [PaletteEntry(f, "", lambda f=f: self.workspace.open_file(f)) for f in files]
        self._show_palette("files", entries, tr("Files"), tr("Open a file…"))

    def show_help(self, topic: str):
        dlg = HelpDialog(topic, self.colors, self)
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.show()

    @staticmethod
    def _visit(address: str) -> None:
        QDesktopServices.openUrl(QUrl(address))

    def report_problem(self, *_):
        from .reporting import ReportDialog

        dialog = ReportDialog(self.workspace.project if self.workspace else None, self.settings.projects_dir, self)
        sheet.run(dialog, self, self.colors.border)
        dialog.deleteLater()

    def about(self):
        AboutDialog(self.colors, self).exec()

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
        if hasattr(self, "auto_status"):
            self._show_automatic()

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
        self._drop_settings()
        self.tex.shutdown()
        if self.workspace:
            self.ask_name()
        self.mcp.stop()
        if self.workspace:
            self.workspace.shutdown()
        self.settings.window_geometry = bytes(self.saveGeometry().toBase64()).decode()
        self.settings.save()
        super().closeEvent(ev)


def _is_our_start(path: str) -> bool:
    """macOS takes what the program was started with for documents, even the script that Python runs. Qt drops what it
    knows to be an argument, but it was not told of that one."""
    started = getattr(sys, "orig_argv", [])[1:]
    given = sys.argv[1:]
    return any(a not in given and os.path.isabs(a) and os.path.realpath(a) == os.path.realpath(path) for a in started)


class Application(QApplication):
    """macOS doesn't start a program with the file to open, but tells the one that runs."""

    def __init__(self, argv):
        super().__init__(argv)
        self._waiting: list[str] | None = []  # until there is a window

    def event(self, ev) -> bool:
        if ev.type() == QEvent.FileOpen and ev.file():
            if _is_our_start(ev.file()):
                return True
            if self._waiting is None:
                self._open(ev.file())
            else:
                self._waiting.append(ev.file())
            return True
        return super().event(ev)

    def ready(self) -> None:
        waiting, self._waiting = self._waiting or [], None
        for path in waiting:
            self._open(path)

    def _open(self, path: str) -> None:
        window = getattr(self, "opentex_window", None)
        if window:
            QTimer.singleShot(0, window, lambda: window.open_path(path))


def leave(code: int) -> None:
    """Ends the program once `run` is over: everything is saved, and the system takes back the rest. Otherwise PySide
    would now delete what is left of the windows, in no particular order, and that crashed now and then."""
    if net := sys.modules.get("opentex.gui.net"):
        net.farewell()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except (AttributeError, OSError, ValueError):  # there is none, or nobody reads it any more
            pass
    os._exit(code)


def title_of(name: str, dirty: bool) -> str:
    """What the dock or the taskbar shows, and the frame that a Linux desktop draws"""
    if sys.platform == "darwin":
        return f"{name}{tr(' — Edited') if dirty else ''} — {APP_NAME}"
    return f"{APP_NAME} ({name}{'*' if dirty else ''})"


def run(argv: list[str] | None = None, open_path: str | None = None) -> int:
    argv = sys.argv if argv is None else argv
    # Name the process "opentex" (X11's WM_CLASS) rather than the interpreter's,
    # and give Wayland the app ID that docks match against opentex.desktop.
    argv = ["opentex", *argv[1:]]
    QApplication.setApplicationName(APP_NAME)
    if sys.platform == "darwin":  # elsewhere, Qt would put it behind every title: "OpenTeX (Paper) — OpenTeX"
        QApplication.setApplicationDisplayName(APP_NAME)
    QApplication.setOrganizationName(APP_NAME)
    QApplication.setApplicationVersion(__version__)
    QGuiApplication.setDesktopFileName(DESKTOP_ID)
    ensure_desktop_entry()
    ensure_app()
    ensure_registered()
    native.name_app(APP_NAME)
    trouble.listen()
    app = QApplication.instance() or Application(argv)
    settings = Settings.load()
    app.setWindowIcon(app_icon(settings.accent))
    language.apply(settings.language)
    updates = Updater(settings, app)
    if settings.check_updates:
        QTimer.singleShot(1500, updates.check)
    win = app.opentex_window = MainWindow(settings, app)
    win.show()
    updates.listen()
    QTimer.singleShot(0, lambda: native.name_in_dock(APP_NAME))
    QTimer.singleShot(300, win.offer_tex)
    if pandoc.bundle():  # unpacked before somebody waits for it
        threading.Thread(target=lambda: which("pandoc"), name="opentex-pandoc", daemon=True).start()
    if open_path:
        QTimer.singleShot(0, lambda: win.open_path(open_path))
    if isinstance(app, Application):
        app.ready()
    while True:
        code = app.exec()
        if not updates.after_closing():
            relaunch.gone()
            return code
        app.opentex_window = MainWindow(settings, app)  # the Dock was clicked meanwhile
        app.opentex_window.show()
