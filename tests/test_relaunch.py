import os
import subprocess
import sys
import time

import pytest

from opentex.core import relaunch

APP = """
import sys, time
from opentex.core import relaunch
relaunch.announce(); print("open", flush=True)
end = time.time() + 20
while time.time() < end:
    if sys.argv[1] == "hears" and relaunch.asked():
        relaunch.answer("/home/ada/My paper"); relaunch.gone(); break
    time.sleep(.02)
"""


def _app(how):
    p = subprocess.Popen([sys.executable, "-c", APP, how], stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "open"
    return p


def _soon_reaped(p, monkeypatch):
    real = relaunch._alive
    monkeypatch.setattr(relaunch, "_alive", lambda pid: p.poll() is None if pid == p.pid else real(pid))


def test_the_open_app_closes_and_the_new_one_gets_its_project(monkeypatch, capsys):
    p = _app("hears")
    _soon_reaped(p, monkeypatch)
    assert relaunch.open_ones() == [p.pid] and "saves all open documents" in relaunch.question()
    started = []
    monkeypatch.setattr(relaunch, "yes", lambda q: True)
    monkeypatch.setattr(relaunch, "start", lambda command, project="": started.append((command, project)))
    assert relaunch.offer(["opentex"])
    assert started == [(["opentex"], "/home/ada/My paper")]
    assert not list(relaunch.folder().iterdir())


def test_an_app_that_does_not_hear_stays(monkeypatch):
    p = _app("deaf")
    try:
        _soon_reaped(p, monkeypatch)
        with pytest.raises(relaunch.StillOpen):
            relaunch.close_all(hears=0.3)
        assert p.poll() is None and not list(relaunch.folder().glob("*.close"))  # it does not close later on either
    finally:
        p.kill()
        p.wait()


def test_what_a_crash_left_is_forgotten():
    relaunch.folder().mkdir(parents=True)
    p = subprocess.Popen([sys.executable, "-c", ""])
    p.wait()
    (relaunch.folder() / f"{p.pid}.open").touch()
    del p
    assert relaunch.open_ones() == [] and not list(relaunch.folder().iterdir())
    relaunch.announce()
    assert relaunch.open_ones() == [os.getpid()]


def test_nobody_there_to_answer_means_no(monkeypatch):
    monkeypatch.setattr(relaunch, "start", lambda *a: pytest.fail("started"))
    monkeypatch.setattr(sys, "stdin", None)
    assert not relaunch.offer(["opentex"])


@pytest.mark.skipif(sys.platform == "win32", reason="no pseudo-terminals")
@pytest.mark.parametrize("answer,said", [("\n", True), ("n\n", False), ("Y\n", True), ("\x04", False)])
def test_the_question_in_a_terminal(answer, said):
    import pty

    main, side = pty.openpty()
    code = "from opentex.core import relaunch; print(relaunch.yes('Now?'))"
    p = subprocess.Popen([sys.executable, "-c", code], stdin=side, stdout=subprocess.PIPE, text=True)
    time.sleep(0.3)
    os.write(main, answer.encode())
    assert str(said) in p.communicate(timeout=20)[0]
    os.close(main)
    os.close(side)


@pytest.mark.parametrize("nix", (True, False))
def test_the_app_in_applications_is_found(tmp_path, monkeypatch, nix):
    from opentex.core import macapp

    monkeypatch.setattr(macapp, "_folders", lambda: [tmp_path])
    inside = tmp_path / "Nix Apps" / macapp.NAME / "Contents"
    (inside / "MacOS").mkdir(parents=True)
    (inside / "Resources").mkdir()
    if nix:  # the app is a program, and says beside it what it starts
        (inside / "MacOS" / "OpenTeX").write_bytes(b"\xcf\xfa\xed\xfe\x0c")
        (inside / "Resources" / "command").write_text("/nix/store/abc/bin/opentex\n")
    else:
        (inside / "MacOS" / "OpenTeX").write_text('#!/bin/sh\nexec /nix/store/abc/bin/opentex "$@"\n')
    assert relaunch._bundle(["/nix/store/abc/bin/opentex"]) == inside.parent
    assert relaunch._bundle(["/nix/store/other/bin/opentex"]) is None


QUIT = """
import sys
from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from opentex import cli
from opentex.gui import app

show = app.MainWindow.show
def shown(window):
    show(window)
    window.destroyed.connect(lambda: print("taken apart", flush=True))
    window.open_project(sys.argv[1])
    editor = window.workspace.editors["main.tex"]
    editor.selectAll()
    QTest.keyClicks(editor, "Changed")
    QTimer.singleShot(300, QApplication.closeAllWindows)
app.MainWindow.show = shown
sys.stdout.reconfigure(line_buffering=False)
print("begun")
cli.main(["gui"])
print("still here", flush=True)
"""


def test_quitting_saves_and_does_not_take_the_windows_apart(tmp_path):
    """What PySide does about them at the end crashed now and then."""
    pytest.importorskip("PySide6")
    from opentex.core.project import create_project

    root = create_project(tmp_path, "Paper", "blank").root
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    p = subprocess.run([sys.executable, "-c", QUIT, str(root)], capture_output=True, text=True, env=env, timeout=60)
    assert (p.returncode, p.stdout.split("\n")) == (0, ["begun", ""]), p.stderr
    assert (root / "main.tex").read_text(encoding="utf-8").strip() == "Changed"
    assert not list(relaunch.folder().glob("*.open"))
