"""Projects are plain folders on disk.

A project folder holds the LaTeX sources as ordinary files, plus a hidden
`.opentex/` folder with `project.json` (name, main file, engine, …) and saved
versions. Build files go to `.tmp/`, or beside the sources if the project says so. Any folder of `.tex` files can be opened; the
metadata is created on first open.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterator

from . import cloud
from .latex import parse_magic_comments
from .templates import ENGINES, Template, get_template, write_template

META_DIR = ".opentex"
META_FILE = "project.json"
TMP_DIR = ".tmp"
FORMATS = ("latex", "amslatex", "revtex", "plain", "context", "typst", "texmacs")
LATEX = ("latex", "amslatex", "revtex")  # the same language, with other classes
TEX = (*LATEX, "plain")  # what an engine of TeX's own is chosen for
TEXT_EXTENSIONS = {
    "tex",
    "typ",
    "mkiv",
    "mkxl",
    "Rnw",
    "Rtex",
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
IGNORED_DIRS = {META_DIR, TMP_DIR, ".git", "__pycache__", "_minted", "node_modules"}
BIB_TOOLS = ("auto", "bibtex", "biber", "none")
SOURCE_SUFFIXES = (".tex", ".Rnw", ".Rtex")
CONTEXT_SUFFIXES = (".mkiv", ".mkxl")
OTHER_FORMATS = {".typ": "typst", ".tm": "texmacs", **dict.fromkeys(CONTEXT_SUFFIXES, "context")}  # known by their names
# What TeX and its helpers write next to a document called <stem>.
GENERATED_SUFFIXES = (
    ".aux", ".log", ".out", ".toc", ".lof", ".lot", ".lol", ".bbl", ".blg", ".bcf", ".run.xml", "-blx.bib", ".fls", ".fdb_latexmk",
    ".synctex.gz", ".synctex", ".synctex(busy)", ".idx", ".ind", ".ilg", ".nav", ".snm", ".vrb", ".xdv", ".dvi", ".thm", ".glo", ".gls",
    ".glg", ".ist", ".acn", ".acr", ".alg", ".nlo", ".nls", ".tuc", ".pytxcode", "-error.log",
)  # fmt: skip


@dataclass
class ProjectMeta:
    name: str
    main: str = "main.tex"
    engine: str = "pdflatex"
    bib_tool: str = "auto"
    backend: str = "auto"  # auto | latexmk | tectonic | engine
    format: str = "latex"  # one of FORMATS
    hide_temp: bool = True  # build files in .tmp rather than beside the sources
    translations: list[dict] = field(default_factory=list)  # between formats (core/translate.py)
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


def walk(root: Path) -> Iterator[str]:
    """The files of a project, relative to it. What cannot be listed is left out: an error in one folder is none of the project."""
    for at, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]
        for name in names:
            path = os.path.join(at, name)
            if name not in IGNORED_DIRS and os.path.isfile(path):
                yield Path(path).relative_to(root).as_posix()


def slugify(name: str) -> str:
    s = re.sub(r"[^\w\s.-]", "", name, flags=re.UNICODE).strip()
    return re.sub(r"\s+", " ", s) or "Untitled"


class Project:
    """A LaTeX project folder."""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise FileNotFoundError(f"Not a folder: {self.root}")
        self.undecided = False  # its files are still online: nobody knows which one is the main document
        self.meta = self._load_meta()
        old = self.meta_dir / "build"  # where build files went before 0.4
        if self.meta.hide_temp and old.is_dir() and not self.build_dir.exists():
            try:
                old.rename(self.build_dir)
            except OSError:
                pass

    # ── metadata ──

    @property
    def meta_dir(self) -> Path:
        return self.root / META_DIR

    @property
    def build_dir(self) -> Path:
        return self.root / TMP_DIR if self.meta.hide_temp else self.root

    @property
    def history_dir(self) -> Path:
        return self.meta_dir / "history"

    def _load_meta(self) -> ProjectMeta:
        f = self.meta_dir / META_FILE
        if cloud.away(f):  # in the list of projects, which does not wait for it; opening one brings it first
            self.undecided = True
            return ProjectMeta(name=self.root.name, updated=f.stat().st_mtime)
        if f.is_file():
            try:
                return ProjectMeta.from_dict(json.loads(f.read_text(encoding="utf-8")))
            except (ValueError, TypeError):
                pass
        meta = ProjectMeta(name=self.root.name)
        self.undecided = any(f.endswith(SOURCE_SUFFIXES) and cloud.away(self.root / f) for f in walk(self.root))
        self._detect(meta)
        return meta

    def _detect(self, meta: ProjectMeta) -> None:
        main = detect_main_file(self.root)
        if main:
            meta.main = main
            meta.engine = detect_engine(self.root / main) or meta.engine
            meta.format = format_of(self.root / main)

    def decide(self) -> None:
        """Once its files are here."""
        self.undecided = False
        self._detect(self.meta)
        self.save_meta()

    def save_meta(self) -> None:
        self.meta.updated = time.time()
        self.meta_dir.mkdir(exist_ok=True)
        if not self.undecided:  # a guess would count as what somebody has chosen
            (self.meta_dir / META_FILE).write_text(json.dumps(asdict(self.meta), indent=2) + "\n", encoding="utf-8")
        gi = self.meta_dir / ".gitignore"
        if not gi.exists():
            gi.write_text("build/\nhistory/\n", encoding="utf-8")

    def keep_out_of_git(self, name: str) -> None:
        """What is only for this computer does not belong into the project's repository."""
        gi = self.meta_dir / ".gitignore"
        lines = gi.read_text(encoding="utf-8").splitlines() if gi.exists() else ["build/", "history/"]
        if name not in lines:
            gi.write_text("\n".join([*lines, name]) + "\n", encoding="utf-8")

    @property
    def name(self) -> str:
        return self.meta.name

    @property
    def main_path(self) -> Path:
        return self.root / self.meta.main

    # ── files ──

    def files(self) -> list[str]:
        """All project files as POSIX paths relative to the root, sorted."""
        out = list(walk(self.root))
        if not self.meta.hide_temp:  # build files share the folder: leave them out
            built = self._built(out)
            out = [f for f in out if f not in built]
        return sorted(out)

    def _built(self, files: list[str]) -> set[str]:
        """Those of `files` that TeX wrote for one of the project's documents."""
        stems = {f[: -len(s)] for f in files for s in (*SOURCE_SUFFIXES, *CONTEXT_SUFFIXES, ".typ") if f.endswith(s)}
        stems |= {Path(s).name for s in stems}
        built = set()
        for f in files:
            for suffix in GENERATED_SUFFIXES:
                if f.endswith(suffix) and f[: -len(suffix)] in stems and not (suffix == ".bbl" and self.meta.bib_tool == "none"):
                    built.add(f)
        pdf = Path(self.meta.main).stem + ".pdf"
        return built | ({pdf} & set(files))

    def generated(self) -> list[str]:
        """Files in the project folder that a compile made (not those hidden in .tmp)."""
        files = list(walk(self.root))
        extra = set(self._recorded()) & set(files)
        return sorted((self._built(files) if not self.meta.hide_temp else set()) | extra)

    def _recorded(self) -> list[str]:
        try:
            return [str(f) for f in json.loads((self.meta_dir / "generated.json").read_text(encoding="utf-8"))]
        except (OSError, ValueError, TypeError):
            return []

    def record_generated(self, new: set[str]) -> None:
        """Remember files that appeared while compiling (say, a CSV the document's code wrote)."""
        if new:
            self.meta_dir.mkdir(exist_ok=True)
            names = sorted(set(self._recorded()) | new)
            (self.meta_dir / "generated.json").write_text(json.dumps(names, indent=2) + "\n", encoding="utf-8")

    def tex_files(self) -> list[str]:
        return [f for f in self.files() if f.endswith(SOURCE_SUFFIXES) or f.lower().endswith(".tex")]

    def read_text(self, rel: str) -> str:
        return (self.root / rel).read_text(encoding="utf-8", errors="replace")

    def glance(self, rel: str) -> str | None:
        """The same, but None at once where the file is only online or cannot be read."""
        if cloud.away(self.root / rel):
            return None
        try:
            return self.read_text(rel)
        except OSError:
            return None

    def write_text(self, rel: str, content: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8", newline="")

    def effective_engine(self) -> str:
        """`% !TEX program = …` in the main file wins over the project setting."""
        magic = parse_magic_comments((self.glance(self.meta.main) or "")[:4000])
        prog = magic.get("program", "").strip().lower()
        return _program(prog) or self.meta.engine

    def pdf_path(self) -> Path:
        return self.build_dir / (Path(self.meta.main).stem + ".pdf")

    def synctex_path(self) -> Path:
        path = self.build_dir / (Path(self.meta.main).stem + ".synctex.gz")
        return path if self.meta.format not in ("context", "typst") else path.with_suffix("")  # not compressed

    def clean_build(self) -> None:
        shutil.rmtree(self.root / TMP_DIR, ignore_errors=True)
        if not self.meta.hide_temp:
            # Beside the sources: remove only what TeX is known to write for these documents.
            everything = [p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file()]
            for rel in self._built([f for f in everything if not any(part in IGNORED_DIRS for part in Path(f).parts)]):
                (self.root / rel).unlink(missing_ok=True)


# ── creation and discovery ──

_DOCCLASS = re.compile(r"^[^%\n]*\\documentclass", re.M)
_CONTEXT = re.compile(r"^[^%\n]*\\start(?:text|component|product|project)\b", re.M)
_CLASS = re.compile(r"^[^%\n]*\\documentclass\s*(?:\[[^\]]*\])?\s*\{\s*([\w-]+)", re.M)
_AMS = ("amsart", "amsbook", "amsproc", "aomart")


def _program(name: str) -> str | None:
    """The engine that a `% !TEX program` means."""
    name = {"aleph": "omega", "lamed": "omega"}.get(name, name)
    return name if name in ENGINES else None


def format_of(path: Path, otherwise: str = "latex") -> str:
    """The format of a document, by its name and by how it begins. `otherwise` is for TeX that does not tell."""
    if path.suffix in OTHER_FORMATS:
        return OTHER_FORMATS[path.suffix]
    try:
        text = path.read_text(encoding="utf-8", errors="replace")[:20000]
    except OSError:
        return otherwise
    if m := _CLASS.search(text):
        return "amslatex" if m[1] in _AMS else "revtex" if m[1].startswith("revtex") else "latex"
    return "context" if _CONTEXT.search(text) else otherwise


def detect_main_file(root: Path) -> str | None:
    """Pick the root document: main.tex, then any file with \\documentclass (shallowest first)."""
    cands = []
    for p in (q for s in SOURCE_SUFFIXES for q in root.rglob("*" + s)):
        rel = p.relative_to(root)
        if any(part in IGNORED_DIRS for part in rel.parts):
            continue
        if cloud.away(p):
            continue
        try:
            head = p.read_text(encoding="utf-8", errors="replace")[:20000]
        except OSError:
            continue
        if _DOCCLASS.search(head) or _CONTEXT.search(head):
            score = (0 if p.name.lower() in ("main.tex", "paper.tex", "thesis.tex", "document.tex") else 1, len(rel.parts), rel.as_posix())
            cands.append((score, rel.as_posix()))
    if cands:
        return min(cands)[1]
    for suffix in OTHER_FORMATS:  # no LaTeX: a project in another format
        rels = [p.relative_to(root) for p in root.rglob("*" + suffix)]
        rels = [r for r in rels if not any(part in IGNORED_DIRS for part in r.parts)]
        if rels:
            return min(rels, key=lambda r: (len(r.parts), r.stem.lower() != "main", r.as_posix())).as_posix()
    return None


def detect_engine(main: Path) -> str | None:
    try:
        text = main.read_text(encoding="utf-8", errors="replace")[:20000]
    except OSError:
        return None
    if prog := _program(parse_magic_comments(text).get("program", "").strip().lower()):
        return prog
    if re.search(r"\\usepackage(?:\[[^\]]*\])?\{[^}]*\b(?:fontspec|unicode-math|polyglossia|xeCJK)\b", text):
        return "xelatex"
    if re.search(r"\\usepackage(?:\[[^\]]*\])?\{[^}]*\bluacode|\\directlua", text):
        return "lualatex"
    return None


def copy_of(path: Path) -> Path:
    """Where a copy of a file or folder goes: beside it, and without a space, which TeX does not like in names."""
    suffix = "" if path.is_dir() else path.suffix
    stem = re.sub(r"-copy(-\d+)?$", "", path.name[: len(path.name) - len(suffix)])
    n, new = 1, path.with_name(f"{stem}-copy{suffix}")
    while new.exists():
        n += 1
        new = path.with_name(f"{stem}-copy-{n}{suffix}")
    return new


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
    proj.meta = ProjectMeta(name=name, main=t.main, engine=t.engine, template=t.id, tags=list(t.tags[:3]), format=t.format, bib_tool=t.bib_tool)
    proj.save_meta()
    return proj


def is_project_dir(p: Path) -> bool:
    if (p / META_DIR / META_FILE).is_file():
        return True
    return any(any(p.glob(pattern)) for pattern in ("*.tex", *("*" + s for s in OTHER_FORMATS)))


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
