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

from . import cloud, textfile
from .latex import parse_magic_comments
from .naming import title_in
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
    ".glg", ".ist", ".acn", ".acr", ".alg", ".nlo", ".nls", ".slnc", ".tuc", ".pytxcode", "-error.log",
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
    named: str = ""  # who gave the name: "" the user; "folder" it is the folder's; "template" nobody yet, so it is asked for
    first_title: str = ""  # what the template had in \title, which is no name that somebody has chosen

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
    waiting = [(str(root), "")]
    while waiting:
        at, before = waiting.pop()
        folders = []
        try:
            with os.scandir(at) as there:
                entries = list(there)
        except OSError:
            continue
        for e in entries:
            if e.name in IGNORED_DIRS:
                continue
            try:
                if e.is_dir():
                    if not e.is_symlink():  # it could lead in circles
                        folders.append((e.path, f"{before}{e.name}/"))
                elif e.is_file():
                    yield before + e.name
            except OSError:
                continue
        waiting += reversed(folders)


def slugify(name: str) -> str:
    s = re.sub(r"[^\w\s.-]", "", name, flags=re.UNICODE).strip()
    return re.sub(r"\s+", " ", s) or "Untitled"


class Project:
    """A LaTeX project folder."""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise FileNotFoundError(f"Not a folder: {self.root}")
        self._encoding: tuple = (None, "")  # what encoding() said, and of which state of which file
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
                meta = ProjectMeta.from_dict(json.loads(f.read_text(encoding="utf-8")))
                if not (self.root / meta.main).is_file():  # renamed elsewhere, or never more than a guess
                    self._detect(meta)
                return meta
            except (ValueError, TypeError):
                pass
        meta = ProjectMeta(name=self.root.name, named="folder")
        self._detect(meta)
        return meta

    def _detect(self, meta: ProjectMeta) -> None:
        self.undecided = any(f.endswith(SOURCE_SUFFIXES) and cloud.away(self.root / f) for f in walk(self.root))
        main = detect_main_file(self.root) or guess_main_file(self.root)
        if not main:
            return
        meta.main = main
        if not cloud.away(self.root / main):
            meta.engine = detect_engine(self.root / main) or meta.engine
            meta.format = format_of(self.root / main)

    def decide(self) -> bool:
        """Which one is the main document, from what is here by now. True if that is certain; only then is it kept."""
        self._detect(self.meta)
        if not self.undecided and self.main_path.is_file():
            self.save_meta()
        return not self.undecided

    def save_meta(self) -> None:
        self.meta.updated = time.time()
        self.meta_dir.mkdir(exist_ok=True)
        if not self.undecided:  # a guess would count as what somebody has chosen
            textfile.whole(self.meta_dir / META_FILE, json.dumps(asdict(self.meta), indent=2) + "\n")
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

    def rename(self, name: str) -> None:
        """A name that somebody has chosen: from now on, the source does not change it."""
        self.meta.name, self.meta.named = name.strip()[:200] or self.meta.name, ""
        self.save_meta()

    def name_from(self, text: str) -> bool:
        """Take the title in the main document for the name, as long as nobody has chosen another one. Whether it changed"""
        if not self.meta.named:
            return False
        title = title_in(text, self.meta.format)
        if not title or title == self.meta.first_title or title == self.meta.name:
            return False
        self.meta.name = title
        return True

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
        pdfs = {Path(self.meta.main).stem + ".pdf", Path(self.meta.main).with_suffix(".pdf").as_posix()}
        return built | (pdfs & set(files))

    def generated(self) -> list[str]:
        """Files in the project folder that a compile made, here or in another program (not those hidden in .tmp)."""
        files = list(walk(self.root))
        extra = set(self._recorded()) & set(files)
        built = self._built(files)
        if self.meta.hide_temp:  # another program put them there; a .bbl may well be handed in with the sources
            built = {f for f in built if not f.endswith((".bbl", ".ist"))}
        return sorted(built | extra | self._orphans(files))

    def _orphans(self, files: list[str]) -> set[str]:
        """What TeX wrote for a document that is not here any more, or that had another name: an .aux and what is called like it."""
        stems = {f[: -len(".aux")] for f in files if f.endswith(".aux")}
        kinds = [s for s in GENERATED_SUFFIXES if s not in (".bbl", ".ist", "-blx.bib")]
        return {f for f in files for s in kinds if f.endswith(s) and f[: -len(s)] in stems}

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

    def encoding(self) -> str:
        """What the main document says that its files are written in; nothing if it says nothing"""
        try:
            path = self.main_path
            st = path.stat()
            stamp = (str(path), st.st_mtime_ns, st.st_size)
            if self._encoding[0] != stamp:
                with open(path, "rb") as f:
                    self._encoding = (stamp, textfile.declared(f.read(20000).decode("latin_1")))
            return self._encoding[1]
        except OSError:
            return ""

    def read_text(self, rel: str) -> str:
        return textfile.read(self.root / rel, self.encoding())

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
        textfile.write(p, content, self.encoding())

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
    name = (name.split() or [""])[0].strip("\"'")  # without options such as --shell-escape
    name = re.sub(r"(?<=latex)(?:mk|-dev)$|\.exe$", "", name)
    same = {"aleph": "omega", "lamed": "omega", "pdftex": "pdflatex", "xetex": "xelatex", "luatex": "lualatex"}
    name = same.get(name, name)
    return name if name in ENGINES else None


def format_of(path: Path, otherwise: str = "latex") -> str:
    """The format of a document, by its name and by how it begins. `otherwise` is for TeX that does not tell."""
    if path.suffix in OTHER_FORMATS:
        return OTHER_FORMATS[path.suffix]
    try:
        text = textfile.read(path)[:20000]
    except OSError:
        return otherwise
    if m := _CLASS.search(text):
        return "amslatex" if m[1] in _AMS else "revtex" if m[1].startswith("revtex") else "latex"
    return "context" if _CONTEXT.search(text) else otherwise


_BEGIN = re.compile(r"^[^%\n]*\\begin\s*\{document\}", re.M)
_SUBFILE = re.compile(r"^[^%\n]*\\documentclass\s*\[([^\],]*)\]\s*\{subfiles\}", re.M)
_USUAL = ("main", "paper", "thesis", "document")
_PARTS = ("formatting", "preamble")


def detect_main_file(root: Path) -> str | None:
    """Pick the root document by what the files say: the one that others name as theirs, then main.tex and the like, then any
    that is a whole document (shallowest first). Files that are only online say nothing."""
    names = list(walk(root))
    texts = {}
    for rel in names:
        if rel.endswith(SOURCE_SUFFIXES) and not cloud.away(root / rel):
            try:
                texts[rel] = textfile.read(root / rel)
            except OSError:
                continue
    named, parts, cands = set(), set(), []
    for rel, text in texts.items():
        sub = _SUBFILE.search(text)
        up = sub[1] if sub else parse_magic_comments(text[:4000]).get("root", "")
        if up:
            to = os.path.normpath(os.path.join(os.path.dirname(rel), up.strip().strip("\"'"))).replace(os.sep, "/")
            found = next((t for t in (to, to + ".tex") if t in names), None)
            if found and found != rel:
                named.add(found)
                parts.add(rel)
    for rel, text in texts.items():
        begins, classy = bool(_BEGIN.search(text)), bool(_DOCCLASS.search(text))
        if begins or classy or _CONTEXT.search(text):
            p = Path(rel)
            whole = 0 if classy == begins else 1 if begins else 2  # the class may be in another file, such as formatting.tex
            cands.append((rel in parts, rel not in named, p.stem.lower() not in _USUAL, whole, len(p.parts), rel))
    if cands:
        return min(cands)[-1]
    if any(rel.endswith(SOURCE_SUFFIXES) and rel not in texts for rel in names):
        return None
    for suffix in OTHER_FORMATS:  # no LaTeX: a project in another format
        rels = [Path(n) for n in names if n.endswith(suffix)]
        if rels:
            return min(rels, key=lambda r: (len(r.parts), r.stem.lower() != "main", r.as_posix())).as_posix()
    return None


def guess_main_file(root: Path) -> str | None:
    """The same by names alone, where the content does not tell: a document that was compiled before has files of its name."""
    names = set(walk(root))
    built = (".pdf", ".aux", ".log", ".synctex.gz", ".fls", ".fdb_latexmk")

    def rank(rel: str) -> tuple:
        p = Path(rel)
        stem = rel[: -len(p.suffix)]
        return p.stem.lower() in _PARTS, p.stem.lower() not in _USUAL, -sum(stem + s in names for s in built), len(p.parts), rel

    return min((n for n in names if n.endswith(SOURCE_SUFFIXES)), key=rank, default=None)


def detect_engine(main: Path) -> str | None:
    try:
        text = textfile.read(main)[:20000]
    except OSError:
        return None
    if prog := _program(parse_magic_comments(text).get("program", "").strip().lower()):
        return prog
    if re.search(r"\\usepackage(?:\[[^\]]*\])?\{[^}]*\b(?:fontspec|unicode-math|polyglossia|xeCJK)\b", text):
        return "xelatex"
    if re.search(r"\\usepackage(?:\[[^\]]{0,5000}\])?\{[^}]{0,5000}\bluacode|\\directlua", text):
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


def create_project(parent: str | Path, name: str, template: str | Template = "blank", named: bool = True) -> Project:
    """`named`: whether somebody has chosen the name"""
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
    if not named:
        proj.meta.named, proj.meta.first_title = "template", title_in(proj.glance(t.main) or "", t.format)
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
