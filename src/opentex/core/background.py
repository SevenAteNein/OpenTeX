"""TeXmacs without an icon in macOS' Dock.

OpenTeX runs TeXmacs without a window, but its Mac version still registers as
an app like any other. macOS reads from the bundle whether it is one, so
OpenTeX starts it from a bundle of its own: links to the installed TeXmacs, and
its Info.plist with "this is an agent" added. The installation is not touched.
"""

from __future__ import annotations

import os
import plistlib
import shutil
import sys
import tempfile
from pathlib import Path


def _place() -> Path:
    return Path.home() / "Library" / "Caches" / "OpenTeX" / "TeXmacs.app"


def _same(ours: Path, plist: bytes, links: dict[str, Path]) -> bool:
    try:
        return (ours / "Contents/Info.plist").read_bytes() == plist and all(
            (ours / "Contents" / name).readlink() == target for name, target in links.items()
        )
    except OSError:
        return False


def without_dock_icon(exe: str, place: Path | None = None) -> str:
    """The program to start in place of `exe`; `exe` itself where there is nothing to do."""
    if sys.platform != "darwin":
        return exe
    real = Path(exe).resolve()
    contents = real.parent.parent
    if real.parent.name != "MacOS" or contents.name != "Contents":
        return exe  # not in a bundle, or started by a script
    place = place or _place()
    try:
        info = plistlib.loads((contents / "Info.plist").read_bytes())
        if info.get("LSUIElement") or info.get("LSBackgroundOnly"):
            return exe
        plist = plistlib.dumps({**info, "LSUIElement": True})
        links = {p.name: p for p in contents.iterdir() if p.name not in ("Info.plist", "MacOS", "_CodeSignature")}
        links[f"MacOS/{real.name}"] = real
        if not _same(place, plist, links):
            place.parent.mkdir(parents=True, exist_ok=True)
            fresh = Path(tempfile.mkdtemp(dir=place.parent))
            try:
                (fresh / "Contents" / "MacOS").mkdir(parents=True)
                (fresh / "Contents" / "Info.plist").write_bytes(plist)
                for name, target in links.items():
                    (fresh / "Contents" / name).symlink_to(target)
                if place.exists():
                    os.rename(place, fresh / "old")
                os.rename(fresh / "Contents", _made(place) / "Contents")
            finally:
                shutil.rmtree(fresh, ignore_errors=True)
        return str(place / "Contents" / "MacOS" / real.name)
    except (OSError, ValueError, plistlib.InvalidFileException):
        return exe  # an icon in the Dock is better than no TeXmacs


def _made(place: Path) -> Path:
    place.mkdir(exist_ok=True)
    return place
