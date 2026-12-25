"""Is there a newer OpenTeX, and how does this one become it?

That depends on how it was installed, which `find_way` finds out. What was installed from the repository (Nix, pipx, pip)
follows its main branch; the prebuilt apps follow the releases. Asking is one plain request to GitHub that says nothing
about the computer or its user."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from typing import Callable

from opentex import __version__

from .i18n import tr
from .paths import config_dir
from .tinytex import outside_env
from .web import fetch

REPOSITORY = "SevenAteNein/OpenTeX"
FLAKE = f"github:{REPOSITORY}"
ARCHIVE = f"https://github.com/{REPOSITORY}/archive/main.zip"
VERSION_AT = f"https://raw.githubusercontent.com/{REPOSITORY}/%s/src/opentex/__init__.py"
MAIN = VERSION_AT % "main"
TESTS = f"https://api.github.com/repos/{REPOSITORY}/actions/workflows/ci.yml/runs?branch=main&event=push&per_page=1"
RELEASE = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPOSITORY}/releases/latest"

APP, PIPX, PIP, NIX_RUN, NIX_PROFILE = "app", "pipx", "pip", "nix-run", "nix-profile"
NIXOS, NIX_DARWIN, HOME_MANAGER = "nixos", "nix-darwin", "home-manager"
SOURCE, PACKAGE = "source", "package"

Say = Callable[[str], None]


class UpdateError(Exception):
    pass


class Cancelled(UpdateError):
    pass


@dataclass
class Way:
    """How this OpenTeX is updated."""

    kind: str
    commands: list[list[str]] = field(default_factory=list)
    place: Path | None = None  # of a prebuilt app

    @property
    def alone(self) -> bool:
        """Whether it needs nobody: no password, no decision."""
        return self.kind in (APP, PIPX, PIP, NIX_RUN, NIX_PROFILE)

    @property
    def flake(self) -> bool:
        """Whether it is part of somebody's own flake."""
        return self.kind in (NIXOS, NIX_DARWIN, HOME_MANAGER)


# ── which version is there? ──


def number(version: str) -> tuple[int, ...]:
    m = re.match(r"v?(\d+(?:\.\d+)*)", version.strip())
    parts = [int(n) for n in m[1].split(".")] if m else []
    while parts and not parts[-1]:
        parts.pop()
    return tuple(parts)


def is_newer(version: str, than: str = __version__) -> bool:
    return number(version) > number(than)


def newest(way: Way) -> str | None:
    """The version that `way` leads to, or None if nothing was published yet."""
    try:
        if way.kind == APP:
            tag = str(_release().get("tag_name", ""))
            return tag.lstrip("v") if number(tag) else None
        version = _version_at(MAIN)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise UpdateError(tr("GitHub could not be asked: {error}", error=e)) from e
    except (OSError, ValueError) as e:
        raise UpdateError(tr("GitHub could not be asked: {error}", error=getattr(e, "reason", e))) from e
    if not version:
        raise UpdateError(tr("GitHub could not be asked: {error}", error=MAIN))
    return version


def _version_at(url: str) -> str:
    with fetch(url, 10) as r:
        m = re.search(r'^__version__ = "([\d.]+)"', r.read(1 << 16).decode("utf-8", "replace"), re.M)
    return m[1] if m else ""


def is_tested(way: Way, version: str) -> bool:
    """Whether OpenTeX was built and tested on every system since it became this version, and all went well.

    Whatever is installed from the repository gets the newest that is there, so an older one that is fine does not
    count. A release is made of what has passed."""
    if way.kind == APP:
        return True
    try:
        with fetch(TESTS, 10, "application/vnd.github+json") as r:
            last = json.loads(r.read(1 << 22))["workflow_runs"][0]
        # A change of the README alone is not tested, so the last run may be of an earlier commit, but not of an earlier version.
        return last["conclusion"] == "success" and _version_at(VERSION_AT % last["head_sha"]) == version
    except (OSError, ValueError, LookupError, TypeError) as e:
        raise UpdateError(tr("GitHub could not be asked: {error}", error=getattr(e, "reason", e))) from e


def _release() -> dict:
    with fetch(RELEASE, 10, "application/vnd.github+json") as r:
        return json.loads(r.read(1 << 22))


# ── how was this one installed? ──


def find_way() -> Way:
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve()
        if sys.platform == "darwin":
            bundle = next((p for p in exe.parents if p.suffix == ".app"), None)
            return Way(APP, place=bundle)
        return Way(APP, place=exe.parent)
    command = os.environ.get("OPENTEX_COMMAND", "")  # the Nix package names itself
    if command.startswith("/nix/store/"):
        return _nix_way(Path(*Path(command).parts[:4]))
    try:
        said = metadata.distribution("opentex").read_text("direct_url.json")
        origin = json.loads(said) if said else {}
    except (metadata.PackageNotFoundError, ValueError):
        return Way(SOURCE)
    if "dir_info" in origin:  # from a folder: somebody works on it
        return Way(SOURCE)
    if (Path(sys.prefix) / "pipx_metadata.json").is_file():
        return Way(PIPX, [[*_pipx(), "upgrade", Path(sys.prefix).name]])
    if not origin:
        return Way(PACKAGE)
    extra = "" if sys.platform.startswith("freebsd") else "[all]"
    return Way(PIP, [[sys.executable, "-m", "pip", "install", "--upgrade", f"opentex{extra} @ {ARCHIVE}"]])


def _pipx() -> list[str]:
    # Started from the desktop, OpenTeX does not have what a shell's own settings (say, config.fish) add to PATH.
    usual = (Path.home() / ".local/bin", Path("/opt/homebrew/bin"), Path("/home/linuxbrew/.linuxbrew/bin"), Path("/usr/local/bin"))
    exe = shutil.which("pipx") or shutil.which("pipx", path=os.pathsep.join(map(str, usual)))
    return [exe] if exe else [getattr(sys, "_base_executable", None) or sys.executable, "-m", "pipx"]


def _nix() -> list[str]:
    places = (shutil.which("nix"), "/run/current-system/sw/bin/nix", "/nix/var/nix/profiles/default/bin/nix")
    exe = next((p for p in places if p and Path(p).exists()), "nix")
    return [exe, "--extra-experimental-features", "nix-command flakes"]


def _is_from(link: Path, store: Path) -> bool:
    try:
        return store in link.resolve(strict=True).parents
    except (OSError, RuntimeError):
        return False


def _nix_way(store: Path) -> Way:
    user = os.environ.get("USER") or Path.home().name
    for link in (Path("/run/current-system/sw/bin/opentex"), Path(f"/etc/profiles/per-user/{user}/bin/opentex")):
        if _is_from(link, store):
            return Way(NIX_DARWIN if sys.platform == "darwin" else NIXOS)
    for profile in (Path.home() / ".nix-profile", Path.home() / ".local/state/nix/profile"):
        if _is_from(profile / "bin/opentex", store):
            name = _profile_entry(store)
            return Way(NIX_PROFILE, [[*_nix(), "profile", "upgrade", "--refresh", name]]) if name else Way(HOME_MANAGER)
    package = os.environ.get("OPENTEX_PACKAGE") or "opentex"
    return Way(NIX_RUN, [[*_nix(), "build", "--refresh", "--no-link", "--print-out-paths", f"{FLAKE}#{package}"]])


def _profile_entry(store: Path) -> str | None:
    try:
        p = subprocess.run([*_nix(), "profile", "list", "--json"], capture_output=True, text=True, timeout=20, check=True)
        elements = json.loads(p.stdout)["elements"]
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return None
    pairs = elements.items() if isinstance(elements, dict) else enumerate(elements)
    return next((str(name) for name, e in pairs if str(store) in e.get("storePaths", ())), None)


# ── OpenTeX in somebody's own flake ──


def flake_input(folder: Path) -> str | None:
    """What the flake in `folder` calls OpenTeX, or None if it does not have it."""
    try:
        lock = json.loads((folder / "flake.lock").read_text(encoding="utf-8"))
        nodes = lock["nodes"]
        for name, node in nodes[lock["root"]]["inputs"].items():
            source = nodes[node].get("original", {}) if isinstance(node, str) else {}
            if f"{source.get('owner')}/{source.get('repo')}".lower() == REPOSITORY.lower():
                return name
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        pass
    return None


def find_flake(chosen: str = "") -> Path | None:
    home = Path.home()
    usual = [
        Path("/etc/nixos"),
        Path("/etc/nix-darwin"),
        home / ".config/nix-darwin",
        home / ".config/home-manager",
        home / ".config/nixos",
    ]
    for folder in ([Path(chosen)] if chosen else []) + usual:
        if flake_input(folder):
            return folder.resolve()
    return None


def _quoted(path: str) -> str:
    if "'" in path and not re.search(r'["$`\\!]', path):  # Nushell does not join 'it'"'"'s'
        return f'"{path}"'
    return shlex.quote(path)


def flake_script(way: Way, folder: Path) -> str:
    """The commands, for any shell: sh, bash, zsh, fish, and Nushell read these the same way."""
    nix = "nix --extra-experimental-features 'nix-command flakes'"
    owned = "" if os.access(folder / "flake.lock", os.W_OK) else "sudo "
    rebuild = {
        NIXOS: "sudo nixos-rebuild switch --flake .",
        NIX_DARWIN: "sudo darwin-rebuild switch --flake .",
        HOME_MANAGER: "home-manager switch --flake .",
    }[way.kind]
    return f"cd {_quoted(str(folder))}\n{owned}{nix} flake update {shlex.quote(flake_input(folder) or 'opentex')}\n{rebuild}"


_TERMINALS = (
    ("xdg-terminal-exec", []),
    ("ghostty", ["-e"]),
    ("kitty", []),
    ("foot", []),
    ("alacritty", ["-e"]),
    ("wezterm", ["start", "--"]),
    ("konsole", ["-e"]),
    ("kgx", ["--"]),
    ("gnome-terminal", ["--"]),
    ("xfce4-terminal", ["-x"]),
    ("xterm", ["-e"]),
)


# For what is only on the PATH of the user's own shell.
_NIX_PATH = ":".join(
    (
        "$PATH",
        "/run/wrappers/bin",
        "$HOME/.nix-profile/bin",
        "$HOME/.local/state/nix/profile/bin",
        "/etc/profiles/per-user/$(id -un)/bin",
        "/run/current-system/sw/bin",
        "/nix/var/nix/profiles/default/bin",
    )
)


def terminal_script(script: str, command: str = "opentex") -> str:
    """For /bin/sh, whichever shell the user has. Afterwards, the new `command` offers to take the old one's place."""
    return f"""#!/bin/sh
PATH="{_NIX_PATH}"
export PATH
(
set -ex
{script}
)
status=$?
echo
if [ "$status" -eq 0 ] && command -v {command} >/dev/null; then
  {command} relaunch
  echo
fi
echo "[$status] Press Return to close."
read -r _
"""


def run_in_terminal(script: str) -> bool:
    """Open a terminal that runs these commands, one after another while they succeed. False if there is none."""
    f = config_dir() / "update.command"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(terminal_script(script), encoding="utf-8")
    f.chmod(0o700)
    if sys.platform == "darwin":
        return subprocess.run(["/usr/bin/open", str(f)], check=False).returncode == 0
    wanted = os.environ.get("TERMINAL", "")
    known = dict(_TERMINALS)
    for name, how in ([(wanted, known.get(Path(wanted).name, ["-e"]))] if wanted else []) + list(_TERMINALS):
        exe = shutil.which(name)
        if exe:
            subprocess.Popen([exe, *how, "/bin/sh", str(f)], env=outside_env(), start_new_session=True)
            return True
    return False


# ── doing it ──


def log_file() -> Path:
    return config_dir() / "update.log"


class _Lock:
    """Two of them at once would be in each other's way."""

    def __enter__(self):
        self.f = config_dir() / "update.lock"
        self.f.parent.mkdir(parents=True, exist_ok=True)
        try:
            if time.time() - self.f.stat().st_mtime > 1800:  # left by one that was cut off
                self.f.unlink()
        except OSError:
            pass
        try:
            os.close(os.open(self.f, os.O_CREAT | os.O_EXCL))
        except FileExistsError:
            raise UpdateError(tr("Another OpenTeX is updating already.")) from None
        return self

    def __exit__(self, *_):
        self.f.unlink(missing_ok=True)


def _run(command: list[str], cancelled: Callable[[], bool]) -> str:
    """Run to the end, with all that it says in the log. It may outlive OpenTeX: half an installation is worse."""
    with open(log_file(), "ab") as log:  # and not a pipe, which would end with OpenTeX
        log.write(f"$ {shlex.join(command)}\n".encode())
        log.flush()
        start = log.tell()
        try:
            p = subprocess.Popen(command, env=outside_env(), stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        except OSError as e:
            raise UpdateError(tr("{program} did not start: {error}", program=Path(command[0]).name, error=e)) from e
        while True:
            try:
                p.wait(0.3)
                break
            except subprocess.TimeoutExpired:
                if cancelled():
                    if Path(command[0]).name == "nix":  # it leaves nothing half done
                        p.terminate()
                    raise Cancelled(tr("Stopped.")) from None
    said = log_file().read_bytes()[start:].decode("utf-8", "replace")
    if p.returncode:
        tail = said.strip()[-600:]
        raise UpdateError(tr("{program} could not update OpenTeX:", program=Path(command[0]).name) + "\n" + tail)
    return said


def restart_command(way: Way) -> list[str]:
    if way.kind == APP:
        return [sys.executable]
    if way.kind in (NIX_PROFILE, NIXOS, NIX_DARWIN, HOME_MANAGER):
        return [shutil.which("opentex") or os.environ["OPENTEX_COMMAND"]]
    return [sys.executable, "-m", "opentex"]


def _version_of(command: list[str]) -> str:
    env = {**outside_env(), "QT_QPA_PLATFORM": "offscreen"}
    try:
        p = subprocess.run([*command, "--version"], capture_output=True, text=True, timeout=90, env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return ""
    return p.stdout.strip().rsplit(" ", 1)[-1]


def install(way: Way, version: str, say: Say = lambda _s: None, cancelled: Callable[[], bool] = lambda: False) -> list[str]:
    """Make this OpenTeX the newer one. Returns the command that starts it.

    On Windows, where a running program cannot be replaced, `finish_on_windows` does the last step."""
    if not way.alone:
        raise UpdateError(tr("This OpenTeX is updated with what installed it."))
    log_file().parent.mkdir(parents=True, exist_ok=True)
    log_file().write_bytes(b"")
    with _Lock():
        if way.kind == APP:
            return _install_app(way, version, say, cancelled)
        say(tr("Installing ver.{version}", version=version))
        out = "".join(_run(c, cancelled) for c in way.commands)
        command = restart_command(way)
        if way.kind == NIX_RUN:
            store = next((line for line in reversed(out.splitlines()) if re.fullmatch(r"/nix/store/[\w.+-]+", line)), "")
            command = [f"{store}/bin/opentex"]
            if sys.platform == "darwin" and not os.environ.get("OPENTEX_NO_DESKTOP_ENTRY"):
                _run([*command, "install-desktop-entry"], cancelled)  # the app in Applications starts the new one
        now = _version_of(command)
        if not now or is_newer(version, now):
            raise UpdateError(tr("The commands ran, but OpenTeX is still at ver.{version}.", version=now or "?"))
        return command


def _asset_name() -> str:
    arm = (os.uname().machine if hasattr(os, "uname") else "") in ("arm64", "aarch64")
    if sys.platform == "darwin":
        return f"OpenTeX-macos-{'arm64' if arm else 'x86_64'}.zip"
    if sys.platform == "win32":
        old = "7" if sys.version_info < (3, 10) else ""  # packaging/legacy
        return f"OpenTeX-windows{old}-{'x64' if sys.maxsize > 2**32 else 'x86'}.zip"
    return "OpenTeX-linux-x86_64.tar.gz"


def replaceable(place: Path | None) -> bool:
    """Whether this user may swap the app. macOS runs a new download from a hidden, read-only place."""
    return bool(place) and "AppTranslocation" not in str(place) and os.access(place.parent, os.W_OK) and os.access(place, os.W_OK)


def _install_app(way: Way, version: str, say: Say, cancelled: Callable[[], bool]) -> list[str]:
    place = way.place
    if not replaceable(place):
        raise UpdateError(tr("OpenTeX may not change the folder that it is in. Download the new version here: {page}", page=RELEASES_PAGE))
    try:
        release = _release()
        asset = next(a for a in release["assets"] if a["name"] == _asset_name())
        kind, _, wanted = str(asset.get("digest") or "").partition(":")
    except (OSError, ValueError, KeyError, StopIteration) as e:
        raise UpdateError(tr("There is no download for this system yet: {page}", page=RELEASES_PAGE)) from e
    if kind != "sha256" or number(release["tag_name"]) < number(version):
        raise UpdateError(tr("There is no download for this system yet: {page}", page=RELEASES_PAGE))
    for left in place.parent.glob(".opentex-update-*"):  # from one that was cut off
        shutil.rmtree(left, ignore_errors=True)
    work = Path(tempfile.mkdtemp(prefix=".opentex-update-", dir=place.parent))
    keep = False
    try:
        archive = work / asset["name"]
        digest, done, size = hashlib.sha256(), 0, max(1, int(asset["size"]))
        with fetch(asset["browser_download_url"]) as r, open(archive, "wb") as f:
            while block := r.read(1 << 18):
                if cancelled():
                    raise Cancelled(tr("Stopped."))
                f.write(block)
                digest.update(block)
                done += len(block)
                say(tr("Downloading ver.{version}: {done} of {size} MB", version=version, done=done >> 20, size=size >> 20))
        if digest.hexdigest() != wanted:
            raise UpdateError(tr("The download is not what it should be (its checksum differs), so it was not used."))
        say(tr("Installing ver.{version}", version=version))
        inside = work / "new"
        inside.mkdir()
        _unpack(archive, inside)
        fresh = inside / ("OpenTeX.app" if sys.platform == "darwin" else "OpenTeX")
        exe = fresh / Path(sys.executable).resolve().relative_to(place.resolve())
        now = _version_of([str(exe)]) if sys.platform != "win32" else (version if exe.is_file() else "")  # it has no console there
        if not now or is_newer(version, now):
            raise UpdateError(tr("The new version does not start on this computer, so the old one stays."))
        archive.unlink()
        if sys.platform == "win32":
            keep = True
            way.commands = [["swap", str(fresh), str(place), str(work)]]
            return [str(sys.executable)]
        os.rename(place, work / "old")
        try:
            os.rename(fresh, place)
        except OSError:
            os.rename(work / "old", place)
            raise
        return [str(sys.executable)]
    except OSError as e:
        raise UpdateError(tr("The update could not be installed: {error}", error=e)) from e
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)


def _unpack(archive: Path, into: Path) -> None:
    if archive.suffix == ".gz":
        with tarfile.open(archive) as t:
            t.extractall(into, **({"filter": "tar"} if hasattr(tarfile, "tar_filter") else {}))
    elif sys.platform == "darwin":  # zipfile would lose the links and permissions in an app
        subprocess.run(["/usr/bin/ditto", "-x", "-k", str(archive), str(into)], check=True, capture_output=True)
    else:
        shutil.unpack_archive(archive, into)


# ── Windows ──


def _ps(s: str) -> str:
    return "'" + s.replace("'", "''").replace("\u2019", "\u2019\u2019").replace("\u2018", "\u2018\u2018") + "'"


def windows_script(way: Way, pid: int, restart: list[str] | None) -> str:
    """What is left to do once OpenTeX has ended, for PowerShell."""
    lines = [f"Wait-Process -Id {pid} -Timeout 120 -ErrorAction SilentlyContinue", "Start-Sleep -Seconds 2"]
    log = _ps(str(log_file()))
    for c in way.commands:
        if c[0] == "swap":
            fresh, place, work = map(_ps, c[1:])
            old = _ps(c[3] + "\\old")
            lines += [
                "try {",
                f"  Move-Item -LiteralPath {place} -Destination {old} -ErrorAction Stop",
                f"  try {{ Move-Item -LiteralPath {fresh} -Destination {place} -ErrorAction Stop }}",
                f"  catch {{ Move-Item -LiteralPath {old} -Destination {place}; throw }}",
                f"}} catch {{ $_ | Out-File -Append -Encoding utf8 {log} }}",
                f"Remove-Item -LiteralPath {work} -Recurse -Force -ErrorAction SilentlyContinue",
            ]
        else:
            lines.append(f"& {' '.join(map(_ps, c))} 2>&1 | Out-File -Append -Encoding utf8 {log}")
    if restart:
        rest = f" -ArgumentList {_ps(subprocess.list2cmdline(restart[1:]))}" if restart[1:] else ""
        lines.append(f"Start-Process -FilePath {_ps(restart[0])}{rest}")
    return "\r\n".join(lines) + "\r\n"


def finish_on_windows(way: Way, restart: list[str] | None = None) -> None:
    """Let PowerShell update OpenTeX as soon as this process has ended."""
    script = config_dir() / "update.ps1"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(windows_script(way, os.getpid(), restart), encoding="utf-8-sig")
    subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        env=outside_env(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=0x08000000 | 0x00000200,  # no window, and a group of its own
        close_fds=True,
    )
