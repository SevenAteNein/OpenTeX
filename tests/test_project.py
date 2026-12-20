import zipfile

import pytest

from opentex.core import history
from opentex.core.latex import mask_latex
from opentex.core.project import Project, create_project, detect_main_file, list_projects
from opentex.core.templates import get_template, list_templates
from opentex.core.zipio import export_zip, import_zip


def test_templates_load():
    ts = list_templates()
    assert len(ts) >= 15
    for t in ts:
        assert t.main in t.files and t.engine in ("pdflatex", "xelatex", "lualatex")
        assert "TexIt" not in "".join(v for v in t.files.values() if isinstance(v, str))
        # the preamble lives in formatting.tex; main.tex loads it after \documentclass
        assert "formatting.tex" in t.files
        main = mask_latex(t.files[t.main])  # comments blanked
        assert main.index("\\documentclass") < main.index("\\input{formatting}") < main.index("\\begin{document}")
        assert "\\usepackage" not in main.split("\\begin{document}")[0]
        png = t.preview_bytes()
        assert png and png.startswith(b"\x89PNG")


def test_create_and_list(tmp_path):
    p = create_project(tmp_path, "My thesis", "thesis")
    assert (p.root / "chapters" / "introduction.tex").is_file()
    again = Project(p.root)
    assert again.meta.name == "My thesis" and again.meta.template == "thesis"
    assert create_project(tmp_path, "My thesis").root.name == "My thesis (2)"
    assert {x.name for x in list_projects(tmp_path)} == {"My thesis"}
    assert ".opentex/project.json" not in p.files()


def test_open_plain_folder_detects_main_and_engine(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "part.tex").write_text("\\section{x}")
    (tmp_path / "paper.tex").write_text("\\documentclass{article}\n\\usepackage{fontspec}\n")
    assert detect_main_file(tmp_path) == "paper.tex"
    p = Project(tmp_path)
    assert p.meta.main == "paper.tex" and p.meta.engine == "xelatex"


def test_magic_comment_wins(tmp_path):
    p = create_project(tmp_path, "x", "blank")
    p.write_text("main.tex", "% !TEX program = lualatex\n" + p.read_text("main.tex"))
    assert p.effective_engine() == "lualatex"


def test_zip_roundtrip_strips_top_folder_and_blocks_zip_slip(tmp_path):
    src = tmp_path / "in.zip"
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("paper/main.tex", "\\documentclass{article}\\begin{document}x\\end{document}")
        z.writestr("paper/img/a.png", b"\x89PNG")
        z.writestr("paper/../../evil.txt", "nope")
        z.writestr("__MACOSX/paper/._main.tex", "junk")
    p = import_zip(src, tmp_path / "projects")
    assert sorted(p.files()) == ["img/a.png", "main.tex"]
    assert not (tmp_path / "evil.txt").exists()
    out = export_zip(p, tmp_path / "out.zip")
    assert sorted(zipfile.ZipFile(out).namelist()) == ["img/a.png", "main.tex"]


def test_history_save_diff_restore(tmp_path):
    p = create_project(tmp_path, "h", "blank")
    v1 = history.save_version(p, "first")
    p.write_text("main.tex", "changed\n")
    p.write_text("extra.tex", "new file\n")
    assert "+changed" in history.diff_version(p, v1)
    backup = history.restore_version(p, v1)
    assert "documentclass" in p.read_text("main.tex") and not (p.root / "extra.tex").exists()
    assert history.version_text(backup, "main.tex") == "changed\n"
    assert [v.label for v in history.list_versions(p)][-1] == "first"


def test_unknown_template(tmp_path):
    with pytest.raises(KeyError):
        create_project(tmp_path, "x", "nope")
    assert get_template("article") is not None
