"""The desktop launcher (Linux and BSD): name, icon, and command for menus and docks.

Wayland docks match a window to its launcher through the window's app ID,
which OpenTeX sets to ``opentex`` (``QGuiApplication.setDesktopFileName``).
A launcher called ``opentex.desktop`` then gives the window its name and
icon, and pinning it to a dock starts OpenTeX normally.

Packages (the Nix package, distribution packages) install that launcher
system-wide. Installed with pip or pipx there is none, so OpenTeX writes one
for the user on first start (``ensure_desktop_entry``), or on request with
``opentex install-desktop-entry``.
"""

from __future__ import annotations

import os
import shutil
import sys
from importlib import resources
from pathlib import Path

DESKTOP_ID = "opentex"  # the app ID, and the launcher's file name without .desktop


def _data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def _data_dirs() -> list[Path]:
    dirs = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    return [Path(d) for d in dirs.split(os.pathsep) if d]


def existing_entry() -> Path | None:
    """An opentex.desktop that menus and docks already see, if any."""
    for d in [_data_home(), *_data_dirs()]:
        f = d / "applications" / f"{DESKTOP_ID}.desktop"
        if f.is_file():
            return f
    return None


def launch_command() -> str:
    """The command a launcher should run."""
    exe = shutil.which("opentex")
    if exe:
        return f'"{exe}"' if " " in exe else exe
    py = sys.executable
    return f'"{py}" -m opentex' if " " in py else f"{py} -m opentex"


def entry_text(exec_cmd: str) -> str:
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=OpenTeX\n"
        "GenericName=LaTeX editor\n"
        "Comment=Write and compile LaTeX on your own machine\n"
        f"Exec={exec_cmd} %f\n"
        f"Icon={DESKTOP_ID}\n"
        "Terminal=false\n"
        "Categories=Office;Publishing;TextEditor;Qt;\n"
        "MimeType=text/x-tex;application/x-tex;\n"
        "StartupWMClass=OpenTeX\n"
        "StartupNotify=true\n"
    )


def install_desktop_entry(force: bool = False) -> Path:
    """Write the launcher and the icon to the user's data folder. Returns the launcher's path."""
    apps = _data_home() / "applications"
    icons = _data_home() / "icons" / "hicolor" / "scalable" / "apps"
    apps.mkdir(parents=True, exist_ok=True)
    icons.mkdir(parents=True, exist_ok=True)
    icon = resources.files("opentex") / "data" / "icon.svg"
    (icons / f"{DESKTOP_ID}.svg").write_bytes(icon.read_bytes())
    f = apps / f"{DESKTOP_ID}.desktop"
    if force or not f.exists():
        f.write_text(entry_text(launch_command()), encoding="utf-8")
    return f


def colour_icon(svg: bytes) -> None:
    """The launcher's icon in other colours, if it is the one that OpenTeX put in the user's folder. Never raises."""
    f = _data_home() / "icons" / "hicolor" / "scalable" / "apps" / f"{DESKTOP_ID}.svg"
    try:
        if sys.platform not in ("darwin", "win32") and f.is_file() and not f.is_symlink() and f.read_bytes() != svg:
            f.write_bytes(svg)
    except OSError:
        pass


def ensure_desktop_entry() -> Path | None:
    """On Linux/BSD, install the launcher once if nothing provides one. Never raises."""
    if sys.platform in ("darwin", "win32") or os.environ.get("OPENTEX_NO_DESKTOP_ENTRY"):
        return None
    try:
        return existing_entry() or install_desktop_entry()
    except OSError:
        return None
