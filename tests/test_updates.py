"""Finding a newer OpenTeX and becoming it, for each way to install it. Nothing here touches the network."""

import hashlib
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.error
from pathlib import Path

import pytest

from opentex import __version__
from opentex.core import updates as u


@pytest.fixture(autouse=True)
def nothing_from_outside(monkeypatch):
    for name in ("OPENTEX_COMMAND", "OPENTEX_PACKAGE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(u, "fetch", lambda *_a, **_k: pytest.fail("the network"))


def _origin(monkeypatch, origin):
    class Dist:
        def read_text(self, _name):
            return json.dumps(origin) if origin else None

    monkeypatch.setattr(u.metadata, "distribution", lambda _n: Dist())


def test_versions(monkeypatch):
    assert u.is_newer("0.10.0", "0.9.9") and u.is_newer("v1.0", "0.9") and u.is_newer("0.7.7.1", "0.7.7")
    assert not u.is_newer("0.7.0", "0.7") and not u.is_newer("", "0.1") and not u.is_newer("0.7.6", "0.7.7") and not u.is_newer(__version__)
    monkeypatch.setattr(u, "fetch", lambda *_a: io.BytesIO(b'"""x"""\nAPP_NAME = "OpenTeX"\n__version__ = "9.8.7"\n'))
    assert u.newest(u.Way(u.PIPX)) == "9.8.7"
    monkeypatch.setattr(u, "fetch", lambda *_a: io.BytesIO(b'{"tag_name": "v9.1.0"}'))
    assert u.newest(u.Way(u.APP)) == "9.1.0"

    def missing(*_a):
        raise urllib.error.HTTPError("https://x", 404, "no", {}, None)

    monkeypatch.setattr(u, "fetch", missing)
    assert u.newest(u.Way(u.APP)) is None  # nothing was published yet

    def offline(*_a):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(u, "fetch", offline)
    with pytest.raises(u.UpdateError, match="offline"):
        u.newest(u.Way(u.PIPX))


def test_only_what_has_passed_is_offered(monkeypatch):
    run, asked = {"conclusion": "success", "head_sha": "abc"}, []

    def answer(url, *_a):
        asked.append(url)
        return io.BytesIO(json.dumps({"workflow_runs": [run]}).encode() if url == u.TESTS else b'__version__ = "9.8.7"\n')

    monkeypatch.setattr(u, "fetch", answer)
    way = u.Way(u.PIPX)
    assert u.is_tested(way, "9.8.7") and "/abc/" in asked[-1]
    assert not u.is_tested(way, "9.9.0")  # so new that its tests are not even listed
    for conclusion in (None, "failure", "cancelled"):
        run["conclusion"] = conclusion
        assert not u.is_tested(way, "9.8.7")
    asked.clear()
    assert u.is_tested(u.Way(u.APP), "9.8.7") and not asked  # releases have passed
    monkeypatch.setattr(u, "fetch", lambda *_a: io.BytesIO(b'{"workflow_runs": []}'))
    with pytest.raises(u.UpdateError):
        u.is_tested(way, "9.8.7")


def test_the_command_waits_too(monkeypatch, capsys):
    from opentex.cli import main

    monkeypatch.setattr(u, "find_way", lambda: u.Way(u.PIPX, [["x"]]))
    monkeypatch.setattr(u, "newest", lambda _way: "99.1.2")
    monkeypatch.setattr(u, "is_tested", lambda _way, _v: False)
    monkeypatch.setattr(u, "install", lambda *_a: pytest.fail("installed"))
    assert main(["update"]) == 0 and "99.1.2 has not passed" in capsys.readouterr().out


def test_ways(monkeypatch, tmp_path):
    _origin(monkeypatch, {"url": "file:///x", "dir_info": {"editable": True}})
    assert u.find_way().kind == u.SOURCE
    _origin(monkeypatch, None)
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    assert u.find_way().kind == u.PACKAGE and not u.find_way().alone
    _origin(monkeypatch, {"url": u.ARCHIVE, "archive_info": {}})
    way = u.find_way()
    assert way.kind == u.PIP and way.alone and way.commands[0][-1].endswith(u.ARCHIVE)
    (tmp_path / "pipx_metadata.json").write_text("{}")
    way = u.find_way()
    assert way.kind == u.PIPX and way.commands[0][-2:] == ["upgrade", tmp_path.name]
    monkeypatch.setenv("OPENTEX_COMMAND", "/nix/store/abc-opentex-0.1/bin/opentex")
    monkeypatch.setenv("OPENTEX_PACKAGE", "opentex-full")
    monkeypatch.setattr(u, "_is_from", lambda _link, _store: False)
    way = u.find_way()
    assert way.kind == u.NIX_RUN and way.commands[0][-1] == u.FLAKE + "#opentex-full"
    monkeypatch.setattr(u, "_is_from", lambda link, _store: link.as_posix().startswith("/run/current-system"))
    monkeypatch.setattr(sys, "platform", "darwin")
    assert u.find_way().kind == u.NIX_DARWIN and not u.find_way().alone
    monkeypatch.setattr(sys, "platform", "linux")
    assert u.find_way().kind == u.NIXOS and u.find_way().flake
    monkeypatch.setattr(u, "_is_from", lambda link, _store: ".nix-profile" in str(link))
    monkeypatch.setattr(u, "_profile_entry", lambda _store: "opentex")
    assert u.find_way().commands[0][-1] == "opentex"
    monkeypatch.setattr(u, "_profile_entry", lambda _store: None)
    assert u.find_way().kind == u.HOME_MANAGER


def test_own_flake(tmp_path):
    folder = tmp_path / "my config"
    folder.mkdir()
    assert u.flake_input(folder) is None
    lock = {
        "root": "root",
        "nodes": {
            "root": {"inputs": {"nixpkgs": "nixpkgs", "tex": "tex_2", "x": ["tex", "nixpkgs"]}},
            "nixpkgs": {"original": {"owner": "NixOS", "repo": "nixpkgs"}},
            "tex_2": {"original": {"owner": "sevenatenein", "repo": "OpenTeX", "type": "github"}},
        },
    }
    (folder / "flake.lock").write_text(json.dumps(lock))
    assert u.flake_input(folder) == "tex" and u.find_flake(str(folder)) == folder.resolve()
    lines = u.flake_script(u.Way(u.NIXOS), folder).splitlines()
    assert (
        lines[0].startswith("cd '")
        and u._quoted("/a/it's") == '"/a/it\'s"'
        and lines[1].endswith("flake update tex")
        and not lines[1].startswith("sudo")
    )
    assert lines[2] == "sudo nixos-rebuild switch --flake ."


@pytest.mark.skipif(sys.platform == "win32", reason="done by PowerShell there")
def test_commands(monkeypatch):
    say = [sys.executable, "-c", "print('some words')"]
    way = u.Way(u.PIPX, [say])
    monkeypatch.setattr(u, "_version_of", lambda _c: "9.0.0")
    assert u.install(way, "9.0.0") == [sys.executable, "-m", "opentex"]
    assert "some words" in u.log_file().read_text() and not (u.config_dir() / "update.lock").exists()
    monkeypatch.setattr(u, "_version_of", lambda _c: "0.1.0")
    with pytest.raises(u.UpdateError, match="still at"):
        u.install(way, "9.0.0")
    with pytest.raises(u.UpdateError, match="broken"):
        u.install(u.Way(u.PIP, [[sys.executable, "-c", "import sys; sys.exit('broken')"]]), "9.0.0")
    with pytest.raises(u.Cancelled):
        u.install(u.Way(u.PIP, [[sys.executable, "-c", "import time; time.sleep(2)"]]), "9.0.0", cancelled=lambda: True)
    with u._Lock(), pytest.raises(u.UpdateError, match="Another"):
        u.install(way, "9.0.0")
    with pytest.raises(u.UpdateError):
        u.install(u.Way(u.NIXOS), "9.0.0")


@pytest.mark.skipif(sys.platform == "win32", reason="done by PowerShell there")
def test_prebuilt_app(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "linux")
    place = tmp_path / "apps" / "OpenTeX"
    place.mkdir(parents=True)
    (place / "OpenTeX").write_text("old")
    monkeypatch.setattr(sys, "executable", str(place / "OpenTeX"))
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as t:
        info = tarfile.TarInfo("OpenTeX/OpenTeX")
        info.size = 3
        t.addfile(info, io.BytesIO(b"new"))
    raw = data.getvalue()
    asset = {"name": u._asset_name(), "size": len(raw), "browser_download_url": "https://x", "digest": "sha256:" + "0" * 64}
    release = {"tag_name": "v9.0.0", "assets": [asset]}
    monkeypatch.setattr(u, "_release", lambda: release)
    monkeypatch.setattr(u, "fetch", lambda *_a: io.BytesIO(raw))
    monkeypatch.setattr(u, "_version_of", lambda _c: "9.0.0")
    way = u.Way(u.APP, place=place)
    with pytest.raises(u.UpdateError, match="checksum"):
        u.install(way, "9.0.0")
    asset["digest"] = ""
    with pytest.raises(u.UpdateError, match="no download"):  # one that nobody vouches for is not used
        u.install(way, "9.0.0")
    asset["digest"] = "sha256:" + hashlib.sha256(raw).hexdigest()
    monkeypatch.setattr(u, "_version_of", lambda _c: "")
    with pytest.raises(u.UpdateError, match="does not start"):
        u.install(way, "9.0.0")
    assert (place / "OpenTeX").read_text() == "old"
    monkeypatch.setattr(u, "_version_of", lambda _c: "9.0.0")
    assert u.install(way, "9.0.0") == [str(place / "OpenTeX")]
    assert (place / "OpenTeX").read_text() == "new" and os.listdir(place.parent) == ["OpenTeX"]
    assert not u.replaceable(Path("/private/var/folders/x/AppTranslocation/1/d/OpenTeX.app"))


def test_windows_script():
    way = u.Way(u.PIPX, [["C:\\It's here\\python.exe", "-m", "pipx", "upgrade", "opentex"]])
    text = u.windows_script(way, 42, ["C:\\a b\\python.exe", "-m", "opentex", "gui", "D:\\my thesis"])
    assert "Wait-Process -Id 42" in text and "& 'C:\\It''s here\\python.exe' '-m' 'pipx' 'upgrade' 'opentex'" in text
    assert "Start-Process -FilePath 'C:\\a b\\python.exe' -ArgumentList '-m opentex gui \"D:\\my thesis\"'" in text
    text = u.windows_script(u.Way(u.APP, [["swap", "C:\\w\\new\\OpenTeX", "C:\\OpenTeX", "C:\\w"]]), 1, None)
    assert "Move-Item -LiteralPath 'C:\\OpenTeX' -Destination 'C:\\w\\old'" in text and "Start-Process" not in text


@pytest.mark.skipif(sys.platform == "win32", reason="no Nix there")
@pytest.mark.parametrize("shell", ["sh", "dash", "bash", "zsh", "fish", "nu"])
def test_commands_in_each_shell(tmp_path, shell):
    """They are copied into whatever shell somebody uses."""
    exe = shutil.which(shell)
    if not exe:
        pytest.skip(f"no {shell}")
    folder, tools, home = tmp_path / "it's my config", tmp_path / "bin", tmp_path / "shell home"
    for d in (folder, tools, home):
        d.mkdir()
    lock = {"root": "r", "nodes": {"r": {"inputs": {"tex": "t"}}, "t": {"original": {"owner": "SevenAteNein", "repo": "OpenTeX"}}}}
    (folder / "flake.lock").write_text(json.dumps(lock))
    for name in ("nix", "sudo"):
        (tools / name).write_text(f'#!/bin/sh\nfor a in {name} "$PWD" "$@"; do printf "%s|" "$a"; done >> "{tmp_path}/said"\n')
        (tools / name).chmod(0o755)
    env = {"PATH": "/usr/bin:/bin", "HOME": str(home)}
    # By their full paths: a shell's own settings may put the real ones first on PATH.
    script = u.flake_script(u.Way(u.NIXOS), folder).replace("\nnix ", f"\n{tools}/nix ").replace("\nsudo ", f"\n{tools}/sudo ")
    assert script.count(str(tools)) == 2
    subprocess.run([exe, "-c", script], env=env, check=True, timeout=30)
    said = (tmp_path / "said").read_text()
    here = str(folder.resolve())
    assert (
        said == f"nix|{here}|--extra-experimental-features|nix-command flakes|flake|update|tex|sudo|{here}|nixos-rebuild|switch|--flake|.|"
    )
    if shell == "sh":  # what OpenTeX opens in a terminal
        p = subprocess.run([exe, "-c", u.terminal_script(script, "no-such-program")], env=env, input="\n", capture_output=True, text=True, timeout=30)
        assert "[0] Press Return" in p.stdout and (tmp_path / "said").read_text() == said * 2
        p = subprocess.run(
            [exe, "-c", u.terminal_script("false\necho no", "no-such-program")], env=env, input="\n", capture_output=True, text=True, timeout=30
        )
        assert "[1] Press Return" in p.stdout and "\nno" not in p.stdout
        new = tmp_path / "opentex new"
        new.write_text('#!/bin/sh\necho "asked: $*"\n')
        new.chmod(0o755)
        for script, asked in (("true", True), ("false", False)):  # only a new version offers to start
            text = u.terminal_script(script, shlex.quote(str(new)))
            p = subprocess.run([exe, "-c", text], env=env, input="\n", capture_output=True, text=True, timeout=30)
            assert ("asked: relaunch" in p.stdout) == asked


@pytest.mark.skipif(sys.platform != "win32", reason="needs PowerShell")
def test_windows_script_runs(tmp_path):
    work, place = tmp_path / "it's work", tmp_path / "Open TeX"
    fresh = work / "new" / "OpenTeX"
    for folder, text in ((fresh, "new"), (place, "old")):
        folder.mkdir(parents=True)
        (folder / "which.txt").write_text(text)
    u.log_file().parent.mkdir(parents=True, exist_ok=True)
    note = tmp_path / "started again.txt"
    way = u.Way(u.APP, [["swap", str(fresh), str(place), str(work)], [sys.executable, "-c", "print('logged')"]])
    ended = subprocess.Popen([sys.executable, "-c", ""])
    ended.wait()
    restart = [sys.executable, "-c", "import sys; open(sys.argv[1], 'w').close()", str(note)]
    script = tmp_path / "update.ps1"
    script.write_text(u.windows_script(way, ended.pid, restart), encoding="utf-8-sig")
    subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)], check=True, timeout=60)
    assert (place / "which.txt").read_text() == "new" and not work.exists()
    assert "logged" in u.log_file().read_text(encoding="utf-8-sig", errors="replace")
    for _ in range(100):
        if note.exists():
            break
        time.sleep(0.1)
    assert note.exists()
