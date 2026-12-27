"""Projects in OneDrive, iCloud Drive, and the like, whose files may be only online."""

import errno
import json
import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from opentex.core import autosave, cloud  # noqa: E402
from opentex.core.project import Project  # noqa: E402
from opentex.core.settings import Settings  # noqa: E402
from opentex.gui import app as gui  # noqa: E402

MAIN = "\\documentclass{book}\n\\usepackage{fontspec}\n\\begin{document}\n\\input{parts/one}\n\\label{here}\n\\end{document}\n"


@pytest.fixture
def online(monkeypatch):
    """Files that are away, and those that never come. Whoever reads one in the window's thread fails the test."""
    away, stuck, wrong = set(), set(), []
    real = {name: getattr(Path, name) for name in ("read_text", "read_bytes")}

    def guarded(name):
        def read(self, *a, **k):
            if str(self) in away:
                wrong.append(self.name)
                raise TimeoutError(errno.ETIMEDOUT, "Operation timed out")
            return real[name](self, *a, **k)

        return read

    def fetch(path, tries=3, pause=0):
        assert tries < 3 or threading.current_thread() is not threading.main_thread()
        time.sleep(0.05)
        if str(path) in stuck:
            raise TimeoutError(errno.ETIMEDOUT, "Operation timed out")
        away.discard(str(path))

    for name in real:
        monkeypatch.setattr(Path, name, guarded(name))
    monkeypatch.setattr(cloud, "away", lambda p: str(p) in away)
    monkeypatch.setattr(cloud, "fetch", fetch)
    yield away, stuck
    assert not wrong


@pytest.fixture
def folder(tmp_path):
    root = tmp_path.resolve() / "Charter"
    (root / "parts").mkdir(parents=True)
    (root / "charter.tex").write_text(MAIN, encoding="utf-8")
    (root / "parts" / "one.tex").write_text("\\label{one}\nSome words here.\n", encoding="utf-8")
    (root / "refs.bib").write_text("@book{knuth, title={The TeXbook}}\n", encoding="utf-8")
    return root


@pytest.fixture
def window(tmp_path):
    app = QApplication.instance() or QApplication([])
    w = gui.MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False, animations=False), app)
    w.offer_tex = lambda *_: None
    w.show()
    yield w
    w.close_project()
    w.close()


def _until(test, ms=5000):
    for _ in range(ms // 50):
        if test():
            return
        QTest.qWait(50)
    assert test()


def _all(root):
    return {str(p) for p in root.rglob("*") if p.is_file()}


def test_a_folder_that_is_only_online_opens_at_once_and_fills_in(window, folder, online):
    away, _stuck = online
    away |= _all(folder)
    window.open_project(str(folder))
    ws = window.workspace
    assert ws and ws.project.undecided and not ws.editors
    assert not (folder / ".opentex" / "project.json").exists()  # nothing has been decided for somebody
    _until(lambda: not away and "charter.tex" in ws.editors)
    assert ws.editors["charter.tex"].text() == MAIN and not ws.editors["charter.tex"].document().isModified()
    kept = json.loads((folder / ".opentex" / "project.json").read_text(encoding="utf-8"))
    assert (kept["main"], kept["engine"]) == ("charter.tex", "xelatex")
    assert {n for n, _ in ws._index["label"]} == {"here", "one"} and ws._index["citation"][0][0] == "knuth"


def test_one_file_that_does_not_come_leaves_the_rest_alone(window, folder, online, monkeypatch):
    away, stuck = online
    said = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: said.append(a[2]))
    one = str(folder / "parts" / "one.tex")
    away.add(one), stuck.add(one)
    window.open_project(str(folder))
    ws = window.workspace
    assert "charter.tex" in ws.editors and not said
    _until(lambda: "parts/one.tex" in ws._shown)
    assert {n for n, _ in ws._index["label"]} == {"here"}
    # somebody opens it: nothing empty takes its place, and it is tried again
    assert ws.open_file("parts/one.tex") is None and "parts/one.tex" not in ws.editors
    _until(lambda: not len(ws.fetcher) and not ws.fetcher._tell.isActive())
    assert "parts/one.tex" not in ws.editors
    stuck.clear()
    ws.open_file("parts/one.tex", 2)
    _until(lambda: "parts/one.tex" in ws.editors)
    assert "Some words" in ws.editors["parts/one.tex"].text()
    _until(lambda: {n for n, _ in ws._index["label"]} == {"here", "one"})


def test_when_nothing_comes_the_main_document_is_still_known(window, folder, online, monkeypatch):
    away, stuck = online
    (folder / "charter.log").write_text("", encoding="utf-8")
    away |= _all(folder)
    stuck |= _all(folder)
    window.open_project(str(folder))
    ws = window.workspace
    _until(lambda: not len(ws.fetcher) and not ws.fetcher._tell.isActive())
    assert ws.project.undecided and ws.project.meta.main == "charter.tex" and not ws.editors
    assert "charter.tex" in ws._shown and "in time" in ws._shown
    assert not (folder / ".opentex" / "project.json").exists()
    assert ws.proxy.generated == {"charter.log"}
    # the drive has them after all, without anybody asking again
    stuck.clear(), away.clear()
    ws.fetcher._look()
    _until(lambda: "charter.tex" in ws.editors)
    assert not ws.project.undecided and not ws.fetcher.lost and not ws.fetcher._patience.isActive()


def test_it_says_only_once_what_did_not_come(window, folder, online, monkeypatch):
    away, stuck = online
    one = str(folder / "parts" / "one.tex")
    away.add(one), stuck.add(one)
    window.open_project(str(folder))
    f, said = window.workspace.fetcher, []
    f.failed.connect(said.append)
    _until(lambda: said)
    monkeypatch.setattr("opentex.gui.fetch.TRY", 1)
    f._look()
    assert len(f)
    _until(lambda: not len(f) and not f._tell.isActive())
    assert f.lost == {"parts/one.tex"} and len(said) == 1


def test_compiling_waits_for_the_main_document(window, folder, online, monkeypatch):
    away, _stuck = online
    window.open_project(str(folder))
    ws = window.workspace
    away.add(str(folder / "charter.tex"))
    ran = []
    monkeypatch.setattr("opentex.gui.workspace._CompileWorker", lambda *a: ran.append(a) or 1 / 0)
    ws.compile()
    assert not ran and ws._compile_then
    monkeypatch.setattr(ws, "compile", lambda: ran.append("then"))
    _until(lambda: ran == ["then"])


def test_comments_that_do_not_come_are_not_taken_for_lost(window, folder, online, monkeypatch):
    away, stuck = online
    said = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: said.append(a[2]))
    Project(folder).save_meta()
    kept = folder / ".opentex" / "comments.json"
    kept.write_text("[]", encoding="utf-8")
    away.add(str(kept)), stuck.add(str(kept))
    window.open_project(str(folder))
    assert window.workspace is None and "OneDrive" in said[0]
    assert kept.is_file() and len(list(kept.parent.glob("comments*"))) == 1


def test_the_list_of_projects_does_not_wait(window, folder, online):
    away, stuck = online
    Project(folder).save_meta()
    kept = folder / ".opentex" / "project.json"
    before = kept.read_text(encoding="utf-8")
    away.add(str(kept)), stuck.add(str(kept))
    (found,) = (p for p in window.dashboard.projects() if p.root == folder)
    found.save_meta()
    stuck.clear(), away.clear()
    assert found.name == "Charter" and kept.read_text(encoding="utf-8") == before


def test_autosaves_do_not_download_everything(folder, online, tmp_path):
    away, _stuck = online
    away.add(str(folder / "refs.bib"))
    p = Project(folder)
    made = autosave.make(p, Settings(projects_dir=str(tmp_path), autosaves_dir=str(tmp_path / "copies")))
    import zipfile

    names = zipfile.ZipFile(made).namelist()
    assert any(n.endswith("charter.tex") for n in names) and not any(n.endswith("refs.bib") for n in names)


def test_fetching_tries_again(monkeypatch, tmp_path):
    f = tmp_path / "a.tex"
    f.write_text("text")
    assert not cloud.away(f) and not cloud.away(tmp_path / "none")
    tries = []

    def slow(path, mode):
        tries.append(path)
        if len(tries) < 3:
            raise TimeoutError(errno.ETIMEDOUT, "Operation timed out")
        return f.open(mode)

    monkeypatch.setattr("builtins.open", slow)
    cloud.fetch(f, pause=0)
    assert len(tries) == 3
    monkeypatch.undo()
    with pytest.raises(FileNotFoundError):
        cloud.fetch(tmp_path / "none")
