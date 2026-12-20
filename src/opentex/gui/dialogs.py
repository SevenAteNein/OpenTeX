"""Settings, project settings, version history and the command palette."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFontComboBox,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from opentex.ai import client as ai
from opentex.core import history
from opentex.core.compiler import BACKENDS, find_tools
from opentex.core.project import BIB_TOOLS, Project
from opentex.core.settings import Settings
from opentex.core.templates import ENGINES

ACCENTS = {
    "Violet": "#7c3aed",
    "Blue": "#2563eb",
    "Teal": "#0d9488",
    "Green": "#16a34a",
    "Amber": "#d97706",
    "Rose": "#e11d48",
    "Slate": "#475569",
    "Pink": "#db2777",
}


def _combo(values, current) -> QComboBox:
    c = QComboBox()
    for v in values:
        c.addItem(v, v)
    i = c.findData(current)
    c.setCurrentIndex(max(0, i))
    return c


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, plugins: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.resize(560, 480)
        self.s = settings
        tabs = QTabWidget()

        # General
        g = QWidget()
        f = QFormLayout(g)
        self.projects_dir = QLineEdit(settings.projects_dir)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.projects_dir, 1)
        row.addWidget(browse)
        f.addRow("Projects folder", row)
        self.theme = _combo(["system", "light", "dark"], settings.theme)
        f.addRow("Theme", self.theme)
        self.accent = QComboBox()
        for name, col in ACCENTS.items():
            self.accent.addItem(name, col)
        self.accent.setCurrentIndex(max(0, self.accent.findData(settings.accent)))
        f.addRow("Accent color", self.accent)
        tabs.addTab(g, "General")

        # Editor
        e = QWidget()
        f = QFormLayout(e)
        self.font = QFontComboBox()
        self.font.setFontFilters(QFontComboBox.MonospacedFonts)
        self.font.setCurrentFont(QFont(settings.editor_font) if settings.editor_font else QFontDatabase.systemFont(QFontDatabase.FixedFont))
        f.addRow("Font", self.font)
        self.size = QSpinBox(minimum=8, maximum=32, value=settings.editor_font_size)
        f.addRow("Font size", self.size)
        self.tabw = QSpinBox(minimum=1, maximum=8, value=settings.tab_width)
        f.addRow("Indent width", self.tabw)
        self.wrap = QCheckBox("Wrap long lines", checked=settings.word_wrap)
        self.close = QCheckBox("Auto-close brackets and $", checked=settings.auto_close_brackets)
        f.addRow(self.wrap)
        f.addRow(self.close)
        self.autosave = QSpinBox(minimum=0, maximum=60000, singleStep=250, value=settings.auto_save_ms, suffix=" ms")
        self.autosave.setSpecialValueText("off")
        f.addRow("Auto-save after typing", self.autosave)
        tabs.addTab(e, "Editor")

        # Compiler
        c = QWidget()
        f = QFormLayout(c)
        self.autocompile = QCheckBox("Compile after saving", checked=settings.auto_compile)
        f.addRow(self.autocompile)
        self.backend = _combo(BACKENDS, settings.backend)
        f.addRow("Default backend", self.backend)
        tools = find_tools()
        lines = "\n".join(f"{'✓' if p else '✗'}  {t:<10} {p or 'not found'}" for t, p in tools.items())
        info = QPlainTextEdit(lines, readOnly=True)
        info.setObjectName("plain")
        info.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        f.addRow(QLabel("Detected TeX tools"))
        f.addRow(info)
        tabs.addTab(c, "Compiler")

        # AI
        a = QWidget()
        f = QFormLayout(a)
        self.provider = _combo(["openai-compatible", "anthropic"], settings.ai_provider)
        f.addRow("Provider", self.provider)
        self.base_url = QLineEdit(settings.ai_base_url)
        f.addRow("Base URL", self.base_url)
        self.model = QLineEdit(settings.ai_model)
        f.addRow("Model", self.model)
        self.key = QLineEdit(ai.get_key(settings.ai_provider))
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText("Not needed for local models")
        f.addRow("API key", self.key)
        hint = QLabel(
            "Off until you use it. For a local model run Ollama and keep the default URL "
            "(http://localhost:11434/v1). Keys go to the OS keychain when the 'keyring' package is installed, "
            "otherwise they last for this session only."
        )
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        f.addRow(hint)
        tabs.addTab(a, "AI")

        # Plugins
        p = QWidget()
        pl = QVBoxLayout(p)
        self.plugins = QListWidget()
        for info in plugins:
            it = QListWidgetItem(
                f"{info.name}  ({info.source})" + (f"\n  error: {info.error}" if info.error else f"\n  {info.description}")
            )
            it.setData(Qt.UserRole, info.id)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if info.id not in settings.disabled_plugins and not info.error else Qt.Unchecked)
            self.plugins.addItem(it)
        pl.addWidget(self.plugins)
        note = QLabel("Changes to plugins apply after a restart. User plugins live in the 'plugins' folder of the config directory.")
        note.setWordWrap(True)
        note.setObjectName("muted")
        pl.addWidget(note)
        tabs.addTab(p, "Plugins")

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addWidget(bb)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Projects folder", self.projects_dir.text())
        if d:
            self.projects_dir.setText(d)

    def apply(self) -> None:
        s = self.s
        s.projects_dir = self.projects_dir.text().strip() or s.projects_dir
        s.theme = self.theme.currentData()
        s.accent = self.accent.currentData()
        s.editor_font = self.font.currentFont().family()
        s.editor_font_size = self.size.value()
        s.tab_width = self.tabw.value()
        s.word_wrap = self.wrap.isChecked()
        s.auto_close_brackets = self.close.isChecked()
        s.auto_save_ms = self.autosave.value()
        s.auto_compile = self.autocompile.isChecked()
        s.backend = self.backend.currentData()
        s.ai_provider = self.provider.currentData()
        s.ai_base_url = self.base_url.text().strip()
        s.ai_model = self.model.text().strip()
        ai.set_key(s.ai_provider, self.key.text().strip())
        s.disabled_plugins = [
            self.plugins.item(i).data(Qt.UserRole) for i in range(self.plugins.count()) if self.plugins.item(i).checkState() != Qt.Checked
        ]
        s.save()


class ProjectSettingsDialog(QDialog):
    def __init__(self, project: Project, parent=None):
        super().__init__(parent)
        self.p = project
        self.setWindowTitle(f"Project settings — {project.name}")
        f = QFormLayout()
        self.name = QLineEdit(project.meta.name)
        f.addRow("Name", self.name)
        self.main = _combo(project.tex_files() or [project.meta.main], project.meta.main)
        f.addRow("Main document", self.main)
        self.engine = _combo(ENGINES, project.meta.engine)
        f.addRow("Engine", self.engine)
        eff = project.effective_engine()
        if eff != project.meta.engine:
            n = QLabel(f"The main file asks for {eff} with a % !TEX program comment; that wins.")
            n.setObjectName("muted")
            n.setWordWrap(True)
            f.addRow(n)
        self.bib = _combo(BIB_TOOLS, project.meta.bib_tool)
        f.addRow("Bibliography", self.bib)
        self.backend = _combo(BACKENDS, project.meta.backend)
        f.addRow("Backend", self.backend)
        self.shell = QCheckBox(
            "Allow shell escape (needed by minted, gnuplottex …; runs commands from the document)", checked=project.meta.shell_escape
        )
        self.shell.setStyleSheet("QCheckBox { spacing: 8px; }")
        f.addRow(self.shell)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(f)
        lay.addWidget(bb)

    def apply(self):
        m = self.p.meta
        m.name = self.name.text().strip() or m.name
        m.main = self.main.currentData()
        m.engine = self.engine.currentData()
        m.bib_tool = self.bib.currentData()
        m.backend = self.backend.currentData()
        m.shell_escape = self.shell.isChecked()
        self.p.save_meta()


class HistoryDialog(QDialog):
    def __init__(self, project: Project, before_restore: Callable[[], None], parent=None):
        super().__init__(parent)
        self.p = project
        self.before_restore = before_restore
        self.restored = False
        self.setWindowTitle(f"Versions — {project.name}")
        self.resize(900, 560)
        self.list = QListWidget()
        self.diff = QPlainTextEdit(readOnly=True)
        self.diff.setObjectName("plain")
        self.diff.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.diff.setLineWrapMode(QPlainTextEdit.NoWrap)
        split = QSplitter()
        split.addWidget(self.list)
        split.addWidget(self.diff)
        split.setSizes([260, 640])
        save = QPushButton("Save version…")
        save.clicked.connect(self._save)
        restore = QPushButton("Restore this version")
        restore.clicked.connect(self._restore)
        row = QHBoxLayout()
        row.addWidget(save)
        row.addStretch(1)
        row.addWidget(restore)
        lay = QVBoxLayout(self)
        lay.addWidget(split, 1)
        lay.addLayout(row)
        self.list.currentRowChanged.connect(self._show)
        self._load()

    def _load(self):
        self.list.clear()
        self.versions = history.list_versions(self.p)
        for v in self.versions:
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(v.created))
            it = QListWidgetItem(f"{v.label or 'Unnamed version'}\n{when} · {v.files} files")
            self.list.addItem(it)
        if not self.versions:
            self.diff.setPlainText("No saved versions yet. Use “Save version…” (Ctrl+Alt+S) to keep a snapshot of the sources.")
        else:
            self.list.setCurrentRow(0)

    def _show(self, row: int):
        if 0 <= row < len(self.versions):
            d = history.diff_version(self.p, self.versions[row])
            self.diff.setPlainText(d or "No differences from the current sources.")

    def _save(self):
        label, ok = QInputDialog.getText(self, "Save version", "Label (optional):")
        if ok:
            self.before_restore()
            history.save_version(self.p, label)
            self._load()

    def _restore(self):
        row = self.list.currentRow()
        if not (0 <= row < len(self.versions)):
            return
        v = self.versions[row]
        if (
            QMessageBox.question(
                self,
                "Restore",
                "Replace the current sources with this version?\nThe current state is saved as a version first, so you can undo this.",
            )
            != QMessageBox.Yes
        ):
            return
        self.before_restore()
        history.restore_version(self.p, v)
        self.restored = True
        self._load()


@dataclass
class PaletteEntry:
    title: str
    shortcut: str
    run: Callable[[], object]


class CommandPalette(QDialog):
    def __init__(self, entries: list[PaletteEntry], parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.entries = sorted(entries, key=lambda e: e.title.lower())
        self.resize(560, 420)
        self.query = QLineEdit(placeholderText="Type a command…")
        self.list = QListWidget()
        lay = QVBoxLayout(self)
        lay.addWidget(self.query)
        lay.addWidget(self.list)
        self.query.textChanged.connect(self._fill)
        self.query.returnPressed.connect(self._run)
        self.list.itemActivated.connect(lambda _: self._run())
        self.query.installEventFilter(self)
        self._fill("")

    def eventFilter(self, obj, ev):  # noqa: N802
        if obj is self.query and ev.type() == ev.Type.KeyPress and ev.key() in (Qt.Key_Down, Qt.Key_Up):
            r = self.list.currentRow() + (1 if ev.key() == Qt.Key_Down else -1)
            self.list.setCurrentRow(max(0, min(self.list.count() - 1, r)))
            return True
        return super().eventFilter(obj, ev)

    def _fill(self, q: str):
        self.list.clear()
        words = q.lower().split()
        for e in self.entries:
            if all(w in e.title.lower() for w in words):
                it = QListWidgetItem(f"{e.title}" + (f"    {e.shortcut}" if e.shortcut else ""))
                it.setData(Qt.UserRole, e)
                self.list.addItem(it)
        self.list.setCurrentRow(0)

    def _run(self):
        it = self.list.currentItem()
        if it:
            e: PaletteEntry = it.data(Qt.UserRole)
            self.accept()
            e.run()

    def showEvent(self, ev):  # noqa: N802
        super().showEvent(ev)
        if self.parent():
            pw = self.parent().window()
            g = pw.geometry()
            self.move(g.x() + (g.width() - self.width()) // 2, g.y() + 80)
        self.query.setFocus()
