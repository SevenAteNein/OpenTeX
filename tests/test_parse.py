"""Documents of other programs as LaTeX projects: core/parse.py, pdfread.py, pdfmath.py, and pdftree.py"""

import re
import shutil
import subprocess

import pytest

from opentex.core import parse as P
from opentex.core.project import Project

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
