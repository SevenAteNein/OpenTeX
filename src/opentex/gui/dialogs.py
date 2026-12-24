"""Settings, project settings, version history and the command palette."""

from __future__ import annotations

import html
import time
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QFont, QFontDatabase, QIcon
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
    QVBoxLayout,
    QWidget,
)

from opentex import APP_NAME, __version__
from opentex.ai import client as ai
from opentex.core import history, i18n, tinytex
from opentex.core import palettes as P
from opentex.core.compiler import BACKENDS, find_tools
from opentex.core.i18n import ntr, tr
from opentex.core.project import BIB_TOOLS, Project
from opentex.core.settings import Settings
from opentex.core.templates import ENGINES

from . import updates
from .motion import SmoothTabs
from .net import relay_host
from .texsetup import has_tex
from .theme import display_family, mono_family
from .updates import Updater
from .widgets import FadeLine, LogoLabel


def _swatch(pal, dark: bool) -> QIcon:
    """Four dots: surface, text, primary, secondary."""
    from PySide6.QtGui import QColor, QPainter, QPixmap

    pm = QPixmap(128, 32)
    pm.fill(Qt.transparent)
    pm.setDevicePixelRatio(2.0)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    if pal is None:
        cols = ["#888888", "#cccccc", "#555555", "#aaaaaa"]
    else:
        v = pal.variant(dark)
        cols = [v["surface"], v["on_surface"], v["primary"], v["secondary"]]
    for i, col in enumerate(cols):
        p.setBrush(QColor(col))
        p.setPen(QColor(0, 0, 0, 60))
        p.drawEllipse(2 + i * 15, 2, 12, 12)
    p.end()
    return QIcon(pm)


def _combo(values, current) -> QComboBox:
    c = QComboBox()
    for v in values:
        c.addItem(v, v)
    i = c.findData(current)
    c.setCurrentIndex(max(0, i))
    return c


class AboutDialog(QDialog):
    def __init__(self, colours, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("About {app_name}", app_name=APP_NAME))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(36, 28, 36, 22)
        lay.setSpacing(12)
        lay.addWidget(LogoLabel(colours.logo, 52), 0, Qt.AlignHCenter)
        link = "https://github.com/SevenAteNein/OpenTeX"
        texts = (
            (tr("Version {version}", version=__version__), "muted"),
            (tr("A local-first, free and open-source LaTeX studio for Linux, macOS and Windows."), ""),
            (tr("Licensed under the GNU Affero General Public License v3.0<br>by Anton-August Macklin"), ""),
            (tr("Repository accessible online at <a href='{link}'>{link}</a>", link=link), "repository"),
        )
        for text, name in texts:
            lab = QLabel(text)
            lab.setObjectName(name)
            lab.setOpenExternalLinks(True)
            if name:
                lab.setAlignment(Qt.AlignCenter)
            if name == "repository":
                lay.addSpacing(2)
                lay.addWidget(FadeLine(colours.muted))
                lay.addSpacing(2)
            lay.addWidget(lab)
        box = QDialogButtonBox(QDialogButtonBox.Ok)
        box.accepted.connect(self.accept)
        lay.addSpacing(4)
        lay.addWidget(box)
        self.setFixedWidth(self.sizeHint().width())


class PageTabs(SmoothTabs):
    """Tabs with a line below them that fades out towards its ends."""

    def __init__(self, colours=None):
        super().__init__()
        self.setObjectName("prefs")
        self.setDocumentMode(True)
        self.tabBar().setDrawBase(False)  # the style's own line, above
        self.line = FadeLine(colours.muted if colours else "#808080", self)

        self.tabBar().installEventFilter(self)

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        if obj is self.tabBar() and ev.type() in (QEvent.Resize, QEvent.Move):
            self.line.setGeometry(0, obj.geometry().bottom() + 1, self.width(), 1)
            self.line.raise_()
        return super().eventFilter(obj, ev)

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self.line.setFixedWidth(self.width())


class TextCheck(QWidget):
    """A checkbox whose text may take several lines."""

    def __init__(self, text: str, checked: bool):
        super().__init__()
        self.box = QCheckBox(checked=checked)
        self.box.setAccessibleName(text)
        self.label = QLabel(text)
        self.label.setWordWrap(True)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(self.box, 0, Qt.AlignTop)
        row.addWidget(self.label, 1)

    def isChecked(self) -> bool:  # noqa: N802
        return self.box.isChecked()

    def mouseReleaseEvent(self, ev):  # noqa: N802
        if self.isEnabled() and self.rect().contains(ev.position().toPoint()):
            self.box.toggle()


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, plugins: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Settings"))
        self.resize(560, 480)
        self.s = settings
        tabs = PageTabs(getattr(parent, "colors", None))

        # General
        g = QWidget()
        f = QFormLayout(g)
        self.projects_dir = QLineEdit(settings.projects_dir)
        browse = QPushButton(tr("Browse…"))
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.projects_dir, 1)
        row.addWidget(browse)
        f.addRow(tr("Projects folder"), row)
        self.language = QComboBox()
        self.language.addItem(tr("The system's"), "")
        for code, name in i18n.languages().items():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(max(0, self.language.findData(settings.language)))
        f.addRow(tr("Language"), self.language)
        if parent is not None and not getattr(parent, "can_reopen", lambda: True)():
            hint = QLabel(tr("Another language applies from the next start: something is still at work here."))
            hint.setObjectName("muted")
            hint.setWordWrap(True)
            f.addRow("", hint)
        self._add_updates(f, getattr(parent, "updates", None))
        tabs.addTab(g, tr("General"))

        # Appearance: light/dark and where the colours come from
        ap = QWidget()
        al = QVBoxLayout(ap)
        f2 = QFormLayout()
        self.appearance = _combo(["dark", "light", "system"], settings.appearance)
        for i, label in enumerate((tr("Dark"), tr("Light"), tr("Follow the system"))):
            self.appearance.setItemText(i, label)
        self.appearance.currentIndexChanged.connect(lambda _i: self._fill_palettes())
        f2.addRow(tr("Appearance"), self.appearance)
        self.animations = QCheckBox(tr("Animate changes between tabs and views"), checked=settings.animations)
        f2.addRow(tr("Motion"), self.animations)
        self.auto_display = QCheckBox(tr("ABC Arizona Flare if it is installed, else the system's"), checked=not settings.display_font)
        self.display = QFontComboBox()
        self.display.setCurrentFont(QFont(display_family()))
        self.display.setEnabled(bool(settings.display_font))
        self.auto_display.toggled.connect(self.display.setDisabled)
        f2.addRow(tr("Title font"), self.auto_display)
        f2.addRow("", self.display)
        al.addLayout(f2)
        head = QHBoxLayout()
        lab = QLabel(tr("COLOURS"))
        lab.setObjectName("sectionTitle")
        head.addWidget(lab)
        head.addStretch(1)
        self.palette_search = QLineEdit(placeholderText=tr("Filter palettes"))
        self.palette_search.setFixedWidth(200)
        self.palette_search.textChanged.connect(self._filter_palettes)
        head.addWidget(self.palette_search)
        al.addLayout(head)
        self.palettes = QListWidget()
        self.palettes.setIconSize(QSize(64, 16))
        al.addWidget(self.palettes, 1)
        row2 = QHBoxLayout()
        self.community_note = QLabel()
        self.community_note.setObjectName("muted")
        self.community_note.setWordWrap(True)
        row2.addWidget(self.community_note, 1)
        self.b_download = QPushButton(tr("Download community palettes"))
        self.b_download.clicked.connect(self._download_palettes)
        row2.addWidget(self.b_download)
        al.addLayout(row2)
        self._fill_palettes()
        tabs.addTab(ap, tr("Appearance"))

        # Editor
        e = QWidget()
        f = QFormLayout(e)
        self.auto_font = QCheckBox(tr("Monocraft if it is installed, else the system's"), checked=not settings.editor_font)
        self.font = QFontComboBox()
        self.font.setFontFilters(QFontComboBox.MonospacedFonts)
        self.font.setCurrentFont(QFont(settings.editor_font or mono_family()))
        self.font.setEnabled(bool(settings.editor_font))
        self.auto_font.toggled.connect(self.font.setDisabled)
        f.addRow(tr("Font"), self.auto_font)
        f.addRow("", self.font)
        self.size = QSpinBox(minimum=8, maximum=32, value=settings.editor_font_size)
        f.addRow(tr("Font size"), self.size)
        self.tabw = QSpinBox(minimum=1, maximum=8, value=settings.tab_width)
        f.addRow(tr("Indent width"), self.tabw)
        self.wrap = QCheckBox(tr("Wrap long lines"), checked=settings.word_wrap)
        self.autoclose = QCheckBox(tr("Auto-close brackets and $"), checked=settings.auto_close_brackets)
        f.addRow(self.wrap)
        f.addRow(self.autoclose)
        self.autosave = QSpinBox(minimum=0, maximum=60000, singleStep=250, value=settings.auto_save_ms, suffix=" ms")
        self.autosave.setSpecialValueText(tr("off"))
        f.addRow(tr("Auto-save after typing"), self.autosave)
        tabs.addTab(e, tr("Editor"))

        # Compiler
        c = QWidget()
        f = QFormLayout(c)
        self.autocompile = QCheckBox(tr("Compile after saving"), checked=settings.auto_compile)
        f.addRow(self.autocompile)
        self.backend = _combo(BACKENDS, settings.backend)
        f.addRow(tr("Default backend"), self.backend)
        self.fetch = QCheckBox(tr("With TinyTeX, fetch missing LaTeX packages from CTAN"), checked=settings.fetch_packages)
        f.addRow(self.fetch)
        if parent and hasattr(parent, "offer_tex") and not has_tex() and tinytex.available():
            setup = QPushButton(tr("Set Up TeX"))
            setup.setToolTip(tr("TinyTeX: a small TeX Live, only for your user account"))
            setup.clicked.connect(lambda: (self.accept(), parent.tex.start()))
            f.addRow(tr("No TeX was found"), setup)
        tools = find_tools()
        lines = "\n".join(f"{'✓' if p else '✗'}  {t:<10} {p or tr('not found')}" for t, p in tools.items())
        info = QPlainTextEdit(lines, readOnly=True)
        info.setObjectName("plain")
        info.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        f.addRow(QLabel(tr("Detected TeX tools")))
        f.addRow(info)
        tabs.addTab(c, tr("Compiler"))

        # AI
        a = QWidget()
        f = QFormLayout(a)
        self.provider = _combo(["openai-compatible", "anthropic"], settings.ai_provider)
        f.addRow(tr("Provider"), self.provider)
        self.base_url = QLineEdit(settings.ai_base_url)
        f.addRow(tr("Base URL"), self.base_url)
        self.model = QLineEdit(settings.ai_model)
        f.addRow(tr("Model"), self.model)
        self.key = QLineEdit(ai.get_key(settings.ai_provider))
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText(tr("Not needed for local models"))
        f.addRow(tr("API key"), self.key)
        hint = QLabel(
            tr(
                "Off until you use it. For a local model run Ollama and keep the default URL "
                "(http://localhost:11434/v1). Keys go to the OS keychain when the 'keyring' package is installed, "
                "otherwise they last for this session only."
            )
        )
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        f.addRow(hint)
        tabs.addTab(a, tr("AI"))

        # Co-working
        w = QWidget()
        f = QFormLayout(w)
        self.collab_name = QLineEdit(settings.collab_name, placeholderText=tr("Shown to the others, and on your comments"))
        self.collab_name.setMaxLength(40)
        f.addRow(tr("Your name"), self.collab_name)
        self.relay = QLineEdit(settings.collab_relay, placeholderText=tr("The public relays of iroh's makers"))
        f.addRow(tr("Relay"), self.relay)
        hint = QLabel(
            tr(
                "Sharing with anyone, anywhere uses iroh. A relay helps the two computers find each other and passes the "
                "traffic on where they cannot connect directly. It sees IP addresses and amounts of data, never your text. "
                "If you run a relay of your own, enter its https address."
            )
        )
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        f.addRow(hint)
        tabs.addTab(w, tr("Co-working"))

        # Plugins
        p = QWidget()
        pl = QVBoxLayout(p)
        self.plugins = QListWidget()
        for info in plugins:
            it = QListWidgetItem(
                f"{tr(info.name)}  ({tr(info.source)})"
                + (tr("\n  error: {error}", error=info.error) if info.error else f"\n  {tr(info.description)}")
            )
            it.setData(Qt.UserRole, info.id)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if info.id not in settings.disabled_plugins and not info.error else Qt.Unchecked)
            self.plugins.addItem(it)
        pl.addWidget(self.plugins)
        note = QLabel(tr("Changes to plugins apply after a restart. User plugins live in the 'plugins' folder of the config directory."))
        note.setWordWrap(True)
        note.setObjectName("muted")
        pl.addWidget(note)
        tabs.addTab(p, tr("Plugins"))

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        self.resize(max(560, tabs.tabBar().sizeHint().width() + 32), 480)  # all tabs, in any language
        lay.addWidget(bb)

    def _fill_palettes(self) -> None:
        self.palettes.clear()
        current = self.s.theme_source
        desk = P.load_desktop_palette()
        entries = [("desktop", tr("Desktop"), tr("Noctalia's current palette, live") if desk else tr("The system's light/dark mode and accent colour"),
                    desk[0] if desk else None)]  # fmt: skip
        entries += [(p.key, p.name, tr("Built in"), p) for p in P.BUILTIN]
        community = P.community_palettes()
        entries += [(p.key, p.name, tr("Community"), p) for p in community]
        for key, name, note, pal in entries:
            it = QListWidgetItem(f"{name}\n{note}")
            it.setData(Qt.UserRole, key)
            it.setIcon(_swatch(pal, self.appearance.currentData() != "light"))
            self.palettes.addItem(it)
            if key == current:
                self.palettes.setCurrentItem(it)
        if self.palettes.currentItem() is None:
            self.palettes.setCurrentRow(1)
        age = P.community_cache_age()
        if community and age is not None:
            days = int(age // 86400)
            when = tr("today") if days == 0 else ntr("{n} day ago", "{n} days ago", days)
            self.community_note.setText(
                tr(
                    "{community} community palettes, downloaded {when} from {source_url}.",
                    community=len(community),
                    when=when,
                    source_url=P.SOURCE_URL,
                )
            )
            self.b_download.setText(tr("Update"))
        else:
            self.community_note.setText(
                tr(
                    "Community palettes come from {source_url}. OpenTeX downloads them once when you ask, and keeps a copy.",
                    source_url=P.SOURCE_URL,
                )
            )
        self._filter_palettes(self.palette_search.text())

    def _filter_palettes(self, text: str) -> None:
        t = text.lower().strip()
        for i in range(self.palettes.count()):
            it = self.palettes.item(i)
            it.setHidden(bool(t) and t not in it.text().lower())

    def _download_palettes(self) -> None:
        from PySide6.QtWidgets import QApplication

        self.b_download.setEnabled(False)
        self.community_note.setText(tr("Downloading…"))
        QApplication.processEvents()
        try:
            P.download_community_palettes()
        except Exception as e:  # noqa: BLE001 - network, JSON
            QMessageBox.warning(self, tr("Community palettes"), tr("The download failed:\n{error}", error=e))
        self.b_download.setEnabled(True)
        self._fill_palettes()

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, tr("Projects folder"), self.projects_dir.text())
        if d:
            self.projects_dir.setText(d)

    def _add_updates(self, form: QFormLayout, updater: Updater | None) -> None:
        self.updater = updater
        self.check_updates = TextCheck(tr("Automatically check for updates when the app launches?"), self.s.check_updates)
        self.update_on_close = TextCheck(
            tr("Keep the app open for a short period of time after “closing” it to automatically install new updates?"), self.s.update_on_close
        )
        head = QLabel(tr("UPDATES"))
        head.setObjectName("sectionTitle")
        head.setContentsMargins(0, 14, 0, 2)
        form.addRow(head)
        form.addRow(self.check_updates)
        form.addRow(self.update_on_close)
        self.b_check = QPushButton(tr("Manually check for any new updates"))
        self.b_check.setAutoDefault(False)
        self.update_state = QLabel()
        self.update_state.setObjectName("muted")
        self.update_state.setWordWrap(True)
        self.update_state.linkActivated.connect(self._update_link)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self.b_check)
        row.addWidget(self.update_state, 1)
        form.addRow(row)
        if updater is None:
            self.b_check.setEnabled(False)
            return
        if not updater.way.alone:
            self.update_on_close.setEnabled(False)
            self.update_on_close.setToolTip(tr("This OpenTeX is updated with what installed it."))
        self.b_check.clicked.connect(updater.check)
        updater.changed.connect(self._show_update)
        self._show_update()

    def _show_update(self) -> None:
        up = self.updater
        self.b_check.setEnabled(not up.busy and up.state != updates.READY)
        text = html.escape(up.said).replace("\n", "<br>")
        if up.state == updates.AVAILABLE:
            text += " " + tr('<a href="now">Update now</a>')
        elif up.state == updates.READY:
            text = tr('ver.{version} is ready. <a href="restart">Restart now</a>', version=up.version)
        self.update_state.setText(text)

    def _update_link(self, link: str) -> None:
        if link == "now":
            self.updater.wanted_now(self)
        else:
            window = self.parent()
            ws = getattr(window, "workspace", None)
            self.reject()
            QTimer.singleShot(0, lambda: self.updater.restart(window, str(ws.project.root) if ws else ""))

    def apply(self) -> None:
        s = self.s
        s.check_updates = self.check_updates.isChecked()
        s.update_on_close = self.update_on_close.isChecked()
        s.projects_dir = self.projects_dir.text().strip() or s.projects_dir
        s.language = self.language.currentData()
        s.appearance = self.appearance.currentData()
        s.animations = self.animations.isChecked()
        it = self.palettes.currentItem()
        if it is not None:
            s.theme_source = it.data(Qt.UserRole)
        s.editor_font = "" if self.auto_font.isChecked() else self.font.currentFont().family()
        s.display_font = "" if self.auto_display.isChecked() else self.display.currentFont().family()
        s.editor_font_size = self.size.value()
        s.tab_width = self.tabw.value()
        s.word_wrap = self.wrap.isChecked()
        s.auto_close_brackets = self.autoclose.isChecked()
        s.auto_save_ms = self.autosave.value()
        s.auto_compile = self.autocompile.isChecked()
        s.fetch_packages = self.fetch.isChecked()
        s.backend = self.backend.currentData()
        s.collab_name = self.collab_name.text().strip()
        relay = self.relay.text().strip()
        if not relay or relay_host(relay):
            s.collab_relay = relay_host(relay) or ""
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
        self.setWindowTitle(tr("Project settings — {name}", name=project.name))
        f = QFormLayout()
        self.name = QLineEdit(project.meta.name)
        f.addRow(tr("Name"), self.name)
        self.main = _combo(project.tex_files() or [project.meta.main], project.meta.main)
        f.addRow(tr("Main document"), self.main)
        self.engine = _combo(ENGINES, project.meta.engine)
        f.addRow(tr("Engine"), self.engine)
        eff = project.effective_engine()
        if eff != project.meta.engine:
            n = QLabel(tr("The main file asks for {eff} with a % !TEX program comment; that wins.", eff=eff))
            n.setObjectName("muted")
            n.setWordWrap(True)
            f.addRow(n)
        self.bib = _combo(BIB_TOOLS, project.meta.bib_tool)
        f.addRow(tr("Bibliography"), self.bib)
        self.backend = _combo(BACKENDS, project.meta.backend)
        f.addRow(tr("Backend"), self.backend)
        n = QLabel(tr("Shell escape, R code and scripts are permitted in the popover under the sliders button."))
        n.setObjectName("muted")
        n.setWordWrap(True)
        f.addRow(n)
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
        self.p.save_meta()


class HistoryDialog(QDialog):
    def __init__(self, project: Project, before_restore: Callable[[], None], parent=None):
        super().__init__(parent)
        self.p = project
        self.before_restore = before_restore
        self.restored = False
        self.setWindowTitle(tr("Versions — {name}", name=project.name))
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
        save = QPushButton(tr("Save version…"))
        save.clicked.connect(self._save)
        restore = QPushButton(tr("Restore this version"))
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
            it = QListWidgetItem(tr("{label}\n{when} · {files} files", label=v.label or tr("Unnamed version"), when=when, files=v.files))
            self.list.addItem(it)
        if not self.versions:
            self.diff.setPlainText(tr("No saved versions yet. Use “Save version…” (Ctrl+Alt+S) to keep a snapshot of the sources."))
        else:
            self.list.setCurrentRow(0)

    def _show(self, row: int):
        if 0 <= row < len(self.versions):
            d = history.diff_version(self.p, self.versions[row])
            self.diff.setPlainText(d or tr("No differences from the current sources."))

    def _save(self):
        label, ok = QInputDialog.getText(self, tr("Save version"), tr("Label (optional):"))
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
                tr("Restore"),
                tr("Replace the current sources with this version?\nThe current state is saved as a version first, so you can undo this."),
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
        self.query = QLineEdit(placeholderText=tr("Type a command…"))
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
