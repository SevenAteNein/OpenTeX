"""Compile a project with the TeX installed on this machine.

Backends:

* ``latexmk``  – TeX Live / MacTeX / MiKTeX through latexmk (runs BibTeX/Biber
  and makeindex as needed). The default when available.
* ``tectonic`` – the self-contained Tectonic engine (downloads packages on demand).
* ``engine``   – runs pdflatex/xelatex/lualatex directly, then BibTeX or Biber,
  makeindex, and reruns until cross-references settle.

Output goes to ``<project>/.opentex/build`` so the source folder stays clean.
"""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .logparser import Diagnostic, parse_latex_log
from .project import Project

BACKENDS = ("auto", "latexmk", "tectonic", "engine")
TOOLS = ("latexmk", "tectonic", "pdflatex", "xelatex", "lualatex", "bibtex", "biber", "makeindex", "synctex", "kpsewhich")


def _extra_bin_dirs() -> list[str]:
    """Where TeX usually lives when it is not on the PATH of a GUI app."""
    home = Path.home()
    if sys.platform == "darwin":
        dirs = [
            "/Library/TeX/texbin",
            "/opt/homebrew/bin",
            "/usr/local/bin",
            str(home / ".nix-profile/bin"),
            "/run/current-system/sw/bin",
            "/nix/var/nix/profiles/default/bin",
        ]
    elif sys.platform == "win32":
        la = os.environ.get("LOCALAPPDATA", "")
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        dirs = [
            os.path.join(la, r"Programs\MiKTeX\miktex\bin\x64"),
            os.path.join(pf, r"MiKTeX\miktex\bin\x64"),
            *sorted(glob.glob(r"C:\texlive\*\bin\windows"), reverse=True),
            *sorted(glob.glob(r"C:\texlive\*\bin\win64"), reverse=True),
            *sorted(glob.glob(r"C:\texlive\*\bin\win32"), reverse=True),
            os.path.join(la, r"Programs\tectonic"),
        ]
    else:
        dirs = [
            str(home / ".nix-profile/bin"),
            "/run/current-system/sw/bin",
            "/usr/local/bin",
            "/usr/bin",
            str(home / ".local/bin"),
            str(home / ".cargo/bin"),
        ]
        dirs += sorted(glob.glob("/usr/local/texlive/*/bin/*"), reverse=True)
    return [d for d in dirs if d and os.path.isdir(d)]


def tool_env(base: dict | None = None) -> dict:
    env = dict(os.environ if base is None else base)
    path = env.get("PATH", "")
    parts = path.split(os.pathsep) if path else []
    for d in _extra_bin_dirs():
        if d not in parts:
            parts.append(d)
    env["PATH"] = os.pathsep.join(parts)
    return env


def which(tool: str) -> str | None:
    return shutil.which(tool, path=tool_env()["PATH"])


def find_tools() -> dict[str, str | None]:
    return {t: which(t) for t in TOOLS}


def resolve_backend(requested: str, engine: str) -> str | None:
    """Pick a backend that is installed. None if nothing usable is found."""
    if requested == "latexmk" and which("latexmk") and which(engine):
        return "latexmk"
    if requested == "tectonic" and which("tectonic"):
        return "tectonic"
    if requested == "engine" and which(engine):
        return "engine"
    # "auto", or the requested backend is missing: take the best one installed.
    # MiKTeX's latexmk is a Perl script; without Perl run the engine directly.
    if which("latexmk") and which(engine) and (sys.platform != "win32" or which("perl")):
        return "latexmk"
    if which(engine):
        return "engine"
    if which("tectonic"):
        return "tectonic"
    return None


@dataclass
class CompileResult:
    ok: bool
    backend: str | None
    pdf: Path | None = None
    synctex: Path | None = None
    log: str = ""
    output: str = ""
    diagnostics: list[Diagnostic] = field(default_factory=list)
    duration: float = 0.0
    cancelled: bool = False
    message: str = ""

    @property
    def errors(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.severity == "error"]

    @property
    def warnings(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.severity == "warning"]


class Compiler:
    """One compile run. Thread-safe `cancel()`; `on_output` receives console lines."""

    def __init__(
        self,
        project: Project,
        backend: str | None = None,
        engine: str | None = None,
        on_output: Callable[[str], None] | None = None,
        timeout: float = 600,
    ):
        self.project = project
        self.engine = engine or project.effective_engine()
        self.requested = backend or project.meta.backend
        self.on_output = on_output
        self.timeout = timeout
        self._proc: subprocess.Popen | None = None
        self._cancel = threading.Event()
        self._output: list[str] = []

    def cancel(self) -> None:
        self._cancel.set()
        p = self._proc
        if p and p.poll() is None:
            try:
                p.terminate()
            except OSError:
                pass

    # ── process helpers ──

    def _emit(self, line: str) -> None:
        self._output.append(line)
        if self.on_output:
            self.on_output(line)

    def _run(self, args: list[str], cwd: Path, env: dict | None = None) -> int:
        if self._cancel.is_set():
            return -1
        exe = which(args[0]) or args[0]
        self._emit("$ " + " ".join([Path(exe).name] + args[1:]))
        kwargs: dict = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
        try:
            self._proc = subprocess.Popen(
                [exe, *args[1:]],
                cwd=cwd,
                env=env or tool_env(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                **kwargs,
            )
        except OSError as e:
            self._emit(f"Could not start {args[0]}: {e}")
            return -1
        timer = threading.Timer(self.timeout, self.cancel)
        timer.start()
        try:
            assert self._proc.stdout is not None
            for line in self._proc.stdout:
                self._emit(line.rstrip("\n"))
            return self._proc.wait()
        finally:
            timer.cancel()

    # ── backends ──

    def _prepare_build_dir(self) -> Path:
        build = self.project.build_dir
        build.mkdir(parents=True, exist_ok=True)
        # \include{chapters/x} writes chapters/x.aux into the output folder: mirror subfolders.
        for rel in self.project.files():
            parent = Path(rel).parent
            if str(parent) != ".":
                (build / parent).mkdir(parents=True, exist_ok=True)
        return build

    def _latexmk(self, build: Path) -> None:
        flag = {"pdflatex": "-pdf", "xelatex": "-xelatex", "lualatex": "-lualatex"}.get(self.engine, "-pdf")
        args = ["latexmk", flag, "-f", "-interaction=nonstopmode", "-file-line-error", "-synctex=1", f"-outdir={build}"]
        if self.project.meta.bib_tool == "none":
            args.append("-bibtex-")
        if self.project.meta.shell_escape:
            args.append("-shell-escape")
        args.append(self.project.meta.main)
        self._run(args, self.project.root)

    def _tectonic(self, build: Path) -> None:
        args = ["tectonic", "--outdir", str(build), "--synctex", "--keep-logs", "--keep-intermediates"]
        if self.project.meta.shell_escape:
            args += ["-Z", "shell-escape"]
        args.append(self.project.meta.main)
        self._run(args, self.project.root)

    def _engine(self, build: Path) -> None:
        main = self.project.meta.main
        stem = Path(main).stem
        args = [self.engine, "-synctex=1", "-interaction=nonstopmode", "-file-line-error", f"-output-directory={build}"]
        if self.project.meta.shell_escape:
            args.append("-shell-escape")
        args.append(main)
        env = tool_env()
        sep = os.pathsep
        root = str(self.project.root)
        for var in ("BIBINPUTS", "BSTINPUTS", "TEXINPUTS"):
            env[var] = root + sep + env.get(var, "")  # trailing separator = also search the defaults

        self._run(args, self.project.root, env)
        bib = self.project.meta.bib_tool
        ran_bib = False
        aux = build / f"{stem}.aux"
        bcf = build / f"{stem}.bcf"
        if bib in ("auto", "biber") and bcf.is_file() and which("biber"):
            ran_bib = self._run(["biber", "--input-directory", root, "--output-directory", str(build), stem], build, env) >= 0
        elif bib in ("auto", "bibtex") and aux.is_file() and re.search(r"\\bibdata\{", aux.read_text(encoding="utf-8", errors="replace")):
            ran_bib = self._run(["bibtex", stem], build, env) >= 0
        idx = build / f"{stem}.idx"
        if idx.is_file() and which("makeindex"):
            self._run(["makeindex", f"{stem}.idx"], build, env)
        for i in range(4):
            log = self._read(build / f"{stem}.log")
            if not (ran_bib and i == 0) and not re.search(r"Rerun to get|Please rerun LaTeX|may have changed\. Rerun|Rerun LaTeX", log):
                break
            self._run(args, self.project.root, env)
            if i >= 1:
                ran_bib = False

    @staticmethod
    def _read(p: Path) -> str:
        try:
            return p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    # ── entry point ──

    def run(self) -> CompileResult:
        t0 = time.time()
        backend = resolve_backend(self.requested, self.engine)
        if backend is None:
            msg = (
                "No TeX installation found. Install TeX Live, MacTeX or MiKTeX (with latexmk), or Tectonic, "
                "then compile again. Run `opentex doctor` to see what OpenTeX looks for."
            )
            return CompileResult(False, None, message=msg, diagnostics=[Diagnostic("error", msg, code="no-tex")])
        build = self._prepare_build_dir()
        stem = Path(self.project.meta.main).stem
        pdf = build / f"{stem}.pdf"
        getattr(self, "_" + backend)(build)

        log = self._read(build / f"{stem}.log")
        extra = "\n".join(self._read(p) for p in (build / f"{stem}.blg",) if p.is_file())
        if backend == "tectonic" or not log:
            log = log + "\n" + "\n".join(self._output)
        files = self.project.files()
        diags = parse_latex_log(log + ("\n" + extra if extra else ""), files, self.project.meta.main)
        fresh = pdf.is_file() and pdf.stat().st_mtime >= t0 - 1
        syn = build / f"{stem}.synctex.gz"
        res = CompileResult(
            ok=fresh and not any(d.severity == "error" for d in diags) and not self._cancel.is_set(),
            backend=backend,
            pdf=pdf if pdf.is_file() else None,
            synctex=syn if syn.is_file() else None,
            log=log,
            output="\n".join(self._output),
            diagnostics=diags,
            duration=time.time() - t0,
            cancelled=self._cancel.is_set(),
        )
        if res.cancelled:
            res.message = "Compile cancelled."
        elif not fresh:
            res.message = "No PDF was produced. See the problems and the raw log."
        elif res.errors:
            res.message = f"Compiled with {len(res.errors)} error(s)."
        else:
            res.message = f"Compiled in {res.duration:.1f}s with {backend}."
        return res


def compile_project(project: Project, **kw) -> CompileResult:
    return Compiler(project, **kw).run()
