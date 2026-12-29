"""Figures, tables, and ornaments in Typst: core/assets_typst.py"""

import json
import shutil
import subprocess
from importlib import resources

import pytest

from opentex.core import assets, dialects  # noqa: F401
from opentex.core import assets_typst as A

DOC = """#set page(width: 12cm)
#let logo = image("logo.png") // not a place in the document
= One
See @fig:one, #ref(<fig:one>) (or not). // #image("no.png")
#figure(
  image("a.png", width: 80%), // keep
  caption: [A _fine_ picture (really)],
  placement: top,
) <fig:one>

Text #image("b.png", height: 1cm) goes on, `#image("x.png")`.

#figure(
  table(
    columns: (auto, 1fr, auto),
    align: (left, center, right),
    inset: 4pt,
    stroke: none,
    table.hline(),
    table.header([Name], table.cell(colspan: 2)[Both]),
    table.hline(stroke: 0.5pt),
    [a, b], [1 (one)], [$x^2, y$],
    [c], table(columns: 2, [i], [j]), [3],
    table.hline(),
  ),
  caption: "Numbers",
)

#table(columns: 2, [a], [b], [c])
"""


def found(text, n=None):
    all_ = A.find_assets(text)
    return all_ if n is None else all_[n]


def grid(text, a):
    return [[c.text for c in r] for r in A.read_grid(text, a).rows]


def test_what_is_found():
    assert [(a.kind, a.env, a.line, A.position(DOC, a)) for a in found(DOC)] == [
        ("figure", "figure", 5, "float"),
        ("figure", "", 11, "inline"),
        ("table", "table", 13, "here"),
        ("table", "", 29, "inline"),
    ]
    a = found(DOC, 0)
    assert a.label.of(DOC) == "fig:one" and a.images[0].file.of(DOC) == "a.png" and a.images[0].options.get("width") == "80%" and A.where(DOC, a) == "t"


def test_one_thing_at_a_time():
    a = found(DOC, 0)
    o = a.images[0].options
    assert assets.apply(DOC, o.change({"width": "5cm"})) == DOC.replace("80%", "5cm")
    assert assets.apply(DOC, o.change({"width": None})) == DOC.replace(", width: 80%", "")
    assert assets.apply(DOC, o.change({"alt": 'A "b"'})) == DOC.replace("80%)", '80%, alt: "A \\"b\\"")')
    assert assets.apply(DOC, A.set_caption(DOC, a, "New")) == DOC.replace("A _fine_ picture (really)", "New")
    assert assets.apply(DOC, A.set_caption(DOC, a, "")) == DOC.replace("  caption: [A _fine_ picture (really)],\n", "")
    assert assets.apply(DOC, A.set_label(DOC, a, "fig two")) == DOC.replace("fig:one", "fig-two")
    t = found(DOC, 2)
    assert assets.apply(DOC, A.set_label(DOC, t, "tab")).count('caption: "Numbers",\n) <tab>\n') == 1
    here = assets.apply(DOC, A.set_position(DOC, a, "here"))
    assert here == DOC.replace("  placement: top,\n", "")
    wide = assets.apply(here, A.set_position(here, found(here, 0), "wide", "tb"))
    assert '  placement: auto,\n  scope: "parent",\n' in wide and A.position(wide, found(wide, 0)) == "wide"
    assert '#figure(\n  image("b.png", height: 1cm),\n)' in assets.apply(DOC, A.set_position(DOC, found(DOC, 1), "here"))


def test_grids():
    a = found(DOC, 2)
    g = A.read_grid(DOC, a)
    assert grid(DOC, a) == [["Name", "Both"], ["a, b", "1 (one)", "$x^2, y$"], ["c", "table(columns: 2, [i], [j])", "3"]]
    assert g.style() == "booktabs" and [c.kind for c in g.columns] == ["l", "c", "r"] and A.nested(DOC, a) == [[(2, 1)]]
    assert assets.apply(DOC, A.set_cell(g, 1, 1, "7")) == DOC.replace("1 (one)", "7")
    A.add_row(g, 3)
    A.add_column(g, 3)
    text = assets.apply(DOC, A.write_grid(DOC, a, g))
    b = found(text, 2)
    assert A.read_grid(text, b).style() == "booktabs" and len(grid(text, b)) == 4 and "inset: 4pt" in text
    deep = A.within(DOC, a, [(2, 1)])
    assert grid(DOC, deep) == [["i", "j"]]
    assert "[i], [z]" in assets.apply(DOC, A.set_cell(A.read_grid(DOC, deep), 0, 1, "z"))
    more = assets.apply(DOC, A.put_table(DOC, a, 1, 0))
    assert grid(more, A.within(more, found(more, 2), [(1, 0)])) == [["a, b", ""], ["", ""]]
    flat = assets.apply(more, A.dissolve(more, found(more, 2), 1, 0))
    assert grid(flat, found(flat, 2)) == grid(DOC, a)
    assert assets.apply(DOC, A.dissolve(DOC, a, 2, 1)).count("[i j]") == 1
    alone = found(DOC, 3)
    assert A.read_grid(DOC, alone).style() == "lines" and grid(DOC, alone) == [["a", "b"], ["c"]]


def test_side_by_side():
    text = assets.apply(DOC, A.add_beside(DOC, found(DOC, 0), "c.png"))
    assert 'grid(columns: (1fr, 1fr), gutter: 1em, image("a.png", width: 100%), image("c.png", width: 100%))' in text
    text = assets.apply(text, A.add_beside(text, found(text, 0), "d.png"))
    assert "(1fr, 1fr, 1fr)" in text and len(found(text, 0).images) == 3
    own = assets.apply(text, A.set_each(text, found(text, 0), True))
    a = found(own, 0)
    assert A.each(a) and a.caption.of(own).startswith("A _fine_")
    own = assets.apply(own, A.set_caption(own, a.images[1].part, "Middle"))
    back = assets.apply(own, A.set_each(own, found(own, 0), False))
    assert "caption: [A _fine_ picture (really). (b) Middle]" in back and not A.each(found(back, 0))


def test_a_large_letter_and_ornaments():
    text = "= Title\nOnce upon a time.\nIt was.\n\nNext."
    made = assets.apply(text, A.lettrine_at(text, 12))
    assert made == "= Title\n#dropcap(height: 2, gap: 4pt)[Once upon a time.\nIt was.]\n\nNext." and A.packages(made) == ["droplet"]
    a = found(made, 0)
    assert a.env == "lettrine" and assets.apply(made, A.remove(made, a)) == text
    code = A.ornament("ornaments/aldine.svg")
    a = found(f"x {code} y", 0)
    assert (a.kind, a.env, a.values[0].of(f"x {code} y")) == ("ornament", "svg", "ornaments/aldine.svg")


@pytest.mark.skipif(not shutil.which("typst"), reason="Typst is not installed")
def test_typst_takes_what_is_written(tmp_path):
    (tmp_path / "ornaments").mkdir()
    entry = json.loads((resources.files("opentex") / "data" / "ornaments.json").read_text(encoding="utf-8"))[30]
    (tmp_path / A.file_of(entry)).write_text(A.svg_of(entry))
    for n in "abcd":
        (tmp_path / f"{n}.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="40" height="30"><rect width="40" height="30"/></svg>')
    text = DOC.replace(".png", ".svg").replace('#let logo = image("logo.svg")', "").replace('`#image("x.svg")`', "")
    for step in (
        lambda t: A.add_beside(t, found(t, 0), "c.svg"),
        lambda t: A.set_each(t, found(t, 0), True),
        lambda t: A.set_caption(t, found(t, 0).images[0].part, "Left"),
        lambda t: A.set_position(t, found(t, 0), "wide", "b"),
        lambda t: A.put_table(t, found(t, 2), 1, 1),
        lambda t: A.set_label(t, found(t, 2), "tab"),
        lambda t: A.set_position(t, found(t, 1), "float"),
        lambda t: found(t, 0).images[1].options.change({"alt": "x"}),
    ):
        text = assets.apply(text, step(text))
    for style in ("lines", "none", "booktabs"):
        g = A.new_grid(3, 3)
        A.set_style(g, style)
        A.merge(g, 0, 0, 1)
        g.columns[2].kind = "r"
        text += "\n" + A.table(g, "here", "", f"T [x] {style}", f"t-{style}") + "\n"
        assert A.read_grid(text, found(text)[-1]).style() == style
    text += A.figure(["a.svg", "b.svg"], "here", "", "", "Two", "f", ["l", "r"]) + "\n" + A.ornament(A.file_of(entry)) + A.ornament(A.file_of(entry), "break", "width: 3cm")
    (tmp_path / "t.typ").write_text(text)
    r = subprocess.run(["typst", "compile", "t.typ"], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
