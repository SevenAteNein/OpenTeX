"""Who did what: the entries, their authors, and the project as it was."""

import random

import pytest

from opentex.core import ot
from opentex.core import provenance as P
from opentex.core.progress import Progress
from opentex.core.project import create_project
from opentex.core.provenance import Author, Provenance

ME, ADA = Author("Me", mine=True), Author("Ada", colour="#4cc9f0")


@pytest.fixture
def project(tmp_path):
    p = create_project(tmp_path, "Paper", "blank")
    p.write_text("main.tex", "one two three\nfour five six\n")
    return p


def _texts(prov, entry):
    ((_name, a, b),) = entry.files
    return prov.text(a), prov.text(b)


def test_inverse():
    rng = random.Random(4)
    for _ in range(300):
        text = "".join(rng.choice("abc 𝔸\n") for _ in range(rng.randint(0, 20)))
        op, i = [], 0
        while i < len(text):
            n = rng.randint(1, len(text) - i)
            kind = rng.randint(0, 2)
            if kind == 0:
                op.append(n)
            elif kind == 1:
                op.append(-n)
            else:
                op.append("xy")
                n = 0
            i += n
        assert ot.apply(ot.inverse(op, text), ot.apply(op, text)) == text


def test_writing_is_one_entry_and_taking_it_back_is_none(project):
    prov = Provenance(project)
    start = prov.texts["main.tex"]
    for text in (start + "a", start + "ab", "0" + start + "ab"):
        prov.wrote("main.tex", text, ME)
    (e,) = prov.list()
    assert _texts(prov, e) == (start, "0" + start + "ab")
    assert (e.who, e.mine, e.action, e.added, e.removed) == ("Me", True, P.EDITED, 3, 0)
    prov.wrote("main.tex", start, ME)
    assert prov.list() == []
    prov.save()
    prov.wrote("main.tex", start + "!", ME)
    assert len(prov.list()) == 1


def test_two_at_once_each_have_their_own_changes(project):
    prov = Provenance(project)
    start = prov.texts["main.tex"]
    now = start
    for i in range(4):  # turn by turn, in the same text
        prov.wrote("main.tex", now := now.replace("three", f"three{i}", 1), ME)
        at = now.index("five")
        assert prov.operated("main.tex", [at, f"<{i}>", len(now) - at], ADA)
        now = prov.texts["main.tex"]
    by = {e.who: _texts(prov, e) for e in prov.list()}
    assert len(by) == 2 and now.count("<") == 4
    assert by["Ada"] == (now.replace("<3><2><1><0>", ""), now) or by["Ada"][0].count("<") == 0
    assert "three3210" in by["Ada"][0] and "<" in by["Me"][0] and "three\n" in by["Me"][0]
    assert not prov.operated("main.tex", [3], ADA)  # made on another text


def test_a_pause_begins_another_entry(project, monkeypatch):
    prov = Provenance(project)
    clock = [1000.0]
    monkeypatch.setattr(P.time, "time", lambda: clock[0])
    prov.wrote("main.tex", "a\n", ME)
    clock[0] += P.PAUSE + 1
    prov.wrote("main.tex", "b\n", ME)
    new, old = prov.list()
    assert _texts(prov, new) == ("a\n", "b\n") and _texts(prov, old)[1] == "a\n"


def test_files_and_the_project_as_it_was(project, tmp_path, monkeypatch):
    monkeypatch.setattr(P.time, "time", lambda: 1000.0)  # all at one moment, as with a coarse clock
    prov = Provenance(project)
    first = prov.texts["main.tex"]
    (project.root / "ch.tex").write_text("chapter\n")
    (project.root / "pic.png").write_bytes(b"\x89PNG")
    prov.added(["ch.tex", "pic.png"], ADA)
    prov.wrote("main.tex", "changed\n", ME)
    project.write_text("main.tex", "changed\n")
    (project.root / "ch.tex").rename(project.root / "intro.tex")
    prov.renamed([("ch.tex", "intro.tex")], ME)
    (project.root / "intro.tex").unlink()
    prov.deleted(["intro.tex"], ME)
    gone, renamed, edited, added = prov.list()
    assert [e.action for e in (gone, renamed, edited, added)] == [P.DELETED, P.RENAMED, P.EDITED, P.CREATED]
    assert prov.text(prov.state(added, False)["main.tex"]) == first and prov.state(added, False)["ch.tex"] is None
    copy = prov.materialise(prov.state(renamed, True), tmp_path / "then")
    assert (copy.root / "intro.tex").read_text() == "chapter\n" and not (copy.root / "ch.tex").exists()
    assert copy.read_text("main.tex") == "changed\n" and (copy.root / "pic.png").is_file()
    copy = prov.materialise(prov.state(edited, False), tmp_path / "before")
    assert copy.read_text("main.tex") == first and (copy.root / "ch.tex").is_file()


def test_it_is_kept_and_notices_what_others_did(project):
    prov = Provenance(project)
    prov.wrote("main.tex", "mine\n", ME)
    project.write_text("main.tex", "mine\n")
    prov.save()
    assert "provenance/" in (project.meta_dir / ".gitignore").read_text()
    project.write_text("main.tex", "mine\nand git's\n")
    again = Provenance(project)
    outside, old = again.list()
    assert outside.action == P.OUTSIDE and _texts(again, outside) == ("mine\n", "mine\nand git's\n")
    assert old.who == "Me" and _texts(again, old)[1] == "mine\n"
    # While it is open, too; but not what is newer in an editor.
    project.write_text("main.tex", "more\n")
    again.scan({"main.tex"}, ME)
    assert again.texts["main.tex"] == "mine\nand git's\n"
    again.scan(set(), ME)
    assert again.texts["main.tex"] == "more\n"
    # Texts nobody needs any more go.
    again.entries.clear()
    again._open.clear()
    again._changed = True
    again.save()
    assert not list((again.dir / "objects").glob("*.gz"))


def test_a_broken_log_is_put_aside(project):
    folder = project.meta_dir / "provenance"
    folder.mkdir(parents=True)
    (folder / "log.json").write_text("<<<<<<< conflict")
    assert Provenance(project).list() == [] and list(folder.glob("log-unreadable-*"))
    (folder / "log.json").write_text('[{"action": "evil"}, 3, {"id": 1}]')
    assert Provenance(project).list() == []


def test_progress_only_rises():
    clock = [0.0]
    p = Progress(lambda: clock[0])
    seen = [p.value()]
    for line in ["$ latexmk -pdf main.tex", "Run number 1 of rule 'pdflatex'", *["(x.sty)"] * 90, "Run number 1 of rule 'bibtex main'",
                 "Run number 2 of rule 'pdflatex'", *["x"] * 90, *["Run number 3 of rule 'pdflatex'"] * 9]:  # fmt: skip
        clock[0] += 0.05
        p.feed(line)
        seen.append(p.value())
    clock[0] += 3600
    seen.append(p.value())
    assert seen == sorted(seen) and seen[0] < 0.01 and 0.9 < seen[-1] < 1
