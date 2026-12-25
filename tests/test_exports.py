"""The document as SVG, EPUB, ODT, DOCX and PPTX."""

import re
import zipfile

import pytest
from test_pdfrender import _minimal_pdf

from opentex.core import exports
from opentex.core.compiler import which
from opentex.core.exports import PANDOC, _slides, export
from opentex.core.project import create_project
from opentex.core.translate import TranslateError

needs_pandoc = pytest.mark.skipif(not which("pandoc"), reason="needs Pandoc")


def _slide_texts(pptx):
    with zipfile.ZipFile(pptx) as z:
        names = [n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
        names.sort(key=lambda n: int(re.findall(r"\d+", n)[0]))
        return [" ".join(re.findall(r"<a:t[^>]*>([^<]*)</a:t>", z.read(n).decode())) for n in names]


def test_frames_become_headings():
    tex = _slides(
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
    p.meta.format = "plain"
    with pytest.raises(TranslateError, match="Plain TeX"):
        export(p, tmp_path / "a.docx")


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
@pytest.mark.parametrize("fmt", PANDOC)
def test_an_article(tmp_path, fmt):
    p = create_project(tmp_path, "Demo", "article")
    before = {f: (p.root / f).read_bytes() for f in p.files()}
    (tmp_path / f"a.{fmt}").write_text("old", encoding="utf-8")
    made = export(p, tmp_path / f"a.{fmt}")
    assert zipfile.is_zipfile(made.path) and made.lost == ["1 drawing"]  # TikZ, and every formula came along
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
