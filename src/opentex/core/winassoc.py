"""Windows: OpenTeX among the programs that Explorer offers under "Open with" for .tex files.

Only for the prebuilt app, for the current user, and without becoming the default."""

from __future__ import annotations

import os
import sys

PROGID = "OpenTeX.tex"
CLASSES = r"Software\Classes"


def entries(exe: str, classes: str = CLASSES) -> list[tuple[str, str, str]]:
    """(key, name, value)"""
    return [
        (rf"{classes}\{PROGID}", "", "TeX document"),
        (rf"{classes}\{PROGID}", "FriendlyAppName", "OpenTeX"),
        (rf"{classes}\{PROGID}\DefaultIcon", "", f'"{exe}",0'),
        (rf"{classes}\{PROGID}\shell\open\command", "", f'"{exe}" "%1"'),
        (rf"{classes}\.tex\OpenWithProgids", PROGID, ""),
    ]


def register(exe: str, classes: str = CLASSES) -> None:
    import winreg

    for key, name, value in entries(exe, classes):
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_READ | winreg.KEY_WRITE) as k:
            try:
                if winreg.QueryValueEx(k, name)[0] == value:
                    continue
            except OSError:
                pass
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)


def ensure_registered() -> None:
    """Never raises."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False) or os.environ.get("OPENTEX_NO_DESKTOP_ENTRY"):
        return
    try:
        register(sys.executable)
    except OSError:
        pass
