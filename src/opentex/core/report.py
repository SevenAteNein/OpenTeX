"""What helps to find a mistake in OpenTeX: about the program, the computer, and what went wrong. Nothing here is sent. The person
who reports a problem reads it first, and changes it as they like. Names, folders, addresses, and keys are taken out."""

from __future__ import annotations

import getpass
import os
import platform
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from importlib import metadata
from pathlib import Path
from urllib.parse import quote

from opentex import VERSION

from .paths import config_dir

ISSUES = "https://github.com/SevenAteNein/OpenTeX/issues/new"
MOST = 7000  # signs of an address that GitHub still takes
TOOLS = ("latexmk", "tectonic", "pdflatex", "xelatex", "lualatex", "biber", "typst", "pandoc", "texmacs", "R")


def scrub(text: str, project: Path | None = None, projects: Path | None = None) -> str:
    """Without what says who or where somebody is"""
    for place, name in ((project, "<project>"), (projects, "<projects>"), (Path.home(), "~")):
        if place and len(str(place)) > 2:
            for said in {str(place), str(place).replace("\\", "/"), str(place).replace("\\", "\\\\")}:
                text = text.replace(said, name)
    # Names may have spaces: all up to the last ending goes, and without one, the rest of the line.
    text = re.sub(r"(<projects?>)[/\\]((?:[^\"'\n<>|:]*(\.\w{1,8})(?!\w))|[^\"'\n<>|:]*)", lambda m: f"{m[1]}/…{m[3] or ''}", text)
    text = re.sub(r"opentex://\S+", "<invitation>", text)
    text = re.sub(r"[\w.+-]{1,64}@[\w-]+(?:\.[\w-]+)+", "<e-mail>", text)
    text = re.sub(r"\b(?:sk|pk|ghp|gho|github_pat|hf|xox[a-z])[-_][\w-]{12,}", "<key>", text)
    text = re.sub(r"(?i)((?:bearer|token|password|api[-_ ]?key|secret)[\"']?\s*[:=]?\s+[\"']?)[\w.~+/-]{8,}", r"\1<key>", text)
    text = re.sub(r"\b(?!(?:127\.0\.0\.1|0\.0\.0\.0)\b)\d{2,3}(?:\.\d{1,3}){3}\b(?!\.\d)", "<address>", text)
    for name in {_user(), platform.node().split(".")[0]}:
        if len(name) > 2 and name.lower() not in ("root", "user", "admin", "localhost", "home", "opentex"):
            text = re.sub(rf"(?<![\w-]){re.escape(name)}(?![\w-])", "<name>", text, flags=re.I)
    return text


def _user() -> str:
    try:
        return getpass.getuser()
    except Exception:  # noqa: BLE001 - there may be none
        return ""


def system_name() -> str:
    if sys.platform == "darwin":
        return f"macOS {platform.mac_ver()[0]}"
    if sys.platform == "win32":
        return f"Windows {platform.release()} ({platform.version()})"
    try:
        about = dict(re.findall(r'^(\w+)="?([^"\n]*)"?$', Path("/etc/os-release").read_text(encoding="utf-8"), re.M))
        name = about.get("PRETTY_NAME") or about.get("NAME", "")
    except OSError:
        name = ""
    return f"{name or platform.system()}, kernel {platform.release()}"


def installed_as() -> str:
    if getattr(sys, "frozen", False):
        return "app"
    if os.environ.get("OPENTEX_PACKAGE") or str(Path(__file__).resolve()).startswith("/nix/store"):
        return "Nix"
    return "Python package"


def _version(name: str) -> str:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return ""


def system(more: dict[str, str] | None = None) -> dict[str, str]:
    """`more`: what the window knows of the screen"""
    said = {
        "OpenTeX": f"{VERSION}, {installed_as()}",
        "System": system_name(),
        "Processor": platform.machine(),
        "Python": platform.python_version(),
        **(more or {}),
    }
    if sys.platform not in ("darwin", "win32"):
        said["Desktop"] = ", ".join(filter(None, (os.environ.get("XDG_CURRENT_DESKTOP"), os.environ.get("XDG_SESSION_TYPE")))) or "unknown"
    libraries = [f"{n} {v}" for n in ("PySide6", "PySide6-Essentials", "PySide2", "PyMuPDF", "pdfminer.six", "iroh") if (v := _version(n))]
    if libraries:
        said["Libraries"] = ", ".join(libraries)
    return said


def tools() -> dict[str, str]:
    """Which programs there are, and how new TeX is. Takes a moment"""
    from .compiler import tool_env, which

    found = [t for t in TOOLS if which(t)]
    said = {"Found": ", ".join(found) or "none", "Not found": ", ".join(t for t in TOOLS if t not in found) or "none"}
    asked = [t for t in ("pdflatex", "typst", "pandoc") if t in found]

    def version(name: str) -> str:
        kwargs = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
        try:
            done = subprocess.run([which(name), "--version"], env=tool_env(), stdin=subprocess.DEVNULL, capture_output=True, timeout=10, **kwargs)
            return done.stdout.decode("utf-8", "replace").strip().split("\n")[0][:100]
        except (OSError, subprocess.TimeoutExpired):
            return "does not answer"

    with ThreadPoolExecutor(3) as at_once:  # the first start of a program can take seconds on Windows
        said.update(zip(asked, at_once.map(version, asked)))  # noqa: B905 - Python 3.8
    return said


def about_project(project) -> dict[str, str]:
    """How it is made, without its names or a word of its text"""
    files = project.files()
    kinds: dict[str, int] = {}
    for f in files:
        kind = Path(f).suffix.lower() or "without an ending"
        kinds[kind] = kinds.get(kind, 0) + 1
    m = project.meta
    return {
        "Format": m.format, "Engine": m.engine, "Bibliography": m.bib_tool, "Template": str(m.template or "none"),
        "Files": ", ".join(f"{n} × {k}" for k, n in sorted(kinds.items(), key=lambda i: -i[1])[:10]),
    }  # fmt: skip


def last_errors(most: int = 3) -> str:
    """The newest entries of errors.log (gui/trouble.py)"""
    try:
        text = (config_dir() / "errors.log").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    entries = [e.strip() for e in re.split(r"(?m)^(?=\d{4}-\d\d-\d\d \d\d:\d\d:\d\d  )", text) if e.strip()]
    out = []
    for e in entries[-most:]:
        lines = e.split("\n")
        out.append("\n".join(lines if len(lines) < 32 else [*lines[:2], "…", *lines[-28:]]))
    return "\n\n".join(out)


def as_text(title: str, rows: dict[str, str]) -> str:
    return f"### {title}\n" + "\n".join(f"- {k}: {v}" for k, v in rows.items() if v) + "\n"


def address(title: str, body: str) -> tuple[str, bool]:
    """GitHub's page for a new issue with this in it. Whether all of it fits into an address"""
    make = lambda b: f"{ISSUES}?title={quote(title)}&body={quote(b)}"  # noqa: E731
    whole = make(body)
    if len(whole) <= MOST:
        return whole, True
    cut = body
    while len(make(cut)) > MOST - 200:
        cut = cut[: int(len(cut) * 0.9)]
    return make(cut.rstrip() + "\n\n(The rest was copied: please paste it here.)"), False


__all__ = ["about_project", "address", "as_text", "last_errors", "scrub", "system", "tools"]
