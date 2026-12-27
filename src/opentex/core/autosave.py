"""Copies of the open project, made every few minutes: zip files in the autosaves folder, one folder per project.

A copy is only made if something changed since the last one, so the few that are kept are different from each other.
*Import .zip* opens one as a project of its own."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import zipfile
from pathlib import Path

from . import cloud
from .project import Project
from .settings import Settings

_OURS = re.compile(r" \d{4}-\d\d-\d\d \d\d\.\d\d\.\d\d\.zip$")


def folder(settings: Settings) -> Path:
    return Path(settings.autosaves_dir) if settings.autosaves_dir else Path(settings.projects_dir) / "autosaves"


def place(root: Path, settings: Settings) -> Path:
    """Where the copies of the project in `root` are. Projects from elsewhere may have the same name."""
    name = root.name or "project"
    if root.parent != Path(settings.projects_dir).resolve():
        name += f" ({hashlib.sha256(str(root).encode()).hexdigest()[:6]})"
    return folder(settings) / name


def copies(where: Path) -> list[Path]:
    """The newest first. Nothing else that is in the folder counts, and so nothing else is ever deleted."""
    found = [p for p in where.glob("*.zip") if _OURS.search(p.name)] if where.is_dir() else []
    return sorted(found, key=lambda p: (p.stat().st_mtime_ns, p.name), reverse=True)


def _mark(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as zf:
            return str(json.loads(zf.comment.decode() or "{}").get("mark", ""))
    except (OSError, ValueError, AttributeError, zipfile.BadZipFile):
        return ""


def make(project: Project, settings: Settings, texts: dict[str, str] | None = None) -> Path | None:
    """Copy the sources. `texts`: what is in the editor and not saved yet. None if nothing changed."""
    texts = texts or {}
    where, base = place(project.root, settings), folder(settings).resolve()
    names = [f for f in project.files() if base not in (project.root / f).resolve().parents]
    whole = hashlib.sha256()

    def content(name: str) -> bytes | None:
        if name not in texts and cloud.away(project.root / name):  # there is a copy elsewhere, and all of them would have to come
            return None
        try:
            return texts[name].encode("utf-8") if name in texts else (project.root / name).read_bytes()
        except OSError:  # gone meanwhile
            return None

    for name in names:
        data = content(name)
        if data is not None:
            whole.update(f"{name}\0{len(data)}\0".encode())
            whole.update(hashlib.sha256(data).digest())
    mark, old = whole.hexdigest(), copies(where)
    if not names or (old and _mark(old[0]) == mark):
        return None
    where.mkdir(parents=True, exist_ok=True)
    for left in where.glob("*.zip.part"):  # from one that was cut off
        left.unlink(missing_ok=True)
    path = where / f"{project.root.name} {time.strftime('%Y-%m-%d %H.%M.%S')}.zip"
    part = path.with_name(path.name + ".part")
    with zipfile.ZipFile(part, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in names:
            data = content(name)
            if data is not None:
                zf.writestr(name, data)
        zf.comment = json.dumps({"mark": mark}).encode()
    os.replace(part, path)
    for gone in copies(where)[max(1, settings.autosaves_kept) :]:
        gone.unlink(missing_ok=True)
    return path
