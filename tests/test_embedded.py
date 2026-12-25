"""Racket, Scribble, Maple, and Python inside LaTeX."""

import os
import subprocess
import sys

import pytest

from opentex.core import embedded
from opentex.core.compiler import Compiler, which
from opentex.core.project import Project

MAIN = r"""\documentclass{article}
\begin{document}
% \racket{(no)} is a comment
\begin{racketcode}
(define n 6)
(printf "Six squared is ~a." (* n n))
\end{racketcode}
\verb|\racket{(no)}|
\input{chapter}
Last: \racket{(string-append "a{" (number->string (* 2 n)) "}")}.
\end{document}
"""


def _project(at, **files):
    for name, text in files.items():
        (at / f"{name}.tex").write_text(text, encoding="utf-8")
    return Project(at)


def _pdf_text(pdf):
    pymupdf = pytest.importorskip("pymupdf")
    with pymupdf.open(pdf) as doc:
        return " ".join(" ".join(page.get_text().split()) for page in doc)


def test_pieces_in_the_order_of_the_document():
    texts = {"main.tex": MAIN, "chapter.tex": "x \\maple{diff(x^2, x)}\n\\begin{maplecode}\na := 1:\n\\end{maplecode}\n", "z.tex": "\\racket{9}"}
    found = embedded.find(texts, "main.tex")
    assert [(p.kind, p.file, p.line) for p in found] == [
        ("racketcode", "main.tex", 4), ("maple", "chapter.tex", 1), ("maplecode", "chapter.tex", 2), ("racket", "main.tex", 10),
        ("racket", "z.tex", 1),
    ]  # fmt: skip
    assert found[1].code == "diff(x^2, x)" and found[3].code.endswith('"}")')


def test_names_of_the_documents_own_are_left_alone():
    texts = {"main.tex": "\\newcommand{\\maple}[1]{#1}\\newenvironment{scribble}{}{}\n\\maple{x}\\begin{scribble}a\\end{scribble}\\racket{1}"}
    assert [p.kind for p in embedded.find(texts, "main.tex")] == ["racket"]


def test_lines_keep_their_numbers():
    texts = {"main.tex": MAIN}
    pieces = embedded.find(texts, "main.tex")
    for ran, results in ((set(), {}), ({"scribble"}, {0: "embedded-0"}), ({"scribble"}, {})):
        new = embedded.weave(texts, pieces, ran, results)["main.tex"]
        assert new.count("\n") == MAIN.count("\n")
        assert next(i for i, x in enumerate(new.split("\n")) if x.startswith("Last")) == 9
    assert "\\begin{verbatim}\n(define n 6)" in embedded.weave(texts, pieces, set(), {})["main.tex"]


def test_nothing_runs_without_permission(tmp_path, monkeypatch):
    p = _project(tmp_path, main=MAIN.replace("\\input{chapter}", "\\maple{1}"))
    c = Compiler(p, permits=set())
    monkeypatch.setattr(c, "_run", lambda *a, **k: pytest.fail("it ran"))
    c._embed()
    assert [d.code for d in c._notes] == ["scribble-not-permitted", "maple-not-permitted"]
    assert c._source.endswith("main.tex") and "verbatim" in open(c._source, encoding="utf-8").read()


def test_racket_errors_name_the_line():
    pieces = embedded.find({"main.tex": MAIN}, "main.tex")
    script, places = embedded.racket_script(pieces)
    at = script.split("\n").index("(define n 6)") + 1
    assert embedded.racket_errors(f"/x/racket.rkt:{at + 1}:3: car: contract violation", places, pieces) == [("main.tex", 6, "car: contract violation")]
    assert embedded.racket_errors(f"{embedded.MARK}1@@\ncar: contract violation\n  given: 6", places, pieces)[0][1:] == (10, "car: contract violation")


FAKE = """import re, sys
for line in open(sys.argv[-1]).read().split("\\n"):
    if m := re.match(r'printf\\("(.*)"\\):', line):
        print(m[1].replace("\\\\n", "\\n"), end="")
    elif line.startswith("latex("):
        print("Error, (in latex) no" if "bad" in line else "\\\\frac{x^{3}}{3}")
"""


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in is a script")
def test_maple(tmp_path, monkeypatch):
    """With a stand-in: Maple itself is not free."""
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "fake.py").write_text(FAKE, encoding="utf-8")
    (tools / "maple").write_text(f'#!/bin/sh\nexec "{sys.executable}" "{tools}/fake.py" "$@"\n', encoding="utf-8")
    (tools / "maple").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")
    folder = tmp_path / "p"
    folder.mkdir()
    p = _project(folder, main="\\documentclass{article}\\begin{document}\n\\begin{maplecode}\nf := x^2\n\\end{maplecode}\n$\\maple{int(f, x)}$\n$\\maple{bad}$\\end{document}")
    c = Compiler(p, permits={"maple"})
    c._embed()
    text = open(c._source, encoding="utf-8").read()
    assert "$\\frac{x^{3}}{3}$" in text and "??" in text
    assert [(d.code, d.line) for d in c._notes] == [("maple-failed", 6)]
    assert "f := x^2\n\n:" in (folder / ".tmp/knit/maple.mpl").read_text()


@pytest.mark.skipif(not (which("racket") and which("scribble") and which("pdflatex")), reason="needs Racket and TeX")
def test_racket_and_scribble(tmp_path):
    chapter = "\\begin{scribble}\nTwo and two is @(number->string (+ 2 2)). @bold{Bold} & 50%.\n\n@itemlist[@item{one} @item{two}]\n\\end{scribble}\n"
    p = _project(tmp_path, main=MAIN, chapter=chapter)
    r = Compiler(p, permits={"scribble"}).run()
    assert r.ok, (r.message, r.diagnostics)
    said = _pdf_text(r.pdf)
    assert "Six squared is 36." in said and "Two and two is 4. Bold & 50%." in said and "Last: a12." in said
    p.write_text("main.tex", MAIN.replace("(* n n)", "(car n)"))
    r = Compiler(p, permits={"scribble"}).run()
    assert [(d.file, d.line) for d in r.diagnostics if d.code == "scribble-failed"] == [("main.tex", 4)], r.output[-900:]


def _sympy() -> bool:
    python = which("python3") or which("python")
    return bool(python) and subprocess.run([python, "-c", "import sympy, pygments"], capture_output=True).returncode == 0


@pytest.mark.skipif(not (which("pythontex") and which("pdflatex") and _sympy()), reason="needs PythonTeX, SymPy, and Pygments")
def test_sympy(tmp_path):
    main = r"""\documentclass{article}
\usepackage{pythontex}
\begin{document}
\begin{sympycode}
x = symbols("x")
f = integrate(x**2, (x, 0, 3))
\end{sympycode}
It is \sympy{f} or \py{2+3}.
\end{document}
"""
    p = _project(tmp_path, main=main)
    r = Compiler(p, permits=set()).run()
    assert "sympy-not-permitted" in [d.code for d in r.diagnostics]
    r = Compiler(p, permits={"sympy"}).run()
    assert r.ok, (r.message, r.diagnostics, r.output[-1500:])
    assert "It is 9 or 5." in _pdf_text(r.pdf)
    p.write_text("main.tex", main.replace("integrate(x**2, (x, 0, 3))", "undefined_name"))
    r = Compiler(p, permits={"sympy"}).run()
    wrong = [d for d in r.diagnostics if d.code == "sympy-failed"]
    assert wrong and wrong[0].line in (6, 8) and "undefined_name" in wrong[0].message, (wrong, r.output[-2500:])


def test_wolfram_script_is_read_piece_by_piece():
    texts = {"main.tex": "\\begin{wolframcode}\nf[x_] := x^2 (* \u03b1 \"q\" *)\nPrint[f[2]]\n\\end{wolframcode}\n$\\wolfram{Integrate[f[x], x]}$"}
    pieces = embedded.find(texts, "main.tex")
    assert [p.kind for p in pieces] == ["wolframcode", "wolfram"] and {p.language for p in pieces} == {"wolfram"}
    script = embedded.wolfram_script(pieces)
    assert script.isascii()
    assert 'ToExpression["f[x_] := x^2 (* \\:03b1 \\"q\\" *)\\nPrint[f[2]]", InputForm];' in script
    assert 'Print[ToString[ToExpression["Integrate[f[x], x]", InputForm], TeXForm]];' in script


def test_wolfram_messages_are_no_results():
    pieces = embedded.find({"main.tex": "\\begin{wolframcode}\na\n\\end{wolframcode}\n\\wolfram{1/0}\\wolfram{2}"}, "main.tex")
    embedded.take_results(
        f"{embedded.MARK}0@@\n4\n\nPower::infy: Infinite expression 0^(-1) encountered.\n\n{embedded.MARK}1@@\n"
        f"\nToExpression::sntx: Invalid syntax in or before \"(\".\n$Failed\n{embedded.MARK}2@@\n2\n{embedded.MARK}3@@",
        pieces,
    )
    errors = embedded.wolfram_errors(pieces)
    assert [(line, why.split(":")[0]) for _, line, why in errors] == [(1, "Power"), (4, "ToExpression")]
    assert [p.result for p in pieces] == ["4", None, "2"]


def _tool(folder, name, script, monkeypatch):
    """A stand-in for a program that is not here."""
    folder.mkdir(exist_ok=True)
    (folder / f"{name}.py").write_text(script, encoding="utf-8")
    (folder / name).write_text(f'#!/bin/sh\nexec "{sys.executable}" "{folder}/{name}.py" "$@"\n', encoding="utf-8")
    (folder / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")


FAKE_WOLFRAM = r"""import re, sys
assert sys.argv[1] == "-file"
for line in open(sys.argv[2]):
    if m := re.match(r'Print\["\\n(.*)"\];', line):
        print("\n" + m[1])
    elif "TeXForm" in line:
        print("\\frac{x^3}{3}")
    elif "Print" in line:
        print("printed")
"""


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in is a script")
def test_wolfram(tmp_path, monkeypatch):
    _tool(tmp_path / "bin", "wolframscript", FAKE_WOLFRAM, monkeypatch)
    folder = tmp_path / "p"
    folder.mkdir()
    p = _project(folder, main="\\documentclass{article}\\begin{document}\n\\begin{wolframcode}\nPrint[1]\n\\end{wolframcode}\n$\\wolfram{Integrate[x^2, x]}$\\end{document}")
    c = Compiler(p, permits={"wolfram"})
    c._embed()
    assert "$\\frac{x^3}{3}$" in open(c._source, encoding="utf-8").read() and not c._notes
    assert (folder / ".tmp/knit/embedded-0.tex").read_text().strip() == "printed"
    # Without a licence it says so, and nothing else.
    _tool(tmp_path / "bin", "wolframscript", "print('The Wolfram Engine requires one-time activation.')", monkeypatch)
    c = Compiler(p, permits={"wolfram"})
    c._embed()
    assert [(d.code, d.line) for d in c._notes] == [("wolfram-failed", 2)] and "activation" in c._notes[0].message


# What SageTeX does, as far as OpenTeX has to do with it: one file out, another in.
SAGETEX = r"""\ProvidesPackage{sagetex}
\newwrite\sagefile \newcounter{sage}
\AtBeginDocument{\InputIfFileExists{\jobname.sagetex.sout}{}{}\immediate\openout\sagefile=\jobname.sagetex.sage}
\newcommand\sage[1]{\immediate\write\sagefile{ _st_.current_tex_line = \the\inputlineno}\immediate\write\sagefile{ _st_.inline(\thesage, latex(\detokenize{#1}))}\ref{@sageinline\thesage}\stepcounter{sage}}
"""
FAKE_SAGE = r"""import hashlib, re, sys
name = sys.argv[1]
text = open(name).read()
out = ""
for n, code in re.findall(r"inline\((\d+), latex\((.*)\)\)", text):
    if "bad" in code:
        print("\n**** Error in Sage code on line 4 of main.tex! Traceback follows.\nTraceback (most recent call last):\nNameError: name 'bad' is not defined")
        print("\n**** Running Sage on main.sage failed! Fix main.tex and try again.")
        sys.exit(1)
    out += "\\newlabel{@sageinline%s}{{%%\n%s}{}{}{}{}}\n" % (n, eval(code.replace("^", "**")))
lines = [x for x in text.splitlines(True) if not x.startswith((" _st_.goboom", "print('SageT", " _st_.current_tex_line", "_st_.current_tex_line"))]
open(name[:-5] + ".sout", "w").write(out + "%" + hashlib.md5("".join(lines).encode()).hexdigest() + "% md5sum")
"""


@pytest.mark.skipif(sys.platform == "win32" or not which("pdflatex"), reason="needs TeX, and the stand-in is a script")
def test_sage(tmp_path, monkeypatch):
    """With stand-ins for SageMath and its package."""
    _tool(tmp_path / "bin", "sage", FAKE_SAGE, monkeypatch)
    folder = tmp_path / "p"
    folder.mkdir()
    main = "\\documentclass{article}\n\\usepackage{sagetex}\n\\begin{document}\nIt is \\sage{6*7}.\n\\end{document}\n"
    p = _project(folder, main=main)
    (folder / "sagetex.sty").write_text(SAGETEX, encoding="utf-8")
    r = Compiler(p, permits=set()).run()
    assert "sympy-not-permitted" in [d.code for d in r.diagnostics] and "SageMath" in r.diagnostics[0].message
    r = Compiler(p, permits={"sympy"}).run()
    assert r.ok, (r.message, r.diagnostics, r.output[-1500:])
    assert "It is 42." in _pdf_text(r.pdf) and "$ sage main.sagetex.sage" in r.output
    r = Compiler(p, permits={"sympy"}).run()  # the same code does not run twice
    assert r.ok and "$ sage" not in r.output and "It is 42." in _pdf_text(r.pdf)
    p.write_text("main.tex", main.replace("6*7", "bad"))
    r = Compiler(p, permits={"sympy"}).run()
    assert [(d.line, "bad" in d.message) for d in r.diagnostics if d.code == "sympy-failed"] == [(4, True)], (r.diagnostics, r.output[-1500:])
