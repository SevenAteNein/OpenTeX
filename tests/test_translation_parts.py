"""What people really write: the commands of common packages, documents in several files, and Plain TeX and ConTeXt by hand."""

import json
import re
import shutil

import pytest

from opentex.core import dialects, formula, readers, rewrite, translate, tree, writers

pandoc = pytest.mark.skipif(not shutil.which("pandoc"), reason="needs Pandoc")


# ── packages ──


@pytest.mark.parametrize(
    "said, made",
    [
        (r"\qty{4.03 \pm 0.02}{\second\squared\per\metre}", r"4.03 \pm 0.02\,\mathrm{s}^{2}\,\mathrm{m}^{-1}"),
        (r"\SI{9.81}{m.s^{-2}}", r"9.81\,\mathrm{m}\,\mathrm{s}^{-2}"),
        (r"\num{1.5e-3}", r"1.5 \times 10^{-3}"),
        (r"\ang{10}", r"10^{\circ}"),
        (r"\qty{20}{\degreeCelsius}", r"20{}^{\circ}\mathrm{C}"),
        (r"\unit{\kilo\gram\per\cubic\metre}", r"\mathrm{kg}\,\mathrm{m}^{-3}"),
        (r"\qtyrange{1}{2}{\kilo\hertz}", r"1\text{–}2\,\mathrm{kHz}"),
    ],
)
def test_quantities(said, made):
    assert rewrite.quantities(said) == made


def test_other_packages():
    tex = rewrite.delimiters("\\DeclarePairedDelimiter{\\abs}{\\lvert}{\\rvert}\n$\\abs*{x} + \\abs[\\big]{y}$")
    assert "\\newcommand{\\abs}[1]{\\left\\lvert #1\\right\\rvert}" in tex and "$\\abs{x} + \\abs{y}$" in tex
    tex = rewrite.boxed_theorems("\\newtcbtheorem{thm}{Theorem}{red}{t}\n\\begin{thm}{Big}{a}x\\end{thm}\\begin{thm*}{Free}{}y\\end{thm*}")
    assert "\\newtheorem{thm}{Theorem}" in tex and "\\begin{thm}[Big]\\label{t:a}x" in tex and "\\begin{thm*}[Free]y" in tex
    tex = rewrite.bibliography("See \\cite{b} and \\citep[p.~3]{a,b}.\\begin{thebibliography}{9}\\bibitem{a} One.\\bibitem{b} Two.\\end{thebibliography}")
    assert "See [2] and [1, 2, p.~3]." in tex and "\\item[{[2]}] Two." in tex and "\\section*{References}" in tex
    tex = rewrite.front("\\abstract{Short {\\em one}.}\\keywords{a, b}\n\\begin{document}\nx\\end{document}")
    assert tex.index("\\begin{document}") < tex.index("Short {\\em one}.") < tex.index("\\textbf{Keywords:} a, b")
    assert rewrite.columns_of_numbers("\\begin{tabular}{@{}S[table-format=1.3]Sl@{}}") == "\\begin{tabular}{@{}rrl@{}}"
    tex = rewrite.poster("\\column{0.5}\\block{Method}{We {\\bf {really}} did. \\innerblock{In}{side}}")
    assert "\\section*{Method}" in tex and "We {\\bf {really}} did." in tex and "\\textbf{In}" in tex and "\\column" not in tex


# ── LaTeX's classes ──

ARTICLE = r"""\documentclass[11pt]{article}
\title{A {\em big} title}
\author{Ada \and Ben}
\date{May}
\begin{document}
\maketitle
\begin{abstract}
In short.
\end{abstract}
Words.
\end{document}
"""


def test_a_class_that_fits():
    new = dialects.changed_class(ARTICLE, "revtex")
    # REVTeX knows neither the title nor the authors before the document begins, and wants the abstract before the title is made.
    order = ["{revtex4-2}", "\\begin{document}", "\\title{A {\\em big} title}", "\\author{Ada}", "\\author{Ben}", "\\date{May}", "\\begin{abstract}", "\\maketitle", "Words."]
    assert [new.index(x) for x in order] == sorted(new.index(x) for x in order)
    a, b, words = dialects.class_change(ARTICLE, "revtex")
    assert ARTICLE[:a] + words + ARTICLE[b:] == new
    back = dialects.changed_class(new, "latex")
    assert "\\author{Ada \\and Ben}" in back and back.index("\\maketitle") < back.index("\\begin{abstract}")
    assert dialects.class_change(ARTICLE, "latex") is None


# ── Plain TeX and ConTeXt ──

PLAIN = r"""\font\big=cmbx17
\def\R{{\bf R}}
\centerline{\big On Numbers}
\beginsection 1. Introduction

Let $x\in\R$ be {\it small}. Na\"\i ve caf\'e.
Then $${a\over b}=\sum_{n=0}^\infty{n\choose 2}\eqno(1)$$
follows from $|x|=\cases{x&if $x\ge0$\cr -x&otherwise\cr}$ and more.

\input part

\item{(a)} first
\item{(b)} second
\itemitem{--} deeper

\halign{\hfil#&\quad#\hfil\cr
Name&Value\cr
one&1\cr}
\bye
"""
FROM_PLAIN = [
    r"\textbf{On Numbers}",
    r"\section{Introduction}",
    r"\emph{small}",
    r"Na\"{i}ve caf\'{e}",
    r"\frac{a}{b}",
    r"\binom{n}{2}",
    r"\begin{cases} x&\text{if }x\ge0 \\ -x&\text{otherwise} \end{cases}$ and more",
    r"\section{A part}",
    r"Words of the part.",
    r"[label=(\alph*)]",
    r"\begin{tabular}{rl}",
    r"Name & Value",
    r"deeper",
]
CONTEXT = r"""\starttext
\startsubject[title={Before}]
Hello \bold{world} and {\em stress}, \type{a_b}.
\stopsubject
\component comp
See \in{Section}[sec:c], \about[sec:c].
\stoptext
"""
COMPONENT = r"""\startcomponent comp
\startchapter[title={Component},reference=sec:c]
Inside.
\stopchapter
\stopcomponent
"""


def test_plain_by_hand(tmp_path):
    (tmp_path / "part.tex").write_text("\\beginsection 2. A part\n\nWords of the part.\n\n", encoding="utf-8")
    tex, unknown = readers.read(tree.whole(PLAIN, tmp_path, tmp_path), "plain")
    assert not unknown
    assert [x for x in FROM_PLAIN if x not in tex] == []


def test_context_by_hand(tmp_path):
    (tmp_path / "comp.mkiv").write_text(COMPONENT, encoding="utf-8")
    tex, unknown = readers.read(tree.whole(CONTEXT, tmp_path, tmp_path), "context")
    assert not unknown
    wanted = [r"\section*{Before}", r"Hello \textbf{world} and \emph{stress}, \texttt{a\_b}.", "Inside.", r"Section~\ref{sec:c}, ``Component''."]
    assert [x for x in wanted if x not in tex] == []
    assert "stopcomponent" not in tex
    missing, unknown = readers.read("\\starttext\nA \\input nowhere\n B\n\\stoptext", "context")
    assert unknown == {"input"} and "nowhere" not in missing


def test_formulas_that_plain_tex_and_context_lack():
    row = formula.parse(r"\begin{cases} x & \text{if } x \ge 0 \\ y & \text{otherwise} \end{cases}")
    assert "if $x \\ge 0$" in formula.to_tex(row, "plain") and "$" not in formula.to_tex(row, "context")
    assert "\\mfunction{rank}" in formula.to_tex(formula.parse(r"\operatorname{rank} A"), "context")
    assert readers.context_math("\\mfunction{rank} A") == "\\operatorname{rank} A"
    assert "\\gneq" in writers._CONTEXT_LACKS and "\\iint" in writers.DEFINITIONS


# ── what is lost is said ──

MIXED = r"""\documentclass{article}
\usepackage{siunitx,enumitem}
\pagestyle{empty}
\newlength{\mine}
\title{T}\author{A}\affiliation{Uni}
\begin{document}
\maketitle
a\texteuro b x\textendash y \fbox{box} \marginpar{beside} \textbar7 \verb|\dag| $m = \qty{2}{\kilo\gram}$ \unheard{gone}\vspace{1cm}

\begin{tabular}{ll}\toprule a&b\\\cmidrule(lr){1-2} \multicolumn{2}{c}{both}\\\bottomrule\end{tabular}

\begin{enumerate}[label=(\alph*), start=3]
\item three
\end{enumerate}
\end{document}
"""


def test_named():
    assert tree.named(["b", "a", "b"]) == ["\\a, \\b"]
    assert tree.named([]) == []
    assert tree.named("abcdefgh")[0].endswith("\\f, …")


@pandoc
def test_nothing_goes_without_a_word(tmp_path):
    doc, lost = translate._read_latex(MIXED, tmp_path, tmp_path, tmp_path)
    assert lost == ["\\unheard"]  # but \affiliation came along
    said = tree.plain_text(doc["blocks"])
    assert [x for x in ("a€b", "x–y", "box", "beside", "|7", "\\dag", "2\\,\\mathrm{kg}", "both") if x not in said] == []
    assert "1-2" not in said and "lr" not in said
    lists = re.findall(r'"OrderedList", "c": \[\[(\d+), \{"t": "(\w+)"', json.dumps(doc))
    assert lists == [("3", "LowerAlpha")]


@pandoc
def test_symbols_that_typst_renamed(tmp_path):
    tex = r"\documentclass{article}\begin{document}The sect. $A \cap B \otimes \langle c \rangle \odot \hbar$ and \verb|x|.\end{document}"
    (tmp_path / "a.tex").write_text(tex, encoding="utf-8")
    translate._step(tmp_path / "a.tex", tmp_path / "a.typ", tmp_path)
    text = (tmp_path / "a.typ").read_text(encoding="utf-8")
    assert "The sect." in text and re.search(r"A (?:∩|inter) B (?:⊗|times\.o) ⟨ *c *⟩ (?:⊙|dot\.o) ℏ", text), text


def test_words_that_texmacs_did_not_take():
    words = "several different words that every single version should surely contain because people wrote them down here with great care and patience today again"
    doc = {"blocks": [tree.el("Para", tree.words(words))], "meta": {}}
    assert translate._missing(doc, b"<\\body> " + words.encode() + b" </body>") == 0
    assert translate._missing(doc, b"<\\body> several different </body>") > 0.8


@pandoc
def test_a_typst_document_that_reads_others(tmp_path):
    from opentex.core.project import create_project
    from opentex.core.translate import translate as translated

    p = create_project(tmp_path, "Demo", "blank")
    (p.root / "parts").mkdir()
    p.write_text("look.typ", "#let formatted(body) = {\n  set page(margin: 2cm)\n  body\n}\n")
    p.write_text("parts/two.typ", "= Second\n#include \"three.typ\"\n")
    p.write_text("parts/three.typ", "Third.\n")
    p.write_text("main.typ", '#import "look.typ": formatted\n#show: formatted\n= First\nWords.\n#include "parts/two.typ"\n')
    p.meta.main, p.meta.format = "main.typ", "typst"
    made = p.read_text(translated(p, "latex").main)
    assert all(w in made for w in ("section{First}", "Words.", "section{Second}", "Third."))
