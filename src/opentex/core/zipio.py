"""Overleaf-compatible `.zip` import and export."""

from __future__ import annotations

import zipfile
from pathlib import Path, PurePosixPath

from .paths import normalize_path
from .project import IGNORED_DIRS, Project, ProjectMeta, detect_engine, detect_main_file, unique_dir

_JUNK = ("__MACOSX/", ".DS_Store", "Thumbs.db", "desktop.ini")


def _safe_members(zf: zipfile.ZipFile) -> list[tuple[zipfile.ZipInfo, str]]:
    out = []
    for info in zf.infolist():
        if info.is_dir():
            continue
        name = info.filename.replace("\\", "/")
        if any(j in name for j in _JUNK):
            continue
        norm = normalize_path(name)
        # Reject anything that would escape the project folder ("zip slip").
        if not norm or norm.startswith("..") or ":" in norm.split("/")[0]:
            continue
        out.append((info, norm))
    return out


def import_zip(zip_path: str | Path, parent: str | Path, name: str | None = None) -> Project:
    """Unpack an archive into a new project folder under `parent`.

    A single top-level folder shared by every entry is stripped, the main
    document and engine are detected.
    """
    zip_path = Path(zip_path)
    with zipfile.ZipFile(zip_path) as zf:
        members = _safe_members(zf)
        if not members:
            raise ValueError("The archive contains no files")
        tops = {PurePosixPath(n).parts[0] for _, n in members}
        strip = len(tops) == 1 and all("/" in n for _, n in members)
        root = unique_dir(Path(parent), name or zip_path.stem)
        root.mkdir(parents=True)
        for info, norm in members:
            rel = norm.split("/", 1)[1] if strip else norm
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(dest, "wb") as out:
                out.write(src.read())
    proj = Project(root)
    main = detect_main_file(root) or proj.meta.main
    proj.meta.format = {".typ": "typst", ".tm": "texmacs"}.get(Path(main).suffix, proj.meta.format)
    proj.meta = ProjectMeta(name=name or zip_path.stem, main=main, engine=detect_engine(root / main) or "pdflatex")
    proj.save_meta()
    return proj


def export_zip(project: Project, dest: str | Path, include_pdf: bool = False) -> Path:
    dest = Path(dest)
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in project.files():
            if PurePosixPath(rel).parts[0] in IGNORED_DIRS:
                continue
            zf.write(project.root / rel, rel)
        pdf = project.pdf_path()
        if include_pdf and pdf.is_file():
            zf.write(pdf, pdf.name)
    return dest
