import time
import zipfile

from opentex.core import autosave
from opentex.core.project import create_project, list_projects
from opentex.core.settings import Settings


def _tick(monkeypatch):
    """Each copy a minute after the one before."""
    now, real = [time.time()], time.strftime

    def strftime(fmt, *_a):
        now[0] += 60
        return real(fmt, time.localtime(now[0]))

    monkeypatch.setattr(autosave.time, "strftime", strftime)


def test_copies_are_kept_and_make_room(tmp_path, monkeypatch):
    _tick(monkeypatch)
    s = Settings(projects_dir=str(tmp_path))
    p = create_project(tmp_path, "Paper", "article")
    first = autosave.make(p, s)
    assert first.parent == tmp_path / "autosaves" / "Paper"
    assert autosave.make(p, s) is None  # nothing changed
    mine = first.parent / "holiday.zip"
    mine.write_bytes(b"not ours")
    made = [first]
    for i in range(4):
        made.append(autosave.make(p, s, {"main.tex": f"version {i}"}))  # still unsaved in the editor
        time.sleep(0.01)
    assert set(autosave.copies(first.parent)) == set(made[-3:]) and mine.exists()
    with zipfile.ZipFile(made[-1]) as zf:
        assert zf.read("main.tex") == b"version 3" and "formatting.tex" in zf.namelist()
    assert [q.name for q in list_projects(tmp_path)] == [p.name]  # the folder is not taken for a project


def test_the_folder_can_be_elsewhere_or_in_the_project(tmp_path, monkeypatch):
    _tick(monkeypatch)
    p = create_project(tmp_path / "a", "Paper", "article")
    other = create_project(tmp_path / "b", "Paper", "article")
    s = Settings(projects_dir=str(tmp_path / "a"), autosaves_dir=str(p.root / "copies"), autosaves_kept=1)
    one = autosave.make(p, s, {"main.tex": "1"})
    two = autosave.make(p, s, {"main.tex": "2"})
    assert two and not one.exists()
    with zipfile.ZipFile(two) as zf:
        assert not [n for n in zf.namelist() if n.endswith(".zip")]  # copies of copies
    assert autosave.make(other, s).parent != two.parent  # the same name, another project
