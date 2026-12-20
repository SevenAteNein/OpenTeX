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
