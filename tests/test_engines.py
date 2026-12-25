"""AMS-LaTeX, REVTeX, and ConTeXt; e-TeX and Omega."""

import pytest

from opentex.core.compiler import Compiler, which
from opentex.core.project import Project, format_of
from opentex.core.synctex import inverse, load_synctex
from opentex.core.translate import in_format, start_empty, translate

LATEX = "\\documentclass{article}\\usepackage{xcolor}\n\\begin{document}\nHello \\textcolor{red}{you}, see \\ref{a}.\n\\section{A}\\label{a}\n\\end{document}\n"


def _project(at, text, name="main.tex", engine="pdflatex"):
    (at / name).write_text(text, encoding="utf-8")
    p = Project(at)
    p.meta.engine = engine
    return p


@pytest.mark.parametrize("name,text,fmt", [
    ("a.tex", LATEX, "latex"), ("a.tex", "\\documentclass[12pt]{amsart}", "amslatex"), ("a.tex", "%\\documentclass{amsart}\n\\documentclass{book}", "latex"),
    ("a.tex", "\\documentclass[aps,\n prl]{revtex4-2}", "revtex"), ("a.tex", "\\starttext\nHi\\stoptext", "context"), ("a.mkiv", "Hi", "context"),
    ("a.tex", "Hello \\bye", "latex"), ("a.typ", "= Hi", "typst"),
])  # fmt: skip
def test_formats_are_recognised(tmp_path, name, text, fmt):
    (tmp_path / name).write_text(text, encoding="utf-8")
    assert format_of(tmp_path / name) == fmt
    if "bye" not in text:
        p = Project(tmp_path)
        assert (p.meta.main, p.meta.format) == (name, fmt)


def test_magic_comments_name_the_new_engines(tmp_path):
    for word, engine in (("aleph", "omega"), ("etex", "etex"), ("latex", "pdflatex")):
        assert _project(tmp_path, f"% !TEX program = {word}\n{LATEX}").effective_engine() == engine


@pytest.mark.skipif(not (which("latex") and which("dvipdfmx")), reason="needs TeX")
@pytest.mark.parametrize("backend", ["latexmk", "engine"])
def test_etex_reads_latex(tmp_path, backend):
    if backend == "latexmk" and not which("latexmk"):
        pytest.skip("needs latexmk")
    p = _project(tmp_path, LATEX, engine="etex")
    r = Compiler(p, backend=backend, permits=set()).run()
    assert r.ok and r.synctex, (r.message, r.diagnostics, r.output[-1500:])
    assert r.pdf.read_bytes()[:5] == b"%PDF-" and (p.build_dir / "main.dvi").is_file()
    assert not [d for d in r.warnings if "undefined" in d.message]


@pytest.mark.skipif(not (which("pdftex") and which("dvipdfmx")), reason="needs TeX")
@pytest.mark.parametrize("engine,tool", [("etex", "etex"), ("omega", "aleph")])
def test_plain_by_dvi(tmp_path, engine, tool):
    if not which(tool):
        pytest.skip(f"needs {tool}")
    p = _project(tmp_path, "Hello\\par World\\bye\n", engine=engine)
    p.meta.format = "plain"
    r = Compiler(p, permits=set()).run()
    assert r.ok and r.pdf.is_file(), (r.message, r.output[-1500:])


def test_omega_says_that_it_has_no_latex(tmp_path, monkeypatch):
    from opentex.core import compiler

    monkeypatch.setattr(compiler, "which", lambda tool: None if tool == "lamed" else "/x/" + tool)
    r = Compiler(_project(tmp_path, LATEX, engine="omega"), permits=set(), packages=False).run()
    assert not r.ok and [d.code for d in r.diagnostics] == ["no-omega"] and "Plain TeX" in r.message


needs_context = pytest.mark.skipif(not which("context"), reason="needs ConTeXt")
CONTEXT = "\\starttext\n\\startsection[title=Hello,reference=s]\nText from \\in{section}[s].\n\n\\input parts/more\n\\stopsection\n\\stoptext\n"


@needs_context
def test_context(tmp_path):
    (tmp_path / "parts").mkdir()
    (tmp_path / "parts/more.tex").write_text("From another file.\n")
    p = _project(tmp_path, CONTEXT)
    assert p.meta.format == "context" and in_format("parts/more.tex", p)
    r = Compiler(p, permits=set()).run()
    assert r.ok and r.synctex == p.synctex_path(), (r.message, r.diagnostics, r.output[-2500:])
    assert [f.name for f in tmp_path.iterdir() if f.is_file()] == ["main.tex"]  # all else is in .tmp
    data = load_synctex(r.synctex)
    box = next(b for b in data.pages[1] if b.line == 3 and b.width > 9)
    assert inverse(data, 1, box.x + 2, box.y + 2)[1] == 3


@needs_context
def test_context_errors_and_the_sandbox(tmp_path):
    p = _project(tmp_path, "\\starttext\na \\nosuchcommand b\n\\startluacode os.execute('touch made-by-lua') \\stopluacode\n\\stoptext\n")
    r = Compiler(p, permits=set()).run()
    assert [(d.file, d.line, d.severity) for d in r.diagnostics] == [("main.tex", 2, "error")], (r.diagnostics, r.output[-2500:])
    assert r.pdf and not list(tmp_path.rglob("made-by-lua"))


@pytest.mark.skipif(not which("pandoc"), reason="needs Pandoc")
def test_latex_becomes_context(tmp_path):
    p = _project(tmp_path, LATEX)
    new = translate(p, "context")
    assert new.main == "main.mkiv" and "\\starttext" in p.read_text("main.mkiv")
    p.meta.main, p.meta.format = new.main, "context"
    assert not in_format("main.tex", p)
    assert translate(p, "latex").main == "main.tex"  # back, as nothing was changed
    if which("context"):
        assert Compiler(p, permits=set()).run().ok
    p.write_text("main.mkiv", "\\starttext \\startsection[title={Other}] {\\em Words}. \\stopsection\\stoptext")
    back = translate(p, "latex")  # changed: a translation of its own
    assert back.main == "main-from-context.tex" and p.read_text("main.tex") == LATEX
    assert "\\section{Other}" in p.read_text(back.main) and "\\emph{Words}" in p.read_text(back.main)


def test_an_empty_context_document(tmp_path):
    p = _project(tmp_path, LATEX)
    p.meta.name = "50% & {more}"
    new = start_empty(p, "context")
    assert new.main == "main.mkiv" and "title={50\\% \\& more}" in p.read_text("main.mkiv")
    if which("context"):
        p.meta.main, p.meta.format = new.main, "context"
        r = Compiler(p, permits=set()).run()
        assert r.ok, (r.message, r.output[-1500:])


def test_templates_of_other_formats(tmp_path):
    from opentex.core.project import create_project

    for template, fmt in (("journal-ams", "amslatex"), ("journal-aps", "revtex"), ("context-article", "context"), ("article", "latex")):
        p = create_project(tmp_path, template, template)
        assert Project(p.root).meta.format == fmt == format_of(p.main_path)
