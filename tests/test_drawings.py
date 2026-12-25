"""TikZ drawings on their way into formats that cannot draw them, and back."""

from __future__ import annotations

import zlib

import pytest

from opentex.core import drawings
from opentex.core.drawings import NAME, Drawings, find, needs_of, spoken

DRAWING = "\\begin{tikzpicture}\\draw (0,0) -- (1,1);\\end{tikzpicture}"
PREAMBLE = r"""\documentclass[11pt]{article}
\usepackage{tikz}
\usetikzlibrary{arrows.meta,positioning}
\definecolor{accent}{HTML}{0284C7}
"""


@pytest.fixture
def compiles(monkeypatch):
    """Without TeX: every drawing becomes a page of 100 by 50 points."""
    made = []

    def compile_(tex, target):
        made.append(tex)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"%PDF-1.5 /MediaBox [0 0 100 50]")
        return True

    monkeypatch.setattr(drawings, "_compile", compile_)
    return made


def test_find_leaves_comments_and_code_alone():
    tex = f"% {DRAWING}\n\\begin{{verbatim}}\n{DRAWING}\n\\end{{verbatim}}\nA {DRAWING} B \\tikz\\draw (0,0) -- (1,0); C"
    assert [tex[a:b] for a, b in find(tex)] == [DRAWING, "\\tikz\\draw (0,0) -- (1,0);"]


def test_find_takes_what_scales_it():
    tex = f"See \\resizebox{{5cm}}{{!}}{{{DRAWING}}}."
    assert [tex[a:b] for a, b in find(tex)] == [tex[4:-1]]


def test_only_what_a_drawing_needs():
    need = needs_of(PREAMBLE + "\\definecolor{unused}{HTML}{FFFFFF}\n", "\\begin{tikzpicture}\\draw[accent] (0,0) -- (1,1);\\end{tikzpicture}")
    said = need.latex()
    assert "\\usepackage{tikz}" in said and "arrows.meta" in said and "{accent}" in said and "unused" not in said


def test_take_puts_a_name_there_and_the_same_drawing_has_one(tmp_path):
    drawn = Drawings(tmp_path, "main")
    tex = drawn.take(f"{PREAMBLE}\\begin{{document}}A {DRAWING} B {DRAWING}\\end{{document}}")
    assert tex.count(f"\\includegraphics{{{NAME}1}}") == 2 and len(drawn.codes) == 1 and drawn.size == "11pt"


def test_a_preamble_from_another_file(tmp_path):
    drawn = Drawings(tmp_path)
    drawn.take("\\begin{tikzpicture}\\fill[accent] (0,0) circle (1);\\end{tikzpicture}", PREAMBLE)
    assert "{accent}" in drawn.each[0].latex()


def test_pictures_and_the_way_back(tmp_path, compiles):
    drawn = Drawings(tmp_path, "main")
    drawn.take(f"{PREAMBLE}\\begin{{document}}{DRAWING}\\end{{document}}")
    assert drawn.pictures([1], "typst" if drawings._typst_reads_pdf() else "context") == {1: "drawings/main-1.pdf"}
    assert DRAWING in (tmp_path / "drawings/main-1.tikz").read_text(encoding="utf-8")
    back = Drawings(tmp_path)
    assert back.from_picture("drawings/main-1.pdf") == f"{NAME}1" and back.codes == [DRAWING]
    assert back.from_picture("figures/photo.png") == "figures/photo.png"


def test_a_drawing_from_before_is_used_again_and_no_other_replaced(tmp_path, compiles):
    first = Drawings(tmp_path, "main")
    first.take(f"{PREAMBLE}\\begin{{document}}{DRAWING}\\end{{document}}")
    first.pictures([1], "context")
    second = Drawings(tmp_path, "main")
    other = DRAWING.replace("(1,1)", "(2,2)")
    second.take(f"{PREAMBLE}\\begin{{document}}{other} {DRAWING}\\end{{document}}")
    assert second.pictures([1, 2], "context") == {1: "drawings/main-2.pdf", 2: "drawings/main-1.pdf"}
    assert len(compiles) == 2 and DRAWING in (tmp_path / "drawings/main-1.tikz").read_text(encoding="utf-8")


def test_one_that_does_not_compile_has_no_file(tmp_path, monkeypatch):
    monkeypatch.setattr(drawings, "_compile", lambda tex, target: False)
    drawn = Drawings(tmp_path, "main")
    drawn.take(f"\\begin{{document}}{DRAWING}\\end{{document}}")
    assert drawn.pictures([1], "context") == {1: ""} and not (tmp_path / "drawings").exists()


@pytest.mark.parametrize(
    ("language", "begin", "end"), (("context", "\\starttikzpicture", "\\stoptikzpicture"), ("plain", "\\tikzpicture", "\\endtikzpicture"))
)
def test_other_languages_and_back(tmp_path, language, begin, end):
    said = spoken(DRAWING, language)
    assert begin in said and end in said and "\\begin{" not in said
    drawn = Drawings(tmp_path)
    text = f"\\starttext\n{said}\n\\stoptext" if language == "context" else f"Hi\n\n{said}\n\\bye"
    assert f"{NAME}1" in drawn.take_other(text, language) and drawn.codes[0].replace("\n", "") == DRAWING


def test_how_wide_a_picture_is(tmp_path):
    box = b"<</Type/Page/MediaBox [0 0 810.6 93.9]>>"
    assert drawings._breadth(b"%PDF " + box) == 810.6
    assert drawings._breadth(b"1 0 obj <</Type /ObjStm /Filter/FlateDecode>> stream\n" + zlib.compress(box) + b"\nendstream") == 810.6
    assert drawings._breadth(b"nothing") == 0
    (tmp_path / "a.pdf").write_bytes(box)
    drawn = Drawings(tmp_path)
    assert drawn.is_wide("a.pdf") and not drawn.is_wide("gone.pdf")
