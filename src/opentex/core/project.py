"""Projects are plain folders on disk.

A project folder holds the LaTeX sources as ordinary files, plus a hidden
`.opentex/` folder with `project.json` (name, main file, engine, …), the build
output and saved versions. Any folder of `.tex` files can be opened; the
metadata is created on first open.
"""

from __future__ import annotations

import json
import re
import shutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .latex import parse_magic_comments
from .templates import ENGINES, Template, get_template, write_template

META_DIR = ".opentex"
META_FILE = "project.json"
TEXT_EXTENSIONS = {
    "tex",
    "ltx",
    "latex",
    "sty",
    "cls",
    "bib",
    "bst",
    "bbx",
    "cbx",
    "dtx",
    "ins",
    "def",
    "cfg",
    "clo",
    "txt",
    "md",
    "csv",
    "tsv",
    "dat",
    "tikz",
    "pgf",
    "lua",
    "py",
    "json",
    "yaml",
    "yml",
    "toml",
    "xml",
    "svg",
    "gitignore",
    "latexmkrc",
    "lco",
    "fd",
    "ist",
    "gst",
    "asy",
    "R",
    "m",
    "sh",
    "bat",
}
IGNORED_DIRS = {META_DIR, ".git", "__pycache__", "_minted", "node_modules"}
BIB_TOOLS = ("auto", "bibtex", "biber", "none")


@dataclass
class ProjectMeta:
    name: str
    main: str = "main.tex"
    engine: str = "pdflatex"
    bib_tool: str = "auto"
    backend: str = "auto"  # auto | latexmk | tectonic | engine
    shell_escape: bool = False
    tags: list[str] = field(default_factory=list)
    template: str | None = None
    created: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)

    @classmethod
    def from_dict(cls, d: dict) -> "ProjectMeta":
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known)


def is_text_file(path: str | Path) -> bool:
    name = Path(path).name
    ext = name.rsplit(".", 1)[-1] if "." in name else name
    return ext in TEXT_EXTENSIONS or ext.lower() in TEXT_EXTENSIONS


def slugify(name: str) -> str:
    s = re.sub(r"[^\w\s.-]", "", name, flags=re.UNICODE).strip()
    return re.sub(r"\s+", " ", s) or "Untitled"


class Project:
    """A LaTeX project folder."""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise FileNotFoundError(f"Not a folder: {self.root}")
        self.meta = self._load_meta()

    # ── metadata ──

    @property
    def meta_dir(self) -> Path:
        return self.root / META_DIR

    @property
    def build_dir(self) -> Path:
        return self.meta_dir / "build"

    @property
    def history_dir(self) -> Path:
        return self.meta_dir / "history"

    def _load_meta(self) -> ProjectMeta:
        f = self.meta_dir / META_FILE
        if f.is_file():
            try:
                return ProjectMeta.from_dict(json.loads(f.read_text(encoding="utf-8")))
            except (ValueError, TypeError):
                pass
        meta = ProjectMeta(name=self.root.name)
        main = detect_main_file(self.root)
        if main:
            meta.main = main
            meta.engine = detect_engine(self.root / main) or meta.engine
        return meta

    def save_meta(self) -> None:
        self.meta.updated = time.time()
        self.meta_dir.mkdir(exist_ok=True)
        (self.meta_dir / META_FILE).write_text(json.dumps(asdict(self.meta), indent=2) + "\n", encoding="utf-8")
        gi = self.meta_dir / ".gitignore"
        if not gi.exists():
            gi.write_text("build/\nhistory/\n", encoding="utf-8")

    @property
    def name(self) -> str:
        return self.meta.name

    @property
    def main_path(self) -> Path:
        return self.root / self.meta.main

    # ── files ──

    def files(self) -> list[str]:
        """All project files as POSIX paths relative to the root, sorted."""
        out = []
        for p in self.root.rglob("*"):
            rel = p.relative_to(self.root)
            if any(part in IGNORED_DIRS for part in rel.parts) or not p.is_file():
                continue
            out.append(rel.as_posix())
        return sorted(out)

    def tex_files(self) -> list[str]:
        return [f for f in self.files() if f.lower().endswith(".tex")]

    def read_text(self, rel: str) -> str:
        return (self.root / rel).read_text(encoding="utf-8", errors="replace")

    def write_text(self, rel: str, content: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8", newline="")

    def effective_engine(self) -> str:
        """`% !TEX program = …` in the main file wins over the project setting."""
        try:
            magic = parse_magic_comments(self.read_text(self.meta.main)[:4000])
        except OSError:
            magic = {}
        prog = magic.get("program", "").strip().lower()
        return prog if prog in ENGINES else self.meta.engine

    def pdf_path(self) -> Path:
        return self.build_dir / (Path(self.meta.main).stem + ".pdf")

    def synctex_path(self) -> Path:
        return self.build_dir / (Path(self.meta.main).stem + ".synctex.gz")

    def clean_build(self) -> None:
        shutil.rmtree(self.build_dir, ignore_errors=True)


# ── creation and discovery ──

_DOCCLASS = re.compile(r"^[^%\n]*\\documentclass", re.M)


def detect_main_file(root: Path) -> str | None:
    """Pick the root document: main.tex, then any file with \\documentclass (shallowest first)."""
    cands = []
    for p in root.rglob("*.tex"):
        rel = p.relative_to(root)
        if any(part in IGNORED_DIRS for part in rel.parts):
            continue
        try:
            head = p.read_text(encoding="utf-8", errors="replace")[:20000]
        except OSError:
            continue
        if _DOCCLASS.search(head):
            score = (0 if p.name.lower() in ("main.tex", "paper.tex", "thesis.tex", "document.tex") else 1, len(rel.parts), rel.as_posix())
            cands.append((score, rel.as_posix()))
    return min(cands)[1] if cands else None


def detect_engine(main: Path) -> str | None:
    try:
        text = main.read_text(encoding="utf-8", errors="replace")[:20000]
    except OSError:
        return None
    prog = parse_magic_comments(text).get("program", "").lower()
    if prog in ENGINES:
        return prog
    if re.search(r"\\usepackage(?:\[[^\]]*\])?\{[^}]*\b(?:fontspec|unicode-math|polyglossia|xeCJK)\b", text):
        return "xelatex"
    if re.search(r"\\usepackage(?:\[[^\]]*\])?\{[^}]*\bluacode|\\directlua", text):
        return "lualatex"
    return None


def unique_dir(parent: Path, name: str) -> Path:
    base = slugify(name)
    p = parent / base
    i = 2
    while p.exists():
        p = parent / f"{base} ({i})"
        i += 1
    return p


def create_project(parent: str | Path, name: str, template: str | Template = "blank") -> Project:
    t = get_template(template) if isinstance(template, str) else template
    if t is None:
        raise KeyError(f"Unknown template: {template}")
    parent = Path(parent)
    parent.mkdir(parents=True, exist_ok=True)
    root = unique_dir(parent, name)
    root.mkdir()
    write_template(t, root)
    proj = Project(root)
    proj.meta = ProjectMeta(name=name, main=t.main, engine=t.engine, template=t.id, tags=list(t.tags[:3]))
    proj.save_meta()
    return proj


def is_project_dir(p: Path) -> bool:
    if (p / META_DIR / META_FILE).is_file():
        return True
    return any(p.glob("*.tex"))


def list_projects(parent: str | Path) -> list[Project]:
    parent = Path(parent)
    if not parent.is_dir():
        return []
    out = []
    for d in parent.iterdir():
        if d.is_dir() and not d.name.startswith(".") and is_project_dir(d):
            try:
                out.append(Project(d))
            except OSError:
                pass
    out.sort(key=lambda p: p.meta.updated, reverse=True)
    return out
