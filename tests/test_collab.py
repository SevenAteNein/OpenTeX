"""Hosting and joining over the loopback interface."""

import json
import os
import random

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtNetwork import QAbstractSocket, QTcpSocket  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from opentex.core.project import Project, create_project  # noqa: E402
from opentex.gui import collab, net  # noqa: E402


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


def test_files_are_renamed_and_removed_for_everybody(host, tmp_path):
    """While all of them type, in files whose names change under their hands"""
    guests = [_join(host, tmp_path, 1), _join(host, tmp_path, 2)]
    guests[1].able = False  # somebody with an older OpenTeX: the host sends that one a new file
    host._guests[1].able = False
    for s in (host, guests[0]):  # what the workspace does on the disk
        root = s.project.root
        s.moved.connect(lambda rel, to, root=root, s=s: ((root / rel).rename(root / to) if (root / rel).exists() else None, s.settled(to)))
        s.removed.connect(lambda rel, root=root, s=s: ((root / rel).unlink() if (root / rel).exists() else None, s.settled(rel)))
    rng = random.Random(5)
    names = ["formatting.tex"]
    for n in range(60):
        for s in (host, *guests):
            for rel in [names[-1], "main.tex"]:
                if rel in s.texts:
                    t = s.texts[rel]
                    i = rng.randint(0, 30)
                    s.local_text(rel, t[:i] + rng.choice("xyz\n") + t[i + rng.randint(0, 1) :])
        if n % 9 == 4:
            new = f"part/{n}.tex"
            (host.project.root / "part").mkdir(exist_ok=True)
            (guests[0].project.root / "part").mkdir(exist_ok=True)
            if rng.random() < 0.5:
                (host.project.root / names[-1]).rename(host.project.root / new)
                host.move(names[-1], new)
                host.settled(new)
            else:
                assert not guests[0].move(names[-1], new)  # the host has to agree
            names.append(new)
            assert _until(lambda new=new: new in host.texts)
        if rng.random() < 0.3:
            _until(lambda: False, 10)
    same = lambda: all(s.texts[r] == host.texts[r] for s in guests for r in (names[-1], "main.tex"))  # noqa: E731
    assert _until(lambda: all(names[-1] in s.texts for s in guests)) and _until(same)
    for old in names[:-1]:
        assert old not in host.texts and old not in guests[0].texts
        assert not (host.project.root / old).exists() and not (guests[0].project.root / old).exists()
    # What an older one still says about the old name does not bring it back.
    guests[1].local_text(names[0], "zombie")
    assert not guests[0].remove("references.bib")
    assert _until(lambda: "references.bib" not in host.texts and not (guests[0].project.root / "references.bib").exists())
    _until(lambda: False, 200)
    assert names[0] not in host.texts and not (host.project.root / names[0]).exists()
    # Names that lead out of the project, or are taken
    for bad in ("../x.tex", ".latexmkrc", "main.tex", "logo.tex"):
        guests[0].link.send(t="move", f="logo.png" if bad == "logo.tex" else names[-1], to=bad)
    _until(lambda: False, 200)
    assert names[-1] in host.texts and (host.project.root / "logo.png").exists()


def test_a_window_follows_what_the_others_do_with_files(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog, QMessageBox

    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow
    from opentex.gui.workspace import Workspace

    monkeypatch.setattr(Workspace, "compile", lambda *a, **k: None)
    monkeypatch.setattr("opentex.gui.workspace.QFile", type("NoTrash", (), {"moveToTrash": staticmethod(lambda _path: False)}))  # not the one of whoever runs this
    app = QApplication.instance() or QApplication([])
    made = lambda name, who: MainWindow(Settings(projects_dir=str(tmp_path / name), collab_name=who, tex_declined=True, auto_compile=False), app)  # noqa: E731
    one, two = made("one", "Ada"), made("two", "Grace")
    p = create_project(tmp_path / "one", "Paper", "article")
    (p.root / "chapter.tex").write_text("Chapter text\n")
    one.open_project(str(p.root))
    h = one.workspace
    try:
        h.set_session(collab.Host(h.project, "Ada", "127.0.0.1", 0, parent=h))
    except OSError as e:
        pytest.skip(f"cannot listen here: {e}")
    two.join(h.session.invitation)
    assert _until(lambda: two.workspace is not None and two.workspace.session is not None)
    g = two.workspace
    root, there = h.project.root, g.project.root
    ed = g.open_file("chapter.tex")
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)

    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("intro.tex", True))
    h.rename(root / "chapter.tex")
    assert _until(lambda: "intro.tex" in g.editors) and g.editors["intro.tex"] is ed and not (there / "chapter.tex").exists()
    ed.insertPlainText("From Grace. ")
    assert _until(lambda: "From Grace" in (root / "intro.tex").read_text()) and not (root / "chapter.tex").exists()

    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("start.tex", True))
    g.rename(there / "intro.tex")
    ed.insertPlainText("At once. ")  # before the host has agreed
    assert _until(lambda: (root / "start.tex").is_file() and "start.tex" in g.editors and not (there / "intro.tex").exists())
    assert _until(lambda: "At once" in (root / "start.tex").read_text()) and not (root / "intro.tex").exists()

    h.set_main("start.tex")
    h.project.meta.engine = "lualatex"
    h.options_changed()
    assert _until(lambda: (g.project.meta.main, g.project.meta.engine) == ("start.tex", "lualatex"))

    g.trash(there / "formatting.tex")
    assert _until(lambda: not (root / "formatting.tex").exists() and not (there / "formatting.tex").exists())
    h.session.scan(set(h.editors))
    g.session.scan(set(g.editors))
    _until(lambda: False, 200)
    assert not (root / "formatting.tex").exists() and not (there / "formatting.tex").exists()
    assert (root / ".opentex" / "removed" / "formatting.tex").is_file()  # without a trash, it is still there
    one.close_project()
    assert _until(lambda: g.session is None)
    two.close_project()
    one.close()
    two.close()


def test_a_latin_1_project_stays_one_for_guests(tmp_path):
    _ = QApplication.instance() or QApplication([])
    p = create_project(tmp_path, "Old", "blank")
    (p.root / "main.tex").write_bytes("\\documentclass{article}\n\\usepackage[latin1]{inputenc}\n\\begin{document}\\input{a}ß\\end{document}\n".encode("latin-1"))
    (p.root / "a.tex").write_bytes("Größe\r\n".encode("latin-1"))
    h = collab.Host(p, "Ada", "127.0.0.1", 0)
    try:
        g = _join(h, tmp_path, 1)
        assert g.texts["a.tex"] == "Größe\n" and (g.project.root / "a.tex").read_bytes() == "Größe\n".encode("latin-1")
        g.edited.connect(lambda rel, _op: g.write_text(rel))
        h.edited.connect(lambda rel, _op: h.write_text(rel))
        g.local_text("a.tex", "Größe ä\n")
        assert _until(lambda: (p.root / "a.tex").read_bytes() == "Größe ä\r\n".encode("latin-1"))
        h.local_text("a.tex", "Größe äö\n")
        assert _until(lambda: (g.project.root / "a.tex").read_bytes() == "Größe äö\n".encode("latin-1"))
    finally:
        h.leave()


def _over_iroh(tmp_path, parent=None):
    """A host that is reached through iroh, without the internet: no relay, addresses told directly."""
    pytest.importorskip("iroh")
    _ = QApplication.instance() or QApplication([])
    h = collab.Host(create_project(tmp_path, "Far", "article"), "Ada", collab.ANYWHERE, relay=net.NO_RELAY)
    ready, failed = [], []
    h.reachable.connect(lambda: ready.append(1))
    h.ended.connect(failed.append)
    assert _until(lambda: ready or failed, 15000)
    if failed:
        pytest.skip(f"iroh cannot start here: {failed[0]}")
    h.near = ["127.0.0.1:" + a.rsplit(":", 1)[1] for a in h.node._ep.bound_sockets() if a.startswith("0.0.0.0")]
    return h


def test_iroh(tmp_path):
    h = _over_iroh(tmp_path)
    (h.project.root / "big.png").write_bytes(os.urandom(3_000_000))
    g = collab.Guest(h.invitation, "Grace", relay=net.NO_RELAY, direct=h.near)
    got, ended = [], []
    g.ready.connect(got.append)
    g.ended.connect(ended.append)
    assert _until(lambda: got or ended, 20000) and not ended
    root = tmp_path / "guest"
    root.mkdir()
    g.settle(Project(root))
    assert (root / "big.png").read_bytes() == (h.project.root / "big.png").read_bytes()
    for i in range(50):
        g.local_text("main.tex", f"g{i}" + g.texts["main.tex"])
        h.local_text("main.tex", h.texts["main.tex"] + f"h{i}")
    assert _until(lambda: g.texts == h.texts and not g.docs["main.tex"].sent)
    assert g.texts["main.tex"].startswith("g49") and "h49" in g.texts["main.tex"]
    # iroh may take a moment to say which way a connection goes.
    assert _until(lambda: g.route(0) == "direct" and h.route(1) == "direct")

    # An invitation with another code gets nothing.
    eve = collab.Guest(h.invitation[:-4] + "AAAA", "Eve", relay=net.NO_RELAY, direct=h.near)
    refused = []
    eve.ended.connect(refused.append)
    assert _until(lambda: refused, 20000) and "not valid" in refused[0] and not eve.texts

    h.leave()
    assert _until(lambda: ended) and "ended" in ended[0]


def test_invitations():
    key = "A" * 43
    assert net.parse_anywhere(f"opentex://{key}@relay.example.org./abcdEFGH_-12") == (key, "relay.example.org.", "abcdEFGH_-12")
    assert net.parse_anywhere(f" opentex://{key}/abcdEFGH_-12\n") == (key, "", "abcdEFGH_-12")
    assert net.parse_anywhere(f"{key}@relay.example.org/abcdEFGH_-12") == (key, "relay.example.org", "abcdEFGH_-12")
    assert net.parse_anywhere(f"https://{key}/abcdEFGH_-12") is None and net.parse_anywhere("abcdEFGH_-12") is None
    assert net.parse_anywhere("opentex://100.100.10.10:6969/abcdEFGH_-12") is None
    assert collab.parse_invitation(f"opentex://{key}@relay.example.org/abcdEFGH_-12") is None
    assert net.relay_host("https://relay.example.org/") == "relay.example.org" and net.relay_host("http://x/") is None


def test_chat_and_notes_rules(host, tmp_path):
    from opentex.core.comments import Comments

    notes = Comments(host.project)
    old = notes.add("main.tex", 0, 1, "x", "", "written alone")
    notes.apply(old)
    notes.apply(notes.add("main.tex", 0, 1, "x", "", "secret", private=True))
    host.comments = lambda: notes.shareable("Ada")
    host.author_of = lambda i: notes.all[i].author if i in notes.all else None
    host.accept = notes.apply
    a, b = _join(host, tmp_path, 1), _join(host, tmp_path, 2)
    assert [(n["author"], n["text"]) for n in a.notes] == [("Ada", "written alone")]
    heard = []
    b.noted.connect(heard.append)

    forged = notes.add("main.tex", 0, 1, "x", "Ada", "by whom?", private=True)
    a.note(forged)
    assert _until(lambda: heard) and heard[0]["c"]["author"] == "Guest 1" and heard[0]["c"]["private"] is False
    b.note(Comments.delete(forged["c"]["id"]))  # not theirs
    a.note(Comments.delete(old["c"]["id"]))  # not theirs either
    a.note({"do": "add", "c": {**forged["c"], "id": "0" * 16, "file": "../x"}})
    b.note(Comments.reply(forged["c"]["id"], "Ada", "me"))
    assert _until(lambda: notes.all[forged["c"]["id"]].replies)
    assert notes.all[forged["c"]["id"]].replies[0].author == "Guest 2" and len(notes.all) == 3
    a.note(Comments.delete(forged["c"]["id"]))
    assert _until(lambda: forged["c"]["id"] not in notes.all)

    a.say(" hello\x00 ")
    host.say("<b>hi</b>")
    assert _until(lambda: len(b.chat) == 2 and len(a.chat) == 2 and len(host.chat) == 2)
    assert {(m.name, m.text) for m in b.chat} == {("Guest 1", "hello"), ("Ada", "<b>hi</b>")}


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
    bad = (
        "../x.tex",
        "/etc/passwd",
        ".latexmkrc",
        "latexmkrc",
        "a/LatexmkRC",
        ".opentex/project.json",
        "a//b",
        "c:\\x",
        "a/../b",
        "",
        None,
        3,
    )
    assert all(map(collab.shareable, ok)) and not any(map(collab.shareable, bad))
    assert collab.parse_invitation("100.100.10.10:6969/abcdEFGH_-12") == ("100.100.10.10", 6969, "abcdEFGH_-12")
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


def test_how_good_the_connections_are(host, tmp_path, monkeypatch):
    from opentex.gui.signal_bars import LOST, bars

    a, b = _join(host, tmp_path, 1), _join(host, tmp_path, 2)
    assert _until(lambda: len(a.others) == 2 and a.ping() is not None and all(p.ms is not None for p in host.others.values()))
    assert _until(lambda: len(a.link._took) == 3)
    assert a.ping() >= 0 and a.others[0].ms == a.ping() and host.ping() >= 0
    other = next(p for i, p in a.others.items() if i)
    assert other.ms is None  # only the host knows
    host._tell_pings()
    assert _until(lambda: other.ms is not None and other.ms >= 0)
    host._tell_peers()  # somebody comes or goes: what is known stays
    assert _until(lambda: a.others[other.id] is not other) and a.others[other.id].ms == other.ms
    assert [bars(ms) for ms in (None, LOST, 150, 400, 401)] == [None, 0, 3, 2, 1]
    # No sign of life, then one again.
    heard = []
    a.measured.connect(lambda: heard.append(a.ping()))
    a.link._silent = collab.QUIET
    assert a.ping() == LOST
    host._guests[0].link.measure()
    assert _until(lambda: heard and heard[-1] >= 0)
    # An OpenTeX that does not know these pings: connected, and nothing to tell.
    link = host._guests[0].link
    monkeypatch.setattr(link, "_answered", lambda n: None)
    link._took = []
    link.measure()
    assert link.ping() is None and bars(link.ping()) is None
    # Leaving is not failing; a connection that breaks is.
    b.leave()
    ended = []
    a.ended.connect(ended.append)
    host._guests[0].link.wire.sock.abort()
    assert _until(lambda: ended) and a.failed and not b.failed


def test_the_host_says_goodbye(tmp_path, host):
    a, ended = _join(host, tmp_path, 1), []
    a.ended.connect(ended.append)
    sock = host._guests[0].link.wire.sock
    host.leave()
    # Hanging up first could take the goodbye with it, on Windows: that is for the guest to do.
    assert sock.state() == QAbstractSocket.ConnectedState
    assert _until(lambda: ended) and not a.failed
    assert _until(lambda: sock.state() == QAbstractSocket.UnconnectedState, 1500)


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

    # The bars at the Co-working symbol, and beside every name.
    assert _until(lambda: all(ws.signal.ms is not None and not ws.signal.isHidden() for ws in (host, guest)))
    for ws in (host, guest):
        assert ws.side_tabs.buttons[3].toolTip().startswith("Co-working • ping: ") and "<img src='signal:" in ws.collab_panel._page
        ws.left.grab()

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
    # Both know who wrote what, and each entry holds only what that person wrote.
    host.save_all(compile_after=False)
    guest.save_all(compile_after=False)
    for ws, other, theirs, own in ((host, "Grace", "from the guest", "from the host"), (guest, "Ada", "from the host", "from the guest")):
        found = {(e.mine, e.who): e for e in ws.prov.list() if e.files and e.files[0][0] == "main.tex"}
        assert set(found) >= {(True, ws._my_name()), (False, other)}
        (_, before, after) = found[False, other].files[0]
        assert theirs not in ws.prov.text(before) and theirs in ws.prov.text(after)
        assert (own in ws.prov.text(before)) == (own in ws.prov.text(after))

    # Syncing: both have the same list then, each with their own as their own.
    from opentex.core.attendance import Attendance
    from opentex.gui.history import HistoryPopover

    assert guest.prov.share == host.prov.share and one.settings.person != two.settings.person
    assert _until(lambda: any(q.person == two.settings.person for q in host.session.others.values()))
    two.show_history()
    pop = two.findChildren(HistoryPopover)[-1]
    pop.tabs.setCurrentIndex(1)
    page = pop.provenance
    assert not page.sync_bar.isHidden() and page.b_sync.isEnabled() and "Ada" in page.sync_note.text()
    page.b_sync.click()
    assert _until(lambda: "Synced" in page.sync_note.text())
    lists = [[(e.id, e.who, e.action, e.files) for e in ws.prov.list()] for ws in (host, guest)]
    assert lists[0] == lists[1] and {who for _i, who, *_ in lists[0]} == {"Ada", "Grace"}
    assert all(e.mine == (e.who == "Grace") and guest.prov.text(e.files[0][2]) is not None for e in guest.prov.list())
    assert Attendance(host.prov.share, two.settings.person).visits() and len(page.entries) == len(lists[0])
    pop.close()

    # Comments and chat.
    host.current_editor().select_span(*(lambda t: (t.index("from the host"), t.index("from the host") + 13))(a.text()))
    host.begin_comment()
    host.notes_panel.text.setPlainText("<i>Which</i> host?")
    host.notes_panel._submit()
    assert _until(lambda: guest.comments.all)
    (c,) = guest.comments.all.values()
    assert (c.author, c.text, c.quote) == ("Ada", "<i>Which</i> host?", "from the host") and not guest._may_delete(c)
    b.go_to_line(1)
    b.insertPlainText("𝔸 pushed along ")
    guest.notes_panel.replied.emit(c.id, "This one.")
    assert _until(lambda: a.text() == b.text() and host.comments.all[c.id].replies)
    for ws, ed in ((host, a), (guest, b)):
        ws.track_comments()
        assert ed.text()[ws.comments.all[c.id].start : ws.comments.all[c.id].end] == "from the host"
    guest.session.say("Hello there")
    assert _until(lambda: host.session.chat) and "Hello there" in host.notes_panel.talk.toPlainText()

    one.stop_collab()  # ends the session for everybody
    one.close_project()
    assert _until(lambda: guest.session is None) and guest.signal.isHidden()  # that was no failure
    assert "from the host" in guest.editors["main.tex"].text()
    assert Compiler(guest.project).permits == set()
    _until(lambda: not guest.compiling, 60000)
    two.close_project()
    one.close()
    two.close()


def test_a_broken_connection_shows(host, tmp_path, monkeypatch):
    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    w = MainWindow(Settings(projects_dir=str(tmp_path / "mine"), collab_name="Grace", auto_compile=False), app)
    w.offer_tex = lambda *_: None
    w.join(host.invitation)
    assert _until(lambda: w.workspace is not None and w.workspace.session is not None)
    ws = w.workspace
    ws.compile = lambda *_a, **_k: None
    try:
        assert _until(lambda: ws.signal.ms is not None and ws.signal.ms >= 0)
        monkeypatch.setattr(MainWindow, "WAITS", (0.05,))
        monkeypatch.setattr(MainWindow, "MOST_TRIES", 2)
        host.server.close()  # nobody is there any more
        host._guests[0].link.wire.sock.abort()
        assert _until(lambda: ws.session is None) and "connecting" in ws.side_tabs.buttons[3].toolTip()
        assert _until(lambda: w._back is None, 30000) and ws.signal.ms == -1 and not ws.signal.isHidden()
        button = ws.side_tabs.buttons[3]
        assert button.toolTip() == "Co-working • the connection failed"
        ws.side_stack.setCurrentIndex(3)  # somebody looks there
        assert ws.signal.isHidden() and button.toolTip() == "Co-working"
    finally:
        w.close_project()
        w.close()


def test_the_bars_run_while_a_connection_is_built(monkeypatch):
    from PySide6.QtWidgets import QToolButton

    from opentex.gui import motion, signal_bars
    from opentex.gui.theme import apply_theme

    app = QApplication.instance() or QApplication([])
    c, button = apply_theme(app, "opentex", "dark"), QToolButton()
    button.setCheckable(True)
    button.show()
    badge, now = signal_bars.SignalBadge(button), [100.0]
    monkeypatch.setattr(signal_bars, "monotonic", lambda: now[0])
    monkeypatch.setattr(motion, "on", lambda: True)
    badge.show_building(c)
    seen = []
    for part in (0, 0.25, 0.5, 0.75):  # smallest, middle, biggest, middle
        now[0] = 100 + part * badge.RUN
        seen.append([round(x) for x in badge.glow()])
    assert seen == [[1, 0, 0], [0, 1, 0], [0, 0, 1], [0, 1, 0]] and badge._running.isActive()
    badge.grab()
    now[0] = 1000
    badge._run()
    assert badge.building  # that may take long
    badge.show_ping(None, c)  # connected, and not measured yet
    now[0] += badge.PATIENCE - 1
    badge.show_ping(None, c)
    badge._run()
    assert badge.building
    now[0] += 2
    badge._run()  # an old OpenTeX does not answer
    badge.show_ping(None, c)
    assert not badge.building and not badge._running.isActive() and not badge.isHidden()
    badge.show_building(c)
    monkeypatch.setattr(motion, "on", lambda: False)
    assert badge.glow() == (1, 1, 1)
    badge.show_ping(20, c)
    assert not badge.building and badge.glow() == ()
    badge.gone()
    assert badge.isHidden()


def test_a_guest_comes_back(tmp_path, monkeypatch):
    """The connection breaks while both go on writing."""
    from PySide6.QtWidgets import QMessageBox

    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow
    from opentex.gui.workspace import Workspace

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(Workspace, "compile", lambda *a, **k: None)
    monkeypatch.setattr("opentex.gui.workspace.QFile", type("NoTrash", (), {"moveToTrash": staticmethod(lambda _path: False)}))  # not the one of whoever runs this
    monkeypatch.setattr(MainWindow, "WAITS", (0.3, 0.3, 0.3))
    made = lambda name, who: MainWindow(Settings(projects_dir=str(tmp_path / name), collab_name=who, tex_declined=True, auto_compile=False), app)  # noqa: E731
    one, two = made("one", "Ada"), made("two", "Grace")
    p = create_project(tmp_path / "one", "Paper", "article")
    for name in ("old.tex", "changed.tex"):
        (p.root / name).write_text("Some text\n")
    one.open_project(str(p.root))
    h = one.workspace
    try:
        h.set_session(collab.Host(h.project, "Ada", "127.0.0.1", 0, parent=h))
    except OSError as e:
        pytest.skip(f"cannot listen here: {e}")
    two.join(h.session.invitation)
    assert _until(lambda: two.workspace is not None and two.workspace.session is not None)
    g = two.workspace
    root, there = h.project.root, g.project.root
    a, b = h.open_file("main.tex"), g.open_file("main.tex")
    b.insertPlainText("Before. ")
    assert _until(lambda: a.text() == b.text())

    for _ in range(2):  # it happens again
        g.session.link.wire.sock.abort()
        assert _until(lambda: g.session is None) and two._back
        b.go_to_line(3)
        b.insertPlainText("Grace wrote this offline. ")
        a.go_to_line(1)
        a.insertPlainText("Ada went on. ")
        if (root / "old.tex").exists():
            h.session.remove("old.tex")
            (root / "old.tex").unlink()
            h.session.remove("changed.tex")
            (root / "changed.tex").unlink()
            g.project.write_text("changed.tex", "Some text, and more of it\n")
            g.project.write_text("formatting.tex", "% offline, too\n" + g.project.read_text("formatting.tex"))
            g.project.write_text("new.tex", "New\n")
        assert _until(lambda: g.session is not None, 30000) and g.project.root == there and len(list((tmp_path / "two").iterdir())) == 1
        assert _until(lambda: a.text() == b.text()), (a.text()[:200], b.text()[:200])
        assert _until(lambda: [q.name for q in h.session.others.values()] == ["Grace"])
    assert a.text().count("Grace wrote this offline. ") == 2 and a.text().count("Ada went on. ") == 2 and a.text().count("Before. ") == 1
    assert _until(lambda: (root / "new.tex").is_file() and (root / "formatting.tex").read_text().startswith("% offline, too"))
    assert not (there / "old.tex").exists() and _until(lambda: (root / "changed.tex").is_file()) and "more of it" in (root / "changed.tex").read_text()

    h.session.leave()  # on purpose: nobody tries to come back
    h.set_session(None)
    assert _until(lambda: g.session is None) and two._back is None
    for w in (one, two):
        w.close_project()
        w.close()


def test_it_goes_on_another_day(tmp_path, monkeypatch):
    """The host closes the project, both go on writing, and everybody finds everything, with the same invitation in the same copy"""
    from PySide6.QtWidgets import QMessageBox

    from opentex.core import sessions
    from opentex.core.settings import Settings
    from opentex.gui.app import MainWindow
    from opentex.gui.workspace import Workspace

    app = QApplication.instance() or QApplication([])
    told = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: told.append(a))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: told.append(a))
    monkeypatch.setattr(Workspace, "compile", lambda *a, **k: None)
    monkeypatch.setattr(MainWindow, "WAITS", (0.3,))
    made = lambda name, who: MainWindow(Settings(projects_dir=str(tmp_path / name), collab_name=who, tex_declined=True, auto_compile=False), app)  # noqa: E731
    one, two = made("one", "Ada"), made("two", "Grace")
    p = create_project(tmp_path / "one", "Paper", "article")
    one.open_project(str(p.root))
    try:
        one.share("127.0.0.1")
    except OSError as e:
        pytest.skip(f"cannot listen here: {e}")
    if one.workspace.session is None:
        pytest.skip("cannot listen here")
    invitation = one.workspace.session.invitation
    two.join(invitation)
    assert _until(lambda: two.workspace is not None and two.workspace.session is not None)
    there = two.workspace.project.root
    two.workspace.open_file("main.tex").insertPlainText("First day. ")
    assert _until(lambda: "First day" in one.workspace.session.texts["main.tex"])

    # The host closes the project: the guest goes on, and waits.
    one.close_project()
    assert _until(lambda: two.workspace.session is None) and two._back is not None
    two.workspace.open_file("main.tex").insertPlainText("Grace alone. ")
    two.workspace.save_all(compile_after=False)
    # The guest closes OpenTeX, too, and the host writes something and takes something away.
    two.close_project()
    text = (p.root / "main.tex").read_text(encoding="utf-8")
    (p.root / "main.tex").write_text(text.replace("First day. ", "").replace("\\end{document}", "Ada alone.\n\\end{document}"), encoding="utf-8")

    one.open_project(str(p.root))
    panel = one.workspace.collab_panel
    assert not panel.b_again.isHidden()
    panel.b_again.click()
    assert _until(lambda: one.workspace.session is not None and one.workspace.session.invitation == invitation)
    two.join(invitation)
    assert _until(lambda: two.workspace is not None and two.workspace.session is not None)
    assert two.workspace.project.root == there and [d.name for d in (tmp_path / "two").iterdir()] == [there.name]
    a, b = one.workspace.open_file("main.tex"), two.workspace.open_file("main.tex")
    assert _until(lambda: a.text() == b.text() and "Grace alone. " in a.text())
    assert "Ada alone." in a.text() and "First day" not in a.text()

    # The host's OpenTeX breaks down before it has saved: what the guest still has is not taken for deleted.
    b.insertPlainText("Not saved by the host. ")
    assert _until(lambda: "Not saved" in a.text())
    (p.root / "main.tex").write_text(a.text().replace("Not saved by the host. ", ""), encoding="utf-8")
    host = one.workspace.session
    host._over = True
    host.server.close()
    for g in list(host._guests):
        g.link.wire.sock.abort()
    one.workspace.set_session(None)
    a.document().setModified(False)
    one.close_project()
    assert _until(lambda: two.workspace.session is None)
    one.open_project(str(p.root))
    one.workspace.collab_panel.b_again.click()
    assert _until(lambda: two.workspace.session is not None, 20000)  # by itself
    a = one.workspace.open_file("main.tex")
    assert _until(lambda: "Not saved by the host. " in a.text() and a.text() == two.workspace.editors["main.tex"].text())

    one.stop_collab()  # for good: the invitation does not count any more
    assert _until(lambda: two.workspace.session is None) and two._back is None and not sessions.hosted(p.root)
    for w in (one, two):
        w.close_project()
        w.close()


def test_what_is_remembered_is_for_its_owner_only(tmp_path):
    from opentex.core import sessions

    (tmp_path / "Copy" / ".opentex").mkdir(parents=True)
    sessions.keep_hosted(tmp_path, code="verysecret", key="00", address="anywhere", port=0)
    sessions.keep_joined("othersecret", tmp_path / "Copy", "seat")
    sessions.snapshot(tmp_path / "h", "othersecret", "r", True, {"a.tex": "ä\ud800"})
    assert sessions.hosted(tmp_path)["code"] == "verysecret" and sessions.joined("othersecret") == (tmp_path / "Copy", "seat")
    assert sessions.last_seen(tmp_path / "h", "othersecret") == ("r", True, {"a.tex": "ä\ud800"}) and sessions.last_seen(tmp_path / "h", "another") is None
    f = sessions._file()
    assert "othersecret" not in f.read_text() and (os.name != "posix" or f.stat().st_mode & 0o077 == 0)
    sessions.end_hosted(tmp_path)
    assert not sessions.hosted(tmp_path)


def test_a_whole_text_can_be_replaced_near_the_limit(host, tmp_path, monkeypatch):
    """What goes counts as well as what comes: otherwise, the guest's text jumps back to what it was."""
    g = _join(host, tmp_path, 1)
    g.local_text("main.tex", "a" * 1000)
    assert _until(lambda: host.texts["main.tex"] == "a" * 1000)
    monkeypatch.setattr(collab, "MAX_FILE", 1500)
    g.local_text("main.tex", "b" * 1200)
    assert _until(lambda: host.texts["main.tex"] == g.texts["main.tex"] == "b" * 1200)
