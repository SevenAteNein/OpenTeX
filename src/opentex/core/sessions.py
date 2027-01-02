"""Co-working goes on after OpenTeX was closed: the address and the code of an invitation that somebody gave out, and which
copy belongs to an invitation that somebody has used. In OpenTeX's own folder, readable for its owner only."""

from __future__ import annotations

import contextlib
import gzip
import hashlib
import json
import os
import secrets
import time
from pathlib import Path

from .paths import config_dir
from .textfile import whole

DAYS = 30  # an invitation that nobody has used for so long is forgotten
SNAPSHOT = "session.json.gz"


def _file() -> Path:
    return config_dir() / "sessions.json"


def _load() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return {k: {n: e for n, e in d.get(k, {}).items() if isinstance(e, dict) and time.time() - float(e.get("when", 0)) < DAYS * 86400} for k in ("hosted", "joined")}
    except (OSError, ValueError, AttributeError, TypeError):
        return {"hosted": {}, "joined": {}}


def _store(d: dict) -> None:
    with contextlib.suppress(OSError):
        _file().parent.mkdir(parents=True, exist_ok=True)
        if not _file().exists():  # before there is anything in it
            _file().touch(mode=0o600)
        whole(_file(), json.dumps(d, indent=1) + "\n")
        if os.name == "posix":
            _file().chmod(0o600)


# ── who shares ──


def hosted(root: Path) -> dict:
    """What an invitation to this project consists of, if it was not ended: address, code, key, port"""
    return dict(_load()["hosted"].get(str(root), {}))


def keep_hosted(root: Path, **what) -> None:
    d = _load()
    d["hosted"][str(root)] = {**what, "when": time.time()}
    _store(d)


def end_hosted(root: Path) -> None:
    d = _load()
    if d["hosted"].pop(str(root), None):
        _store(d)


def new_key() -> bytes:
    return secrets.token_bytes(32)


# ── who joins ──


def name_of(code: str) -> str:
    """Tells invitations apart without saying what they are"""
    return hashlib.sha256(b"OpenTeX session " + code.encode()).hexdigest()[:24]


def joined(code: str) -> tuple[Path, str] | None:
    """The copy that belongs to this invitation, and as whom we were there"""
    e = _load()["joined"].get(name_of(code))
    if not e or not (Path(e.get("root", "")) / ".opentex").is_dir():
        return None
    return Path(e["root"]), str(e.get("seat", ""))


def keep_joined(code: str, root: Path, seat: str) -> None:
    d = _load()
    d["joined"][name_of(code)] = {"root": str(root), "seat": seat, "when": time.time()}
    _store(d)


def snapshot(folder: Path, code: str, run: str, clean: bool, texts: dict[str, str]) -> None:
    """What the host had when we last heard of it: with it, both sides' changes can be told apart later. `folder`: of the history,
    which Git leaves out"""
    with contextlib.suppress(OSError):
        folder.mkdir(parents=True, exist_ok=True)
        data = gzip.compress(json.dumps({"session": name_of(code), "run": run, "clean": clean, "texts": texts}, ensure_ascii=False).encode("utf-8", "surrogatepass"), 5, mtime=0)
        part = folder / f".{SNAPSHOT}.{os.getpid()}"
        part.write_bytes(data)
        part.replace(folder / SNAPSHOT)


def last_seen(folder: Path, code: str) -> tuple[str, bool, dict[str, str]] | None:
    """→ which run of the host that was, whether it said goodbye, and its texts"""
    try:
        d = json.loads(gzip.decompress((folder / SNAPSHOT).read_bytes()).decode("utf-8", "surrogatepass"))
        if d.get("session") != name_of(code):
            return None
        return str(d.get("run", "")), bool(d.get("clean")), {str(k): str(v) for k, v in d["texts"].items()}
    except (OSError, ValueError, KeyError, AttributeError, EOFError):
        return None
