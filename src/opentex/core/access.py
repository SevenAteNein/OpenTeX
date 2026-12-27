"""Whether OpenTeX may work in a folder: macOS guards some of them, and some drives can only be read."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from .project import IGNORED_DIRS, unique_dir

LARGEST = 500_000_000  # bytes; more than this is no folder to copy while somebody waits
SETTINGS = "x-apple.systempreferences:com.apple.preference.security?Privacy_FilesAndFolders"  # macOS: Files & Folders


def trouble(folder: Path) -> tuple[str, OSError] | None:
    """"closed": it cannot be read; "fixed": it cannot be changed; None: all is well. On macOS, trying makes the system ask."""
    try:
        with os.scandir(folder) as entries:
            next(entries, None)
    except (FileNotFoundError, NotADirectoryError):
        return None  # no question of permission: opening it says so
    except OSError as e:
        return "closed", e
    try:
        with tempfile.TemporaryFile(prefix=".opentex-", dir=folder):
            pass
    except OSError as e:
        return "fixed", e
    return None


def size(folder: Path) -> int:
    total = 0
    for at, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]
        for name in files:
            try:
                total += os.lstat(os.path.join(at, name)).st_size
            except OSError:
                pass
        if total > LARGEST:
            break
    return total


def copy(folder: Path, projects: Path) -> Path:
    """The folder as a new one among the projects, where it can be changed"""
    projects.mkdir(parents=True, exist_ok=True)
    to = unique_dir(projects, folder.name or "Untitled")
    skip = shutil.ignore_patterns(*IGNORED_DIRS)
    try:
        shutil.copytree(folder, to, ignore=skip, copy_function=shutil.copyfile, ignore_dangling_symlinks=True)  # not that nobody may write
    except (OSError, shutil.Error):
        shutil.rmtree(to, ignore_errors=True)
        raise
    for at, dirs, _files in os.walk(to):  # a read-only drive's folders are read-only as well
        for name in ("", *dirs):
            os.chmod(os.path.join(at, name), 0o755)
    return to
