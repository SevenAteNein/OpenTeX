"""User settings, persisted as JSON in the per-user config folder."""

from __future__ import annotations

import json
import secrets
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import textfile
from .paths import config_dir, default_projects_dir

LIVE = 1.5  # seconds: what one run may take for compiling while someone types


@dataclass
class Settings:
    projects_dir: str = field(default_factory=lambda: str(default_projects_dir()))
    autosaves_dir: str = ""  # copies of the open project; empty = "autosaves" in the projects folder
    autosave_minutes: int = 15  # how often such a copy is made (0 = never)
    autosaves_kept: int = 3  # per project
    language: str = ""  # of the interface: a code such as "de"; empty = the system's
    check_updates: bool = True  # when OpenTeX starts
    update_on_close: bool = False  # install a newer version after the window has closed
    update_flake: str = ""  # the folder of the flake that OpenTeX is part of (NixOS, nix-darwin, home-manager)
    welcomed: bool = True  # False only from the very first start on, until somebody has answered the welcome or opened a project
    recent_projects: list[str] = field(default_factory=list)
    # Colours: where they come from, and light or dark.
    #   theme_source: "desktop" (Noctalia's palette, else the system's),
    #   "opentex:<name>" (built in) or "community:<name>" (downloaded palette)
    theme_source: str = "opentex:OpenTeX"
    appearance: str = "dark"  # dark | light | system (ignored by "desktop": it follows the desktop)
    accent: str = ""  # "#rrggbb" in place of the palette's own accent
    version: int = 0  # 5 once the font settings of 0.10 have been applied
    # Fonts; empty = the ones OpenTeX prefers, if they are installed
    display_font: str = ""  # titles
    ui_font: str = ""  # buttons, lists, settings
    second_font: str = ""  # menus, the project options, the status of a compile
    mono_font: str = ""  # code and numbers in the interface
    editor_font: str = ""  # the text of a document; empty = mono_font
    editor_font_size: int = 13
    console_font_size: float = 0  # of the output and the raw log; 0 = as the interface
    tab_width: int = 2
    word_wrap: bool = True
    animations: bool = True
    scroll_shadows: bool = True  # where the source and the PDF go on above and below
    show_line_numbers: bool = True
    auto_close_brackets: bool = True
    auto_compile: bool = True  # compile by itself after edits
    live_compile: bool = False  # and while typing, where one run of TeX is quick enough
    auto_save_ms: int = 1500  # save this long after the last keystroke (0 = off)
    backend: str = "auto"  # default backend for projects that say "auto"
    tex_declined: bool = False  # no TeX, and no wish to be asked at every start
    fetch_packages: bool = True  # with TinyTeX: get missing LaTeX packages from CTAN
    pdf_zoom: float = 1.0
    scroll_link: bool = False  # the PDF and the source scroll together
    live_position: bool = False  # the PDF shows where the cursor is, all the time
    ai_provider: str = "openai-compatible"  # openai-compatible | anthropic
    ai_base_url: str = "http://localhost:11434/v1"
    ai_model: str = "llama3.1"
    ai_active: bool = False  # its symbol is beside every issue; asking it once is enough to turn this on
    ai_dialogue: bool = True  # answers are written into core.dialogue.FILE in the project
    mcp_server: bool = False  # AI programs on this computer can ask about the open project
    mcp_writes: bool = False  # and change its files
    mcp_token: str = ""  # the secret in its address
    disabled_plugins: list[str] = field(default_factory=list)
    # What each project folder may do on this machine: "shell", "scripts", and the languages in
    # compiler.CODE.
    # Kept here and not in the project, so a downloaded project cannot grant itself anything.
    permits: dict[str, list[str]] = field(default_factory=dict)
    # The Macros menu, beyond what it has by itself: name, before, after, shortcut.
    macros: list[dict] = field(default_factory=list)
    formulas: list[dict] = field(default_factory=list)  # saved for later in the formula editor: code, dialect, time; the last one first
    collab_name: str = ""  # shown to the people you co-work with
    person: str = ""  # a random id by which the others' computers know whose changes are whose
    collab_relay: str = ""  # an iroh relay of one's own; empty = the public ones
    dressed: str = ""  # the projects folder that got OpenTeX's icon
    window_geometry: str = ""
    window_state: str = ""

    @classmethod
    def path(cls) -> Path:
        return config_dir() / "settings.json"

    @classmethod
    def load(cls) -> "Settings":
        try:
            data = json.loads(cls.path().read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls(welcomed=cls._used_before())
        except (OSError, ValueError):
            return cls()
        if "theme" in data and "appearance" not in data:  # settings from 0.1
            data["appearance"] = data["theme"]
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})

    @staticmethod
    def _used_before() -> bool:
        """Every OpenTeX before has written its settings when it was closed, so an update is not a first start. If they are
        missing, they may also have been deleted: then something else is left of it."""
        return any((config_dir() / name).exists() for name in ("attendance.json", "sessions.json", "templates", "palettes"))

    def save(self) -> None:
        p = self.path()
        p.parent.mkdir(parents=True, exist_ok=True)
        textfile.whole(p, json.dumps(asdict(self), indent=2) + "\n")

    def who(self) -> str:
        if not self.person:
            self.person = secrets.token_hex(8)
            self.save()
        return self.person

    def permitted(self, root: str | Path) -> set[str]:
        return set(self.permits.get(str(root), ()))

    def permit(self, root: str | Path, what: str, on: bool) -> None:
        now = self.permitted(root)
        now = now | {what} if on else now - {what}
        if now:
            self.permits[str(root)] = sorted(now)
        else:
            self.permits.pop(str(root), None)

    def add_recent(self, path: str) -> None:
        if path in self.recent_projects:
            self.recent_projects.remove(path)
        self.recent_projects.insert(0, path)
        del self.recent_projects[12:]
