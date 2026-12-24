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
