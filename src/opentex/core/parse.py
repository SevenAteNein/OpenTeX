"""A document of another program as a LaTeX project: Word, OpenDocument, RTF, EPUB, HTML, Markdown, and PDF.

Everything becomes the tree that translations use (tree.py), and is written from there. Pandoc reads what has a structure.
LibreOffice turns what Pandoc does not know, such as the old .doc, into something that it does. PDFs have no structure at all: that
is worked out from the places of their signs (pdftree.py), and every formula is compiled and compared with the original before
it is believed. What could not be read for certain is a picture, with a to-do beside it."""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from . import ocr, pdfread, pdftree, translate, tree
from .compiler import program, tool_env, which
from .fields import FORM
from .i18n import ntr, tr
from .naming import title_in
from .pdfread import Box, Char, PdfError
from .project import META_DIR, Project, ProjectMeta, unique_dir
from .tree import el, plain_text, raw

PANDOC = {
    ".docx": "docx", ".docm": "docx", ".dotx": "docx", ".odt": "odt", ".ott": "odt", ".rtf": "rtf", ".epub": "epub", ".html": "html", ".htm": "html", ".xhtml": "html",
    ".md": "markdown", ".markdown": "markdown", ".rst": "rst", ".org": "org", ".ipynb": "ipynb", ".fb2": "fb2", ".docbook": "docbook", ".jats": "jats", ".textile": "textile", ".wiki": "mediawiki",
}  # fmt: skip
OFFICE = {".doc": "docx", ".dot": "docx", ".fodt": "odt", ".wpd": "odt", ".wps": "odt", ".sxw": "odt", ".pages": "odt", ".abw": "odt", ".lwp": "odt"}
PDF = ".pdf"
SUFFIXES = (PDF, *PANDOC, *OFFICE)
_OFFICES = ("/Applications/LibreOffice.app/Contents/MacOS/soffice", r"C:\Program Files\LibreOffice\program\soffice.exe", r"C:\Program Files (x86)\LibreOffice\program\soffice.exe")
PAPERS = {"a4paper": (595.3, 841.9), "letterpaper": (612, 792), "legalpaper": (612, 1008), "a5paper": (419.5, 595.3), "b5paper": (498.9, 708.7), "executivepaper": (522, 756)}


OTHER_SCRIPTS = r"[\u0370-\u03ff]{3}|[\u0400-\u06ff\u0900-\u0dff\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]"  # which pdfTeX's usual fonts do not have
_KNOWN = set("–—‘’‚“”„†‡•…‰‹›€™ŒœŠšŽžŸƒˆ˜\u00a0\u200b\u2009\u202f\u2212\ufeff\ufffd")  # beside Latin letters: what LaTeX prints by itself
SIGNS = {  # and what it prints with a word from us
    "☐": "$\\square$", "□": "$\\square$", "☑": "\\rlap{\\,$\\checkmark$}$\\square$", "☒": "$\\boxtimes$", "✓": "$\\checkmark$", "✔": "$\\checkmark$", "✗": "$\\times$", "✘": "$\\times$", "■": "$\\blacksquare$", "▪": "$\\blacksquare$",
    "●": "$\\bullet$", "○": "$\\circ$", "◦": "$\\circ$", "★": "$\\bigstar$", "➢": "$\\triangleright$", "▶": "$\\blacktriangleright$", "→": "$\\to$", "←": "$\\leftarrow$", "↔": "$\\leftrightarrow$", "⇒": "$\\Rightarrow$", "⇐": "$\\Leftarrow$", "⇔": "$\\Leftrightarrow$", "↑": "$\\uparrow$", "↓": "$\\downarrow$",
    "≤": "$\\leq$", "≥": "$\\geq$", "≠": "$\\neq$", "≈": "$\\approx$", "≡": "$\\equiv$", "∞": "$\\infty$", "√": "$\\surd$", "∑": "$\\sum$", "∏": "$\\prod$", "∫": "$\\int$", "∂": "$\\partial$", "∆": "$\\Delta$", "∇": "$\\nabla$", "∈": "$\\in$", "∉": "$\\notin$", "∅": "$\\emptyset$", "∩": "$\\cap$", "∪": "$\\cup$", "⊂": "$\\subset$", "⊆": "$\\subseteq$", "∀": "$\\forall$", "∃": "$\\exists$", "∝": "$\\propto$", "∼": "$\\sim$", "⋅": "$\\cdot$", "∙": "$\\cdot$", "′": "$'$", "″": "$''$", "⅓": "$\\frac13$", "⅔": "$\\frac23$", "⅛": "$\\frac18$", "№": "No.", "ℓ": "$\\ell$", "ℝ": "$\\mathbb{R}$", "ℕ": "$\\mathbb{N}$", "ℤ": "$\\mathbb{Z}$", "\u2011": "\\mbox{-}", "\u2010": "-", "₂": "$_2$", "₃": "$_3$", "⁴": "$^4$", "⁻": "$^-$", "⁺": "$^+$",
    **{c: f"$\\{n}$" for c, n in zip("αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΥΦΨΩ", "alpha beta gamma delta varepsilon zeta eta theta iota kappa lambda mu nu xi pi rho sigma tau upsilon varphi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega".split())},  # noqa: B905 - Python 3.8
}  # fmt: skip
FONTS = r"""% Letters that the main font does not have come from the first of these that is installed.
\directlua{others = {}}
\newcommand{\otherfont}[1]{\IfFontExistsTF{#1}{\directlua{table.insert(others, "#1:mode=harf;")}}{}}
\otherfont{CMU Serif}\otherfont{FreeSerif}\otherfont{Noto Serif}\otherfont{DejaVu Serif}
\otherfont{Noto Naskh Arabic}\otherfont{Noto Serif Hebrew}\otherfont{Amiri}
\otherfont{Noto Serif CJK SC}\otherfont{FandolSong}\otherfont{HaranoAjiMincho-Regular.otf}\otherfont{Noto Serif CJK KR}\otherfont{UnBatang}
\directlua{luaotfload.add_fallback("others", others)}
\setmainfont{Latin Modern Roman}[RawFeature={fallback=others}]"""
_CAPTION_STYLES = {"caption", "beschriftung", "table caption", "image caption", "légende", "epígrafe", "didascalia", "bildunterschrift", "tabellenbeschriftung", "figure caption"}
_CAPTION = re.compile(r"\s*(?P<word>tab(?:le|elle|leau|la|ela)?|fig(?:ure|ura)?|abb(?:ildung)?|bild|diagram(?:m)?|chart|schema)\b\.?\s*(?P<n>[\dA-Z]+(?:[.\-–]\d+)*)?\s*[:.–—-]?\s*", re.I)


class ParseError(Exception):
    pass


class NeedsOcr(ParseError):
    """Pages are only pictures: somebody has to say in which language, or that they are left out."""

    def __init__(self, pages: int, total: int):
        super().__init__(tr("The pages of this PDF are pictures, and have no text."))
        self.pages, self.total = pages, total


@dataclass
class Parsed:
    root: Path
    notes: list[str] = field(default_factory=list)  # what is to be looked at


def parse(file: str | Path, projects_dir: str | Path, seen=lambda step, share: None, check: bool = True, languages: list[str] | None = ()) -> Parsed:
    """A new project with what `file` says. `seen` is told what goes on, and how far it is (0 to 1). `check`: formulas, by TeX.
    `languages`: in which to recognize pages that are pictures (ocr.py). Empty: leave them out; None: raise NeedsOcr if there are any"""
    file = Path(file).resolve()
    kind = file.suffix.lower()
    if kind not in SUFFIXES:
        raise ParseError(tr("OpenTeX does not know how to read {kind} files.", kind=kind or file.name))
    parent = Path(projects_dir).resolve()
    parent.mkdir(parents=True, exist_ok=True)
    root = unique_dir(parent, file.stem)
    root.mkdir()
    try:
        with tempfile.TemporaryDirectory(prefix="opentex-") as d:
            work = Path(d).resolve()
            job = _Job(file, root, work, seen, check, languages)
            job.pdf() if kind == PDF else job.text(kind)
    except BaseException:
        import shutil

        shutil.rmtree(root, ignore_errors=True)
        raise
    return Parsed(root, job.notes)


def office() -> str | None:
    return which("soffice") or which("libreoffice") or next((p for p in _OFFICES if Path(p).is_file()), None)


def by_office(file: Path, to: str, work: Path) -> Path:
    """LibreOffice converts it, without a window, without macros, and apart from an open LibreOffice"""
    exe = office()
    if not exe:
        raise ParseError(tr("LibreOffice reads {kind} files for OpenTeX, and it was not found on this computer. It is free: {site}", kind=file.suffix, site="www.libreoffice.org"))
    out = work / "office"
    out.mkdir(exist_ok=True)
    args = [exe, f"-env:UserInstallation={(work / 'profile').as_uri()}", "--headless", "--norestore", "--convert-to", to, "--outdir", str(out), str(file)]
    kwargs = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    try:
        subprocess.run(args, env=tool_env(), stdin=subprocess.DEVNULL, capture_output=True, timeout=180, **kwargs)
    except subprocess.TimeoutExpired:
        raise ParseError(tr("LibreOffice took too long and was stopped.")) from None
    except OSError as e:
        raise ParseError(str(e)) from None
    made = out / f"{file.stem}.{to}"
    if not made.is_file():
        raise ParseError(tr("LibreOffice could not read {name}.", name=file.name))
    return made


class _Job:
    def __init__(self, file: Path, root: Path, work: Path, seen, check: bool, languages: list[str] | None = ()):
        self.languages = languages
        self.file, self.root, self.work, self.seen, self.check = file, root, work, seen, check
        self.notes: list[str] = []

    # ───────────────────────────── what has a structure ─────────────────────────────

    def text(self, kind: str) -> None:
        file = self.file
        if not program("pandoc"):
            raise ParseError(tr("{name} does the translation, and it was not found on this computer. It is free: {site}", name="Pandoc", site="pandoc.org"))
        begin = file.open("rb").read(8)
        if kind in (".docx", ".docm", ".dotx", ".odt", ".ott", ".epub") and begin[:2] != b"PK":
            if begin == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":  # an old Word file by another name, or one with a password
                if "EncryptedPackage".encode("utf-16-le") in file.read_bytes():
                    raise ParseError(tr("This file wants a password. Save a copy without one, and parse that."))
                self.seen(tr("LibreOffice reads the file…"), 0.1)
                file, kind = by_office(file, "docx", self.work), ".docx"
            elif begin.startswith(b"{\\rtf"):
                kind = ".rtf"
            else:
                raise ParseError(tr("This file is damaged, or it is no {kind} file.", kind=kind))
        if kind in OFFICE:
            self.seen(tr("LibreOffice reads the file…"), 0.1)
            file = by_office(file, OFFICE[kind], self.work)
            kind = file.suffix
        self.seen(tr("Reading the document…"), 0.3)
        reader = PANDOC[kind]
        args = ["-f", "docx+styles" if reader == "docx" else reader, str(file)]
        if reader in ("docx", "odt", "rtf", "epub", "fb2", "ipynb"):  # the others only name their pictures, which may be on the internet
            args.append(f"--extract-media={self.work / 'media'}")
        try:
            doc, _ = translate._tree(args, self.work, self.work)
        except translate.TranslateError as e:
            if "unpack" in str(e):
                raise ParseError(tr("This file is damaged, or it is no {kind} file.", kind=kind)) from None
            raise ParseError(str(e)) from None
        looks = _looks(file, kind)
        self.seen(tr("Writing LaTeX…"), 0.6)
        doc["blocks"] = tree.walk(doc["blocks"], lambda row: self._pictures(row, file))
        if reader == "docx":
            doc["blocks"] = _captioned(tree.walk(doc["blocks"], _unstyled))
        if not any(plain_text(b).strip() or "Image" in str(b) for b in doc["blocks"]) and not doc["meta"].get("title"):
            raise ParseError(tr("There is nothing in this document."))
        doc = tree.tidy(doc)
        numbered = _numbers(doc) or looks.numbered
        self._write(doc, looks, numbered)

    def _pictures(self, row: list[dict], file: Path) -> list[dict]:
        out = []
        for x in row:
            if x.get("t") == "Image":
                name = x["c"][2][0]
                if re.match(r"(?:https?|data):", name):
                    self.notes.append(tr("A picture is only on the internet: {address}", address=name[:80]))
                    out += x["c"][1]
                    continue
                source = Path(name)
                source = source if source.is_absolute() else file.parent / name
                made = self._picture(source) if source.is_file() else None
                if made is None:
                    self.notes.append(tr("The picture {name} could not be taken over.", name=Path(name).name))
                    continue
                attr = x["c"][0]
                sizes = dict(attr[2])
                if m := re.fullmatch(r"([\d.]+)in", sizes.get("width", "")):  # never wider than the line
                    share = float(m[1]) / 6.3
                    attr[2] = [["width", "100%" if share > 0.97 else f"{m[1]}in"]]
                else:
                    attr[2] = [["width", sizes["width"]]] if sizes.get("width", "").endswith("%") else [] if _small(self.root / made) else [["width", "100%"]]
                x["c"][2][0] = made
            out.append(x)
        return out

    def _picture(self, source: Path) -> str | None:
        """Into the project, as something that TeX takes"""
        kind = source.suffix.lower()
        folder = self.root / "figures"
        folder.mkdir(exist_ok=True)
        stem = re.sub(r"[^\w-]+", "-", source.stem).strip("-") or "picture"
        known = getattr(self, "_known", {})
        self._known = known
        if source in known:
            return known[source]
        to = folder / f"{stem}{kind}"
        n = 2
        while to.exists() or to.with_suffix(".pdf").exists() or to.with_suffix(".png").exists():
            to, n = folder / f"{stem}-{n}{kind}", n + 1
        if kind in (".png", ".jpg", ".jpeg", ".pdf"):
            to.write_bytes(source.read_bytes())
        else:
            to = to.with_suffix(".pdf" if kind in (".svg", ".emf", ".wmf", ".eps", ".svm") else ".png")
            if not _converted(source, to, self.work):
                return None
        known[source] = to.relative_to(self.root).as_posix()
        return known[source]

    # ───────────────────────────── PDF ─────────────────────────────

    def pdf(self) -> None:
        self.seen(tr("Reading the pages…"), 0.05)
        try:
            pdf = pdfread.read(self.file, lambda n, all_: self.seen(tr("Reading page {n} of {total}…", n=n, total=all_), 0.05 + (0.05 if self.languages else 0.45) * n / all_))
        except PdfError as e:
            raise ParseError({
                "locked": tr("This PDF wants a password. Save a copy without one, and parse that."),
                "reader": tr("Nothing that can read PDFs is installed here: neither PyMuPDF nor pdfminer.six."),
            }.get(e.what) or tr("This file is damaged, or it is no PDF.")) from None  # fmt: skip
        blind = [p.n for p in pdf.pages if len(p.chars) < 15 and any(b.w * b.h > 0.3 * p.w * p.h for b in p.pictures)]
        if blind and self.languages is None:
            raise NeedsOcr(len(blind), len(pdf.pages))
        if blind and self.languages:
            try:
                self.file = ocr.recognize(self.file, blind, list(self.languages), self.work, lambda what, share: self.seen(what, 0.1 + 0.4 * share))
                pdf = pdfread.read(self.file)
            except ocr.OcrError as e:
                raise ParseError(str(e)) from None
        signs = sum(len(p.chars) for p in pdf.pages)
        if signs < 15 and not blind:
            raise ParseError(tr("There is no text in this PDF."))
        if signs < 15 * len(pdf.pages) and (len(blind) == len(pdf.pages) or not signs):
            raise ParseError(tr("No text was recognized on the pages of this PDF.") if self.languages else str(NeedsOcr(0, 0)))
        if any(p.recognized for p in pdf.pages):
            self.notes.append(tr("This PDF is a scan. Its text is what a program for OCR took it for: compare it with the original. Pictures and lines are not in it."))
        empty = [p.n + 1 for p in pdf.pages if len(p.chars) < 5 and (p.pictures or p.drawings)]
        self.seen(tr("Finding headings, paragraphs, and tables…"), 0.55)
        reader = pdftree.Reader(pdf)
        found = reader.read()
        bad = self._doubtful(found.formulas) if found.formulas else {}
        places = pdftree.cut_places(found, self.root)
        stand: dict[int, str] = {}
        for n in bad:
            f = found.formulas[n]
            name = f"figures/formula-{len(stand) + 1}.pdf"
            stand[n] = name
            room = 1.5
            places.append((f.page, Box(f.box.x0 - room, f.box.y0 - room, f.box.x1 + room, f.box.y1 + room), self.root / name))
        made = {p for p in pdfread.cut(self.file, places)} if places else set()

        def picture(n: int):
            f = found.formulas[n]
            if n not in stand:
                return None
            if self.root / stand[n] not in made:
                return [el("Math", [el("DisplayMath" if f.display else "InlineMath"), f.tex or "?"])]
            down = max(0.0, f.box.y1 - (f.chars[0].y if f.chars else f.box.y1))
            put = f"\\raisebox{{-{down:.1f}pt}}{{\\includegraphics{{{stand[n]}}}}}"
            return [raw("latex", f"\n\\[\n{put}\n\\]\n% #TODO Write this formula: it could not be read for certain. First guess: {' '.join(f.tex.split())}\n" if f.display else f"{put}%\n% #TODO Write this formula: it could not be read for certain. First guess: {' '.join(f.tex.split())}\n")]

        self.seen(tr("Writing LaTeX…"), 0.9)
        doc = pdftree.finish(reader, found, "tex", picture)
        if stand:
            self.notes.append(ntr("{n} formula could not be read for certain. It is a picture, with a to-do beside it.", "{n} formulas could not be read for certain. They are pictures, with a to-do beside each.", len(stand)))
        if lost := self._lost(pdf, found, doc):
            self.notes.append(tr("Much of the text may be missing from page {pages}. Compare it with the original.", pages=", ".join(map(str, lost[:20]))))
        if empty:
            self.notes.append(tr("Without text, and left out: page {pages}", pages=", ".join(map(str, empty[:20]))))
        if found.strange:
            self.notes.append(tr("Some signs have no meaning in the PDF, only a shape. They are shown as �: {fonts}", fonts=", ".join(sorted(found.strange)[:5])))
        looks = Looks(found.size, found.two, found.chapters, "\n".join([*(["\\tableofcontents"] if found.contents else []), *getattr(reader, "lists", [])]), found.paper, found.margins, found.numbered)
        said = "".join(plain_text(b) for b in doc["blocks"][:400])
        looks.unicode = bool(re.search(OTHER_SCRIPTS, said))
        self._write(tree.tidy(doc), looks, found.numbered)

    @staticmethod
    def _lost(pdf, found, doc: dict) -> list[int]:
        """Pages whose words are not in the document, apart from those that are in a picture"""
        from collections import Counter

        words = lambda s: re.findall(r"[^\W\d_]{4,}", s.lower())  # noqa: E731
        made = Counter(words(re.sub(r"[-\u00ad]\s+", "", " ".join(plain_text(b) for b in [*doc["blocks"], *doc["meta"].values()]))))
        pages = []
        everywhere = Counter(w for p in pdf.pages for w in set(words(pdftree.Reader._said(p.chars[:120]))))
        for p in pdf.pages:
            boxes = [box for page, box, _ in found.pictures if page == p.n]
            rows: dict[int, list[Char]] = {}
            for c in p.chars:
                if not any(b.holds(c.mid, c.y - 0.25 * c.size, 2) for b in boxes):
                    rows.setdefault(round(c.y), []).append(c)
            its = [w for r in rows.values() for w in words(pdftree.Reader._said(r)) if everywhere[w] < 3]
            gone = sum(made[w] == 0 for w in its)
            if gone > 25 and gone > 0.3 * len(its):
                pages.append(p.n + 1)
        return pages

    def _doubtful(self, formulas: list) -> dict[int, str]:
        """Those that do not look like the original when they are compiled, or that say themselves that something did not fit"""
        bad = {n: "; ".join(f.doubts) for n, f in enumerate(formulas) if f.doubts}
        if not self.check or not which("pdflatex"):
            return bad
        todo = [n for n, f in enumerate(formulas) if n not in bad and f.tex]
        self.seen(ntr("Checking {n} formula against the original…", "Checking {n} formulas against the original…", len(todo)), 0.65)
        for start in range(0, len(todo), 400):
            part = todo[start : start + 400]
            bad.update(self._compare(part, formulas))
        return bad

    def _compare(self, numbers: list[int], formulas: list) -> dict[int, str]:
        bad: dict[int, str] = {}
        for _ in range(3):
            numbers = [n for n in numbers if n not in bad]
            if not numbers:
                return bad
            folder = self.work / "check"
            folder.mkdir(exist_ok=True)
            lines = ["\\documentclass{article}", "\\usepackage[paperwidth=60cm,paperheight=40cm,margin=2cm]{geometry}", "\\usepackage{amsmath,amssymb,mathrsfs}", "\\pagestyle{empty}", "\\begin{document}"]
            for n in numbers:
                f = formulas[n]
                lines.append(f"\\typeout{{OPENTEX {n}}}\\null\n" + (f"\\[{f.tex}\\]" if f.display else f"${f.tex}$") + "\\clearpage")
            (folder / "check.tex").write_text("\n".join([*lines, "\\end{document}"]), encoding="utf-8")
            args = [which("pdflatex"), "-interaction=nonstopmode", "-no-shell-escape", "check.tex"]
            kwargs = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
            try:
                done = subprocess.run(args, cwd=folder, env=tool_env(), stdin=subprocess.DEVNULL, capture_output=True, timeout=120, **kwargs)
            except (subprocess.TimeoutExpired, OSError):
                return bad
            at, wrong = None, {}
            for line in done.stdout.decode("utf-8", "replace").splitlines():
                if m := re.match(r"OPENTEX (\d+)", line):
                    at = int(m[1])
                elif line.startswith("!") and at is not None:
                    wrong.setdefault(at, line)
            if wrong:
                bad.update(wrong)
                continue
            try:
                pages = pdfread.read(folder / "check.pdf").pages
            except PdfError:
                return bad
            if len(pages) == len(numbers):
                for n, page in zip(numbers, pages):  # noqa: B905 - Python 3.8
                    if said := differs(formulas[n].chars, page.chars):
                        bad[n] = said
            return bad
        return bad

    # ───────────────────────────── writing ─────────────────────────────

    def _write(self, doc: dict, looks: Looks, numbered: bool) -> None:
        if not numbered:  # the numbers are switched off for all, so that the headings are still in the contents
            def plain(row: list[dict]) -> list[dict]:
                for x in row:
                    if x.get("t") == "Header":
                        x["c"][1][1] = [c for c in x["c"][1][1] if c != "unnumbered"]
                return row

            doc["blocks"] = tree.walk(doc["blocks"], plain)
        said = str([doc["meta"], doc["blocks"]])
        looks.unicode = looks.unicode or any(ord(c) > 0x17F and c not in _KNOWN and c not in SIGNS and not 0x300 <= ord(c) < 0x370 and not 0x1E00 <= ord(c) < 0x1F00 for c in set(said))
        engine = "lualatex" if looks.unicode else "pdflatex"
        main = self.root / "main.tex"
        more = ["--top-level-division=chapter"] if looks.chapters else []
        try:
            lost = translate._write(doc, main, "tex", "latex", engine, self.work, more=more)
        except translate.TranslateError as e:
            raise ParseError(str(e)) from None
        text = main.read_text(encoding="utf-8")
        text, form = dress(text, looks, numbered)
        # A picture of a formula stands in the numbered environment itself
        text = re.sub(r"(\\begin\{equation\}(?:\\label\{[^}]*\})?)\s*\\\[\n(.*?)\n\\\]\n(% #TODO[^\n]*\n)\s*(?=\\end\{equation\})", lambda m: f"{m[1]}\n{m[2]}\n{m[3]}", text, flags=re.S)
        main.write_text(text, encoding="utf-8", newline="")
        (self.root / "formatting.tex").write_text(form, encoding="utf-8", newline="")
        if lost:
            self.notes.append(tr("Left out: {what}", what=", ".join(lost[:8])))
        name = title_in(text) or self.file.stem
        project = Project(self.root)
        project.meta = ProjectMeta(name=name[:120], main="main.tex", engine=engine, named="folder", tags=["parsed"])
        project.save_meta()
        assert (self.root / META_DIR).is_dir()
        self.seen("", 1.0)


@dataclass
class Looks:
    size: float = 11
    two: bool = False
    chapters: bool = False
    contents: str | bool = False
    paper: tuple[float, float] = (595.3, 841.9)
    margins: tuple[float, float, float, float] | None = None  # left, right, top, bottom, in points
    numbered: bool = False
    unicode: bool = False


def dress(text: str, looks: Looks, numbered: bool) -> tuple[str, str]:
    """main.tex with what the document says, and formatting.tex with how it looks, as in OpenTeX's templates"""
    head, body = text.split("\\begin{document}", 1)
    m = re.match(r"\s*\\documentclass(?:\[[^\]]*\])?\{[^}]*\}\n?", head)
    rest = head[m.end() :] if m else head
    packages, about = [], []
    for line in rest.split("\n"):
        (packages if re.match(r"\\(?:usepackage|providecommand)|\s*$", line) and not about else about).append(line)
    # Older versions of Pandoc put a target around everything that has a label. LaTeX has \\ref for that.
    body = re.sub(r"\\hypertarget\{([^{}]*)\}\{%\n((?:(?!\\hypertarget).)*?\\label\{\1\})\s*\}", r"\2", body, flags=re.S)
    size = min((10, 11, 12), key=lambda s: abs(s - looks.size))
    paper = next((name for name, (w, h) in PAPERS.items() if abs(w - min(looks.paper)) < 6 and abs(h - max(looks.paper)) < 6), "")
    options = [f"{size}pt", *([paper] if paper else []), *(["landscape"] if looks.paper[0] > looks.paper[1] else []), *(["twocolumn"] if looks.two else [])]
    given = [paper or f"paperwidth={looks.paper[0] / 28.3465:.1f}cm,paperheight={looks.paper[1] / 28.3465:.1f}cm"]
    if looks.paper[0] > looks.paper[1]:
        given.append("landscape")
    if looks.margins:
        names = ("left", "right", "top", "bottom")
        given += [f"{n}={min(max(v / 28.3465, 1), 7):.1f}cm" for n, v in zip(names, looks.margins)]  # noqa: B905 - Python 3.8
    else:
        given.append("margin=2.5cm")
    form = "\n".join(packages)
    form = re.sub(r"\\usepackage\[[^\]]*\]\{geometry\}", lambda _: f"\\usepackage[{','.join(given)}]{{geometry}}", form)
    extra = []
    if "\\mathscr" in body:
        extra.append("\\usepackage{mathrsfs}")
    if "\\hl{" in body:
        extra.append("\\usepackage{xcolor}\n\\IfFileExists{soulutf8.sty}{\\usepackage{soulutf8}}{\\usepackage{soul}}  % \\hl: highlighted")
    if re.search(r"\\(?:TextField|CheckBox|ChoiceMenu)\b", body):
        form = form.rstrip() + "\n" + FORM + "\n"
    if extra:
        form = form.replace("\\usepackage{graphicx}", "\n".join(["\\usepackage{graphicx}", *extra]))
    if looks.unicode and "fontspec" in form:
        form = form.replace("\\usepackage{fontspec}", "\\usepackage{fontspec}\n" + FONTS)
    if signs := sorted({c for c in text if c in SIGNS}):
        new = (lambda c: f"\\newunicodechar{{{c}}}{{\\ensuremath{{{SIGNS[c].strip('$')}}}}}" if SIGNS[c].startswith("$") and SIGNS[c].count("$") == 2 else f"\\newunicodechar{{{c}}}{{{SIGNS[c]}}}")
        form = form.rstrip() + "\n\\usepackage{newunicodechar}\n" + "\n".join(map(new, signs)) + "\n"
    if not numbered:
        form += "\n\\setcounter{secnumdepth}{0}  % headings have no numbers\n"
    note = "% Formatting for main.tex: packages and page layout, as far as the original could tell.\n% main.tex loads this file with \\input{formatting}, right after \\documentclass.\n\n"
    form = note + re.sub(r"\n{3,}", "\n\n", form).strip() + "\n"
    kind = "report" if looks.chapters else "article"
    if looks.contents:
        body = re.sub(r"(\\maketitle\n|\A)", lambda m: m[0] + f"\n{looks.contents if isinstance(looks.contents, str) else chr(92) + 'tableofcontents'}\n", body, count=1)
    about_text = re.sub(r"\n{3,}", "\n\n", "\n".join(about)).strip()
    main = f"\\documentclass[{','.join(options)}]{{{kind}}}\n\\input{{formatting}}  % packages and page layout: formatting.tex\n\n{about_text + chr(10) * 2 if about_text else ''}\\begin{{document}}{body}"
    return main, form


# ───────────────────────────── is it the same formula? ─────────────────────────────


def _key(c: Char) -> str:
    from .pdfmath import _EX_OPS, _EX_PIECES, _EX_SIGN, _letter

    if c.font.extension:
        code = ord(c.c)
        if code in _EX_SIGN:
            return _EX_SIGN[code][0].strip()
        if code in _EX_PIECES:
            return ""  # as many as it takes
        return _EX_OPS.get(code) or ("root" if 112 <= code <= 118 else "accent" if 98 <= code <= 103 else str(code))
    said = re.sub(r"\\(?:mathcal|mathscr|mathfrak|mathbb|boldsymbol|mathbf)\{(.*)\}", r"\1", _letter(c)).strip().lstrip("\\")
    return {"√": "root", "surd": "root", "epsilon": "varepsilon", "phi": "varphi", "mid": "|", "prime": "'", "ast": "*", "to": "rightarrow", "cdot": ".", "neg": "lnot"}.get(said, said)


def differs(a: list[Char], b: list[Char]) -> str:
    """How two settings of a formula differ; nothing if they say the same. Fonts and small shifts do not count."""
    def shape(chars: list[Char]) -> dict[str, list[tuple[float, float]]]:
        its = [(k, c) for c in chars if (k := _key(c))]
        if not its:
            return {}
        size = max(c.size for _, c in its)
        mid = sum((c.top + c.bottom) / 2 for _, c in its) / len(its)
        out: dict[str, list[tuple[float, float]]] = {}
        for k, c in its:
            out.setdefault(k, []).append((c.x0, ((c.top + c.bottom) / 2 - mid) / size))
        return {k: sorted(v) for k, v in out.items()}

    x, y = shape(a), shape(b)
    many = sum(map(len, x.values()))
    if not many:
        return ""
    wrong = sum(abs(len(x.get(k, ())) - len(y.get(k, ()))) for k in {*x, *y})
    if wrong > max(1 if many > 12 else 0, 0.06 * many):
        return "other signs"
    far = 0
    for k, its in x.items():
        for (_, p), (_, q) in zip(its, y.get(k, ())):  # noqa: B905 - Python 3.8
            far += abs(p - q) > 0.55
    return "signs in other places" if far > max(1, 0.12 * many) else ""


# ───────────────────────────── Word's styles ─────────────────────────────


def _style_of(x: dict) -> str | None:
    return next((v for k, v in x["c"][0][2] if k == "custom-style"), None) if x.get("t") in ("Div", "Span") else None


def _unstyled(row: list[dict]) -> list[dict]:
    """Without the names of styles, which Pandoc puts around everything, except for captions"""
    out = []
    for x in row:
        name = _style_of(x)
        if name is None or x["t"] == "Div" and name.lower() in _CAPTION_STYLES:
            out.append(x)
        else:
            out += x["c"][1]
    while out and out[0]["t"] == "Space":  # after the mark of a footnote
        out.pop(0)
    return out


def _captioned(blocks: list[dict]) -> list[dict]:
    """Captions go to the table or picture that they are about"""
    def image(b: dict | None) -> bool:
        return bool(b) and b["t"] in ("Para", "Plain") and any(x["t"] == "Image" for x in b["c"]) and all(x["t"] in ("Image", "Space", "SoftBreak", "LineBreak") for x in b["c"])

    out: list[dict] = []
    waiting: tuple[list[dict], str] | None = None
    known: set[str] = set()

    def give(b: dict, said: list[dict], n: str) -> dict:
        kind = "tab" if b["t"] == "Table" else "fig"
        name = f"{kind}:{n or sum(k.startswith(kind) for k in known) + 1}"
        name = name if name not in known else ""
        known.add(name)
        caption = [None, [el("Plain", said)]] if said else [None, []]
        if b["t"] == "Table":
            b["c"][0][0], b["c"][1] = name or b["c"][0][0], caption
            return b
        return el("Figure", [[name, [], []], caption, [el("Plain", [x for x in b["c"] if x["t"] == "Image"])]])

    for at, b in enumerate(blocks):
        if _style_of(b) is not None:
            said = [x for p in b["c"][1] if p["t"] in ("Para", "Plain") for x in p["c"]]
            if not said:  # an empty one, or one with a picture of its own
                out += b["c"][1]
                continue
            m = _CAPTION.match(plain_text(said))
            tabular = bool(m) and m["word"].lower().startswith("tab")
            rest, many = list(said), len(re.sub(r"\s", "", m[0])) if m else 0
            while rest and many > 0:
                if rest[0]["t"] == "Str":
                    word = rest[0]["c"]
                    many, rest[0] = many - len(word), el("Str", word[many:])
                    if rest[0]["c"]:
                        break
                elif rest[0]["t"] not in ("Space", "SoftBreak"):
                    break
                rest.pop(0)
            while rest and rest[0]["t"] == "Space":
                rest.pop(0)
            n = (m["n"] or "") if m else ""
            after = blocks[at + 1] if at + 1 < len(blocks) else None
            fits = lambda x, tabular=tabular, m=m: bool(x) and (x["t"] == "Table" if tabular else image(x) or not m and x["t"] == "Table")  # noqa: E731
            if out and fits(out[-1]) and not (tabular and out[-1]["c"][1][1]):
                out[-1] = give(out[-1], rest, n)
            elif fits(after):
                waiting = rest, n
            else:
                out.append(el("Para", said))
            continue
        if waiting:
            b, waiting = give(b, *waiting), None
        out.append(b)
    return out


# ───────────────────────────── how a text document looks ─────────────────────────────


def _numbers(doc: dict) -> bool:
    """Whether the headings have numbers that were typed: they go, as LaTeX has its own"""
    heads: list[dict] = []
    doc["blocks"] = tree.walk(doc["blocks"], lambda row: heads.extend(x for x in row if x.get("t") == "Header") or row)
    typed = [h for h in heads if re.match(r"(?:\d+(?:\.\d+)*\.?|[IVX]+\.)\s", plain_text(h["c"][2]) + " ")]
    if len(typed) < 2 or len(typed) < 0.6 * len(heads):
        return False
    for h in typed:
        row = h["c"][2]
        while row and (row[0]["t"] == "Space" or row[0]["t"] == "Str" and re.fullmatch(r"(?:\d+(?:\.\d+)*\.?|[IVX]+\.)", row[0]["c"])):
            last = row.pop(0)
            if last["t"] == "Space":
                break
    for h in heads:
        if h not in typed:
            h["c"][1][1] = [*h["c"][1][1], "unnumbered"]
    return True


def _looks(file: Path, kind: str) -> Looks:
    """Paper, margins, size of the letters, and whether headings are numbered, where the file says so"""
    looks = Looks()
    try:
        with zipfile.ZipFile(file) as z:
            names = set(z.namelist())
            if "word/document.xml" in names:
                text = z.read("word/document.xml").decode("utf-8", "replace")
                styles = z.read("word/styles.xml").decode("utf-8", "replace") if "word/styles.xml" in names else ""
                sect = re.findall(r"<w:sectPr\b.*?</w:sectPr>", text, re.S)[-1:]
                of = lambda tag, a: float(m[1]) / 20 if sect and (m := re.search(rf'<w:{tag}\b[^>]*\bw:{a}="(-?\d+)"', sect[0])) else 0  # noqa: E731
                if of("pgSz", "w"):
                    looks.paper = (of("pgSz", "w"), of("pgSz", "h"))
                if of("pgMar", "left"):
                    looks.margins = (of("pgMar", "left"), of("pgMar", "right"), abs(of("pgMar", "top")), abs(of("pgMar", "bottom")))
                looks.two = bool(sect and re.search(r'<w:cols\b[^>]*w:num="2"', sect[0]))
                normal = re.search(r'<w:style\b[^>]*w:styleId="Normal".*?</w:style>', styles, re.S)
                size = re.search(r'<w:sz w:val="(\d+)"', normal[0]) if normal else None
                size = size or re.search(r'<w:docDefaults>.*?<w:sz w:val="(\d+)"', styles, re.S)
                looks.size = float(size[1]) / 2 if size else 11
                head = re.search(r'<w:style\b[^>]*w:styleId="(?:Heading1|berschrift1|Titre1|Ttulo1)".*?</w:style>', styles, re.S)
                looks.numbered = bool(head and "<w:numPr>" in head[0]) or bool(re.search(r'<w:pStyle w:val="(?:Heading|berschrift)1"/>(?:(?!</w:pPr>).)*<w:numPr>(?:(?!</w:pPr>).)*<w:numId w:val="[1-9]', text, re.S))
                looks.contents = bool(re.search(r"<w:instrText[^>]*>\s*TOC\b", text))
                looks.unicode = bool(re.search(OTHER_SCRIPTS, re.sub(r"<[^>]+>", "", text)))
            elif "styles.xml" in names and "content.xml" in names:
                styles, text = z.read("styles.xml").decode("utf-8", "replace"), z.read("content.xml").decode("utf-8", "replace")
                page = re.search(r"<style:page-layout-properties\b[^>]*>", styles)
                of = lambda a: _points(m[1]) if page and (m := re.search(rf'\b{a}="([^"]+)"', page[0])) else 0  # noqa: E731
                if of("fo:page-width"):
                    looks.paper = (of("fo:page-width"), of("fo:page-height"))
                    looks.margins = (of("fo:margin-left"), of("fo:margin-right"), of("fo:margin-top"), of("fo:margin-bottom"))
                size = re.search(r'<style:default-style style:family="paragraph">.*?fo:font-size="([\d.]+)pt"', styles, re.S)
                looks.size = float(size[1]) if size else 12
                looks.numbered = bool(re.search(r'<text:outline-level-style\b[^>]*text:level="1"[^>]*style:num-format="[^"]', styles))
                looks.contents = "<text:table-of-content" in text
                looks.unicode = bool(re.search(OTHER_SCRIPTS, re.sub(r"<[^>]+>", "", text)))
    except (OSError, zipfile.BadZipFile, ValueError, KeyError):
        if kind not in (".docx", ".odt"):
            try:
                text = file.read_text(encoding="utf-8", errors="replace")[:200_000]
                looks.unicode = bool(re.search(OTHER_SCRIPTS, text))
            except OSError:
                pass
    return looks


def _points(length: str) -> float:
    m = re.fullmatch(r"([\d.]+)(cm|mm|in|pt)", length)
    return float(m[1]) * {"cm": 28.3465, "mm": 2.83465, "in": 72, "pt": 1}[m[2]] if m else 0


def _small(picture: Path) -> bool:
    """Whether it fits on the line as it is"""
    if picture.suffix == ".png":
        data = picture.read_bytes()[:24]
        return data[:4] == b"\x89PNG" and int.from_bytes(data[16:20], "big") < 420
    return False


def _converted(source: Path, to: Path, work: Path) -> bool:
    try:
        import pymupdf

        pymupdf.TOOLS.mupdf_display_errors(False)
        if to.suffix == ".png":
            pymupdf.Pixmap(str(source)).save(str(to))
            return True
        if source.suffix.lower() == ".svg":
            with pymupdf.open(source) as doc:
                to.write_bytes(doc.convert_to_pdf())
            return True
    except Exception:  # noqa: BLE001 - not there, or it does not know the picture
        pass
    try:
        made = by_office(source, to.suffix[1:], work)
    except ParseError:
        return False
    to.write_bytes(made.read_bytes())
    return True


__all__ = ["SUFFIXES", "NeedsOcr", "ParseError", "Parsed", "differs", "parse"]
