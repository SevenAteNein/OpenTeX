"""The Pandoc that comes with the ready-made apps"""

import lzma
import os
import sys

from opentex.core import compiler, pandoc


def test_it_is_unpacked_once_and_an_own_one_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTEX_ONLY_PATH", "1")
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert compiler.which("pandoc") is None
    (tmp_path / "pandoc.xz").write_bytes(lzma.compress(b"#!/bin/sh\necho here\n"))
    monkeypatch.setenv("OPENTEX_PANDOC", str(tmp_path / "pandoc.xz"))
    old = pandoc._place().parent.parent / "pandoc-1.0"
    old.mkdir(parents=True)
    found = compiler.which("pandoc")
    assert found == str(pandoc._place()) and os.access(found, os.X_OK) and not old.exists()
    (tmp_path / "pandoc.xz").unlink()
    assert compiler.which("pandoc") == found
    (tmp_path / "bin").mkdir()
    own = tmp_path / "bin" / ("pandoc.exe" if sys.platform == "win32" else "pandoc")
    own.write_bytes(b"#!/bin/sh\n")
    own.chmod(0o755)
    assert os.path.normcase(compiler.which("pandoc")) == os.path.normcase(str(own))


def test_a_broken_one_is_none(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    (tmp_path / "pandoc.xz").write_bytes(b"nonsense")
    monkeypatch.setenv("OPENTEX_PANDOC", str(tmp_path / "pandoc.xz"))
    assert pandoc.own() is None and not [p for p in pandoc._place().parent.glob("*")]
