"""Hosting and joining over the loopback interface."""

import json
import os
import random

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtNetwork import QTcpSocket  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from opentex.core.project import Project, create_project  # noqa: E402
from opentex.gui import collab  # noqa: E402


def _until(cond, ms=5000):
    for _ in range(ms // 10):
        if cond():
            return True
        loop = QEventLoop()
        QTimer.singleShot(10, loop.quit)
        loop.exec()
    return cond()


@pytest.fixture
def host(tmp_path):
    _ = QApplication.instance() or QApplication([])
    p = create_project(tmp_path, "Shared", "article")
    (p.root / "logo.png").write_bytes(b"\x89PNG\x00\xff")
    (p.root / ".latexmkrc").write_text("system('true')")
    (p.root / "latexmkrc").write_text("system('true')")
    try:
        h = collab.Host(p, "Ada", "127.0.0.1", 0)
    except OSError as e:
        pytest.skip(f"cannot listen here: {e}")
    yield h
    h.leave()


def _join(host, tmp_path, n):
    g = collab.Guest(host.invitation, f"Guest {n}")
    got = []
    g.ready.connect(got.append)
    assert _until(lambda: got)
    root = tmp_path / f"guest{n}"
    root.mkdir()
    g.settle(Project(root))
    return g


def test_files_edits_and_presence(host, tmp_path):
    a, b = _join(host, tmp_path, 1), _join(host, tmp_path, 2)
    assert a.texts == host.texts and (a.project.root / "logo.png").read_bytes() == b"\x89PNG\x00\xff"
    assert not list(a.project.root.glob("*latexmkrc"))
    assert _until(lambda: len(host.others) == 2 and len(a.others) == 2)

    # Everybody types at once, in the same places, without waiting for each other.
    rng = random.Random(3)
    for _ in range(150):
        for s in (host, a, b):
            t = s.texts["main.tex"]
            i = rng.randint(0, 40)
            s.local_text("main.tex", t[:i] + rng.choice(["x", "𝔸\n", ""]) + t[i + rng.randint(0, 2) :])
        if rng.random() < 0.3:
            _until(lambda: False, 10)
    settled = lambda: host.texts == a.texts == b.texts and not any(g.docs["main.tex"].sent for g in (a, b))  # noqa: E731
    assert _until(settled)

    a.set_presence("main.tex", 10, 2)
    assert _until(lambda: any(p.file == "main.tex" and p.pos == 10 for p in b.others.values()))

    # A new file on one side reaches the others and can be edited at once.
    (a.project.root / "chapter.tex").write_text("one")
    a.scan(set())
    assert _until(lambda: "chapter.tex" in host.texts and "chapter.tex" in b.texts)
    assert _until(lambda: "chapter.tex" in a.docs)
    b.local_text("chapter.tex", "one two")
    assert _until(lambda: a.texts["chapter.tex"] == host.texts["chapter.tex"] == "one two")

    a.leave()
    assert _until(lambda: len(host.others) == 1)
    ended = []
    b.ended.connect(ended.append)
    host.leave()
    assert _until(lambda: ended) and "ended" in ended[0]


def test_wrong_code_gets_nothing(host):
    g = collab.Guest(host.invitation[:-4] + "AAAA", "Eve")
    ended = []
    g.ended.connect(ended.append)
    assert _until(lambda: ended)
    assert not g.texts and not host.others


def test_garbage_is_cut_off(host):
    s = QTcpSocket()
    s.connectToHost("127.0.0.1", int(host.address.split(":")[1]))
    assert _until(lambda: s.state() == QTcpSocket.ConnectedState)
    for body in (json.dumps({"t": "op", "f": "main.tex", "op": [1]}).encode(),):
        s.write(len(body).to_bytes(4, "big") + body)
    assert _until(lambda: s.state() == QTcpSocket.UnconnectedState)
    s = QTcpSocket()
    s.connectToHost("127.0.0.1", int(host.address.split(":")[1]))
    assert _until(lambda: s.state() == QTcpSocket.ConnectedState)
    s.write((2**31).to_bytes(4, "big") + b"x")
    assert _until(lambda: s.state() == QTcpSocket.UnconnectedState)


def test_names_that_may_not_cross():
    ok = ("main.tex", "chapters/one.tex", "figures/a b.png")
    bad = ("../x.tex", "/etc/passwd", ".latexmkrc", "latexmkrc", "a/LatexmkRC", ".opentex/project.json", "a//b", "c:\\x", "a/../b", "", None, 3)
    assert all(map(collab.shareable, ok)) and not any(map(collab.shareable, bad))
    assert collab.parse_invitation("opentex://100.100.10.10:6969/abcdEFGH_-12") == ("100.100.10.10", 6969, "abcdEFGH_-12")
    assert collab.parse_invitation("https://example.org/x") is None


def test_symlinks_do_not_lead_out(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    root = tmp_path / "p"
    root.mkdir()
    try:
        (root / "link").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("no symbolic links here")
    assert collab.inside(root, "link/x.tex") is None and collab.inside(root, "x.tex")


def test_two_windows(tmp_path):
    from opentex.core.compiler import Compiler
    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    one = MainWindow(Settings(projects_dir=str(tmp_path / "one"), collab_name="Ada"), app)
    two = MainWindow(Settings(projects_dir=str(tmp_path / "two"), collab_name="Grace"), app)
    p = create_project(tmp_path / "one", "Paper", "article")
    p.meta.engine = "xelatex"
    p.save_meta()
    one.open_project(str(p.root))
    host = one.workspace
    try:
        host.set_session(collab.Host(host.project, "Ada", "127.0.0.1", 0, parent=host))
    except OSError as e:
        pytest.skip(f"cannot listen here: {e}")
    host.compile = lambda: None  # this test is about the editing
    two.settings.auto_compile = False
    two.settings.permits = {}
    two.join(host.session.invitation)
    assert _until(lambda: two.workspace is not None and two.workspace.session is not None)
    guest = two.workspace
    assert guest.project.root.name == "Paper - shared" and guest.project.meta.engine == "xelatex"
    assert _until(lambda: "co-working with 1 other" in one._subtitle() and "co-working with 1 other" in two._subtitle())

    a, b = host.current_editor(), guest.current_editor()
    a.go_to_line(3)
    a.insertPlainText("from the host ")
    b.go_to_line(1)
    b.insertPlainText("from the guest ")
    assert _until(lambda: a.text() == b.text() and "from the host" in a.text() and "from the guest" in a.text())
    assert _until(lambda: a.carets and b.carets and b.carets[0][2] == "Ada")
    # A file nobody has open here is changed on disk.
    guest.open_file("formatting.tex").insertPlainText("% hello\n")
    assert _until(lambda: "% hello" in (p.root / "formatting.tex").read_text())

    one.close_project()  # ends the session for everybody
    assert _until(lambda: guest.session is None)
    assert "from the host" in guest.editors["main.tex"].text()
    assert Compiler(guest.project).permits == set()
    _until(lambda: not guest.compiling, 60000)
    two.close_project()
    one.close()
    two.close()
