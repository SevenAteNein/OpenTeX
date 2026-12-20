import json
import zipfile

from conftest import needs_tex
from opentex.cli import main


def test_templates_and_new_and_export(tmp_path, capsys):
    assert main(["templates"]) == 0
    assert "article" in capsys.readouterr().out
    assert main(["new", "Paper", "-t", "article", "-d", str(tmp_path)]) == 0
    root = capsys.readouterr().out.strip()
    out = tmp_path / "p.zip"
    assert main(["export", root, "-o", str(out)]) == 0
    assert "main.tex" in zipfile.ZipFile(out).namelist()


@needs_tex
def test_compile_json(tmp_path, capsys):
    main(["new", "B", "-t", "blank", "-d", str(tmp_path)])
    root = capsys.readouterr().out.strip()
    assert main(["compile", root, "--json", "-b", "engine"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] and data["pdf"].endswith("main.pdf")
