"""OpenTeX in macOS' Applications folder, when it was not installed as an app.

`nix run`, pip, and pipx leave only a command. On its first start OpenTeX then puts a small OpenTeX.app into
Applications that starts it, as it does with a launcher on Linux. Later starts keep it at the version that
ran last. With nix-darwin or home-manager the Nix package's own OpenTeX.app is linked instead."""

from __future__ import annotations

import os
import plistlib
import shlex
import shutil
import subprocess
import sys
import tempfile
from importlib import resources
from pathlib import Path

from opentex import __commit__, __version__

NAME = "OpenTeX.app"
IDENTIFIER = "io.github.sevenatenein.OpenTeX"
MARK = "OpenTeXLauncher"  # in Info.plist: this one is ours to renew
FLAKE = "github:SevenAteNein/OpenTeX"


# What Finder needs to offer OpenTeX under "Open With". macOS doesn't know TeX by itself.
DOCUMENTS = {
    "CFBundleDocumentTypes": [
        {"CFBundleTypeName": "TeX document", "CFBundleTypeRole": "Editor", "LSHandlerRank": "Alternate", "LSItemContentTypes": ["org.tug.tex"]}
    ],
    "UTImportedTypeDeclarations": [
        {
            "UTTypeIdentifier": "org.tug.tex",
            "UTTypeDescription": "TeX document",
            "UTTypeConformsTo": ["public.plain-text"],
            "UTTypeTagSpecification": {"public.filename-extension": ["tex"], "public.mime-type": ["text/x-tex", "application/x-tex"]},
        },
        *(
            {
                "UTTypeIdentifier": name, "UTTypeDescription": what, "UTTypeConformsTo": ["public.plain-text"],
                "UTTypeTagSpecification": {"public.filename-extension": suffixes},
            }
            for name, what, suffixes in (
                ("org.tug.tex.package", "TeX package or class", ["sty", "cls"]), ("org.tug.tex.bibliography", "BibTeX bibliography", ["bib"]),
                ("app.typst.document", "Typst document", ["typ"]),
            )
        ),
    ],
}

# What macOS says when it asks, once for each kind of place. It remembers the answer.
REASON = "OpenTeX opens and saves the projects that you keep here."
USAGE = {
    f"NS{place}UsageDescription": REASON
    for place in ("RemovableVolumes", "NetworkVolumes", "DesktopFolder", "DocumentsFolder", "DownloadsFolder", "FileProviderDomain")
}


def write_bundle(app: Path, command: list[str], otherwise: str = "") -> Path:
    """Make `app`, which runs `command`. `otherwise` is shell for when the command is gone."""
    info = {
        "CFBundleName": "OpenTeX",
        "CFBundleDisplayName": "OpenTeX",
        "CFBundleIdentifier": IDENTIFIER,
        "CFBundleExecutable": "OpenTeX",
        "CFBundleIconFile": "icon",
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": __version__,
        "CFBundleVersion": str(__commit__),
        "LSMinimumSystemVersion": "12.0",
        "LSArchitecturePriority": [os.uname().machine],  # it is a script: no Rosetta for it
        "NSHighResolutionCapable": True,
        **DOCUMENTS,
        **USAGE,
        MARK: True,
    }
    run = " ".join(shlex.quote(c) for c in command)
    script = f'#!/bin/sh\nif [ -x {shlex.quote(command[0])} ]; then\n  exec {run} "$@"\nfi\n{otherwise}\n'
    app.parent.mkdir(parents=True, exist_ok=True)
    fresh = Path(tempfile.mkdtemp(prefix=".OpenTeX-", dir=app.parent))
    try:
        c = fresh / NAME / "Contents"
        (c / "MacOS").mkdir(parents=True)
        (c / "Resources").mkdir()
        (c / "Info.plist").write_bytes(plistlib.dumps(info))
        (c / "Resources" / "icon.icns").write_bytes((resources.files("opentex") / "data" / "icon.icns").read_bytes())
        (c / "MacOS" / "OpenTeX").write_text(script, encoding="utf-8")
        (c / "MacOS" / "OpenTeX").chmod(0o755)
        if app.exists():
            os.rename(app, fresh / "old")
        os.rename(fresh / NAME, app)
    finally:
        shutil.rmtree(fresh, ignore_errors=True)
    return app


def _folders() -> list[Path]:
    return [Path("/Applications"), Path.home() / "Applications"]


def _is_ours(app: Path) -> bool:
    try:
        return bool(plistlib.loads((app / "Contents" / "Info.plist").read_bytes()).get(MARK)) and not app.is_symlink()
    except (OSError, ValueError, plistlib.InvalidFileException):
        return False


def existing_app() -> Path | None:
    """An OpenTeX.app that somebody else has put there: a download, nix-darwin, or home-manager."""
    for folder in _folders():
        for place in (folder, folder / "Nix Apps", folder / "Home Manager Apps"):
            app = place / NAME
            if app.exists() and not (place == folder and _is_ours(app)):
                return app
    return None


def _command() -> list[str]:
    exe = os.environ.get("OPENTEX_COMMAND") or shutil.which("opentex")  # the Nix package names itself
    return [exe] if exe else [sys.executable, "-m", "opentex"]


def _keep(command: str) -> str:
    """For a program in the Nix store: protect it from garbage collection. Returns what to run if it is gone all the same."""
    if not command.startswith("/nix/store/"):
        return 'osascript -e \'display alert "OpenTeX has moved" message "Start it once from a terminal, then this app works again."\''
    path = Path(*Path(command).parts[:4])
    nix = shutil.which("nix-store") or "/nix/var/nix/profiles/default/bin/nix-store"
    root = Path.home() / "Library" / "Application Support" / "OpenTeX" / "nix-package"
    root.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run([nix, "--realise", str(path), "--add-root", str(root)], capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        pass
    beside = Path(nix).with_name("nix")
    return f"exec {shlex.quote(str(beside))} --extra-experimental-features 'nix-command flakes' run {FLAKE} -- \"$@\""


def install_app(folder: Path | None = None) -> Path:
    if folder is None:
        folder = next((f for f in _folders() if _is_ours(f / NAME)), None)
    if folder is None:
        folder = next((f for f in _folders() if os.access(f, os.W_OK)), _folders()[1])
    command = _command()
    return write_bundle(folder / NAME, command, _keep(command[0]))


def _current(app: Path) -> bool:
    try:
        script = (app / "Contents" / "MacOS" / "OpenTeX").read_text(encoding="utf-8")
        info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    except (OSError, ValueError, plistlib.InvalidFileException):
        return False
    same = (info.get("CFBundleShortVersionString"), info.get("CFBundleVersion")) == (__version__, str(__commit__))
    return same and " ".join(shlex.quote(c) for c in _command()) + ' "$@"' in script


def ensure_app() -> Path | None:
    """On macOS, install or renew the app if nothing else provides one. Never raises."""
    if sys.platform != "darwin" or getattr(sys, "frozen", False) or os.environ.get("OPENTEX_NO_DESKTOP_ENTRY"):
        return None
    try:
        other = existing_app()
        if other:  # nix-darwin came later, say: two of them, and ours would stay at its old version
            for app in (f / NAME for f in _folders()):
                if _is_ours(app):
                    shutil.rmtree(app, ignore_errors=True)
            return other
        ours = next((f / NAME for f in _folders() if _is_ours(f / NAME)), None)
        return ours if ours and _current(ours) else install_app()
    except (OSError, ValueError):
        return None
