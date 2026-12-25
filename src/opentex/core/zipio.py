"""Overleaf-compatible `.zip` import and export, and other archives of a project."""

from __future__ import annotations

import re
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

from .paths import normalize_path
from .project import IGNORED_DIRS, Project, ProjectMeta, detect_engine, detect_main_file, format_of, unique_dir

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
    engine = detect_engine(root / main) or "pdflatex"
    proj.meta = ProjectMeta(name=name or zip_path.stem, main=main, engine=engine, format=format_of(root / main))
    proj.save_meta()
    return proj


def _to_pack(project: Project, dest: Path, include_pdf: bool) -> list[tuple[Path, str]]:
    out = [(project.root / rel, rel) for rel in project.files() if PurePosixPath(rel).parts[0] not in IGNORED_DIRS]
    pdf = project.pdf_path()
    if include_pdf and pdf.is_file() and pdf.name not in {rel for _, rel in out}:
        out.append((pdf, pdf.name))
    return [(p, rel) for p, rel in out if p.resolve() != dest.resolve()]  # an earlier archive in the project itself


def export_zip(project: Project, dest: str | Path, include_pdf: bool = False) -> Path:
    dest = Path(dest)
    files = _to_pack(project, dest, include_pdf)
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path, rel in files:
            zf.write(path, rel)
    return dest


# What a project can be packed into, and how `tarfile` calls the compression.
ARCHIVES = {"zip": "", "tar": "", "tar.gz": "gz", "tar.bz2": "bz2", "tar.xz": "xz"}


def archive_of(name: str) -> str:
    """The one of ARCHIVES that a file's name asks for, or ""."""
    name = name.lower()
    for short, long in ((".tgz", ".tar.gz"), (".tbz2", ".tar.bz2"), (".txz", ".tar.xz")):
        if name.endswith(short):
            name = name[: -len(short)] + long
    return next((k for k in ARCHIVES if name.endswith("." + k)), "")


def export_archive(project: Project, dest: str | Path, kind: str = "", include_pdf: bool = False) -> Path:
    """The project's files in one of ARCHIVES. A tar has them in a folder, as is the custom, and does not say whose they were."""
    dest = Path(dest)
    kind = kind or archive_of(dest.name) or "zip"
    if kind == "zip":
        return export_zip(project, dest, include_pdf)
    files = _to_pack(project, dest, include_pdf)
    folder = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", project.name).strip(" .") or "project"

    def nobody(info: tarfile.TarInfo) -> tarfile.TarInfo:
        info.uid = info.gid = 0
        info.uname = info.gname = ""
        return info

    with tarfile.open(str(dest), "w:" + ARCHIVES[kind], format=tarfile.PAX_FORMAT, dereference=True) as tar:
        for path, rel in files:
            tar.add(str(path), f"{folder}/{rel}", recursive=False, filter=nobody)
    return dest
