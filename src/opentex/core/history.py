"""Saved versions: zip snapshots of a project's sources in `.opentex/history/`."""

from __future__ import annotations

import difflib
import json
import re
import shutil
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path

from . import textfile
from .project import IGNORED_DIRS, Project, is_text_file


@dataclass
class Version:
    id: str
    label: str
    created: float
    path: Path
    files: int


def _safe_label(label: str) -> str:
    return re.sub(r"[^\w .-]", "", label).strip()[:60]


def save_version(project: Project, label: str = "") -> Version:
    project.history_dir.mkdir(parents=True, exist_ok=True)
    created = time.time()
    while True:
        vid = time.strftime("%Y%m%d-%H%M%S", time.localtime(created)) + f"-{int(created * 1000) % 1000:03d}"
        path = project.history_dir / f"{vid}.zip"
        if not path.exists():
            break
        created += 0.001  # another one from the same moment: it must not be replaced
    files = project.files()
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in files:
            zf.write(project.root / rel, rel)
        zf.comment = json.dumps({"label": _safe_label(label), "created": created}).encode()
    return Version(vid, _safe_label(label), created, path, len(files))


def list_versions(project: Project) -> list[Version]:
    out = []
    if not project.history_dir.is_dir():
        return out
    for p in sorted(project.history_dir.glob("*.zip"), reverse=True):
        try:
            with zipfile.ZipFile(p) as zf:
                info = json.loads(zf.comment.decode() or "{}")
                n = len(zf.namelist())
        except (zipfile.BadZipFile, ValueError):
            continue
        out.append(Version(p.stem, info.get("label", ""), info.get("created", p.stat().st_mtime), p, n))
    return out


def version_text(version: Version, rel: str, project_encoding: str = "") -> str | None:
    with zipfile.ZipFile(version.path) as zf:
        try:
            return textfile.decode(zf.read(rel), project_encoding)
        except KeyError:
            return None


def diff_version(project: Project, version: Version) -> str:
    """Unified diff from the version to the current sources (text files only)."""
    with zipfile.ZipFile(version.path) as zf:
        old = set(zf.namelist())
        chunks = []
        for rel in sorted(old | set(project.files())):
            if not is_text_file(rel):
                continue
            a = textfile.decode(zf.read(rel), project.encoding()).splitlines(keepends=True) if rel in old else []
            b_path = project.root / rel
            b = textfile.read(b_path, project.encoding()).splitlines(keepends=True) if b_path.is_file() else []
            chunks.extend(difflib.unified_diff(a, b, f"{version.id}/{rel}", f"current/{rel}"))
    return "".join(chunks)


def restore_version(project: Project, version: Version) -> Version:
    """Replace the sources with a saved version. The current state is saved first and returned."""
    backup = save_version(project, f"Before restoring {version.id}")
    for rel in project.files():
        (project.root / rel).unlink()
    with zipfile.ZipFile(version.path) as zf:
        for name in zf.namelist():
            if name.startswith("/") or ".." in name.split("/"):
                continue
            dest = project.root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(name) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)
    # Drop folders left empty by the restore.
    for d in sorted((p for p in project.root.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        if not IGNORED_DIRS & set(d.relative_to(project.root).parts) and not any(d.iterdir()):
            d.rmdir()
    return backup
