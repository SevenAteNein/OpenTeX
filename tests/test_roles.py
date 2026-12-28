"""What the files are to the document: core/roles.py. The tablet app's roles.js has to say the same about roles.json."""

import json
from pathlib import Path

import pytest

from opentex.core.project import create_project
from opentex.core.roles import facts, find

CASES = json.loads((Path(__file__).parent / "roles.json").read_text(encoding="utf-8"))


def roles(texts, main, *others):
    known = {rel: facts(rel, text, len(text.split())) for rel, text in texts.items()}
    return find([*texts, *others], main, known.get)


@pytest.mark.parametrize("case", CASES, ids=[c["main"] for c in CASES])
def test_documents_spread_over_folders(case):
    assert roles(case["texts"], case["main"], *case["others"]) == case["roles"]


def test_text_that_reads_a_table_is_text():
    got = roles({"main.tex": "\\input{a}", "a.tex": "word " * 200 + "\\input{b}", "b.tex": "x"}, "main.tex")
    assert got["a.tex"] == got["b.tex"] == "leaf"


def test_what_tex_left_without_its_source(tmp_path):
    p = create_project(tmp_path, "Paper")
    for name in ("geneve.aux", "geneve.log", "geneve.slnc", "geneve.bbl", "main.slnc", "data.log", "geneve.csv"):
        (p.root / name).write_text("\\relax \n")
    assert [f for f in p.generated() if f != "main.slnc"] == ["geneve.aux", "geneve.log", "geneve.slnc"]
    p.meta.hide_temp = False
    p.clean_build()  # deletes only what belongs to one of the project's documents
    assert (p.root / "geneve.aux").exists() and not (p.root / "main.slnc").exists()
