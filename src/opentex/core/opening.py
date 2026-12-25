"""A single file that somebody opens with OpenTeX: which project it belongs to."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from .project import META_DIR, META_FILE, OTHER_FORMATS, SOURCE_SUFFIXES, Project, detect_engine, format_of, unique_dir


def home_of(file: Path) -> Path | None:
    """The project that `file` is in, if there is one already."""
    return next((d for d in file.resolve().parents if (d / META_DIR / META_FILE).is_file()), None)


def is_crowded(folder: Path, common: list[Path]) -> bool:
    """Downloads, the desktop, and the like (`common`), or a folder around them: not a project as a whole."""
    folder = folder.resolve()
    return any(folder == c or folder in c.parents for c in (c.resolve() for c in common))


def _lead(project: Project, name: str) -> None:
    """In a folder that was no project until now, the file that was opened is the main one, if it can be."""
    path = project.root / name
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix in OTHER_FORMATS or (path.suffix in SOURCE_SUFFIXES and re.search(r"\\(?:documentclass|starttext)\b", text)):
        project.meta.main = name
        project.meta.format = format_of(path)
        project.meta.engine = detect_engine(path) or project.meta.engine


def settle(file: Path) -> tuple[Path, str]:
    """The project's folder, and the file's path in it. Makes the folder a project if need be."""
    file = file.resolve()
    root = home_of(file)
    if root is None:
        project = Project(root := file.parent)
        _lead(project, file.name)
        project.save_meta()
    return root, file.relative_to(root).as_posix()


def copy_into_project(file: Path, projects_dir: str | Path) -> tuple[Path, str]:
    """A project of its own for a copy of `file`; the original stays as it is."""
    parent = Path(projects_dir)
    parent.mkdir(parents=True, exist_ok=True)
    root = unique_dir(parent, file.stem)
    root.mkdir()
    shutil.copy2(file, root / file.name)
    return settle(root / file.name)
