"""OpenTeX's folder for the projects folder, in Finder, Explorer, and the file managers of Linux.

Only for the folder that OpenTeX made itself, only if it has no icon of its own, and only once: who takes it away again
has taken it away."""

from __future__ import annotations

import ctypes
import shutil
import subprocess
import sys
from ctypes import c_bool, c_long, c_ulong, c_void_p
from importlib import resources
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from ..core.paths import config_dir, default_projects_dir
from . import native

SIZE = {"darwin": 1024, "win32": 256}


def picture(size: int) -> QImage:
    """The drawing in the middle of a square, nearly as wide."""
    art = QSvgRenderer(str(resources.files("opentex") / "data" / "folder.svg"))
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    wide = size * 0.94
    high = wide * art.defaultSize().height() / art.defaultSize().width()
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    art.render(p, QRectF((size - wide) / 2, (size - high) / 2, wide, high))
    p.end()
    return img


def dress(settings) -> None:
    """Gives the projects folder its icon, unless it had one, or got one from here before."""
    folder = Path(settings.projects_dir)
    if settings.dressed == str(folder) or folder.name != default_projects_dir().name or not folder.is_dir():
        return
    if QGuiApplication.platformName() in ("offscreen", "minimal"):
        return
    try:
        {"darwin": _finder, "win32": _explorer}.get(sys.platform, _linux)(folder)
    except Exception:  # noqa: BLE001 - decoration: a folder without it is a folder, too
        pass
    settings.dressed = str(folder)
    settings.save()


def _saved(name: str, kind: str) -> Path:
    """A picture that stays where it is when OpenTeX is updated or moved."""
    path = config_dir() / name
    path.parent.mkdir(parents=True, exist_ok=True)
    picture(SIZE.get(sys.platform, 512)).save(str(path), kind)
    return path


def _finder(folder: Path) -> None:
    if (folder / "Icon\r").exists():
        return
    path = _saved("folder.icns", "ICNS")
    send, text = native._send, native._string
    image = send(send(native._class("NSImage"), "alloc"), "initWithContentsOfFile:", text(str(path)), types=(c_void_p,))
    if image:
        space = send(native._class("NSWorkspace"), "sharedWorkspace")
        send(space, "setIcon:forFile:options:", image, text(str(folder)), 0, types=(c_void_p, c_void_p, c_ulong), returns=c_bool)
        send(image, "release")
    path.unlink()  # Finder has made a copy


def _explorer(folder: Path) -> None:
    ini = folder / "desktop.ini"
    if ini.exists():
        return
    path = _saved("folder.ico", "ICO")
    ini.write_text(f"[.ShellClassInfo]\r\nIconResource={path},0\r\n", encoding="utf-16", newline="")
    attributes = ctypes.windll.kernel32.SetFileAttributesW
    attributes(str(ini), 0x2 | 0x4)  # hidden, system
    attributes(str(folder), 0x1)  # "read-only": for a folder, this has Explorer look at desktop.ini
    changed = ctypes.windll.shell32.SHChangeNotify
    changed.argtypes = [c_long, ctypes.c_uint, ctypes.c_wchar_p, c_void_p]
    changed(0x1000, 0x5, str(folder), None)  # SHCNE_UPDATEDIR, SHCNF_PATHW


def _linux(folder: Path) -> None:
    path = _saved("folder.png", "PNG")
    note = folder / ".directory"  # Dolphin
    if not note.exists():
        note.write_text(f"[Desktop Entry]\nIcon={path}\n", encoding="utf-8")
    if gio := shutil.which("gio"):  # Nautilus, Nemo, and Caja
        key = "metadata::custom-icon"
        known = subprocess.run([gio, "info", "-a", key, str(folder)], capture_output=True, text=True, timeout=5).stdout
        if key not in known:
            subprocess.run([gio, "set", str(folder), key, path.as_uri()], capture_output=True, timeout=5)
