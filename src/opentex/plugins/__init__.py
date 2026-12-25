"""OpenTeX plugin API.

A plugin is a Python module with a ``PLUGIN`` dict (``id``, ``name``,
``description``) and an ``activate(api)`` function. OpenTeX finds plugins in
three places:

1. built-in plugins (``opentex.plugins.builtin``),
2. installed packages that declare an ``opentex.plugins`` entry point,
3. ``*.py`` files in the ``plugins`` folder of the config directory.

``activate`` receives a :class:`PluginAPI` and registers contributions:
commands (palette + optional shortcut), dock panels, status-bar items,
templates, and event handlers. Plugins run with the app's permissions, so only
install plugins you trust.
"""

from __future__ import annotations

import importlib
import importlib.util
import sys
import traceback
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from types import ModuleType
from typing import Any, Callable

from opentex.core.i18n import N
from opentex.core.paths import config_dir
from opentex.core.templates import Template, register_template

BUILTIN = ("opentex.plugins.builtin.wordcount", "opentex.plugins.builtin.symbols")
EVENTS = ("project-opened", "project-closed", "saved", "compiled")


@dataclass
class Command:
    id: str
    title: str
    callback: Callable[[], Any]
    shortcut: str | None = None
    plugin: str = ""


@dataclass
class Panel:
    id: str
    title: str
    factory: Callable[[Any], Any]  # factory(parent) -> QWidget
    area: str = "right"  # left | right | bottom
    plugin: str = ""


@dataclass
class StatusItem:
    id: str
    compute: Callable[[Any], str]  # compute(workspace) -> text
    plugin: str = ""


@dataclass
class PluginInfo:
    id: str
    name: str
    description: str
    source: str
    module: ModuleType | None = None
    error: str | None = None
    enabled: bool = True


@dataclass
class Registry:
    commands: dict[str, Command] = field(default_factory=dict)
    panels: dict[str, Panel] = field(default_factory=dict)
    status_items: dict[str, StatusItem] = field(default_factory=dict)
    handlers: dict[str, list[Callable]] = field(default_factory=lambda: {e: [] for e in EVENTS})
    plugins: list[PluginInfo] = field(default_factory=list)

    def emit(self, event: str, *args) -> None:
        for h in list(self.handlers.get(event, [])):
            try:
                h(*args)
            except Exception:  # noqa: BLE001 - a broken plugin must not break the app
                traceback.print_exc()


class PluginAPI:
    """What a plugin's ``activate(api)`` receives."""

    def __init__(self, registry: Registry, plugin_id: str, host: Any = None):
        self._r = registry
        self._id = plugin_id
        self.host = host  # the main window; use the helpers below instead where possible

    # contributions
    def add_command(self, id: str, title: str, callback: Callable[[], Any], shortcut: str | None = None) -> None:
        self._r.commands[id] = Command(id, title, callback, shortcut, self._id)

    def add_panel(self, id: str, title: str, factory: Callable[[Any], Any], area: str = "right") -> None:
        self._r.panels[id] = Panel(id, title, factory, area, self._id)

    def add_status_item(self, id: str, compute: Callable[[Any], str]) -> None:
        self._r.status_items[id] = StatusItem(id, compute, self._id)

    def add_template(self, template: Template) -> None:
        register_template(template)

    def on(self, event: str, handler: Callable) -> None:
        if event not in EVENTS:
            raise ValueError(f"Unknown event {event!r}; one of {EVENTS}")
        self._r.handlers[event].append(handler)

    # helpers for the open document
    @property
    def workspace(self):
        return getattr(self.host, "workspace", None)

    def insert_text(self, text: str) -> None:
        ws = self.workspace
        if ws and ws.current_editor():
            ws.current_editor().insert_snippet(text)

    def selected_text(self) -> str:
        ws = self.workspace
        ed = ws.current_editor() if ws else None
        return ed.textCursor().selectedText().replace("\u2029", "\n") if ed else ""

    def current_text(self) -> str:
        ws = self.workspace
        ed = ws.current_editor() if ws else None
        return ed.toPlainText() if ed else ""

    def show_message(self, text: str, ms: int = 4000) -> None:
        if self.host is not None:
            self.host.statusBar().showMessage(text, ms)


def _load_module(spec: str) -> ModuleType:
    if spec.endswith(".py"):
        name = "opentex_user_plugin_" + spec.rsplit("/", 1)[-1][:-3].replace("-", "_")
        s = importlib.util.spec_from_file_location(name, spec)
        if s is None or s.loader is None:
            raise ImportError(spec)
        mod = importlib.util.module_from_spec(s)
        sys.modules[name] = mod
        s.loader.exec_module(mod)
        return mod
    return importlib.import_module(spec)


def discover() -> list[tuple[str, str]]:
    """[(source, spec)] for every plugin OpenTeX can find."""
    found = [(N("built-in"), m) for m in BUILTIN]
    try:
        for ep in entry_points(group="opentex.plugins"):
            found.append(("package", ep.value.split(":")[0]))
    except Exception:  # noqa: BLE001
        pass
    user = config_dir() / "plugins"
    if user.is_dir():
        found += [("user", str(p)) for p in sorted(user.glob("*.py"))]
    return found


def load_plugins(registry: Registry, host: Any = None, disabled: list[str] | tuple = ()) -> Registry:
    for source, spec in discover():
        try:
            mod = _load_module(spec)
            meta = getattr(mod, "PLUGIN", {}) or {}
            pid = meta.get("id", spec)
            info = PluginInfo(pid, meta.get("name", pid), meta.get("description", ""), source, mod)
            if pid in disabled:
                info.enabled = False
            else:
                mod.activate(PluginAPI(registry, pid, host))
        except Exception as e:  # noqa: BLE001
            info = PluginInfo(spec, spec, "", source, None, f"{type(e).__name__}: {e}", False)
            traceback.print_exc()
        registry.plugins.append(info)
    return registry
