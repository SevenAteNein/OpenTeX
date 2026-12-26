"""The formula editor: TeX in, pieces, TeX out."""

import os
import time

import pytest

from opentex.core import formula as F

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

SAME = [
    r"x^2",
    r"\frac{a}{b}",
    r"\sqrt[3]{x + 1}",
    r"\left(\frac{1}{2}\right)^n",
    r"\sum_{i = 1}^nx_i",
    r"\begin{pmatrix} a & b \\ c & d \end{pmatrix}",
    r"\mycommand[a]{b}{c}",
    r"\begin{array}{c|c} 1 & 2 \\ \hline 3 & 4 \end{array}",
    r"\text{if $x$}",
    r"\label{eq:a}x",
    "a% why\nb",
    r"\operatorname*{argmin}_x",
    r"\left.x\right|_0",
    r"\left\langle x\right\rangle",
    r"\alpha b\beta 2",
]


@pytest.mark.parametrize("tex", SAME)
def test_what_is_opened_comes_back(tex):
    once = F.to_tex(F.parse(tex))
    assert F.to_tex(F.parse(once)) == once
    assert "".join(once.split()) == "".join(tex.split())


@pytest.mark.parametrize("tex", [r"\frac{a}", "{a", "a}", r"\left(a", r"\begin{pmatrix}a", r"\sqrt[3", "x^", r"\end{x}"])
def test_what_is_not_finished_is_an_error(tex):
    with pytest.raises(F.FormulaError):
        F.parse(tex)


def test_other_kinds_of_tex():
    row = F.parse(r"\frac{a}{b} + \sqrt[3]{x} + \begin{bmatrix}1&2\\3&4\end{bmatrix} + \text{so} + \mathbf{v}")
    plain = F.to_tex(row, "plain")
    assert r"{a \over b}" in plain and r"\root 3 \of {x}" in plain and r"\left[\matrix{1 & 2 \cr 3 & 4 \cr}\right]" in plain
    assert r"\hbox{so}" in plain and r"{\bf v}" in plain
    assert r"\startmatrix[left={\left[},right={\right]}] \NC 1 \NC 2 \NR" in F.to_tex(row, "context")
    assert F.to_tex(F.parse(r"{a \over b}")) == r"\frac{a}{b}"


def test_packages():
    assert F.packages(F.parse(r"\mathbb{R}\binom{a}{b}")) == ["amsmath", "amssymb"]
    assert F.packages(F.parse(r"\frac{a}{b}\sum x")) == []


TEXT = r"""Costs \$5 and $a+b$ and \verb|$no$|. % $not$
\begin{verbatim}
$no$
\end{verbatim}
\[ x \] \begin{equation}\label{e} y \end{equation}
\begin{align*} a &= b \\ c &= d \end{align*} $$z$$ \(w\)"""


@pytest.mark.parametrize(
    "word,kind,body",
    [("+b", "inline", "a+b"), ("x \\]", "display", " x "), (" y ", "equation", "\\label{e} y "), ("c &", "align*", None), ("z$$", "display", "z"), ("w\\)", "inline", "w")],
)
def test_the_formula_at_the_cursor(word, kind, body):
    found = F.formula_at(TEXT, TEXT.index(word) + 1)
    assert found.kind == kind and (body is None or found.body == body) and TEXT[found.inner[0] : found.inner[1]] == found.body


@pytest.mark.parametrize("word", ["$5", "$no$|", "$not$", "$no$\n", "Costs"])
def test_no_formula(word):
    assert F.formula_at(TEXT, TEXT.index(word) + 1) is None


def test_lines_of_a_formula():
    row = F.parse("a &= b \\\\ c &= d \\\\", lines=True)
    assert F.to_tex(row).split() == "a & =b \\\\ c & =d".split()


def test_wrapping():
    assert F.wrap("x", "inline") == "$x$" and F.wrap("x", "display", "plain").startswith("$$")
    assert "\\startplaceformula" in F.wrap("x", "equation", "context") and "\\begin{equation}" in F.wrap("x", "equation")


# ── the window ──


@pytest.fixture
def colours():
    widgets = pytest.importorskip("PySide6.QtWidgets")
    from opentex.gui.theme import colors_for

    app = widgets.QApplication.instance() or widgets.QApplication([])
    yield colors_for(False)
    app.processEvents()


@pytest.fixture
def canvas(colours):
    from opentex.gui.formula import Canvas

    c = Canvas(colours)
    c.resize(500, 200)
    return c


def _type(widget, text):
    from PySide6.QtTest import QTest

    QTest.keyClicks(widget, text)


def _key(widget, key, *mods):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    QTest.keyClick(widget, getattr(Qt, "Key_" + key), mods[0] if mods else Qt.NoModifier)


def _tex(c):
    return F.to_tex(c.root)


def test_typing_a_formula(canvas):
    from PySide6.QtCore import Qt

    _type(canvas, "x^2 ")
    _type(canvas, "+")
    _key(canvas, "F", Qt.ControlModifier)
    _type(canvas, "a")
    _key(canvas, "Tab")
    _type(canvas, "\\beta ")
    _key(canvas, "Right")
    _type(canvas, "sinx")
    assert _tex(canvas) == r"x^2 + \frac{a}{\beta}\sin x"
    canvas.undo()
    assert _tex(canvas) == r"x^2 + \frac{a}{\beta}\sin"
    canvas.redo()
    assert _tex(canvas).endswith("x")


def test_greek_scripts_and_removing(canvas):
    from PySide6.QtCore import Qt

    _key(canvas, "G", Qt.ControlModifier)
    _type(canvas, "a")
    _type(canvas, "_i")
    _key(canvas, "Space")
    _type(canvas, "^n")
    assert _tex(canvas) == r"\alpha_i^n"
    _key(canvas, "Backspace")
    _key(canvas, "Space")
    _key(canvas, "Backspace")  # shows what would go
    assert canvas.selection() == (1, 2)
    _key(canvas, "Backspace")
    assert _tex(canvas) == r"\alpha"


def test_a_selection_goes_into_the_new_piece(canvas):
    _type(canvas, "a+b")
    canvas.select_all()
    canvas.insert_tex("\\sqrt{}")
    assert _tex(canvas) == r"\sqrt{a + b}"
    canvas.select_all()
    canvas.script("^")
    _type(canvas, "2")
    assert _tex(canvas) == r"\sqrt{a + b}^2"


def test_matrices_grow_and_shrink(canvas):
    canvas.insert_tex("\\begin{pmatrix}1&2\\\\3&4\\end{pmatrix}")
    canvas.at = (canvas.root[0].slots[3], 0)
    canvas.grid("+col")
    canvas.grid("+row")
    assert (canvas.root[0].cols, len(canvas.root[0].slots)) == (3, 9)
    canvas.grid("-col")
    canvas.grid("-row")
    assert _tex(canvas) == r"\begin{pmatrix} 1 & 2 \\ 3 & 4 \end{pmatrix}"


def test_every_place_can_be_reached(canvas):
    canvas.set_formula(F.parse(r"\frac{a}{\sqrt[3]{b}}^{x_1}\hat{y}\begin{cases}1&2\\3&4\end{cases}\left(\binom nk\right)\foo{x}"))
    canvas.at = (canvas.root, 0)
    seen = {id(canvas.root)}
    for _ in range(80):
        canvas.step(1)
        assert canvas.cursor_rect().height() > 0
        seen.add(id(canvas.at[0]))
    assert canvas.at == (canvas.root, len(canvas.root))
    assert seen == {id(r) for r, *_ in canvas._rows}
    for _ in range(80):
        canvas.step(-1)
    assert canvas.at[0] is canvas.root and canvas.at[1] == 0
    canvas.grab()


def test_every_entry_of_the_palettes_is_tex(colours):
    from opentex.gui.formula import PALETTES, Palette

    p = Palette(colours)
    for i in range(len(PALETTES)):
        p.tabs.setCurrentIndex(i)
        for tex, _, _ in p.entries(i):
            assert not any(n.kind == "raw" for n in F.parse(tex)), tex


def test_searching_the_pieces(colours):
    from opentex.gui.formula import NAMES, PALETTES, Palette

    p = Palette(colours)
    pieces = [t for name, items in PALETTES if name != "Logic" and items[0][0] in "\\^_" and items[0][1:] not in F.FUNCTIONS for t in items]
    assert set(pieces) == set(NAMES)
    assert {"\\infty", "\\sum_{}^{\\infty}"} <= {t for t, *_ in p.entries(1)}
    first = {"infinity": "\\infty", "infty": "\\infty", "series": "\\sum_{}^{\\infty}", "square root": "\\sqrt{}", "alpha": "\\alpha", "\\alpha": "\\alpha", "sin": "\\sin"}
    for words, tex in first.items():
        assert p.found(words)[0][0] == tex, words
    assert [t for t, *_ in p.found("infinity")] == ["\\infty", "\\sum_{}^{\\infty}"]
    assert p.found("zzz") == []
    got = []
    p.chosen.connect(got.append)
    p.search.setText("bold letters")
    p.search.returnPressed.emit()
    assert got == ["\\mathbf{}"] and p.search.text() == ""
    p.search.setText("zzz")
    p.search.returnPressed.emit()
    assert len(got) == 1
    p.tabs.tabBarClicked.emit(1)
    assert p.search.text() == ""


def test_chevrons_where_the_tabs_go_on(colours):
    from PySide6.QtWidgets import QApplication

    from opentex.gui import motion
    from opentex.gui.formula import Palette

    p = Palette(colours)
    p.resize(520, 300)
    p.show()
    QApplication.processEvents()
    strip, bar, before = p.strip, p.strip.horizontalScrollBar(), motion.enabled
    motion.enabled = False
    try:
        assert strip.on.isVisible() and not strip.back.isVisible()
        strip.on.click()
        assert bar.value() > 0 and strip.back.isVisible()
        p.tabs.setCurrentIndex(p.tabs.count() - 1)
        assert bar.value() == bar.maximum() and strip.back.isVisible() and not strip.on.isVisible()
        p.tabs.setCurrentIndex(0)
        assert bar.value() == 0 and strip.on.isVisible() and not strip.back.isVisible()
        p.resize(2000, 300)
        QApplication.processEvents()
        assert not strip.on.isVisible() and not strip.back.isVisible()
    finally:
        motion.enabled = before
        p.close()


def test_logic_from_classical_to_fuzzy(colours):
    from PySide6.QtWidgets import QLabel, QToolButton

    from opentex.gui.formula import LOGIC, PALETTES, Palette, _shown

    p = Palette(colours)
    at = [name for name, _ in PALETTES].index("Logic")
    p.tabs.setCurrentIndex(at)
    heads = [w.text() for w in p.area.widget().findChildren(QLabel)]
    assert heads == [title for title, _ in LOGIC]
    assert len(p.area.widget().findChildren(QToolButton)) == len(p.entries(at)) == sum(len(some) for _, some in LOGIC)
    for tex, name, _ in p.entries(at):
        assert name and _shown(tex, "typst"), tex
    assert "\\otimes" in {t for t, *_ in p.found("t-norm")} & {t for t, *_ in p.found("tensor")} & {t for t, *_ in p.found("fuzzy")}
    assert {n for _, n, _ in p.found("modus ponens")} == {"modus ponens, affirming the antecedent", "fuzzy modus ponens, with degrees of truth"}
    assert dict((t, k) for t, _, k in p.entries(at))["\\nVdash"] == "amssymb"


def test_the_cursor_goes_into_an_empty_box_within_a_piece(canvas):
    canvas.insert_tex("\\left[\\!\\left[\\right]\\!\\right]")
    canvas.type_text("p")
    assert F.to_tex(canvas.root).replace(" ", "") == "\\left[\\!\\left[p\\right]\\!\\right]"


def test_formulas_are_kept_for_later(colours, tmp_path, monkeypatch):
    from opentex.core.settings import Settings
    from opentex.gui.editor import CodeEditor
    from opentex.gui.formula import Archive, FormulaEditor, archived

    monkeypatch.setattr(Settings, "path", classmethod(lambda cls: tmp_path / "settings.json"))
    s = Settings()
    editor = CodeEditor(colours)

    def opened(text: str, dialect: str = "latex"):
        editor.setPlainText(text)
        w = FormulaEditor(editor, dialect, colours, None, s)
        return w, Archive(s, dialect, w._to_keep, colours, w)

    w, a = opened("")
    assert not a.b_save.isEnabled() and a.entries == []
    w.tex.setPlainText("\\frac{1}{2")
    assert w._to_keep() is None  # not complete
    w.tex.setPlainText("\\frac{1}{2}")
    a.save()
    a.save()  # the same one is not kept twice
    w.tex.setPlainText("\\alpha")
    a.save()
    assert [b.code for b, _ in a.entries] == ["\\alpha", "\\frac{1}{2}"]
    assert [f["code"] for f in Settings.load().formulas] == ["\\alpha", "\\frac{1}{2}"] and time.time() - s.formulas[0]["time"] < 60
    w.tex.setPlainText("x+")
    a.chosen.connect(w._take)
    a.entries[1][0].click()
    assert w.tex.toPlainText().replace(" ", "") == "x+\\frac{1}{2}"
    w, a = opened("$ x $", "typst")
    assert [b.code for b, _ in a.entries] == ["alpha", "1/2"]  # in the file's language
    assert archived({"code": "1/2", "dialect": "typst"}, "latex") == "\\frac{1}{2}"
    a.entries[0][1].click()
    assert [b.code for b, _ in a.entries] == ["1/2"] == [archived(f, "typst") for f in Settings.load().formulas]
    w, a = opened("\\begin{align}a&=b\\\\c&=d\\end{align}")
    a.save()
    assert s.formulas[0]["code"].startswith("\\begin{aligned}")  # whole by itself


def test_a_popover_goes_where_there_is_room(colours):
    from PySide6.QtWidgets import QPushButton, QWidget

    from opentex.core.settings import Settings
    from opentex.gui.bubble import ABOVE, BELOW
    from opentex.gui.formula import Archive

    win = QWidget()
    b = QPushButton("x", win)
    area = win.screen().availableGeometry()
    win.resize(200, 40)
    for y, side in ((area.top() + 10, BELOW), (area.bottom() - 60, ABOVE)):
        win.move(300, y)
        win.show()
        a = Archive(Settings(), "latex", lambda: None, colours, win)
        a.show_at(b)
        size = a.size()
        a.settle()
        assert a._side == side and a.size() == size and area.contains(a.geometry())
        a.close()
