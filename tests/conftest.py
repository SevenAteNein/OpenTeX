import os
import shutil
import sys

import pytest

from opentex.core.compiler import which

HAS_TEX = bool(which("pdflatex"))
needs_tex = pytest.mark.skipif(not HAS_TEX, reason="needs a TeX installation (pdflatex)")


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Keep settings and plugins out of the real user profile."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("APPDATA", str(home / "AppData"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local" / "share"))
    yield


@pytest.fixture(autouse=True, scope="session")
def waiting_lets_others_work():
    """PySide's own qWait keeps Python's lock while it waits: a thread got 20 turns a second instead of 18000, and what a test
    was waiting for could take minutes."""
    try:
        from PySide6.QtCore import QEventLoop, QTimer
        from PySide6.QtTest import QTest
    except ImportError:
        yield
        return

    def wait(ms: int) -> None:
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec() if hasattr(loop, "exec") else loop.exec_()

    before, QTest.qWait = QTest.qWait, staticmethod(wait)
    yield
    QTest.qWait = before


@pytest.fixture(autouse=True)
def no_windows_left():
    """What a test leaves open would burden all that come after it: a thousand windows once took half a second of every turn."""
    yield
    widgets = next((m for n in ("PySide6.QtWidgets", "PySide2.QtWidgets") if (m := sys.modules.get(n))), None)
    app = widgets and widgets.QApplication.instance()
    if not widgets or not isinstance(app, widgets.QApplication):
        return
    from PySide6.QtCore import QCoreApplication, QEvent, Qt

    qt = tuple(int(n) for n in sys.modules[widgets.__package__].__version__.split(".")[:3])
    if (6, 10) <= qt < (6, 11, 3):
        return  # they sometimes crash after a dialog that had another one is deleted, which OpenTeX itself never does
    for w in app.topLevelWidgets():
        # A popup goes with its owner. Qt crashes if a completer's list is gone before the completer.
        if w.windowType() in (Qt.Window, Qt.Dialog, Qt.Sheet, Qt.Widget):
            w.hide()
            w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


_status = 0


def pytest_sessionfinish(exitstatus):
    global _status
    _status = int(exitstatus)


@pytest.hookimpl(trylast=True)
def pytest_unconfigure():
    """Qt now and then crashes when Python takes it down piece by piece: end at once, the results are out."""
    if "PySide6" in sys.modules and sys.platform != "win32":  # there it is this that crashes, with Qt 5
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(_status)


def has(tool: str) -> bool:
    return bool(which(tool)) or bool(shutil.which(tool))


@pytest.fixture
def own_german(tmp_path, monkeypatch):
    """A German of the tests' own: what translators write into the real one must not matter to them."""
    from opentex.core import i18n

    folder = tmp_path / "languages"
    folder.mkdir()
    texts = {
        "Settings": "Einstellungen",
        "Settings…": "Einstellungen …",
        "Ready to compile when you are!": "Bereit",
        "&File": "&Datei",
        "Cancel": "Abbrechen",
        "Source at {size} pt": "Quelltext in {size} pt",
        "What is TeX and LaTeX?": "Was sind TeX und LaTeX?",
    }
    po = 'msgid ""\nmsgstr "Language: de\\nX-Language-Name: Deutsch\\nPlural-Forms: nplurals=2; plural=(n != 1);\\n"\n\n'
    po += 'msgid "{n} warning"\nmsgid_plural "{n} warnings"\nmsgstr[0] "{n} Warnung"\nmsgstr[1] "{n} Warnungen"\n\n'
    po += "\n".join(f'msgid "{a}"\nmsgstr "{b}"\n' for a, b in texts.items())
    (folder / "de.po").write_text(po, encoding="utf-8")
    monkeypatch.setattr(i18n, "_folder", lambda: folder)
