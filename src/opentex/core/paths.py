"""Path helpers shared by the log parser, SyncTeX, and the project model.

Project paths are always POSIX-style and relative to the project root
("chapters/intro.tex"), whatever the host OS.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from opentex import APP_NAME


def normalize_path(p: str) -> str:
    """Collapse `./`, `..`, duplicate and back slashes. Leading `/` is dropped."""
    p = p.replace("\\", "/")
    out: list[str] = []
    for part in p.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if out and out[-1] != "..":
                out.pop()
            else:
                out.append("..")
            continue
        out.append(part)
    return "/".join(out)


def extname(p: str) -> str:
    """Extension without the dot, lower-cased ("" if none)."""
    base = p.replace("\\", "/").rsplit("/", 1)[-1]
    i = base.rfind(".")
    return base[i + 1 :].lower() if i > 0 else ""


def config_dir() -> Path:
    """Per-user configuration folder (settings, plugins)."""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / APP_NAME


def default_projects_dir() -> Path:
    """Where new projects go unless the user picks another folder."""
    docs = Path.home() / "Documents"
    return (docs if docs.is_dir() else Path.home()) / f"{APP_NAME} Projects"
