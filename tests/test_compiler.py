import os

import pytest

from conftest import has, needs_tex
from opentex.core import synctex
from opentex.core.compiler import compile_project, resolve_backend
from opentex.core.project import create_project
from opentex.core.templates import list_templates


@needs_tex
@pytest.mark.parametrize("backend", ["engine", "latexmk"])
def test_compile_blank_and_synctex(tmp_path, backend):
    if backend == "latexmk" and not has("latexmk"):
        pytest.skip("latexmk not installed")
    p = create_project(tmp_path, "b", "blank")
    r = compile_project(p, backend=backend)
    assert r.ok, r.output[-2000:]
    assert r.pdf and r.pdf.parent == p.build_dir and r.synctex
    d = synctex.load_synctex(r.synctex)
    assert synctex.forward(d, "main.tex", 22) or synctex.forward(d, "main.tex", 25)
    assert not (p.root / "main.aux").exists()  # source folder stays clean


@needs_tex
def test_compile_reports_error_with_location(tmp_path):
    p = create_project(tmp_path, "e", "blank")
    head, _, tail = p.read_text("main.tex").rpartition("\\end{document}")
    src = head + "\\nosuchmacro\n\\end{document}" + tail
    p.write_text("main.tex", src)
    r = compile_project(p, backend="engine")
    err = r.errors[0]
    assert err.code == "undefined-control-sequence" and err.file == "main.tex"
    assert src.splitlines()[err.line - 1].strip() == "\\nosuchmacro"


@needs_tex
def test_bibtex_multifile_thesis(tmp_path):
    if not has("bibtex"):
        pytest.skip("bibtex not installed")
    p = create_project(tmp_path, "t", "thesis")
    r = compile_project(p, backend="engine")
    assert r.ok, [d.message for d in r.errors]
    assert not any(d.code in ("undefined-citation", "undefined-references") for d in r.diagnostics)


@pytest.mark.skipif(not os.environ.get("OPENTEX_TEST_ALL_TEMPLATES"), reason="set OPENTEX_TEST_ALL_TEMPLATES=1 (slow)")
@pytest.mark.parametrize("tid", [t.id for t in list_templates()])
def test_every_template_compiles(tmp_path, tid):
    p = create_project(tmp_path, tid, tid)
    r = compile_project(p)
    assert r.ok, [(d.file, d.line, d.message) for d in r.errors]


def test_backend_resolution_without_tex(monkeypatch):
    monkeypatch.setattr("opentex.core.compiler.which", lambda _t: None)
    assert resolve_backend("auto", "pdflatex") is None


@needs_tex
def test_build_files_beside_the_sources(tmp_path):
    p = create_project(tmp_path, "v", "blank")
    p.meta.hide_temp = False
    (p.root / "notes.log").write_text("mine")
    before = p.files()
    r = compile_project(p, backend="engine")
    assert r.ok and r.pdf.parent == p.root
    assert p.files() == before  # not mistaken for sources
    assert {"main.log", "main.pdf"} <= set(p.generated()) and "notes.log" not in p.generated()
    p.clean_build()
    assert sorted(f.name for f in p.root.iterdir() if f.is_file()) == sorted(before)


@needs_tex
def test_plain_tex(tmp_path):
    if not has("pdftex"):
        pytest.skip("pdftex not installed")
    p = create_project(tmp_path, "p", "blank")
    p.write_text("main.tex", "Hello, plain world.\n\\bye\n")
    p.meta.format = "plain"
    r = compile_project(p)
    assert r.ok and "pdftex" in r.message, r.output[-1500:]


CHUNK = "\\documentclass{article}\n\\begin{document}\n<<echo=FALSE, results='asis'>>=\ncat(6*7, 'is the answer')\n@\n\\end{document}\n"


@needs_tex
def test_r_code_needs_permission(tmp_path):
    p = create_project(tmp_path, "r", "blank")
    p.write_text("main.tex", CHUNK)
    r = compile_project(p, backend="engine", permits=set())
    assert any(d.code == "r-not-permitted" for d in r.diagnostics)


@needs_tex
def test_r_code(tmp_path):
    import subprocess

    from opentex.core.compiler import which

    if not has("Rscript") or subprocess.run([which("Rscript"), "-e", "library(knitr)"], capture_output=True).returncode:
        pytest.skip("R with knitr not installed")
    p = create_project(tmp_path, "r", "blank")
    p.write_text("main.tex", CHUNK)
    r = compile_project(p, backend="engine", permits={"r"})
    assert r.ok, r.output[-2000:]
    assert "42 is the answer" in (p.root / ".tmp" / "knit" / "main.tex").read_text()


@needs_tex
@pytest.mark.skipif(os.name == "nt", reason="bash scripts are for Unix")
def test_scripts_run_only_with_permission(tmp_path):
    from opentex.core.scripts import scripts_dir

    p = create_project(tmp_path, "s", "blank")
    d = scripts_dir(create=True)
    (d / "pre-note.sh").write_text('echo "$OPENTEX_MAIN" > "$OPENTEX_BUILD/pre.txt"\n')
    (d / "post-note.sh").write_text('echo "$OPENTEX_OK" > "$OPENTEX_BUILD/post.txt"; exit 3\n')
    compile_project(p, backend="engine", permits=set())
    assert not (p.build_dir / "pre.txt").exists()
    r = compile_project(p, backend="engine", permits={"scripts"})
    assert (p.build_dir / "pre.txt").read_text() == "main.tex\n" and (p.build_dir / "post.txt").read_text() == "1\n"
    assert any(x.code == "script-failed" and "post-note.sh" in x.message for x in r.diagnostics)


def test_a_project_cannot_grant_itself_anything(tmp_path):
    from opentex.core.compiler import Compiler
    from opentex.core.project import Project
    from opentex.core.settings import Settings

    p = create_project(tmp_path, "g", "blank")
    f = p.root / ".opentex" / "project.json"
    f.write_text(f.read_text().replace('"name"', '"shell_escape": true, "permits": ["shell"], "name"'))
    assert Compiler(Project(p.root)).permits == set()
    s = Settings.load()
    s.permit(p.root, "shell", True)
    s.save()
    assert Compiler(Project(p.root)).permits == {"shell"}


def test_old_build_folder_moves(tmp_path):
    from opentex.core.project import Project

    p = create_project(tmp_path, "o", "blank")
    (p.root / ".opentex" / "build").mkdir()
    (p.root / ".opentex" / "build" / "main.pdf").write_bytes(b"%PDF")
    assert Project(p.root).pdf_path().read_bytes() == b"%PDF"


def test_only_path(tmp_path, monkeypatch):
    import os

    from opentex.core import compiler

    monkeypatch.delenv("OPENTEX_ONLY_PATH", raising=False)  # set in the Nix build
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(compiler, "_extra_bin_dirs", lambda: ["/elsewhere"])
    assert compiler.tool_env()["PATH"].split(os.pathsep) == [str(tmp_path), "/elsewhere"]
    monkeypatch.setenv("OPENTEX_ONLY_PATH", "1")
    assert compiler.tool_env()["PATH"] == str(tmp_path)
    assert compiler.which("latexmk") is None and compiler.which("texmacs") is None
