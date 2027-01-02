"""What nobody has caught. Qt goes on after an error in Python, and in an app nobody sees what it writes to the terminal:
to the person, nothing has happened. So it is said in the window, and written down."""

from __future__ import annotations

import sys
import time
import traceback
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from opentex import VERSION
from opentex.core import cloud
from opentex.core.i18n import tr
from opentex.core.paths import config_dir

LARGEST = 200_000  # bytes; then it begins anew

_said: set[str] = set()


def file() -> Path:
    return config_dir() / "errors.log"


def words(e: BaseException) -> str:
    if isinstance(e, OSError) and e.errno in cloud.SLOW:
        return tr("The drive did not send a file in time. If the folder is in OneDrive, iCloud Drive, or the like, check the connection, and try again.")
    return str(e).strip() or type(e).__name__


def note(kind, e, trace) -> None:
    """Only on this computer: nothing is sent anywhere."""
    try:
        f = file()
        f.parent.mkdir(parents=True, exist_ok=True)
        new = f.is_file() and f.stat().st_size > LARGEST
        with f.open("w" if new else "a", encoding="utf-8") as out:
            out.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {VERSION}  {sys.platform}\n")
            out.write("".join(traceback.format_exception(kind, e, trace)) + "\n")
    except OSError:
        pass


def _say(text: str) -> None:
    window = getattr(QApplication.instance(), "opentex_window", None)
    if window:
        window.flash(text, 12000)


def _caught(kind, e, trace) -> None:
    sys.__excepthook__(kind, e, trace)
    if not issubclass(kind, Exception):
        return
    where = "".join(traceback.format_tb(trace)[-1:]) + repr(e)
    if where in _said:  # one that comes back with each key would hide everything else
        return
    _said.add(where)
    note(kind, e, trace)
    app = QApplication.instance()
    if app:
        QTimer.singleShot(0, app, lambda: _say(tr("Something went wrong: {error}. Help → “Report a problem…” helps us to find out why.", error=words(e).rstrip("."))))


def listen() -> None:
    sys.excepthook = _caught
