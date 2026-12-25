"""The document in another shape: SVG pictures of its pages, or a file for a word processor, slides, an e-reader, the web,
or for other programs.

The pages come from the compiled PDF. Everything else is made by Pandoc from the sources: it keeps text, headings,
tables, formulas, pictures, and citations, but not the look. The project itself is never changed: Pandoc reads copies,
in which what it does not know is written in a way that it does."""

from __future__ import annotations

import base64
import io
import json
import os
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

from . import asciimath, drawings, readers, rewrite, tree
from .i18n import ntr, tr
from .outline_yaml import as_yaml
from .project import SOURCE_SUFFIXES, Project
from .translate import TranslateError, _language, _run, _texmacs_as_latex, family_of

# What is made by Pandoc, and what it calls it. XML is JATS: what journals and their archives use for articles.
WRITERS = {
    "epub": "epub", "odt": "odt", "docx": "docx", "pptx": "pptx", "html": "html5", "xhtml": "html4", "xml": "jats", "yaml": "json",
    "mathml": "html5", "asciimath": "json", "opendocument": "odt", "docbook": "docbook5", "tei": "tei",
}  # fmt: skip
PANDOC = tuple(WRITERS)
FORMATS = ("pdf", "svg", *PANDOC)
SUFFIXES = {**{f: f for f in FORMATS}, "mathml": "mml", "opendocument": "fodt", "docbook": "dbk"}  # of the files
BESIDE = ("xml", "yaml", "docbook", "tei")  # their pictures are files in a folder
ALSO = {"htm": "html", "xht": "xhtml", "yml": "yaml", "mathml": "mathml", "am": "asciimath", "docbook": "docbook"}  # other endings for the same
MEDIA = "opentex-media"
DPI = 200  # of figures that are PDFs: word processors show none
PICTURES = (".pdf", ".png", ".jpg", ".jpeg", ".svg")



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
    return Exported(_one_or_many(pages, dest))


def _one_or_many(texts: list[str], dest: Path) -> Path:
    """A file if there is one text, else a new folder of them."""
    if len(texts) == 1:
        dest.write_text(texts[0], encoding="utf-8")
        return dest
    folder = _free(dest.with_suffix(""))
    folder.mkdir()
    width = len(str(len(texts)))
    for n, text in enumerate(texts, 1):
        (folder / f"{dest.stem}-{n:0{width}}{dest.suffix}").write_text(text, encoding="utf-8")
    return folder


def _free(folder: Path) -> Path:
    base, i = folder.name, 1
    while folder.exists():
        i += 1
        folder = folder.with_name(f"{base}-{i}")
    return folder


def compiled(project: Project) -> Path:
    pdf = project.pdf_path()
    if not pdf.is_file():
        raise TranslateError(tr("There is no PDF yet. Compile the document first."))
    return pdf


# ── by way of Pandoc ──


def _find_picture(name: str, folders: list[Path]) -> Path | None:
    for folder in folders:
        for suffix in ("", *PICTURES):
            if (p := folder / (name + suffix)).is_file():
                return p
    return None


def _ease(tex: str, folders: list[Path], work: Path) -> str:
    """What Pandoc stumbles over, written so that it does not."""
    # Word shows a picture's path to whoever asks, so it must not be the one on this computer. Pandoc looks in these, too.
    known = [work, *folders[:2]]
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
        beside = next((found.relative_to(f) for f in known if f in found.parents), found)
        return f"\\includegraphics{m[1] or ''}{{{beside.as_posix()}}}"

    return re.sub(r"\\includegraphics\*?\s*(\[[^\]]*\])?\s*\{([^{}]+)\}", picture, tex)


FORMULAS = ("mathml", "asciimath")  # nothing else is in them


def _draw(drawn: drawings.Drawings, sources: list[Path]) -> None:
    """Put pictures into the sources, where drawings were taken out. One that cannot be made is there as it was."""
    if not drawn.codes:
        return
    made = drawn.pictures(list(range(1, len(drawn.codes) + 1)), "latex")
    for source in sources:
        text = source.read_text(encoding="utf-8", errors="replace")
        for n, file in made.items():
            wide = "[width=\\linewidth]" if file and drawn.is_wide(file) else ""
            shown = f"\\includegraphics{wide}{{{(drawn.folder / file).as_posix()}}}" if file else drawn.codes[n - 1]
            text = text.replace(f"\\includegraphics{{{drawings.NAME}{n}}}", shown)
        source.write_text(text, encoding="utf-8", newline="")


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


def _embed_resources() -> str:
    """The option to put pictures into the page itself, by the name that this Pandoc has for it."""
    try:
        import subprocess

        from .compiler import tool_env, which

        kwargs = {"creationflags": 0x08000000} if os.name == "nt" else {}
        said = subprocess.run([which("pandoc") or "pandoc", "--version"], capture_output=True, env=tool_env(), timeout=30, **kwargs).stdout
        version = tuple(int(n) for n in re.findall(rb"\d+", said.splitlines()[0])[:2])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return "--embed-resources"
    return "--embed-resources" if version >= (2, 19) else "--self-contained"


def _room(x: ET.Element) -> tuple[float, float]:
    """About how wide and high a formula in MathML is, in ems of LibreOffice's 12 points."""
    kind = x.tag.split("}")[-1]
    if kind in ("mi", "mn", "mo", "mtext", "ms"):
        text = (x.text or "").strip()
        if kind == "mo":
            return (0.36 if text in "()[]{}|,.;:′⟨⟩‖" else 1.0 if text in "∑∏∫" else 0.9) * max(len(text), 0.3), 1.9 if text in "∑∏∫" else 1.2
        return sum(0.72 if c.isupper() or c in "mw" else 0.3 if c in "ijl.,t f" else 0.54 for c in text), 1.2
    if kind == "mspace":
        m = re.match(r"-?[\d.]+", x.get("width", ""))
        return max(0.0, float(m[0])) if m else 0.0, 0.0
    if kind in ("annotation", "annotation-xml", "mphantom"):
        return 0.0, 0.0
    parts = [_room(c) for c in x]
    if not parts:
        return 0.0, 1.2
    if kind == "mfrac":
        return max(w for w, _ in parts) + 0.2, sum(h for _, h in parts) + 0.15
    if kind in ("msup", "msub", "msubsup"):
        return parts[0][0] + 0.62 * max(w for w, _ in parts[1:]), parts[0][1] + 0.3 * sum(h for _, h in parts[1:])
    if kind in ("munder", "mover", "munderover"):
        return max(parts[0][0], *(0.62 * w for w, _ in parts[1:])), parts[0][1] + sum(0.62 * h for _, h in parts[1:])
    if kind in ("msqrt", "mroot"):
        return sum(w for w, _ in parts) + 0.8, max(h for _, h in parts) + 0.2
    if kind == "mtable":
        rows = [[_room(cell) for cell in row] for row in x]
        columns = max(len(r) for r in rows)
        wide = sum(max((r[k][0] for r in rows if k < len(r)), default=0.0) for k in range(columns))
        return wide + 0.8 * (columns - 1), sum(max((h for _, h in r), default=1.2) + 0.25 for r in rows)
    return sum(w for w, _ in parts), max(h for _, h in parts)


def _flat(odt: Path) -> bytes:
    """An OpenDocument file is a zip of XML files; it can also be a single one (.fodt)."""
    office, link = "urn:oasis:names:tc:opendocument:xmlns:office:1.0", "{http://www.w3.org/1999/xlink}"
    draw, style = "{urn:oasis:names:tc:opendocument:xmlns:drawing:1.0}", "{urn:oasis:names:tc:opendocument:xmlns:style:1.0}"
    with zipfile.ZipFile(odt) as z:
        names = set(z.namelist())

        def read(name: str) -> ET.Element:
            data = z.read(name)
            for _, (prefix, uri) in ET.iterparse(io.BytesIO(data), events=("start-ns",)):
                if prefix and not re.fullmatch(r"ns\d+", prefix):
                    ET.register_namespace(prefix, uri)
            return ET.fromstring(data)

        parts: dict[str, ET.Element] = {}
        for name in ("meta.xml", "styles.xml", "content.xml"):
            for child in read(name) if name in names else ():
                kind = child.tag.split("}")[1]
                if kind not in parts:
                    parts[kind] = child
                    continue
                known = {(x.tag, x.get(style + "name")) for x in parts[kind]}
                parts[kind].extend(x for x in child if (x.tag, x.get(style + "name")) not in known)
        sizes: dict[ET.Element, tuple[float, float]] = {}
        for holder in list(parts["body"].iter()):
            href = re.sub(r"^\./|/$", "", holder.get(link + "href") or "")
            if holder.tag == draw + "image" and href in names:
                data = ET.SubElement(holder, f"{{{office}}}binary-data")
                data.text = base64.b64encode(z.read(href)).decode()
            elif holder.tag == draw + "object" and f"{href}/content.xml" in names:
                formula = read(f"{href}/content.xml")
                holder.append(formula)
                sizes[holder] = _room(formula)
            else:
                continue
            for name in [n for n in holder.attrib if n.startswith(link)]:
                del holder.attrib[name]
    # Only in a zip does LibreOffice ask a formula for its size: here it would stretch it.
    svg = "{urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0}"
    for frame in parts["body"].iter(draw + "frame"):
        for holder in frame:
            if holder in sizes and frame.get(svg + "width") is None:
                w, h = sizes[holder]
                frame.set(svg + "width", f"{max(w, 0.4) * 0.44:.3f}cm")
                frame.set(svg + "height", f"{max(h, 1.2) * 0.427:.3f}cm")
    root = ET.Element(f"{{{office}}}document")
    root.set(f"{{{office}}}version", "1.3")
    root.set(f"{{{office}}}mimetype", "application/vnd.oasis.opendocument.text")
    for kind in ("meta", "settings", "scripts", "font-face-decls", "styles", "automatic-styles", "master-styles", "body"):
        if kind in parts:
            root.append(parts[kind])
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _formulas(page: str) -> list[str]:
    """Every formula of a page once, in the order of their first appearance."""
    found = dict.fromkeys(re.findall(r"<math\b.*?</math>", page, flags=re.S))
    return [f'<?xml version="1.0" encoding="UTF-8"?>\n{f}\n' for f in found]


def _in_asciimath(doc: dict) -> tuple[str, int]:
    """Every formula once, one to a line, and how many have parts that ASCIIMath cannot say."""
    found: dict[str, None] = {}

    def look(row: list[dict]) -> list[dict]:
        # Newer versions of Pandoc leave \begin{equation} and \label around it
        found.update({tree._formula(x["c"][1])[0]: None for x in row if x.get("t") == "Math"})
        return row

    tree.walk(doc.get("meta", {}), look)
    tree.walk(doc["blocks"], look)
    said = [asciimath.from_tex(tex) for tex in found if tex]
    return "".join(f"`{line}`\n" for line, _ in said), sum(bool(unsaid) for _, unsaid in said)


def _for_slides(doc: dict) -> int:
    """A slide of Pandoc's shows a picture only if it is by itself, so each gets one, under the heading it belongs to.
    Returns how many are left within lines of text, where none is shown."""

    def is_picture(x: dict) -> bool:
        return x["t"] == "Figure" or x["t"] in ("Para", "Plain") and [i["t"] for i in x["c"]] == ["Image"]

    out: list[dict] = []
    heading, filled, alone = tree.el("HorizontalRule"), False, False
    for x in doc["blocks"]:
        if x["t"] in ("Header", "HorizontalRule"):
            heading = tree.el("Header", [x["c"][0], ["", *x["c"][1][1:]], x["c"][2]]) if x["t"] == "Header" else x
            filled = alone = False
        elif is_picture(x) and filled or alone:
            out.append(heading)
            filled, alone = True, is_picture(x)
        else:
            filled, alone = True, is_picture(x)
        out.append(x)
    doc["blocks"] = out
    inside = 0

    def look(row: list[dict]) -> list[dict]:
        nonlocal inside
        if any(x.get("t") in ("Str", "Math") for x in row):
            inside += sum(x.get("t") == "Image" for x in row)
        return row

    tree.walk(out, look)
    return inside


def _convert(reader: list[str], options: list[str], folder: Path, fmt: str) -> tuple[str, list[str]]:
    """Run Pandoc. Returns what it says, and what it would leave out without a word."""
    if fmt != "pptx":
        return _run(["pandoc", *reader, *options], folder), []
    with tempfile.TemporaryDirectory(prefix="opentex-") as d:
        between = Path(d) / "slides.json"
        said = _run(["pandoc", *reader, "-s", "-t", "json", "-o", str(between)], folder)
        doc = json.loads(between.read_text(encoding="utf-8"))
        n = _for_slides(doc)
        between.write_text(json.dumps(doc), encoding="utf-8")
        said += _run(["pandoc", "-f", "json", *options, str(between)], folder)
    return said, [ntr("{n} picture", "{n} pictures", n)] if n else []


def _export_text(project: Project, made: Path, fmt: str) -> list[str]:
    main = project.root / project.meta.main
    if not main.is_file():
        raise TranslateError(tr("The main document, {main}, does not exist.", main=project.meta.main))
    options = ["-s", "-t", WRITERS[fmt], "-o", str(made)]
    if fmt in ("epub", "html", "xhtml", "xml", "docbook", "mathml"):
        options.append("--mathml")
    if fmt in ("html", "xhtml"):
        options.append(_embed_resources())
    if fmt in BESIDE:
        options.append(f"--extract-media={made.parent / MEDIA}")
    if family_of(main.name) == "typst":
        place = f"--resource-path={main.parent}{os.pathsep}{project.root}"
        said, lost = _convert(["-f", "typst", "--citeproc", place, str(main)], [*options, place], main.parent, fmt)
        return [*lost, *_what_is_missing(said, "")]
    language, lost, slides = _language(project.meta.main, project), [], False
    with tempfile.TemporaryDirectory(prefix="opentex-") as d:
        work = Path(d).resolve()
        copies = work / "sources"
        drawn = drawings.Drawings(work)
        if language in ("context", "plain"):
            copy = copies / "main.tex"
            copies.mkdir()
            whole = tree.whole(main.read_text(encoding="utf-8", errors="replace"), main.parent, project.root)
            text, unknown = readers.read(whole if fmt in FORMULAS else drawn.take_other(whole, language), language)
            copy.write_text(text, encoding="utf-8", newline="")
            lost += tree.named(unknown)
            sources = [copy]
        elif language == "texmacs":
            copy = copies / "main.tex"
            copies.mkdir()
            copy.write_text(_texmacs_as_latex(main), encoding="utf-8", newline="")
            sources = [copy]
        else:
            copy = copies / project.meta.main
            for rel in project.files():
                if rel.endswith((*SOURCE_SUFFIXES, ".bib")):
                    (copies / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(project.root / rel, copies / rel)
            sources = [copy]
            text = tree.whole(copy.read_text(encoding="utf-8", errors="replace"), copy.parent, copies)
            slides = bool(re.search(r"\\documentclass\s*(?:\[[^\]]*\])?\s*\{beamer\}", text))
            copy.write_text(tree.prepare_latex(text, None if fmt in FORMULAS else drawn.take), encoding="utf-8", newline="")
        _draw(drawn, sources)
        tex = _all_text(copy)
        folders = [main.parent, project.root]
        for named in re.findall(r"\\graphicspath\s*\{((?:\s*\{[^{}]*\})+)\s*\}", tex):
            folders += [main.parent / p for p in re.findall(r"\{([^{}]*)\}", named)]
        for source in sources:
            text = source.read_text(encoding="utf-8", errors="replace")
            text = _ease(text, folders, work)
            source.write_text(text, encoding="utf-8", newline="")
        heading = rewrite.in_language(rewrite.REFERENCES, tex, "References")
        about = ["-M", f"reference-section-title={heading}"]
        if slides and fmt == "pptx":
            options += ["--slide-level=2"]
        if fmt in ("epub", "html", "xhtml", "docbook", "tei", "xml") and "\\title" not in tex:  # they are listed by it
            about += ["-M", f"title={project.name}"]
        places = os.pathsep.join(str(p) for p in (work, copy.parent, copies, main.parent, project.root))
        place = f"--resource-path={places}"
        said, more = _convert(["-f", "latex", "--citeproc", *about, place, copy.name], [*options, place], copy.parent, fmt)
        return [*lost, *more, *_what_is_missing(said, tex)]


def export(project: Project, dest: str | Path, fmt: str = "") -> Exported:
    """Write the document to `dest`, in the format that its name ends with unless told otherwise."""
    dest = Path(dest)
    if not fmt:
        ending = dest.suffix.lower().lstrip(".")
        fmt = next((f for f, suffix in SUFFIXES.items() if suffix == ending), ALSO.get(ending, ending))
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
            if fmt == "opendocument":
                made.write_bytes(_flat(made))
            elif fmt == "mathml":
                formulas = _formulas(made.read_text(encoding="utf-8"))
                if not formulas:
                    raise TranslateError(tr("There are no formulas in this document."))
                return Exported(_one_or_many(formulas, dest), lost)
            elif fmt == "asciimath":
                text, partly = _in_asciimath(json.loads(made.read_text(encoding="utf-8")))
                if not text:
                    raise TranslateError(tr("There are no formulas in this document."))
                made.write_text(text, encoding="utf-8", newline="")
                if partly:
                    lost.append(ntr("parts of {n} formula", "parts of {n} formulas", partly))
            elif fmt == "yaml":
                made.write_text(as_yaml(made.read_text(encoding="utf-8")), encoding="utf-8", newline="")
            if fmt in ("docbook", "tei"):  # a name in XML cannot have a colon as in “sec:intro”
                names = re.compile(r'\b(xml:id|linkend|target|arearefs)="(#?)([^"/]*)"')
                text = names.sub(lambda m: f'{m[1]}="{m[2]}{m[3].replace(":", "-")}"', made.read_text(encoding="utf-8"))
                made.write_text(text, encoding="utf-8", newline="")
            if (media := made.parent / MEDIA).is_dir():
                folder = _free(dest.with_name(f"{dest.stem}-pictures"))
                shutil.copytree(media, folder)
                text = made.read_text(encoding="utf-8")
                for way in {str(media), media.as_posix()}:
                    text = text.replace(way, folder.name)
                made.write_text(text, encoding="utf-8", newline="")
            shutil.copyfile(made, dest)
        return Exported(dest, lost)
    except OSError as e:
        raise TranslateError(str(e)) from None
