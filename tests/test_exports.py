"""The document in other formats."""

import re
import subprocess
import zipfile

import pytest
from test_pdfrender import _minimal_pdf

from opentex.core import exports
from opentex.core.compiler import which
from opentex.core.exports import export
from opentex.core.project import create_project
from opentex.core.rewrite import slides
from opentex.core.translate import TranslateError


def _can_draw():
    return bool(which("pdflatex") and which("kpsewhich")) and subprocess.run([which("kpsewhich"), "tikz.sty"], stdout=subprocess.DEVNULL).returncode == 0


needs_pandoc = pytest.mark.skipif(not which("pandoc"), reason="needs Pandoc")


def _slide_texts(pptx):
    with zipfile.ZipFile(pptx) as z:
        names = [n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
        names.sort(key=lambda n: int(re.findall(r"\d+", n)[0]))
        return [" ".join(re.findall(r"<a:t[^>]*>([^<]*)</a:t>", z.read(n).decode())) for n in names]


def test_frames_become_headings():
    tex = slides(
        r"""\begin{frame}[plain]
  \titlepage
\end{frame}
\begin{frame}<2->[t]{Why \emph{this}?}{Because}
  \begin{itemize}[<+->] \item<1-> One \pause \uncover<4->{Two} \end{itemize}
\end{frame}
\begin{frame}
  \frametitle{Later} \begin{block}{Note} Text \end{block}
  \begin{columns}[T] \begin{column}{0.4\textwidth} Left \end{column} \end{columns}
\end{frame}"""
    )
    assert tex.count("\\subsection*") == 2 and "titlepage" not in tex and "<" not in tex and "0.4" not in tex and "pause" not in tex
    assert r"\subsection*{Why \emph{this}?}" in tex and r"\emph{Because}" in tex and r"\subsection*{Later}" in tex
    assert r"\textbf{Note}" in tex and "{Two}" in tex and "frame" not in tex


def test_what_cannot_be(tmp_path):
    p = create_project(tmp_path, "Demo", "blank")
    for name in ("a.svg", "a.pdf"):
        with pytest.raises(TranslateError, match="Compile"):
            export(p, tmp_path / name)
    with pytest.raises(TranslateError, match="xyz"):
        export(p, tmp_path / "a.xyz")


def test_pages_as_svg(tmp_path):
    pytest.importorskip("pymupdf") if not which("pdftocairo") else None
    p = create_project(tmp_path, "Demo", "blank")
    p.pdf_path().parent.mkdir(parents=True, exist_ok=True)
    p.pdf_path().write_bytes(_minimal_pdf())
    one = export(p, tmp_path / "one.svg")
    assert one.path == tmp_path / "one.svg" and "<svg" in one.path.read_text(encoding="utf-8")


def test_many_pages_get_a_folder(tmp_path, monkeypatch):
    p = create_project(tmp_path, "Demo", "blank")
    p.pdf_path().parent.mkdir(parents=True, exist_ok=True)
    p.pdf_path().write_bytes(b"%PDF")
    monkeypatch.setattr(exports, "_svg_pages", lambda pdf: ["<svg/>"] * 11)
    for folder in ("out", "out-2"):  # nothing that is there is written over
        made = export(p, tmp_path / "out.svg").path
        assert made == tmp_path / folder and len(list(made.iterdir())) == 11 and (made / "out-01.svg").is_file()


@needs_pandoc
@pytest.mark.parametrize("fmt", ("epub", "odt", "docx", "pptx"))
def test_an_article(tmp_path, fmt):
    p = create_project(tmp_path, "Demo", "article")
    before = {f: (p.root / f).read_bytes() for f in p.files()}
    (tmp_path / f"a.{fmt}").write_text("old", encoding="utf-8")
    made = export(p, tmp_path / f"a.{fmt}")
    assert zipfile.is_zipfile(made.path) and made.lost == ([] if _can_draw() else ["1 drawing"])  # every formula came along
    with zipfile.ZipFile(made.path) as z:
        text = " ".join(z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith(("xml", "xhtml")))
    assert "Barab" in text and "References" in text and "tipping" in text
    assert {f: (p.root / f).read_bytes() for f in p.files()} == before


@needs_pandoc
def test_every_frame_is_a_slide(tmp_path):
    slides = _slide_texts(export(create_project(tmp_path, "Talk", "beamer"), tmp_path / "a.pptx").path)
    for title in ("Why make slides", "Blocks highlight key messages", "Columns and TikZ", "Equations and tables", "Questions?"):
        assert sum(title in s for s in slides) == 1, title
    assert any("Watch out" in s for s in slides) and not any("0.4" in s for s in slides)


@needs_pandoc
def test_a_figure_that_is_a_pdf(tmp_path):
    pytest.importorskip("pymupdf") if not which("pdftocairo") else None
    p = create_project(tmp_path, "Demo", "blank")
    (p.root / "figures").mkdir(exist_ok=True)
    (p.root / "figures" / "plot.pdf").write_bytes(_minimal_pdf())
    tex = r"\documentclass{article}\usepackage{graphicx}\graphicspath{{figures/}}\begin{document}Hi \includegraphics[width=3cm]{plot} \includegraphics{gone}\end{document}"
    (p.root / p.meta.main).write_text(tex, encoding="utf-8")
    made = export(p, tmp_path / "a.docx")
    with zipfile.ZipFile(made.path) as z:
        assert [n for n in z.namelist() if n.endswith(".png")]
    assert made.lost == ["1 picture"]


@needs_pandoc
def test_a_typst_document(tmp_path):
    p = create_project(tmp_path, "Demo", "blank")
    (p.root / "main.typ").write_text("= Hello\n\nSome $x^2$ text.\n", encoding="utf-8")
    p.meta.main, p.meta.format = "main.typ", "typst"
    with zipfile.ZipFile(export(p, tmp_path / "a.docx").path) as z:
        assert "Hello" in z.read("word/document.xml").decode()


FULL = r"""\documentclass{article}\usepackage{graphicx}
\title{A \emph{fine} title}\author{Ada}
\begin{document}\maketitle
\section{First}\label{sec:first}
See \ref{sec:first}. Prices: 5\% \& more. $a^2+b^2$ and $a^2+b^2$ and

\[ \int_0^1 x\,dx \]

\includegraphics{dot.png}
\begin{itemize}\item yes \item no: 1\end{itemize}
\end{document}
"""
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360f8cfc0f01f0005050102cfa02e4d0000000049454e44ae426082"
)


@needs_pandoc
@pytest.mark.parametrize("fmt", ["html", "xhtml", "xml", "yaml", "mathml", "opendocument", "docbook", "tei"])
def test_formats_for_the_web_and_for_programs(tmp_path, fmt):
    from xml.etree import ElementTree as ET

    p = create_project(tmp_path, "Demo", "blank")
    p.write_text("main.tex", FULL)
    (p.root / "dot.png").write_bytes(PNG)
    dest = tmp_path / f"out.{exports.SUFFIXES[fmt]}"
    made = export(p, dest, fmt)
    if fmt == "mathml":
        files = sorted(made.path.iterdir())
        assert [f.name for f in files] == ["out-1.mml", "out-2.mml"]  # the same one only once
        assert all(ET.parse(f).getroot().tag == "{http://www.w3.org/1998/Math/MathML}math" for f in files)
        return
    text = dest.read_text(encoding="utf-8")
    assert made.path == dest and "title" in text and "Ada" in text
    if fmt == "yaml":
        assert "title: A *fine* title" in text or 'title: "A *fine* title"' in text
        assert 'formula: "\\\\int_0^1 x\\\\,dx"' in text and '"no: 1"' in text and "- \"yes\"" in text
    elif fmt == "html":
        assert text.startswith("<!DOCTYPE html>") and "<math" in text and "data:image/png;base64," in text
    else:
        ET.fromstring(re.sub(r"<!DOCTYPE[^>]*>", "", text))
    if fmt == "opendocument":
        assert "<office:binary-data>iVBOR" in text and "<math" in text and 'office:mimetype="application/vnd.oasis.opendocument.text"' in text
    if fmt == "xhtml":
        assert 'xmlns="http://www.w3.org/1999/xhtml"' in text and "<math" in text and "base64" in text
    if fmt in exports.BESIDE:
        pictures = tmp_path / "out-pictures"
        assert len(list(pictures.iterdir())) == 1 and "out-pictures/" in text and str(tmp_path) not in text
    if fmt in ("docbook", "tei"):
        assert 'xml:id="sec-first"' in text


@pytest.mark.skipif(not which("pandoc"), reason="needs Pandoc")
@pytest.mark.parametrize(
    "fmt, main, text",
    [
        ("plain", "main.tex", "\\beginsection 1. First\n\nSome {\\it words}: $${a\\over b}$$\n\\bye\n"),
        ("context", "main.mkiv", "\\starttext\n\\startsection[title={First}]\nSome {\\em words}: \\startformula \\frac{a}{b} \\stopformula\n\\stopsection\n\\stoptext\n"),
    ],
)
def test_plain_and_context(tmp_path, fmt, main, text):
    p = create_project(tmp_path, "Demo", "blank")
    p.meta.format, p.meta.main = fmt, main
    p.write_text(main, text)
    export(p, tmp_path / "a.html")
    page = (tmp_path / "a.html").read_text(encoding="utf-8")
    assert "First</h" in page and "<em>words</em>" in page and "<mfrac>" in page


@needs_pandoc
def test_asciimath(tmp_path):
    p = create_project(tmp_path, "Demo", "blank")
    p.write_text("main.tex", FULL)
    made = export(p, tmp_path / "out.asciimath")
    lines = made.path.read_text(encoding="utf-8").splitlines()
    assert lines and lines == [*dict.fromkeys(lines)] and "`int_0^1 x d x`" in lines, lines
    p.write_text("main.tex", "\\documentclass{article}\\begin{document}$\\unheard{x}$ and $x$\\end{document}")
    assert "parts of 1 formula" in export(p, tmp_path / "b.am").lost


def test_asciimath_of_numbered_formulas():
    from opentex.core.exports import _in_asciimath

    math = [{"t": "Math", "c": [{"t": "DisplayMath"}, tex]} for tex in ("\\begin{equation}\n\\label{eq:a} y=1\n\\end{equation}", "\\label{eq:b} y=1", "\\begin{align*}\n a&=b\\\\ c&=d\n\\end{align*}")]
    assert _in_asciimath({"blocks": [{"t": "Para", "c": math}]}) == ("`y = 1`\n`{:(a,= b),(c,= d):}`\n", 0)


@needs_pandoc
def test_no_paths_of_this_computer(tmp_path):
    p = create_project(tmp_path, "Demo", "blank")
    (p.root / "pictures").mkdir()
    (p.root / "pictures/a.png").write_bytes(PNG)
    p.write_text("main.tex", "\\documentclass{article}\\begin{document}Hi \\includegraphics{pictures/a.png}\\end{document}")
    made = export(p, tmp_path / "a.docx")
    assert not made.lost
    with zipfile.ZipFile(made.path) as z:
        assert not any(str(tmp_path).encode() in z.read(n) or b"opentex-" in z.read(n) for n in z.namelist())
        assert any(n.endswith(".png") for n in z.namelist())


def test_no_formulas(tmp_path):
    p = create_project(tmp_path, "Demo", "blank")
    p.write_text("main.tex", "\\documentclass{article}\\begin{document}Hi\\end{document}")
    if which("pandoc"):
        with pytest.raises(TranslateError, match="no formulas"):
            export(p, tmp_path / "a.mml")


@needs_pandoc
def test_a_poster_is_not_empty(tmp_path):
    made = export(create_project(tmp_path, "Demo", "poster"), tmp_path / "a.docx")
    with zipfile.ZipFile(made.path) as z:
        text, pictures = z.read("word/document.xml").decode(), [n for n in z.namelist() if n.startswith("word/media/")]
    assert "Motivation" in text and "lamp posts" in text and "boxes placed inside" not in text
    assert (len(pictures), made.lost) == ((2, []) if _can_draw() else (0, ["2 drawings"]))


@needs_pandoc
def test_a_drawing_that_does_not_compile_is_named(tmp_path):
    p = create_project(tmp_path, "Demo", "blank")
    tex = r"\documentclass{article}\usepackage{tikz}\begin{document}Hi \begin{tikzpicture}\nonsense\end{tikzpicture} there\end{document}"
    (p.root / p.meta.main).write_text(tex, encoding="utf-8")
    assert export(p, tmp_path / "a.docx").lost == ["1 drawing"]


def test_a_picture_has_a_slide_to_itself():
    image = {"t": "Image", "c": [["", [], []], [], ["a.png", ""]]}
    figure = {"t": "Figure", "c": [["", [], []], [None, []], [{"t": "Plain", "c": [image]}]]}
    words, head = {"t": "Para", "c": [{"t": "Str", "c": "Words"}]}, {"t": "Header", "c": [1, ["a", [], []], [{"t": "Str", "c": "A"}]]}
    doc = {"blocks": [head, figure, head, words, figure, words, {"t": "Para", "c": [{"t": "Str", "c": "See"}, image]}]}
    assert exports._for_slides(doc) == 1  # the one within a line
    assert [x["t"] for x in doc["blocks"]] == ["Header", "Figure", "Header", "Para", "Header", "Figure", "Header", "Para", "Para"]
    assert [x["c"][1][0] for x in doc["blocks"] if x["t"] == "Header"] == ["a", "a", "", ""]  # an anchor is there once


@needs_pandoc
def test_pictures_beside_words_are_on_slides(tmp_path):
    pytest.importorskip("pymupdf") if not which("pdftocairo") else None
    p = create_project(tmp_path, "Demo", "blank")
    (p.root / "plot.pdf").write_bytes(_minimal_pdf())
    tex = r"\documentclass{article}\usepackage{graphicx}\begin{document}\section{One} Words.\begin{figure}\includegraphics{plot.pdf}\caption{It}\end{figure} More.\end{document}"
    (p.root / p.meta.main).write_text(tex, encoding="utf-8")
    made = export(p, tmp_path / "a.pptx")
    with zipfile.ZipFile(made.path) as z:
        assert any(n.startswith("ppt/media/") for n in z.namelist()) and not made.lost
