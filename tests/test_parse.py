"""Documents of other programs as LaTeX projects: core/parse.py, pdfread.py, pdfmath.py, and pdftree.py"""

import re
import shutil
import subprocess

import pytest

from opentex.core import parse as P
from opentex.core.parse import ParseError, parse
from opentex.core.project import Project
from opentex.core.tree import plain_text

pandoc = pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc is not installed")
tex = pytest.mark.skipif(not shutil.which("pdflatex"), reason="TeX is not installed")

SOURCE = r"""\documentclass[11pt]{article}
\usepackage[a4paper,margin=3cm]{geometry}
\usepackage{amsmath,amssymb,graphicx}
\begin{document}
\title{On the Shape of Waves}\author{Ada Example}\date{May 3, 2026}\maketitle
\section{Introduction}
The office of waves is efficient, and its long-range forecasts reach far beyond what anybody would
have expected of a small house by the sea, with \emph{slanted} and \textbf{strong} words.\footnote{A note at the foot.}
Its work began in winter, when the first storms came, and has gone on ever since.

A second paragraph speaks of $x_1^2+\alpha\le\beta$, and of waves whose height is the sum
\begin{equation}
  H = \sum_{i=1}^{n} \sqrt{\frac{a_i^2+1}{\Gamma(k)}} \left(1+\frac{1}{n}\right)^{n}
\end{equation}
over all of them.
\begin{itemize}
  \item The first wave is small, and nobody sees it.
  \item The second is larger.
\end{itemize}
\begin{enumerate}
  \item Wait for the wind.
  \item Go out.
\end{enumerate}
\section{Results}
\begin{table}[h]\centering
\begin{tabular}{lrr}\hline Place & Waves & Height \\ \hline North & 12 & 3.5 \\ South & 7 & 1.25 \\ \hline\end{tabular}
\caption{What was seen.}
\end{table}
\begin{thebibliography}{9}\bibitem{a} Muster, K. \textit{Waves}. Example Press, 1999.\bibitem{b} Sample, R. \textit{Wind}. Example Press, 2001.\end{thebibliography}
\end{document}
"""


def _pdf(folder, source, name="paper"):
    (folder / f"{name}.tex").write_text(source, encoding="utf-8")
    for _ in range(2):
        subprocess.run(["pdflatex", "-interaction=nonstopmode", f"{name}.tex"], cwd=folder, capture_output=True, timeout=60)
    return folder / f"{name}.pdf"


@tex
@pandoc
@pytest.mark.parametrize("reader", ["pymupdf", "pdfminer"])
def test_a_pdf(tmp_path, monkeypatch, reader):
    pytest.importorskip(reader)
    read = P.pdfread.read
    monkeypatch.setattr(P.pdfread, "read", lambda path, seen=lambda a, b: None: read(path, seen, reader))
    made = P.parse(_pdf(tmp_path, SOURCE), tmp_path / "projects")
    assert made.notes == []
    main = (made.root / "main.tex").read_text(encoding="utf-8")
    form = (made.root / "formatting.tex").read_text(encoding="utf-8")
    assert "\\documentclass[11pt,a4paper]{article}\n\\input{formatting}" in main and "left=3.0cm" in form
    assert "\\title{On the Shape of Waves}" in main and "\\author{Ada Example}" in main and "\\date{May 3, 2026}" in main
    assert "\\section{Introduction}" in main and "\\section{Results}" in main
    assert "its long-range forecasts reach far beyond what anybody would have expected of a small house by the sea, with \\emph{slanted}" in main
    assert "\\textbf{strong} words.\\footnote{A note at the foot.} Its work" in main
    assert "\\(x_1^2 +\\alpha \\le \\beta\\)" in main
    assert "\\begin{equation}\\label{eq:1}\nH=\\sum_{i=1}^n \\sqrt{\\frac{a_i^2 +1}{\\Gamma(k)}}" in main
    assert main.count("\\item") == 4 and "\\begin{enumerate}" in main
    assert re.search(r"\\begin\{tabular\}\{lrr\}\n\\hline\nPlace & Waves & Height \\\\\n\\hline\nNorth & 12 & 3\.5", main) and "\\caption{What was seen.}" in main
    assert "\\bibitem{ref1}" in main and "\\emph{Waves}" in main
    assert Project(made.root).name == "On the Shape of Waves"
    done = subprocess.run(["pdflatex", "-interaction=nonstopmode", "main.tex"], cwd=made.root, capture_output=True, timeout=60)
    assert b"\n!" not in done.stdout


@tex
def test_a_formula_that_cannot_be_read_is_a_picture(tmp_path, monkeypatch):
    pytest.importorskip("pymupdf")
    if not shutil.which("pandoc"):
        pytest.skip("Pandoc is not installed")
    monkeypatch.setattr(P, "differs", lambda a, b: "signs in other places" if len(a) > 15 else "")
    made = P.parse(_pdf(tmp_path, SOURCE), tmp_path / "projects")
    main = (made.root / "main.tex").read_text(encoding="utf-8")
    assert "\\includegraphics{figures/formula-1.pdf}" in main and "% #TODO Write this formula" in main and (made.root / "figures/formula-1.pdf").stat().st_size > 500
    assert made.notes == ["1 formula could not be read for certain. It is a picture, with a to-do beside it."]


@tex
def test_the_comparison_sees_what_is_wrong(tmp_path):
    def chars(tex_):
        return P.pdfread.read(_pdf(tmp_path, f"\\documentclass{{article}}\\usepackage{{amsmath}}\\pagestyle{{empty}}\\begin{{document}}\\[{tex_}\\]\\end{{document}}", "f")).pages[0].chars

    right = chars(r"x^2+\frac{a+b}{c}=\sqrt{y_1}")
    assert P.differs(right, chars(r"x^2+\frac{a+b}{c}=\sqrt{y_1}")) == ""
    assert P.differs(right, chars(r"x+\frac{a+b}{c}=\sqrt{y_1}")) and P.differs(right, chars(r"x_2+a+b c=\sqrt{y^1}"))


@pandoc
def test_word(tmp_path):
    (tmp_path / "in.md").write_text(
        "---\ntitle: A Letter\n---\n\n# 1. Greetings\n\nHello *you*, $a^2$.[^1]\n\n[^1]: A note.\n\n# 2. More\n\n| a | b |\n|---|--:|\n| x | 1 |\n\n- one\n- two\n", encoding="utf-8"
    )
    subprocess.run(["pandoc", "in.md", "-o", "in.docx"], cwd=tmp_path, check=True)
    made = P.parse(tmp_path / "in.docx", tmp_path / "projects")
    main = (made.root / "main.tex").read_text(encoding="utf-8")
    assert "\\title{A Letter}" in main and "\\section{Greetings}" in main and "\\emph{you}" in main and re.search(r"\\\(a\^\{?2\}?\\\)", main)
    assert "\\footnote{A note.}" in main and "secnumdepth" not in (made.root / "formatting.tex").read_text()
    assert Project(made.root).name == "A Letter"


@pandoc
@pytest.mark.skipif(not P.office(), reason="LibreOffice is not installed")
def test_old_word_files_by_libreoffice(tmp_path):
    (tmp_path / "in.md").write_text("# Title here\n\nSome words of an old file.\n", encoding="utf-8")
    subprocess.run(["pandoc", "in.md", "-o", "in.docx"], cwd=tmp_path, check=True)
    old = P.by_office(tmp_path / "in.docx", "doc", tmp_path)
    made = P.parse(old, tmp_path / "projects")
    assert "Some words of an old file." in (made.root / "main.tex").read_text(encoding="utf-8")


def test_what_cannot_be_read_says_why(tmp_path):
    (tmp_path / "a.xyz").write_text("x")
    (tmp_path / "b.pdf").write_text("no pdf")
    for name in ("a.xyz", "b.pdf"):
        with pytest.raises(P.ParseError):
            P.parse(tmp_path / name, tmp_path / "projects")
    assert not list((tmp_path / "projects").glob("*"))  # nothing is left behind


FORM = r"""\documentclass[11pt]{article}\usepackage[letterpaper,margin=1in]{geometry}\usepackage{amssymb,booktabs}\usepackage{hyperref}
\AtBeginDocument{\begin{Form}}\AtEndDocument{\end{Form}}\usepackage{fancyhdr}\pagestyle{fancy}\fancyhead[L]{Office of Forms}\setlength{\headheight}{14pt}\setlength{\parindent}{0pt}
\begin{document}
\section*{Application}
\TextField[name=fullname,width=7cm,altname=Your full name,required]{Full name:}

\CheckBox[name=agree,width=1em]{I agree}

\ChoiceMenu[combo,name=state,width=3cm]{State:}{Texas,Utah,Ohio}

Name: \underline{\hspace{6cm}} Date: \underline{\hspace{3cm}}

Telephone: \_\_\_\_\_\_\_\_\_\_\_\_

$\square$ Yes \quad $\square$ No

ZIP: {\fboxsep=0pt\framebox[1.4em]{\rule{0pt}{2.4ex}}\framebox[1.4em]{\rule{0pt}{2.4ex}}\framebox[1.4em]{\rule{0pt}{2.4ex}}\framebox[1.4em]{\rule{0pt}{2.4ex}}\framebox[1.4em]{\rule{0pt}{2.4ex}}}

I, \underline{\hspace{4cm}}, swear that all of this is true, as far as I know it and can say it here, and that
nobody has told me what to write.

\vspace{1cm}
\parbox[t]{6cm}{\hrule\vspace{3pt}\small Signature of the applicant}

An \underline{underlined phrase} is no field, and $\frac{a+b}{c}$ is none.\footnote{And the line above this is none.}

\begin{tabular}{lr}\toprule Place & Waves \\ \midrule North & 12 \\ South & 7 \\ \bottomrule\end{tabular}
\end{document}
"""


@tex
@pandoc
@pytest.mark.parametrize("reader", ["pymupdf", "pdfminer"])
def test_forms_and_what_only_looks_like_a_field(tmp_path, monkeypatch, reader):
    pytest.importorskip(reader)
    read = P.pdfread.read
    monkeypatch.setattr(P.pdfread, "read", lambda path, seen=lambda a, b: None: read(path, seen, reader))
    made = P.parse(_pdf(tmp_path, FORM), tmp_path / "projects")
    main = (made.root / "main.tex").read_text(encoding="utf-8")
    from opentex.core import fields

    its = fields.find(main)
    assert [a.env for a in its] == ["text", "check", "choice", "blank", "blank", "blank", "tick", "tick", "letters", "blank", "sign"], main
    v = fields.values(main, its[0])
    assert v["name"] == "fullname" and v["width"] == "7.0cm" and v["required"] and v["about"] == "Your full name"
    assert fields.values(main, its[2])["choices"] == "Texas, Utah, Ohio" and fields.values(main, its[8]) == {"count": 5}
    assert fields.values(main, its[10])["label"] == "Signature of the applicant" and [fields.values(main, its[n])["width"] for n in (3, 4, 9)] == ["6.0cm", "3.0cm", "4.0cm"]
    assert "\\underline{underlined phrase} is no field" in main and "\\frac{a+b}{c}" in main
    assert "\\footnote{And the line above this is none.}" in main and "\\begin{tabular}" in main and "Office of Forms" not in main
    assert ", swear that all of this is true, as far as I know it and can say it here, and that nobody has told me" in main
    assert fields.FORM in (made.root / "formatting.tex").read_text(encoding="utf-8")
    done = subprocess.run(["pdflatex", "-interaction=nonstopmode", "main.tex"], cwd=made.root, capture_output=True, timeout=60)
    assert b"\n!" not in done.stdout


# ── documents that TeX did not make ──


def _fitz():
    return pytest.importorskip("pymupdf")


def test_the_signs_of_word_s_fonts():
    from opentex.core.pdfread import Font, _char

    say = lambda c, font: _char(c, Font.named(font), 10, 0, 5, 0, False)[0].c  # noqa: E731
    assert say("\uf0b7", "OpenSymbol") == "•" and say("\uf0a7", "Wingdings") == "▪" and say("\uf0fe", "Wingdings") == "☑" and say("\uf06f", "Wingdings-Regular") == "☐"


def _table_pdf(tmp_path):
    fitz = _fitz()
    d = fitz.open()
    p = d.new_page()
    p.insert_text((72, 100), "Before the table there is a line of text, long enough to be one.", fontsize=11)
    xs, ys = (72, 200, 300, 400), (120, 134, 148, 162)
    for y in ys:
        p.draw_line((72, y), (400, y))
    for x in xs:
        p.draw_line((x, 120), (x, 162 if x != 200 else 148))
    for r, row in enumerate((("Street", "", ""), ("City", "Lisbon", "7"), ("All of them", "", "9"))):
        for k, said in enumerate(row):
            p.insert_text((xs[k] + 4, ys[r] + 11), said, fontsize=11)
    p.insert_text((72, 200), "And another line of text below it, which is not in the table.", fontsize=11)
    d.save(tmp_path / "table.pdf")
    return tmp_path / "table.pdf"


@pandoc
def test_lines_around_cells_make_a_table(tmp_path):
    text = (parse(_table_pdf(tmp_path), tmp_path / "out", check=False).root / "main.tex").read_text(encoding="utf-8")
    assert re.search(r"Street & *& *\\\\", text) and "City & Lisbon & 7" in text
    assert re.search(r"\\multicolumn\{2\}\{[^&]*All of them\} & 9", text, re.S) and "below it" in text.split("\\end{")[-2]


@pandoc
def test_a_recognized_scan(tmp_path):
    fitz = _fitz()
    d = fitz.open()
    p = d.new_page()
    p.insert_image(p.rect, pixmap=fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 60, 80), False))
    for y, size, said in ((90, 19, "A Scanned Letter"), (130, 10.3, "The first line of this text was read by a machine,"), (144, 11.2, "and so was the second one, in another size."), (170, 10.6, "e    One thing"), (184, 10.9, "e    Another thing")):
        x = 72
        for word in re.findall(r"\S+\s*", said):
            p.insert_text((x, y), word, fontsize=size, fontname="cour", render_mode=3)
            x += fitz.get_text_length(word, "cour", size)
    d.save(tmp_path / "scan.pdf")
    made = parse(tmp_path / "scan.pdf", tmp_path / "out", check=False)
    text = (made.root / "main.tex").read_text(encoding="utf-8")
    assert "scan" in made.notes[0] and "verbatim" not in text
    assert "read by a machine, and so was the second one, in another size." in text and re.search(r"\\item\s+One thing\s+\\item\s+Another thing", text)


def test_captions_of_word():
    from opentex.core.parse import _captioned, _unstyled
    from opentex.core.tree import el, walk

    words = lambda s: [x for w in s.split() for x in (el("Str", w), el("Space"))][:-1]  # noqa: E731
    styled = lambda name, *b: el("Div", [["", [], [["custom-style", name]]], list(b)])  # noqa: E731
    none = ["", [], []]
    table = el("Table", [["", [], []], [None, []], [], [none, []], [], [none, []]])
    image = el("Para", [el("Image", [["", [], []], [], ["a.png", ""]])])
    blocks = [styled("Body Text", el("Para", words("Some text"))), styled("caption", el("Para", words("Tabelle 3: What was found"))), table, image, styled("caption", el("Para", words("Figure 1. Two bars"))), styled("caption", el("Para", words("Alone")))]
    made = _captioned(walk(blocks, _unstyled))
    assert [b["t"] for b in made] == ["Para", "Table", "Figure", "Para"]
    assert made[1]["c"][0][0] == "tab:3" and plain_text(made[1]["c"][1][1]) == "What was found"
    assert made[2]["c"][0][0] == "fig:1" and plain_text(made[2]["c"][1][1]) == "Two bars"


@pandoc
def test_files_that_are_something_else(tmp_path):
    for name, data, said in (("a.docx", b"", "damaged"), ("b.docx", b"PK\x03\x04 and nonsense", "damaged"), ("c.pdf", b"no", "damaged"), ("d.docx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + "EncryptedPackage".encode("utf-16-le"), "password")):
        (tmp_path / name).write_bytes(data)
        with pytest.raises(ParseError, match=said):
            parse(tmp_path / name, tmp_path / "out")
    assert not list((tmp_path / "out").iterdir())
    (tmp_path / "e.docx").write_bytes(b"{\\rtf1 Hello there\\par}")
    assert "Hello there" in (parse(tmp_path / "e.docx", tmp_path / "out").root / "main.tex").read_text(encoding="utf-8")


@pandoc
def test_signs_that_latex_has_to_be_told_about(tmp_path):
    (tmp_path / "a.md").write_text("☐ Member → μ ≤ 3\n", encoding="utf-8")
    form = (parse(tmp_path / "a.md", tmp_path / "out").root / "formatting.tex").read_text(encoding="utf-8")
    assert "\\newunicodechar{☐}" in form and "fontspec" not in form
    (tmp_path / "b.md").write_text("Привет, мир\n", encoding="utf-8")
    made = parse(tmp_path / "b.md", tmp_path / "out").root
    assert "CMU Serif" in (made / "formatting.tex").read_text(encoding="utf-8") and "lualatex" in (made / ".opentex" / "project.json").read_text(encoding="utf-8")
