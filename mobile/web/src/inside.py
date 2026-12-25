"""The desktop app's translations and exports, inside the tablet app.

They start Pandoc, TeX, and the PDF tools as programs, which a tablet does not
allow. Here `subprocess.run` answers instead. Pandoc is beside Python and answers
at once. The others take their time outside: then `Wanted` ends the pass, the app
does what is wanted, and the pass begins anew with the answers known so far."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

TOOLS = {"pandoc", "pdftocairo", "pdflatex", "xelatex", "lualatex"}
PROJECT, MADE = Path("/project"), Path("/made")


class Wanted(BaseException):
    """Not an Exception: nobody on the way up may take it for a mistake of the program's."""


class _OneByOne:
    """There are no threads here."""

    def __init__(self, *_: object) -> None: ...

    def __enter__(self) -> _OneByOne:
        return self

    def __exit__(self, *_: object) -> None: ...

    @staticmethod
    def map(work, *each):
        done, waits = [], False
        for x in zip(*each):  # noqa: B905 - as map() does
            try:
                done.append(work(*x))
            except Wanted:  # go on, so that the app can do all of them at once
                waits = True
        if waits:
            raise Wanted
        return done


_answers: dict[str, dict] = {}  # what the app has done so far, by what was asked
_wanted: list[dict] = []
_pandoc = None  # (options as JSON, folders) → [exit code, what it said]


# ── Pandoc ──

_WITH = {"-f": "from", "-t": "to", "-o": "output-file", "--template": "template", "--wrap": "wrap", "--log": "log-file",
         "--extract-media": "extract-media"}  # fmt: skip
_ALONE = {"-s": {"standalone": True}, "--mathml": {"html-math-method": {"method": "mathml"}}, "--natbib": {"cite-method": "natbib"},
          "--embed-resources": {"embed-resources": True}, "--citeproc": {"citeproc": True}}  # fmt: skip


def options(args: list[str], cwd: Path) -> dict:
    """A command line for Pandoc in the words of its defaults files, which is what it takes here."""

    def full(p: str) -> str:
        return os.path.normpath(cwd / p)

    out: dict = {"input-files": []}
    rest = iter(args)
    for a in rest:
        name, _, value = a.partition("=") if a.startswith("--") else (a, "", "")
        if name in _ALONE and not value:
            out.update(_ALONE[name])
        elif name in _WITH:
            value = value or next(rest)
            out[_WITH[name]] = full(value) if name in ("-o", "--template", "--log", "--extract-media") else value
        elif name in ("-M", "-V"):
            key, _, said = next(rest).partition("=")
            out.setdefault("metadata" if name == "-M" else "variables", {})[key] = {"true": True, "false": False}.get(said, said)
        elif name == "--resource-path":
            out["resource-path"] = [full(p) for p in value.split(os.pathsep)]
        elif name == "--slide-level":
            out["slide-level"] = int(value)
        elif a.startswith("-"):
            raise ValueError(f"Pandoc's {a} is not known here")
        else:
            out["input-files"].append(full(a))
    out.setdefault("resource-path", [str(cwd)])
    if "template" in out:
        out["standalone"] = True  # as on a command line
    return out


# ── what the app does ──


def _ask(kind: str, folder: Path, files: dict[str, bytes], **more: object) -> dict | None:
    """The app's answer, or None if it has yet to be given."""
    h = hashlib.sha256(json.dumps([kind, more], sort_keys=True).encode())
    for name in sorted(files):
        h.update(name.encode() + b"\0" + hashlib.sha256(files[name]).digest())
    key = h.hexdigest()
    if key not in _answers:
        if all(w["key"] != key for w in _wanted):
            _wanted.append({"key": key, "kind": kind, "files": files, **more})
        return None
    for name, data in _answers[key]["files"].items():
        (folder / name).write_bytes(data)
    return _answers[key]


def _tex(engine: str, args: list[str], cwd: Path) -> tuple[int, str]:
    main = args[-1]
    said = _ask("tex", cwd, {p.name: p.read_bytes() for p in cwd.iterdir() if p.is_file()}, engine=engine, main=main)
    if said is None:
        raise Wanted
    return said["code"], said["said"]


def _pdf(args: list[str]) -> tuple[int, str]:
    source, target = Path(args[-2]), Path(args[-1])
    kind = "svg" if "-svg" in args else "png"
    page = int(args[args.index("-f") + 1]) if "-f" in args else 0 if target.name == "count" else 1
    with tempfile.TemporaryDirectory() as d:
        said = _ask(kind, Path(d), {"it.pdf": source.read_bytes()}, page=page, dpi=int(args[args.index("-r") + 1]) if "-r" in args else 72)
        if said is None:
            raise Wanted
        for i, made in enumerate(sorted(Path(d).iterdir()), 1):
            shutil.copyfile(made, target if kind == "svg" else target.with_name(f"{target.name}-{i}.png" if not page else target.name + ".png"))
    return said["code"], said["said"]


def _run(args: list[str], cwd=None, stdout=None, capture_output=False, **_: object) -> subprocess.CompletedProcess:
    exe, folder = args[0], Path(cwd or ".")
    if exe == "pandoc" and args[1:] == ["--version"]:
        return subprocess.CompletedProcess(args, 0, b"pandoc 3.15", b"")
    if exe == "pandoc":
        code, said = _pandoc(json.dumps(options(args[1:], folder)))
    elif exe == "pdftocairo":
        code, said = _pdf(args)
    elif exe in TOOLS:
        code, said = _tex(exe, args[1:], folder)
    else:
        raise FileNotFoundError(exe)
    said = said.encode()
    return subprocess.CompletedProcess(args, code, b"" if capture_output else said, said if capture_output else b"")


def begin(pandoc) -> None:
    global _pandoc
    _pandoc = pandoc
    subprocess.run = _run
    from opentex.core import compiler, drawings, exports, translate

    def which(tool: str) -> str | None:
        return tool if tool in TOOLS else None

    for module in (compiler, drawings, exports, translate):
        for name in ("which", "program"):
            if hasattr(module, name):
                setattr(module, name, which)
        if hasattr(module, "tool_env"):
            module.tool_env = dict
    drawings.ThreadPoolExecutor = _OneByOne


# ── what the app asks for ──


def answer(key: str, code: int, said: str, files: dict[str, bytes]) -> None:
    _answers[key] = {"code": code, "said": said, "files": files}


def forget() -> None:
    _answers.clear()


def work(kind: str, fmt: str, name: str = "") -> dict:
    """One pass over what lies in /project. `wanted`: do these, answer, and call again."""
    from opentex.core import exports, translate
    from opentex.core.project import Project

    _wanted.clear()
    shutil.rmtree(MADE, ignore_errors=True)
    MADE.mkdir()
    before = _all(PROJECT)
    try:
        project = Project(PROJECT)
        if kind == "export":
            done = exports.export(project, MADE / re.sub(r'[/\\:*?"<>|]', "-", name), fmt)
            return {"path": done.path.name, "lost": done.lost, "files": _all(MADE)}
        outcome = translate.translate(project, fmt)
        translations = project.meta.translations
        now = _all(PROJECT)
        return {"main": outcome.main, "translated": outcome.translated, "translations": translations, "lost": outcome.lost, "files": {p: d for p, d in now.items() if before.get(p) != d}}
    except Wanted:
        _back(before)
        return {"wanted": list(_wanted)}
    except translate.TranslateError as e:
        _back(before)
        return {"failed": str(e)}


def _all(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def _back(before: dict[str, bytes]) -> None:
    shutil.rmtree(PROJECT)
    for rel, data in before.items():
        (PROJECT / rel).parent.mkdir(parents=True, exist_ok=True)
        (PROJECT / rel).write_bytes(data)
