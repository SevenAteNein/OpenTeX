"""The Pandoc that the ready-made apps bring along, for those who have none: one compressed program, unpacked when it is first needed."""

from __future__ import annotations

import contextlib
import hashlib
import lzma
import os
import shutil
import sys
import threading
from pathlib import Path

from .paths import config_dir

VERSION = "3.9.0.2"
BUNDLE = "pandoc.xz"  # packaging/pandoc.py makes it
_lock = threading.Lock()


def bundle() -> Path | None:
    f = Path(os.environ.get("OPENTEX_PANDOC") or Path(getattr(sys, "_MEIPASS", "") or os.devnull) / BUNDLE)
    return f if f.is_file() else None


def _place() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or config_dir()) / "OpenTeX" if sys.platform == "win32" else config_dir()
    return base / "programs" / f"pandoc-{VERSION}" / ("pandoc.exe" if sys.platform == "win32" else "pandoc")


def own() -> str | None:
    """Where it is, after it was unpacked"""
    to = _place()
    if to.is_file():
        return str(to)
    source = bundle()
    if source is None:
        return None
    with _lock:
        if to.is_file():
            return str(to)
        part = to.with_name(f"{to.name}.{os.getpid()}")
        try:
            to.parent.mkdir(parents=True, exist_ok=True)
            with lzma.open(source) as packed, part.open("wb") as out:
                shutil.copyfileobj(packed, out, 1 << 20)
            part.chmod(0o755)
            os.replace(part, to)
        except (OSError, lzma.LZMAError, EOFError):
            with contextlib.suppress(OSError):
                part.unlink()
            return None
    for old in to.parent.parent.glob("pandoc-*"):  # of an earlier OpenTeX
        if old != to.parent:
            shutil.rmtree(old, ignore_errors=True)
    return str(to)


def digest(path: Path) -> str:
    found = hashlib.sha256()
    with path.open("rb") as f:
        while data := f.read(1 << 20):
            found.update(data)
    return found.hexdigest()
