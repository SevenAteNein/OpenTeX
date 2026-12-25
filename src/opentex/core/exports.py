"""The document in another shape: SVG pictures of its pages, or a file for a word processor, slides or an e-reader.

The pages come from the compiled PDF. Everything else is made by Pandoc from the sources: it keeps text, headings,
tables, formulas, pictures and citations, but not the look. The project itself is never changed: Pandoc reads copies,
in which what it does not know is written in a way that it does."""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import ntr, tr
from .project import SOURCE_SUFFIXES, Project
from .translate import TranslateError, _run, _step, family_of

PANDOC = ("epub", "odt", "docx", "pptx")
FORMATS = ("pdf", "svg", *PANDOC)
DPI = 200  # of figures that are PDFs: word processors show none
PICTURES = (".pdf", ".png", ".jpg", ".jpeg", ".svg")
ARG = r"\{((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\}"  # {…}, with two more levels inside
REFERENCES = {"german": "Literatur", "spanish": "Referencias", "french": "Références", "italian": "Riferimenti bibliografici",
              "portuguese": "Referências", "dutch": "Referenties"}  # fmt: skip


@dataclass
class Exported:
    path: Path  # a file, or a folder of pictures
    lost: list[str] = field(default_factory=list)


# ── pictures of the pages ──


def _svg_pages(pdf: Path) -> list[str]:
    try:
        import pymupdf  # type: ignore
    except ImportError:
        pymupdf = None
    if pymupdf:
        with pymupdf.open(pdf) as doc:
            return [page.get_svg_image(text_as_path=True) for page in doc]
    with tempfile.TemporaryDirectory(prefix="opentex-") as d:
        shown = Path(d) / "page.svg"
        pages = []
        for n in range(1, _count(pdf, Path(d)) + 1):
            _run(["pdftocairo", "-svg", "-f", str(n), "-l", str(n), str(pdf), str(shown)], Path(d))
            pages.append(shown.read_text(encoding="utf-8"))
        return pages


def _count(pdf: Path, folder: Path) -> int:
    """How many pages: a PNG of each, as small as can be."""
    _run(["pdftocairo", "-png", "-r", "2", str(pdf), str(folder / "count")], folder)
    return len(list(folder.glob("count*.png")))


def _picture(pdf: Path, png: Path) -> bool:
    """The first page of a figure."""
    try:
        import pymupdf  # type: ignore

        with pymupdf.open(pdf) as doc:
            doc[0].get_pixmap(dpi=DPI).save(str(png))
    except ImportError:
        try:
            _run(["pdftocairo", "-png", "-r", str(DPI), "-singlefile", str(pdf), str(png.with_suffix(""))], png.parent)
        except TranslateError:
            return False
    except Exception:  # noqa: BLE001 — a damaged figure must not end the export
        return False
    return png.is_file()


def _export_pages(project: Project, dest: Path) -> Exported:
    pages = _svg_pages(compiled(project))
    if len(pages) == 1:
        dest.write_text(pages[0], encoding="utf-8")
        return Exported(dest)
    folder, i = dest.with_suffix(""), 1
    while folder.exists():
        i += 1
        folder = dest.with_name(f"{dest.stem}-{i}")
    folder.mkdir()
    width = len(str(len(pages)))
    for n, page in enumerate(pages, 1):
        (folder / f"{dest.stem}-{n:0{width}}.svg").write_text(page, encoding="utf-8")
    return Exported(folder)


def compiled(project: Project) -> Path:
    pdf = project.pdf_path()
    if not pdf.is_file():
        raise TranslateError(tr("There is no PDF yet. Compile the document first."))
    return pdf


# ── by way of Pandoc ──


def _slides(tex: str) -> str:
    """Beamer's frames and blocks are unknown to Pandoc: a heading starts a slide."""
    tex = re.sub(r"\\(?:uncover|only|onslide|visible|invisible)\s*<[^<>]*>", "", tex)
    tex = re.sub(r"(\\(?:item|alert|begin\{\w+\*?\}))\s*<[^<>]*>", r"\1", tex)
    tex = re.sub(r"(\\begin\{(?:itemize|enumerate|description)\})\s*\[<[^\]]*\]", r"\1", tex)
    tex = re.sub(r"\\pause(?![A-Za-z])", "", tex)
    tex = re.sub(r"\\begin\{column\}\s*(?:\[[^\]]*\])?\s*" + ARG, r"\\begin{column}", tex)
    tex = re.sub(r"\\begin\{columns\}\s*\[[^\]]*\]", r"\\begin{columns}", tex)
    tex = re.sub(r"\\begin\{(block|alertblock|exampleblock)\}\s*" + ARG, r"\n\n\\textbf{\2}\n\n", tex)
    tex = re.sub(r"\\end\{(?:block|alertblock|exampleblock)\}", "\n\n", tex)

    def frame(m: re.Match) -> str:
        title, inside = m[1] or "", m[3]
        if t := re.search(r"\\frametitle\s*(?:<[^<>]*>)?\s*" + ARG, inside):
            title, inside = t[1], inside.replace(t[0], "", 1)
        inside = re.sub(r"\\framesubtitle\s*" + ARG, r"\n\n\\emph{\1}\n\n", inside)
        inside = re.sub(r"\\(?:titlepage|maketitle|tableofcontents(?:\[[^\]]*\])?|centering)(?![A-Za-z])", "", inside)
        if not re.sub(r"(?<!\\)%.*", "", inside).strip():  # the title has a slide already, and a table of contents nothing to show
            return ""
        subtitle = f"\\emph{{{m[2]}}}\n\n" if m[2] else ""
        return f"\n\n\\subsection*{{{title}}}\n\n{subtitle}{inside}\n\n"

    tex = re.sub(r"\\subsection\*?\s*(?:\[[^\]]*\])?\s*" + ARG, "", tex)  # shown in the outline, not on a slide
    head = r"\\begin\{frame\}\s*(?:<[^<>]*>)?\s*(?:\[[^\]]*\])?(?:[ \t]*" + ARG + r")?(?:[ \t]*" + ARG + r")?"
    return re.sub(head + r"(.*?)\\end\{frame\}", frame, tex, flags=re.S)


def _find_picture(name: str, folders: list[Path]) -> Path | None:
    for folder in folders:
        for suffix in ("", *PICTURES):
            if (p := folder / (name + suffix)).is_file():
                return p
    return None


def _ease(tex: str, folders: list[Path], work: Path) -> str:
    """What Pandoc stumbles over, written so that it does not."""
    # It gives up on a whole formula because of these.
    tex = re.sub(r"\\(?:notag|nonumber|qedhere)(?![A-Za-z])", "", tex)

    def picture(m: re.Match) -> str:
        found = _find_picture(m[2].strip(), folders)
        if not found:
            return m[0]
        if found.suffix.lower() == ".pdf":
            png = work / f"figure-{len(list(work.glob('figure-*.png'))) + 1}.png"
            if _picture(found, png):
                found = png
        return f"\\includegraphics{m[1] or ''}{{{found.as_posix()}}}"

    return re.sub(r"\\includegraphics\*?\s*(\[[^\]]*\])?\s*\{([^{}]+)\}", picture, tex)


def _all_text(main: Path, seen: set[Path] | None = None) -> str:
    """The document with the files that it reads."""
    seen = set() if seen is None else seen
    if main in seen or not main.is_file():
        return ""
    seen.add(main)
    text = re.sub(r"(?<!\\)%.*", "", main.read_text(encoding="utf-8", errors="replace"))
    root = min((p.parent for p in seen), key=lambda p: len(p.parts))
    for name in re.findall(r"\\(?:input|include|subfile)\s*\{([^{}]+)\}", text):
        text += _all_text(root / (name if name.endswith(SOURCE_SUFFIXES) else name + ".tex"), seen)
    return text


def _what_is_missing(said: str, tex: str) -> list[str]:
    lost = []
    if n := said.count("Could not convert TeX math"):
        lost.append(ntr("{n} formula", "{n} formulas", n))
    if n := len(re.findall(r"\\begin\{(?:tikzpicture|pspicture|tikzcd|picture)\}", tex.split("\\begin{document}")[-1])):
        lost.append(ntr("{n} drawing", "{n} drawings", n))
    if n := len(set(re.findall(r"(?:Could not fetch resource|Could not find image) '?([^\s':]+)", said))):
        lost.append(ntr("{n} picture", "{n} pictures", n))
    return lost


def _export_text(project: Project, made: Path, fmt: str) -> list[str]:
    main = project.root / project.meta.main
    if not main.is_file():
        raise TranslateError(tr("The main document, {main}, does not exist.", main=project.meta.main))
    if project.meta.format == "plain":
        raise TranslateError(tr("Plain TeX has no headings or lists that could be told apart, so only its pages can be exported."))
    options = ["-s", "-t", fmt, "-o", str(made), *(["--mathml"] if fmt == "epub" else [])]
    if family_of(main.name) == "typst":
        said = _run(["pandoc", "-f", "typst", "--citeproc", *options, f"--resource-path={main.parent}{os.pathsep}{project.root}", str(main)], main.parent)
        return _what_is_missing(said, "")
    with tempfile.TemporaryDirectory(prefix="opentex-") as d:
        work = Path(d).resolve()
        copies = work / "sources"
        if family_of(main.name) == "texmacs":
            copy = copies / "main.tex"
            copies.mkdir()
            _step(main, copy, project.root)
            sources = [copy]
        else:
            copy = copies / project.meta.main
            sources = []
            for rel in project.files():
                if rel.endswith((*SOURCE_SUFFIXES, ".bib")):
                    (copies / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(project.root / rel, copies / rel)
                    if not rel.endswith(".bib"):
                        sources.append(copies / rel)
        tex = _all_text(copy)
        folders = [main.parent, project.root]
        for named in re.findall(r"\\graphicspath\s*\{((?:\s*\{[^{}]*\})+)\s*\}", tex):
            folders += [main.parent / p for p in re.findall(r"\{([^{}]*)\}", named)]
        slides = bool(re.search(r"\\documentclass\s*(?:\[[^\]]*\])?\s*\{beamer\}", tex))
        for source in sources:
            text = source.read_text(encoding="utf-8", errors="replace")
            text = _ease(_slides(text) if slides else text, folders, work)
            source.write_text(text, encoding="utf-8", newline="")
        language = next((word for name, word in REFERENCES.items() if re.search(rf"\\(?:usepackage|documentclass)\s*\[[^\]]*{name}", tex)), "References")
        options += ["-M", f"reference-section-title={language}"]
        if slides and fmt == "pptx":
            options += ["--slide-level=2"]
        if fmt == "epub" and "\\title" not in tex:  # e-readers list books by it
            options += ["-M", f"title={project.name}"]
        places = os.pathsep.join(str(p) for p in (copy.parent, copies, main.parent, project.root))
        said = _run(["pandoc", "-f", "latex", "--citeproc", *options, f"--resource-path={places}", copy.name], copy.parent)
        return _what_is_missing(said, tex)


def export(project: Project, dest: str | Path, fmt: str = "") -> Exported:
    """Write the document to `dest`, in the format that its name ends with unless told otherwise."""
    dest = Path(dest)
    fmt = fmt or dest.suffix.lower().lstrip(".")
    if fmt not in FORMATS:
        raise TranslateError(tr("OpenTeX does not export to {format}.", format=fmt or dest.name))
    try:
        if fmt == "pdf":
            shutil.copyfile(compiled(project), dest)
            return Exported(dest)
        if fmt == "svg":
            return _export_pages(project, dest)
        # What is there is replaced only when all went well.
        with tempfile.TemporaryDirectory(prefix="opentex-") as d:
            made = Path(d) / f"made.{fmt}"
            lost = _export_text(project, made, fmt)
            if not made.is_file() or not made.stat().st_size:
                raise TranslateError(tr("The translation came out empty."))
            shutil.copyfile(made, dest)
        return Exported(dest, lost)
    except OSError as e:
        raise TranslateError(str(e)) from None
