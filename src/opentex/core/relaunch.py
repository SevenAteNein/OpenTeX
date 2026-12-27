"""After an update in a terminal: close the OpenTeX that is open, and start the new one.

Each running app has a file in `running/`, named after its process. Another file beside it asks it to close. It saves
everything, answers with the project that was open, and ends."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from opentex import APP_NAME

from .paths import config_dir
from .tinytex import outside_env


class StillOpen(Exception):
    pass


def folder() -> Path:
    return config_dir() / "running"


def _file(pid: int, what: str) -> Path:
    return folder() / f"{pid}.{what}"


# ── in the app ──


def announce() -> None:
    folder().mkdir(parents=True, exist_ok=True)
    open_ones()  # drops what a crash has left
    for what in ("close", "closed"):
        _file(os.getpid(), what).unlink(missing_ok=True)
    _file(os.getpid(), "open").touch()


def asked() -> bool:
    """Whether this app shall close. Taking the question away says that it was heard."""
    try:
        _file(os.getpid(), "close").unlink()
        return True
    except OSError:
        return False


def answer(project: str) -> None:
    f = _file(os.getpid(), "closed")
    part = f.with_suffix(".part")
    part.write_text(json.dumps(project), encoding="utf-8")
    os.replace(part, f)


def gone() -> None:
    _file(os.getpid(), "open").unlink(missing_ok=True)


# ── in the terminal ──


def _alive(pid: int) -> bool:
    if sys.platform == "win32":  # where os.kill(pid, 0) ends the program
        from ctypes import windll

        handle = windll.kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return False
        running = windll.kernel32.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT
        windll.kernel32.CloseHandle(handle)
        return running
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # somebody else's by now: OpenTeX runs as this user
        return False
    return True


def open_ones() -> list[int]:
    found = []
    for f in folder().glob("*.open"):
        if f.stem.isdigit() and _alive(int(f.stem)):
            found.append(int(f.stem))
        else:
            for what in ("open", "close", "closed"):
                f.with_suffix(f".{what}").unlink(missing_ok=True)
    return sorted(found)


def close_all(hears: float = 10, ends: float = 60) -> list[str]:
    """Have every open OpenTeX save and close. Returns the project that each had open, or "" for none."""
    pids, projects = open_ones(), []
    for pid in pids:
        _file(pid, "closed").unlink(missing_ok=True)
        _file(pid, "close").touch()
    begun = time.monotonic()
    for pid in pids:
        while _alive(pid):
            waited = time.monotonic() - begun
            if waited > (hears if _file(pid, "close").exists() else ends):
                for other in pids:
                    _file(other, "close").unlink(missing_ok=True)
                raise StillOpen
            time.sleep(0.1)
        try:
            projects.append(str(json.loads(_file(pid, "closed").read_text(encoding="utf-8"))))
        except (OSError, ValueError):
            projects.append("")
        for what in ("open", "close", "closed"):
            _file(pid, what).unlink(missing_ok=True)
    return projects


def _bundle(command: list[str]) -> Path | None:
    """macOS: the app in Applications that runs this very command, so that it does not run as a part of the terminal."""
    from .macapp import NAME, _folders

    if getattr(sys, "frozen", False):
        return next((p for p in Path(sys.executable).resolve().parents if p.suffix == ".app"), None)
    for place in _folders():
        for app in (place / NAME, place / "Nix Apps" / NAME, place / "Home Manager Apps" / NAME):
            try:
                script = app / "Contents" / "Resources" / "command"  # Nix's: the app itself is a program
                script = (script if script.is_file() else app / "Contents" / "MacOS" / "OpenTeX").read_text(encoding="utf-8")
                if command[0] in script or os.path.realpath(command[0]) in script:  # nix-darwin's names the store's
                    return app
            except (OSError, ValueError):
                continue
    return None


def start(command: list[str], project: str = "") -> None:
    rest = ["gui", project] if project else []
    app = _bundle(command) if sys.platform == "darwin" else None
    if app and subprocess.run(["/usr/bin/open", "-n", str(app), *(["--args", *rest] if rest else [])], check=False).returncode == 0:
        return
    null = subprocess.DEVNULL
    subprocess.Popen([*command, *rest], env=outside_env(), stdin=null, stdout=null, stderr=null, start_new_session=True)


def yes(question: str) -> bool:
    """Return means yes. Where nobody can answer, it is no."""
    if not sys.stdin or not sys.stdin.isatty():
        return False
    try:
        return input(f"{question} [Y/n] ").strip().lower() in ("", "y", "yes")
    except (EOFError, KeyboardInterrupt):
        print()
        return False


def question() -> str:
    if open_ones():
        return f"Restart {APP_NAME} now? It saves all open documents before it closes."
    return f"Start {APP_NAME} now?"


def offer(command: list[str]) -> bool:
    """Ask, and do it. True if it was started."""
    if not yes(question()):
        return False
    try:
        projects = close_all()
    except StillOpen:
        print(f"{APP_NAME} is still open: it may be waiting for an answer. Close it yourself, then start it again.")
        return False
    for project in projects or [""]:
        start(command, project)
    print(f"{APP_NAME} is starting.")
    return True
