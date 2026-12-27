"""Which file is the main document, and with what it wants to be compiled."""

import json

import pytest

from opentex.core import cloud
from opentex.core.compiler import Compiler
from opentex.core.latex import comment_out_magic, parse_magic_comments
from opentex.core.project import Project, detect_main_file, guess_main_file

WHOLE = "\\documentclass{article}\n\\begin{document}\nHello\n\\end{document}\n"
CV = "Curriculum vitae, ver. V"


def _write(root, **files):
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


def _put(root, files):
    _write(root, **files)
    return root.resolve()


@pytest.mark.parametrize(
    "files, main",
    [
        ({f"{CV}.tex": WHOLE, "formatting.tex": "\\usepackage{xcolor}\n"}, f"{CV}.tex"),
        # the class is in the other file, or in neither
        ({"formatting.tex": "\\documentclass{article}\n", "zebra.tex": "\\input{formatting}\n\\begin{document}\nHi\n\\end{document}\n"}, "zebra.tex"),
        ({"a.tex": WHOLE, "book.tex": WHOLE, "one/part.tex": "% !TEX root = ../book.tex\nText\n"}, "book.tex"),
        ({"a.tex": "\\documentclass[book]{subfiles}\n\\begin{document}\n\\end{document}\n", "book.tex": WHOLE}, "book.tex"),
        ({"a.tex": WHOLE, "Main.tex": WHOLE}, "Main.tex"),
        ({"note.tex": "% \\documentclass{article}\nHello \\bye\n"}, "note.tex"),
    ],
)
def test_the_main_document(tmp_path, files, main):
    assert Project(_put(tmp_path, files)).meta.main == main


def test_a_guess_goes_by_names(tmp_path):
    root = _put(tmp_path, {f"{CV}.tex": "", f"{CV}.aux": "", f"{CV}.pdf": "", "appendix.tex": "", "formatting.tex": ""})
    assert detect_main_file(root) is None and guess_main_file(root) == f"{CV}.tex"


def test_a_guess_is_not_kept_and_a_wrong_one_is_mended(tmp_path, monkeypatch):
    root = _put(tmp_path, {f"{CV}.tex": "% !TEX program = lualatex\n" + WHOLE, "formatting.tex": "", "other.typ": ""})
    gone = {str(root / f"{CV}.tex"), str(root / "formatting.tex")}
    monkeypatch.setattr(cloud, "away", lambda p: str(p) in gone)
    p = Project(root)
    kept = root / ".opentex" / "project.json"
    assert p.undecided and p.meta.main == f"{CV}.tex" and p.meta.format == "latex"
    assert not p.decide() and not kept.exists()
    p.save_meta()
    assert not kept.exists()
    gone.clear()
    assert p.decide() and json.loads(kept.read_text(encoding="utf-8"))["engine"] == "lualatex"
    # what 0.20.6 wrote when nothing could be downloaded
    p.meta.main, p.meta.engine = "main.tex", "pdflatex"
    p.save_meta()
    again = Project(root)
    assert (again.meta.main, again.meta.engine, again.undecided) == (f"{CV}.tex", "lualatex", False)


def test_what_another_program_built_is_no_source(tmp_path):
    made = [f"{CV}{s}" for s in (".aux", ".log", ".out", ".pdf", ".synctex.gz")]
    p = Project(_put(tmp_path, {f"{CV}.tex": WHOLE, f"{CV}.bbl": "", "figure.pdf": "", "notes.log": "", **dict.fromkeys(made, "")}))
    assert p.generated() == sorted(made)
    assert set(p.files()) >= set(made)  # and nothing is deleted
    p.clean_build()
    assert all((p.root / f).is_file() for f in made)


def test_without_a_main_document_tex_does_not_start(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    p = Project(tmp_path)
    res = Compiler(p, permits=set()).run()
    assert not res.ok and res.diagnostics[0].code == "no-main" and "main.tex" in res.message
    (tmp_path / "new.tex").write_text(WHOLE)
    c = Compiler(p, permits=set())
    assert p.meta.main == "new.tex" and c.project.main_path.is_file()


@pytest.mark.parametrize(
    "line, engine",
    [
        ("% !TEX program = lualatex", "lualatex"),
        ("!TEX program = lualatex", "lualatex"),
        ("%!TeX TS-program = XeLaTeX", "xelatex"),
        ("% ! TEX program=lualatexmk", "lualatex"),
        ("!TEX TS-program = lualatex --shell-escape", "lualatex"),
        ("% !TEX program = luatex", "lualatex"),
        ("% !TEX program = something", "pdflatex"),
        ("% hello\n\n!TEX encoding = UTF-8 Unicode\n!TEX program = xelatex", "xelatex"),
    ],
)
def test_the_engine_that_a_document_asks_for(tmp_path, line, engine):
    p = Project(_put(tmp_path, {"cv.tex": f"{line}\n{WHOLE}"}))
    assert (p.meta.engine, p.effective_engine()) == (engine, engine)


def test_only_the_beginning_may_lack_the_percent_sign():
    late = WHOLE.replace("Hello", "!TEX program = lualatex")
    assert comment_out_magic(late) == late and not parse_magic_comments(late)
    assert comment_out_magic("\ufeff!TEX program = xelatex\r\nA") == "\ufeff%!TEX program = xelatex\r\nA"
    assert comment_out_magic("!TEX program = x") == "%!TEX program = x"
    assert comment_out_magic("Wow!\n!TEX a = b") == "Wow!\n!TEX a = b"


def test_tex_gets_a_copy_with_the_percent_sign(tmp_path):
    p = Project(_put(tmp_path, {"cv.tex": "!TEX program = pdflatex\n" + WHOLE, "part.tex": "Text\n"}))
    c = Compiler(p, permits=set())
    c._hide_magic()
    copy = p.root / ".tmp" / "magic" / "cv.tex"
    assert c._source == str(copy) and copy.read_text(encoding="utf-8").startswith("%!TEX") and not (copy.parent / "part.tex").exists()
    assert p.read_text("cv.tex").startswith("!TEX")  # the document stays as it is
    p.write_text("cv.tex", WHOLE)
    c = Compiler(p, permits=set())
    c._hide_magic()
    assert c._source == "cv.tex" and not copy.exists() and c._knit_dir is None
