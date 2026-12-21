"""User settings, persisted as JSON in the per-user config folder."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .paths import config_dir, default_projects_dir


@dataclass
class Settings:
    projects_dir: str = field(default_factory=lambda: str(default_projects_dir()))
    recent_projects: list[str] = field(default_factory=list)
    # Colours: where they come from, and light or dark.
    #   theme_source: "desktop" (Noctalia's palette, else the system's),
    #   "opentex:<name>" (built in) or "community:<name>" (downloaded palette)
    theme_source: str = "opentex:OpenTeX"
    appearance: str = "dark"  # dark | light | system (ignored by "desktop": it follows the desktop)
    editor_font: str = ""
    editor_font_size: int = 13
    tab_width: int = 2
    word_wrap: bool = True
    show_line_numbers: bool = True
    auto_close_brackets: bool = True
    auto_compile: bool = True  # compile after saving
    auto_save_ms: int = 1500  # save this long after the last keystroke (0 = off)
    backend: str = "auto"  # default backend for projects that say "auto"
    pdf_zoom: float = 1.0
    scroll_link: bool = False  # the PDF and the source scroll together
    ai_provider: str = "openai-compatible"  # openai-compatible | anthropic
    ai_base_url: str = "http://localhost:11434/v1"
    ai_model: str = "llama3.1"
    disabled_plugins: list[str] = field(default_factory=list)
    window_geometry: str = ""
    window_state: str = ""

    @classmethod
    def path(cls) -> Path:
        return config_dir() / "settings.json"

    @classmethod
    def load(cls) -> "Settings":
        try:
            data = json.loads(cls.path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        if "theme" in data and "appearance" not in data:  # settings from 0.1
            data["appearance"] = data["theme"]
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})

    def save(self) -> None:
        p = self.path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")

    def add_recent(self, path: str) -> None:
        if path in self.recent_projects:
            self.recent_projects.remove(path)
        self.recent_projects.insert(0, path)
        del self.recent_projects[12:]
