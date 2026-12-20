import shutil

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


def has(tool: str) -> bool:
    return bool(which(tool)) or bool(shutil.which(tool))
