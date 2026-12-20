from opentex.core.logparser import parse_latex_log, resolve_project_path, unwrap_log_lines

FILES = ["main.tex", "chapters/intro.tex", "references.bib"]

LOG = r"""This is pdfTeX, Version 3.141592653-2.6-1.40.26 (TeX Live 2024) (preloaded format=pdflatex)
(./main.tex
LaTeX2e <2023-11-01>
(/usr/local/texlive/2024/texmf-dist/tex/latex/base/article.cls
Document Class: article 2023/05/17 v1.4n Standard LaTeX document class
(/usr/local/texlive/2024/texmf-dist/tex/latex/base/size10.clo))
(./chapters/intro.tex
! Undefined control sequence.
l.12 \foo
         bar
The control sequence at the end of the top line
of your error message was never \def'ed.

)
LaTeX Warning: Reference `sec:missing' on page 1 undefined on input line 20.

Overfull \hbox (12.3pt too wide) in paragraph at lines 30--32
[]\OT1/cmr/m/n/10 Some long text|

! LaTeX Error: File `nonexistent.sty' not found.

Type X to quit or <RETURN> to proceed,
or enter new name. (Default extension: sty)

Enter file name:
! Emergency stop.
<read *>

l.40 \usepackage
                {nonexistent}^^M
)
"""


def test_errors_warnings_and_badboxes():
    d = parse_latex_log(LOG, FILES, "main.tex")
    errs = [x for x in d if x.severity == "error"]
    assert errs[0].code == "undefined-control-sequence"
    assert (errs[0].file, errs[0].line) == ("chapters/intro.tex", 12)
    missing = [x for x in errs if x.code == "missing-package"]
    assert missing and missing[0].file == "main.tex" and missing[0].line == 40
    ref = next(x for x in d if x.code == "undefined-reference")
    assert ref.file == "main.tex" and ref.line == 20
    box = next(x for x in d if x.severity == "badbox")
    assert box.code == "overfull-hbox" and box.line == 30
    # the "Emergency stop" after a real error is not reported again
    assert not any(x.code == "emergency-stop" for x in d)


def test_file_line_error_style():
    log = "./chapters/intro.tex:7: Missing $ inserted.\n<inserted text>\n                $\nl.7 a^\n      b\n"
    d = parse_latex_log(log, FILES)
    assert d[0].code == "missing-dollar" and d[0].file == "chapters/intro.tex" and d[0].line == 7


def test_bibtex_and_biber():
    blg = 'Warning--I didn\'t find a database entry for "knuth84"\n'
    biber = "[123] Utils.pm:409> WARN - Duplicate entry key 'x' in file 'references.bib', skipping ...\n"
    d = parse_latex_log(blg + biber, FILES)
    assert d[0].code == "missing-bib-entry"
    assert d[1].severity == "warning" and d[1].code == "biber-warning"


def test_unwrap_joins_79_column_lines():
    long = "x" * 79
    assert unwrap_log_lines(long + "\nyz\n") == [long + "yz", ""]


def test_resolve_project_path():
    assert resolve_project_path("/home/u/proj/./chapters/intro.tex", FILES) == "chapters/intro.tex"
    assert resolve_project_path("chapters/intro", FILES) == "chapters/intro.tex"
    assert resolve_project_path("/usr/share/texmf-dist/tex/latex/base/main.tex", FILES) is None
