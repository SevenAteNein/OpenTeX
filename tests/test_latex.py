from opentex.core.latex import analyze_latex, count_words, lint_latex, mask_latex, parse_bibtex, parse_magic_comments
from opentex.core.latex_data import commands, environments, expand_snippet

SRC = r"""% !TEX program = xelatex
% !BIB TS-program = biber
\documentclass{article}
\usepackage{amsmath,graphicx} % comment \section{Hidden}
\title{A \emph{Title}}
\newcommand{\R}{\mathbb{R}}
\begin{document}
\section{Intro}\label{sec:intro}
See \cref{sec:intro} and \cite{knuth84,lamport94}.
\begin{verbatim}
\section{Not a section}
\end{verbatim}
\subsection*{Details}
Text with $x^2$ math. \verb|\section{no}|
\input{chapters/one}
\end{document}
"""


def test_mask_keeps_offsets():
    m = mask_latex(SRC)
    assert len(m) == len(SRC) and m.count("\n") == SRC.count("\n")
    assert "Hidden" not in m and "Not a section" not in m and "\\section{no}" not in m


def test_magic_comments():
    magic = parse_magic_comments(SRC)
    assert magic["program"] == "xelatex"
    assert magic["bib-ts-program"] == "biber" and magic["bib-program"] == "biber"


def test_analyze():
    a = analyze_latex(SRC)
    assert [(o.kind, o.title, o.starred) for o in a.outline] == [("section", "Intro", False), ("subsection", "Details", True)]
    assert a.labels == [("sec:intro", 8)]
    assert ("sec:intro", 9) in a.refs
    assert [c for c, _ in a.citations] == ["knuth84", "lamport94"]
    assert ("input", "chapters/one", 15) in a.includes
    assert [p for p, _ in a.packages] == ["amsmath", "graphicx"]
    assert a.document_class == "article" and a.title == "A Title"
    assert ("R", 6) in a.commands


def test_bibtex():
    bib = r"""@string{acm = "ACM Press"}
@book{knuth84, title = {The {\TeX}book}, author="Knuth, Donald", year = 1984, publisher = acm # { NY}}
@comment{ignored}
@article(lamport94,
  title = {LaTeX},
}"""
    es = parse_bibtex(bib)
    assert [e.key for e in es] == ["knuth84", "lamport94"]
    assert es[0].fields["title"] == r"The {\TeX}book"
    assert es[0].fields["publisher"] == "ACM Press NY"
    assert es[0].fields["year"] == "1984" and es[1].line == 4


def test_word_count():
    wc = count_words(r"\begin{document}\section{Hello world} One two three $a+b$. \[ x \] \end{document}")
    assert wc.words == 5 and wc.math_inline == 1 and wc.math_display == 1 and wc.headers == 1


def test_lint():
    issues = lint_latex("\\begin{itemize}\n\\item a\n\\end{enumerate}\n{")
    msgs = " ".join(m for _, m in issues)
    assert "never closed" in msgs and "unclosed brace" in msgs


def test_catalog_and_snippets():
    assert len(commands()) > 500 and any(e.name == "figure" for e in environments())
    text, s, e = expand_snippet("frac{${1:num}}{${2:den}}")
    assert text == "frac{num}{den}" and text[s:e] == "num"


def test_the_words_of_a_texmacs_document():
    from opentex.core.texmacs_words import count_texmacs

    tm = b"""<TeXmacs|2.1.5>

<style|<tuple|article|std-latex>>

<\\body>
  <\\hide-preamble>
    <assign|foo|<macro|x|not this>>
  </hide-preamble>

  <doc-data|<doc-title|Two words>>

  <section|Three><label|sec:no>

  Paul Erd\xaes met <with|font-series|bold|A>da <math|a+b> at <hlink|home|http://no.example>
  \\<less\\>\\; and <cite|no1984>.<footnote|Yes, 3.5 times.>

  <\\equation>
    x=y<label|eq:no>
  </equation>

  <big-figure|<image|<tuple|<#89504E47>|no.png>|1par|||>|A caption>

  <\\with|par-mode|center>
    In the middle
  </with>
</body>

<\\initial>
  <\\collection>
    <associate|language|german>
  </collection>
</initial>
"""
    wc = count_texmacs(tm)
    assert (wc.words, wc.math_inline, wc.math_display, wc.headers, wc.floats) == (18, 1, 1, 1, 1)
    for broken in (b"", b">", b"<", b"</x>|", b"<a|b", b"<|x>c", b"<<x>", tm[:300], tm[200:]):
        count_texmacs(broken)  # half-written files do no harm
