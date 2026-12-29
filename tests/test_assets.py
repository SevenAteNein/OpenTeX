"""Figures, tables, and ornaments in the source: core/assets.py"""

import re
from pathlib import Path

import pytest

from conftest import needs_tex
from opentex.core import assets as A
from opentex.core.compiler import compile_project
from opentex.core.project import create_project

DOC = r"""\documentclass{article}
\newcommand{\logo}{\includegraphics{logo}} % not a place in the document
\begin{document}
See Figures~\ref{fig:one} and \cref{tab:t,fig:one}. % \includegraphics{no}
\begin{figure}[tb]   % keep me
  \centering
  \includegraphics[ width = 5cm , trim={1 2 3 4}, clip]{pics/a.png}
  \caption[Short]{A \emph{fine} picture}\label{fig:one}
\end{figure}
\begin{wrapfigure}{r}{0.3\textwidth}
  \includegraphics[width=\linewidth]{b}
\end{wrapfigure}
Text \includegraphics{c.pdf} goes on.
\begin{table}
  \caption{Numbers}
  \begin{tabular}{@{}l|cr@{}}
    \toprule
    Name & \multicolumn{2}{c}{Both} \\
    \cmidrule(lr){2-3}
    a \& b & 1 & 2 \\[2pt]
    c   &  {x & y}  & 3 \\
    \bottomrule
  \end{tabular}
\end{table}
\lettrine[lines=3]{O}{nce} upon a time \ding{167} there was \adfhangingflatleafright, and \pgfornament[width=2cm]{88}.
\begin{verbatim}
\includegraphics{nothing}
\end{verbatim}
\end{document}
"""


def found(text, n=None):
    all_ = A.find_assets(text)
    return all_ if n is None else all_[n]


def test_what_is_found():
    got = [(a.kind, a.env, a.line, A.position(DOC, a) if a.kind != "ornament" else a.title(DOC)) for a in found(DOC)]
    assert got == [
        ("figure", "figure", 5, "float"),
        ("figure", "wrapfigure", 10, "right"),
        ("figure", "", 13, "inline"),
        ("table", "table", 14, "float"),
        ("ornament", "lettrine", 25, "Once"),
        ("ornament", "ding", 25, "\\ding{167}"),
        ("ornament", "adfhangingflatleafright", 25, "\\adfhangingflatleafright"),
        ("ornament", "pgfornament", 25, "\\pgfornament[width=2cm]{88}"),
    ]
    one = found(DOC, 0)
    assert one.title(DOC) == "A fine picture" and one.label.of(DOC) == "fig:one" and one.placement.of(DOC) == "tb"
    assert {k: v for k, (_, v) in one.images[0].options.own.items()} == {"width": "5cm", "trim": "1 2 3 4", "clip": "true"}


@pytest.mark.parametrize(
    "new,out",
    [
        ({"width": "4cm"}, "[ width=4cm , trim={1 2 3 4}, clip]"),
        ({"width": None}, "[ trim={1 2 3 4}, clip]"),
        ({"trim": None, "clip": None}, "[ width = 5cm ]"),
        ({"angle": "90"}, "[ width = 5cm , trim={1 2 3 4}, clip,angle=90]"),
        ({"width": None, "trim": None, "clip": None}, ""),
        ({"width": None, "trim": None}, "[ clip]"),
        ({"width": "5cm"}, "[ width = 5cm , trim={1 2 3 4}, clip]"),
    ],
)
def test_one_option_at_a_time(new, out):
    text = A.apply(DOC, found(DOC, 0).images[0].options.change(new))
    assert text == DOC.replace("[ width = 5cm , trim={1 2 3 4}, clip]", out)
    assert found(text, 0).images[0].file.of(text) == "pics/a.png"


def test_captions_and_labels():
    a = found(DOC, 0)
    assert A.apply(DOC, A.set_caption(DOC, a, "New")) == DOC.replace("A \\emph{fine} picture", "New")
    assert A.apply(DOC, A.set_caption(DOC, a, "")) == DOC.replace("\\caption[Short]{A \\emph{fine} picture}", "")
    renamed = A.apply(DOC, A.set_label(DOC, a, "fig: two"))
    assert renamed == DOC.replace("fig:one", "fig:-two") and renamed.count("fig:-two") == 3
    w = found(DOC, 1)
    text = A.apply(DOC, A.set_caption(DOC, w, "Beside"))
    assert "  \\includegraphics[width=\\linewidth]{b}\n  \\caption{Beside}\n\\end{wrapfigure}" in text
    text = A.apply(text, A.set_label(text, found(text, 1), "fig:b"))
    assert "\\caption{Beside}\\label{fig:b}\n" in text
    assert A.apply(text, A.set_label(text, found(text, 1), "")).count("\\label") == 1
    t = found(DOC, 3)
    assert A.apply(DOC, A.set_label(DOC, t, "tab:t")).count("\\caption{Numbers}\\label{tab:t}") == 1
    assert A.apply(DOC, A.set_caption(DOC, t, "")) == DOC.replace("  \\caption{Numbers}\n", "")


def test_places():
    text = A.apply(DOC, A.set_position(DOC, found(DOC, 0), "left"))
    assert "\\begin{wrapfigure}{l}{5cm}   % keep me" in text and "[ width=\\linewidth , trim" in text
    assert A.position(text, found(text, 0)) == "left"
    back = A.apply(text, A.set_position(text, found(text, 0), "here"))
    assert "\\begin{figure}[H]   % keep me" in back and "[ width=5cm , trim" in back
    wide = A.apply(back, A.set_position(back, found(back, 0), "wide", "t"))
    assert "\\begin{figure*}[t]" in wide and wide.count("\\end{figure*}") == 1
    assert A.apply(wide, A.set_position(wide, found(wide, 0), "float", "tb")).count("\\begin{figure}[tb]   % keep me") == 1
    alone = A.apply(DOC, A.set_position(DOC, found(DOC, 2), "float", "h"))
    assert "\\begin{figure}[h]\n  \\centering\n  \\includegraphics{c.pdf}\n\\end{figure}" in alone
    assert A.alignment(DOC, found(DOC, 0)) == "center"
    assert "  \\raggedleft\n  \\includegraphics[ width" in A.apply(DOC, A.set_alignment(DOC, found(DOC, 0), "right"))
    assert A.apply(DOC, A.set_alignment(DOC, found(DOC, 0), "")) == DOC.replace("  \\centering\n", "", 1)
    two = A.apply(DOC, A.add_beside(DOC, found(DOC, 1), "d"))
    assert "[width=0.48\\linewidth]{b}\\hfill\n  \\includegraphics[width=0.48\\linewidth]{d}\n" in two and len(found(two, 1).images) == 2


def test_a_grid():
    a = found(DOC, 3)
    g = A.read_grid(DOC, a)
    assert [str(c) for c in g.columns] == ["@{}l", "|c", "r@{}"]
    assert [[c.text for c in r] for r in g.rows] == [["Name", "Both"], ["a \\& b", "1", "2"], ["c", "{x & y}", "3"]]
    assert g.rules == ["\\toprule", "\\cmidrule(lr){2-3}", "", "\\bottomrule"] and g.ends == ["\\\\", "\\\\[2pt]", "\\\\"]
    assert A.apply(DOC, A.set_cell(g, 1, 2, "7")) == DOC.replace("& 1 & 2 ", "& 1 & 7 ")
    assert A.apply(DOC, A.set_cell(g, 0, 1, "All")) == DOC.replace("{Both}", "{All}")
    A.add_row(g, 3)
    A.add_column(g, 1, "c")
    text = A.apply(DOC, A.write_grid(DOC, a, g))
    again = A.read_grid(text, found(text, 3))
    assert [[c.text for c in r] for r in again.rows] == [["Name", "", "Both"], ["a \\& b", "", "1", "2"], ["c", "", "{x & y}", "3"], ["", "", "", ""]]
    assert again.ends[1] == "\\\\[2pt]" and again.rules[1] == "\\cmidrule(lr){2-3}"


def test_rows_columns_and_lines():
    g = A.new_grid(3, 3)
    assert g.style() == "booktabs"
    for r in range(3):
        for c in range(3):
            g.rows[r][c].text = f"{r}{c}"
    A.merge(g, 0, 1, 2)
    assert [c.span for c in g.rows[0]] == [1, 2] and g.rows[0][1].text == "01 02"
    A.drop_column(g, 2)
    assert [c.span for c in g.rows[0]] == [1, 1] and [c.text for c in g.rows[1]] == ["10", "11"]
    A.merge(g, 0, 0, 1)
    A.split(g, 0, 1)
    assert [c.text for c in g.rows[0]] == ["00 01 02", ""]
    A.set_style(g, "lines")
    A.add_column(g, 2, "r")
    A.add_row(g, 0)
    assert g.style() == "lines" and "".join(map(str, g.columns)) == "|l|l|r|" and len(g.rules) == 5
    A.drop_column(g, 2)
    A.drop_row(g, 3)
    assert "".join(map(str, g.columns)) == "|l|l|" and g.style() == "lines"
    A.set_style(g, "none")
    assert "|" not in A.grid_whole(g) and "\\hline" not in A.grid_whole(g)


def test_percent_signs_are_not_comments():
    text = "\\begin{tabular}{lr}\n5\\% & 1 \\\\\n2 & 50\\,\\% \\\\\n\\end{tabular}"
    assert [[c.text for c in r] for r in A.read_grid(text, found(text, 0)).rows] == [["5\\%", "1"], ["2", "50\\,\\%"]]


def test_what_is_left_to_the_source():
    for inside in ("a & b \\\\% note\n", "a & b \\\\ % note\n", "\\begin{tabular}{c}x\\end{tabular} & b", "a & b & c & d & e"):
        text = f"\\begin{{tabular}}{{ll}}\n{inside}\n\\end{{tabular}}"
        assert A.read_grid(text, found(text, 0)) is None, inside
    text = "\\begin{tabular}{*{3}{c}} a & b & c \\end{tabular}"
    assert A.read_grid(text, found(text, 0)) is None


def test_from_a_spreadsheet():
    assert A.from_spreadsheet("Name\tShare\nA & B\t50%\n") == [["Name", "Share"], ["A \\& B", "50\\%"]]
    assert A.from_spreadsheet('a,b\n"x, y",$2') == [["a", "b"], ["x, y", "\\$2"]]
    assert A.from_spreadsheet("Just a sentence, with a comma.") is None


def test_a_large_first_letter():
    text = "\\section{One}\\label{s}\n\nÉtude is a word.\nMore.\n\n\\noindent It's here.\n\n\\LaTeX{} begins this."
    at = text.index("More")
    assert "\n\n\\lettrine{É}{tude} is a word." in A.apply(text, A.lettrine_at(text, at))
    assert "\\noindent \\lettrine{I}{t's} here." in A.apply(text, A.lettrine_at(text, text.index("here")))
    assert A.lettrine_at(text, len(text)) is None
    a = found(DOC, 4)
    assert "\nOnce upon a time" in A.apply(DOC, A.remove(DOC, a))
    assert "[lines=2]{O}" in A.apply(DOC, a.options.change({"lines": "2"}))


def _templates():
    root = Path(A.__file__).parents[1] / "data" / "templates"
    return sorted(root.glob("*/files/**/*.tex"))


def test_every_template_keeps_all_that_is_not_changed():
    seen = {"figure": 0, "table": 0}
    grids = 0
    for f in _templates():
        text = f.read_text(encoding="utf-8")
        for n, a in enumerate(found(text)):
            if a.kind == "ornament":
                continue
            seen[a.kind] += 1
            if a.caption:
                old = a.caption.of(text)
                there = A.apply(text, A.set_caption(text, a, "OTHER"))
                assert A.apply(there, A.set_caption(there, found(there, n), old)) == text.replace("{" + old + "}", "{" + old.strip() + "}", 1), f
            for img in a.images:
                there = A.apply(text, img.options.change({"angle": "7"}))
                assert there.count("angle=7") == 1 and len(found(there)) == len(found(text))
            if a.kind == "table" and (g := A.read_grid(text, a)):
                grids += 1
                there = A.apply(text, A.write_grid(text, a, g))
                h = A.read_grid(there, found(there, n))
                assert [[(c.text, c.span) for c in r] for r in h.rows] == [[(c.text, c.span) for c in r] for r in g.rows], f
                assert [" ".join(r.split()) for r in h.rules] == [" ".join(r.split()) for r in g.rules]
                squeeze = lambda t: re.sub(r"\s+", "", t)  # noqa: E731
                assert squeeze(there) == squeeze(text), f
    assert seen["table"] > 10 and grids > 10


@needs_tex
def test_tex_takes_what_is_written(tmp_path):
    g = A.new_grid(3, 3, "lines")
    for r, row in enumerate(g.rows):
        for c, cell in enumerate(row):
            cell.text = f"{r}{c}"
    A.merge(g, 0, 1, 2)
    parts = [
        A.figure(["example-image-a"], caption="One", label="fig:a"),
        A.figure(["example-image-a", "example-image-b"], position="here", caption="Two", own=["left", "right"]),
        A.figure(["example-image-a", "example-image-b"], position="wide"),
        A.figure(["example-image-a"], position="right", caption="Beside") + "\n" + "Words go around it. " * 60,
        A.figure(["example-image-a"], position="inline", width="1cm"),
        A.table(g, caption="Table", label="tab:x"),
        A.table(A.new_grid(2, 2, "none"), position="inline"),
        "\n\\lettrine[lines=3]{O}{nce} upon a time. " + "Words. " * 60,
    ]
    body = "\n\n".join(parts) + "\nSee \\ref{fig:a} and \\ref{tab:x}."
    for n, a in reversed(list(enumerate(found(body)))):  # and what it becomes elsewhere
        if a.env and A.position(body, a) == "float":
            body = A.apply(body, A.set_position(body, found(body, n), "here"))
    need = A.packages(body)
    assert {"graphicx", "wrapfig", "float", "subcaption", "lettrine"} <= set(need)
    p = create_project(tmp_path, "a", "blank")
    p.write_text("main.tex", "\\documentclass{article}\n" + "".join(f"\\usepackage{{{n}}}\n" for n in need) + "\\begin{document}\n" + body + "\n\\end{document}\n")
    r = compile_project(p, backend="engine")
    assert r.ok and not [d for d in r.diagnostics if d.severity == "error"], [d.message for d in r.diagnostics]
