"""A TeX of its own for whoever has none: TinyTeX, a small TeX Live by Yihui Xie (https://yihui.org/tinytex/).

The prebuilt apps contain it and unpack it on their first start. Everywhere else it is one click, or
`opentex install-tex`, away: a download that is checked against a checksum in this package. It goes where
TinyTeX always goes, in the user's own folders, needs no administrator, and leaves PATH alone. A TeX that is
installed otherwise comes first.

It has the packages that OpenTeX's templates need. Others are fetched from CTAN when a document asks for them."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from importlib import resources
from pathlib import Path
from typing import Callable, Iterable

from .i18n import tr
from .web import fetch

URL = "https://github.com/rstudio/tinytex-releases/releases/download"
BUNDLE = "tinytex.tar.xz"
# What the templates need beyond TinyTeX's own choice (tests/test_tinytex.py compiles them all).
PACKAGES = tuple(
    """a0poster ae babel-german babel-spanish beamer biber biblatex caption cleveref csquotes enumitem extsizes fancyhdr grfext
    hyphen-german hyphen-spanish ieeetran lineno listings makeindex mathtools microtype parskip pdfcol pgf pgfplots siunitx tcolorbox tex-gyre
    tikzfill tikzposter titlesec ulem xstring""".split()
)
SEARCHES = 12  # at most so many new files in one search

Progress = Callable[[str, float], None]  # what is happening, and how far it is: 0–1, or -1 if nobody knows


class TinyTexError(Exception):
    pass


class Cancelled(TinyTexError):
    pass


def _data() -> dict:
    return json.loads((resources.files("opentex") / "data" / "tinytex.json").read_text(encoding="utf-8"))


def root() -> Path:
    """Where TinyTeX lives, by its own convention."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "TinyTeX"
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        if re.search(r"[^!-~]", base):  # TeX on Windows stumbles over spaces and umlauts in its own path
            base = os.environ.get("ProgramData") or r"C:\ProgramData"
        return Path(base) / "TinyTeX"
    return Path.home() / ".TinyTeX"


def bin_dir(at: Path | None = None) -> Path | None:
    found = sorted((at or root()).glob("bin/*/"))
    return next((d for d in found if (d / _exe("pdflatex")).exists()), None)


def _exe(name: str) -> str:
    return name + (".bat" if name == "tlmgr" else ".exe") if sys.platform == "win32" else name


def installed() -> bool:
    return bin_dir() is not None


def is_ours(program: str | None) -> bool:
    """Is this program from TinyTeX, whose packages we may add to?"""
    d = bin_dir()
    return bool(d and program and Path(program).parent == d)


def asset() -> dict | None:
    """What to download for this machine; None if there is no TinyTeX for it."""
    machine = platform.machine().lower()
    if sys.platform == "darwin":
        key = "darwin"
    elif sys.platform == "win32":
        key = "windows" if machine != "x86" else ""  # its programs are 64-bit ones
    elif sys.platform.startswith("linux") and not Path("/etc/NIXOS").exists():  # NixOS cannot run its programs
        key = "linux-arm64" if machine in ("aarch64", "arm64") else "linux-x86_64" if machine in ("x86_64", "amd64") else ""
    else:
        key = ""
    d = _data()
    return {**d["assets"][key], "version": d["version"]} if key in d["assets"] else None


def bundle() -> Path | None:
    """TinyTeX as the prebuilt apps carry it, with the templates' packages."""
    places = [os.environ.get("OPENTEX_TINYTEX", ""), str(Path(getattr(sys, "_MEIPASS", "") or os.devnull) / BUNDLE)]
    return next((Path(p) for p in places if p and Path(p).is_file()), None)


def available() -> bool:
    return bool(bundle() or asset())


def outside_env() -> dict:
    """The environment for other programs. PyInstaller points the loader at the app's own libraries: not for them."""
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        for name in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
            before = env.pop(name + "_ORIG", None)
            env.pop(name, None)
            if before:
                env[name] = before
    return env


def _quiet() -> dict:
    return {"creationflags": 0x08000000} if sys.platform == "win32" else {}  # CREATE_NO_WINDOW


def _fetch(a: dict, to: Path, progress: Progress, cancelled: Callable[[], bool]) -> None:
    digest, done = hashlib.sha256(), 0
    try:
        with fetch(f"{URL}/{a['version']}/{a['name']}") as r, open(to, "wb") as f:
            while block := r.read(1 << 18):
                if cancelled():
                    raise Cancelled("Stopped.")
                f.write(block)
                digest.update(block)
                done += len(block)
                progress(tr("Downloading TeX: {done} of {size} MB", done=done >> 20, size=a["size"] >> 20), min(1.0, done / a["size"]))
    except OSError as e:
        raise TinyTexError(tr("The download failed: {error}", error=e)) from e
    if digest.hexdigest() != a["sha256"]:
        raise TinyTexError(tr("The download is not what it should be (its checksum differs), so it was not used."))


def _unpack(archive: Path, into: Path) -> Path:
    if archive.suffix == ".exe":  # 7-Zip's own unpacker; the checksum said that it is the right one
        done = subprocess.run([str(archive), "-y"], cwd=into, capture_output=True, **_quiet())
        if done.returncode:
            raise TinyTexError(tr("TeX could not be unpacked."))
    else:
        with tarfile.open(archive) as t:
            t.extractall(into, **({"filter": "tar"} if hasattr(tarfile, "tar_filter") else {}))
    found = next((d for d in into.iterdir() if d.is_dir() and bin_dir(d)), None)
    if not found:
        raise TinyTexError(tr("TeX could not be unpacked: there is no pdfLaTeX in it."))
    return found


def install(
    progress: Progress = lambda _what, _how: None,
    cancelled: Callable[[], bool] = lambda: False,
    to: Path | None = None,
    bundled: Path | None = None,
) -> Path:
    """Set TinyTeX up. Nothing is there until all of it is; what is there already stays."""
    to = to or root()
    if to.exists():
        if bin_dir(to):
            return to
        if any(to.iterdir()):
            raise TinyTexError(tr("{to} is in the way: it is not a TinyTeX that works. Move it elsewhere and try again.", to=to))
        to.rmdir()
    a, carried = asset(), bundled or bundle()
    if not (a or carried):
        raise TinyTexError(tr("There is no TinyTeX for this system. Install TeX Live with its package manager."))
    try:
        to.parent.mkdir(parents=True, exist_ok=True)
        for left in to.parent.glob(".opentex-tex-*"):  # from a start that was cut off
            shutil.rmtree(left, ignore_errors=True)
        work = Path(tempfile.mkdtemp(prefix=".opentex-tex-", dir=to.parent))
    except OSError as e:
        raise TinyTexError(tr("TeX cannot be put into {parent}: {error}", parent=to.parent, error=e)) from e
    try:
        archive = carried
        if not archive:
            archive = work / a["name"]
            _fetch(a, archive, progress, cancelled)
        progress(tr("Unpacking TeX"), -1)
        inside = work / "new"
        inside.mkdir()
        tree = _unpack(archive, inside)
        if cancelled():
            raise Cancelled("Stopped.")
        if not carried:
            progress(tr("Adding the packages of OpenTeX's templates"), -1)
            try:
                add(PACKAGES, at=tree, cancelled=cancelled)
            except Cancelled:
                raise
            except TinyTexError:
                pass  # they come when a document needs them
        os.replace(tree, to)
    except OSError as e:
        raise TinyTexError(tr("TeX could not be set up: {error}", error=e)) from e
    finally:
        shutil.rmtree(work, ignore_errors=True)
    progress(tr("TeX is ready"), 1.0)
    return to


# ── packages ──


def _tlmgr(args: list[str], at: Path | None, say: Callable[[str], None], cancelled: Callable[[], bool]) -> str:
    where = bin_dir(at)
    if not where:
        raise TinyTexError("TinyTeX is not installed.")
    env = outside_env()
    env["PATH"] = os.pathsep.join([str(where), env.get("PATH", "")])
    for name in ("TEXMFHOME", "TEXMFDIST", "TEXMFCNF", "PERL5LIB"):  # of another TeX
        env.pop(name, None)
    command = [str(where / _exe("tlmgr"))]
    if sys.platform == "win32" and "--self" not in args:
        # tlmgr is a batch file there: cmd would read a | or & in an argument as its own. Only the update needs it.
        tree = where.parents[1]
        perl = tree / "tlpkg" / "tlperl"
        command = [str(perl / "bin" / "perl.exe"), str(tree / "texmf-dist" / "scripts" / "texlive" / "tlmgr.pl")]
        env["PATH"] = os.pathsep.join([str(perl / "bin"), env["PATH"]])
        env["PERL5LIB"] = str(perl / "lib")
    try:
        p = subprocess.Popen(
            [*command, *args],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            **_quiet(),
        )
    except OSError as e:
        raise TinyTexError(f"tlmgr did not start: {e}") from e
    out = []
    for line in p.stdout or ():
        out.append(line)
        say(line.rstrip())
        if cancelled():
            p.terminate()
    p.wait()
    if cancelled():
        raise Cancelled("Stopped.")
    text = "".join(out)
    if p.returncode and not re.search(r"already present|is already installed", text):
        raise TinyTexError(text.strip()[-1200:] or f"tlmgr ended with {p.returncode}")
    return text


def _manage(args: list[str], at: Path | None, say: Callable[[str], None], cancelled: Callable[[], bool]) -> str:
    """tlmgr, with the two things in between that it would leave to the user."""
    repository: list[str] = []
    for _ in range(3):
        try:
            text = _tlmgr([*repository, *args], at, say, cancelled)
        except Cancelled:
            raise
        except TinyTexError as e:
            text = str(e)
            if not re.search("tlmgr itself needs to be updated|is older than remote", text):
                raise
        # Not only after an error: on Windows, tlmgr says that all went well.
        if "tlmgr itself needs to be updated" in text:
            _tlmgr([*repository, "update", "--self"], at, say, cancelled)
            continue
        if "is older than remote" not in text:
            return text
        # Each spring CTAN moves on to a new TeX Live. For last year's, its final state is kept in the archive.
        release = ((at or root()) / "release-texlive.txt").read_text(encoding="utf-8", errors="replace")
        year = re.search(r"version (\d{4})", release)
        if not year or repository:
            break
        repository = ["--repository", f"https://ftp.math.utah.edu/pub/tex/historic/systems/texlive/{year[1]}/tlnet-final"]
    raise TinyTexError("CTAN's packages do not fit this TinyTeX any more.")


def _nothing(_line: str) -> None:
    pass


def can_fetch() -> bool:
    """tlmgr brings its own way to download on Windows and macOS (curl); on Linux it takes the system's."""
    return not sys.platform.startswith("linux") or any(map(shutil.which, ("wget", "curl")))


def add(
    packages: Iterable[str],
    say: Callable[[str], None] = _nothing,
    cancelled: Callable[[], bool] = lambda: False,
    at: Path | None = None,
) -> None:
    names = [p for p in packages if re.fullmatch(r"[\w.+-]+", p) and not p.startswith("-")]
    if names:
        text = _manage(["install", *names], at, say, cancelled)
        there = (at or root()) / "tlpkg" / "tlpobj"
        if lacking := [p for p in names if not (there / f"{p}.tlpobj").is_file()]:
            raise TinyTexError(f"Not installed: {', '.join(lacking)}\n{text.strip()[-1200:]}")


# What TeX says when a file is not there. The name is what is searched for on CTAN.
_FILE = [
    re.compile(p, re.M)
    for p in (
        r"File [`']([^'`\n]+?)' not\s+found",
        r"! I can't find file [`']([^'`\n]+?)'",
        r"[`']([\w.-]+\.(?:sty|cls|def|ldf|fd|cfg|tex|clo|bbx|cbx|lbx|code\.tex))' not found",
        r"^! .*?([\w.-]+\.(?:sty|cls|ldf|def)) not found",
        r"Couldn't find file name [`']([^'`\n]+)'",
        r"I couldn't open style file ([\w.-]+\.bst)",
        r"language definition file\s+([\w-]+\.ldf)\s+was not found",
    )
]
_TFM = re.compile(
    r"Font [^\n=]{0,500}=([\w-]+)[^\n]{0,500} not load\w*: Metric \(TFM\)|mktextfm ([\w-]+)|Font ([\w-]+) at \d+ not found|kpathsea: Running mktexpk [^\n]{0,500} ([\w-]+)\s*$",
    re.M,
)
_FONTSPEC = re.compile(r'The font "([^"]+)" cannot be\s+found')
_TIKZ = re.compile(r"I did not find the tikz\s+library '([\w.-]+)'")
_BABEL = re.compile(r"Unknown option [`']([\w-]+)'\. Either you misspelled|Package babel Error: Unknown option [`']([\w-]+)'")
_PROGRAM = re.compile(
    r"(?:^|\b)(biber|makeindex|bibtex): (?:command )?not found|Could not start (biber|makeindex)|sh: (?:\d+: )?(biber|makeindex)", re.M
)


def missing(log: str) -> list[str]:
    """Patterns for the files that a log says are missing; `=name` is a package itself."""
    # A log breaks its lines after 79 characters.
    joined = re.sub(r"(?<=.{79})\n", "", log)
    out: list[str] = []
    for text in (joined, log):
        for rx in _FILE:
            for name in rx.findall(text):
                name = name.strip().split("/")[-1]
                # Chapters and pictures are the document's own.
                if re.fullmatch(r"[\w.+-]+\.(?:sty|cls|def|ldf|fd|cfg|clo|bbx|cbx|lbx|bst|code\.tex)", name, re.A):
                    out.append(re.escape(name))
        for names in _TFM.findall(text):
            out += [re.escape(n) + r"(\.(tfm|mf|otf|ttf|pfb))" for n in names if n]
        for name in _FONTSPEC.findall(text):
            plain = re.sub(r"\s+", "", name).lower()
            if not re.fullmatch(r"[\w.-]+", plain, re.A):
                continue
            if not re.search(r"\.(otf|ttf)$", plain):
                plain += ("" if "-" in plain else "-regular") + ".otf"
            out.append(re.escape(plain[:-4]) + r"\.(otf|ttf)")
        out += [rf"tikzlibrary{re.escape(n)}\.code\.tex" for n in _TIKZ.findall(text)]
        out += [rf"{re.escape(a or b)}\.ldf" for a, b in _BABEL.findall(text)]
        out += ["=" + next(n for n in names if n) for names in _PROGRAM.findall(text)]
    return list(dict.fromkeys(out))[:SEARCHES]


_USES = re.compile(r"\\(usepackage|RequirePackage|documentclass|LoadClass|usetikzlibrary)\s*(?:\[[^\]]{0,5000}\])?\s*\{([^}]{0,2000})\}")


def absent(sources: str) -> list[str]:
    """What these sources name and TinyTeX lacks: all at once, and not one after the other as TeX finds out."""
    names = []
    for command, what in _USES.findall(re.sub(r"(?<!\\)%.*", "", sources)):
        for name in what.split(","):
            if re.fullmatch(r"[\w.-]+", name := name.strip()):
                kind = {"documentclass": "{}.cls", "LoadClass": "{}.cls", "usetikzlibrary": "tikzlibrary{}.code.tex"}.get(command, "{}.sty")
                names.append(kind.format(name))
    names = list(dict.fromkeys(names))
    where = bin_dir()
    if not names or not where:
        return []
    try:
        there = subprocess.run(
            [str(where / _exe("kpsewhich")), *names], capture_output=True, text=True, timeout=60, env=outside_env(), **_quiet()
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    have = {re.split(r"[\\/]", line.strip())[-1] for line in there.splitlines()}
    return [re.escape(n) for n in names if n not in have]


_nowhere: set[str] = set()  # CTAN does not have these: do not ask again at every save


def search(patterns: Iterable[str], say: Callable[[str], None] = _nothing, cancelled: Callable[[], bool] = lambda: False) -> list[str]:
    """The packages that have these files."""
    patterns = [p for p in patterns if p not in _nowhere]
    found = [p[1:] for p in patterns if p.startswith("=")]
    files = [p for p in patterns if not p.startswith("=")]
    if files:
        rx = "/(?i:" + "|".join(files) + ")$"
        out = _manage(["search", "--global", "--file", rx], None, _nothing, cancelled)
        at: dict[str, list[str]] = {}
        package = ""
        for line in out.splitlines():
            if m := re.match(r"^(\S+):$", line):
                package = m[1]
            elif package and line[:1].isspace():
                at.setdefault(line.strip().rsplit("/", 1)[-1].lower(), []).append(package)
        _nowhere.update(p for p in files if not any(re.fullmatch(p, name, re.I) for name in at))
        for name, packages in at.items():
            stem = name.split(".")[0]
            best = next((p for p in packages if p.lower() == stem), None)  # its own package, not one that has a copy
            found.append(best or packages[0])
            if name.endswith(".ldf"):
                found.append("hyphen-" + stem)
    names = [p for p in dict.fromkeys(found) if "." not in p]
    if names:
        say("Missing packages: " + ", ".join(names))
    return names
