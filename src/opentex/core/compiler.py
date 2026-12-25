"""Compile a project with the TeX installed on this machine.

Backends:

* ``latexmk``  – TeX Live / MacTeX / MiKTeX through latexmk (runs BibTeX/Biber
  and makeindex as needed). The default when available.
* ``tectonic`` – the self-contained Tectonic engine (downloads packages on demand).
* ``engine``   – runs pdflatex/xelatex/lualatex directly, then BibTeX or Biber,
  makeindex, and reruns until cross-references settle.

Output goes to ``<project>/.tmp`` so the source folder stays clean, or beside the
sources when the project turns that off. Documents in plain TeX always run the
engine directly. Typst and TeXmacs documents go to their own programs.

Shell escape, R code and the user's scripts need a permission that is stored in
the user's settings for that folder, never in the project.
"""

from __future__ import annotations

import glob
import hashlib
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

from . import tinytex
from .background import without_dock_icon
from .i18n import ntr, tr
from .logparser import Diagnostic, parse_latex_log
from .notstarted import NAMES, Fault, ended_at_once, explain, sign
from .project import SOURCE_SUFFIXES, TMP_DIR, Project
from .scripts import find_scripts, scripts_supported
from .settings import Settings

BACKENDS = ("auto", "latexmk", "tectonic", "engine")
TOOLS = (
    "latexmk",
    "tectonic",
    "pdflatex",
    "xelatex",
    "lualatex",
    "bibtex",
    "biber",
    "makeindex",
    "synctex",
    "kpsewhich",
    "Rscript",
    "typst",
    "pandoc",
    "texmacs",
)
MAKERS = ("latexmk", "tectonic", "pdflatex", "xelatex", "lualatex", "pdftex", "xetex", "luatex", "typst", "texmacs")  # of the PDF
PLAIN = {"pdflatex": "pdftex", "xelatex": "xetex", "lualatex": "luatex"}
RX_TYPST = re.compile(r"^(?:(?P<file>.+?):(?P<line>\d+):\d+: )?(?P<kind>error|warning): (?P<text>.*)$")
RX_CHUNK = re.compile(r"^\s*<<.*>>=", re.M)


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
    own = tinytex.bin_dir()
    if own:
        dirs.append(str(own))  # last: a TeX that somebody installed on purpose comes first
    return [d for d in dirs if d and os.path.isdir(d)]


def tool_env(base: dict | None = None) -> dict:
    """The environment for TeX and the like: PATH, and where their installers put them.

    OPENTEX_ONLY_PATH leaves it at PATH, for builds that must not see what else is installed."""
    env = tinytex.outside_env() if base is None else dict(base)
    if os.environ.get("OPENTEX_ONLY_PATH"):
        return env
    path = env.get("PATH", "")
    parts = path.split(os.pathsep) if path else []
    for d in _extra_bin_dirs():
        if d not in parts:
            parts.append(d)
    env["PATH"] = os.pathsep.join(parts)
    return env


def which(tool: str) -> str | None:
    found = shutil.which(tool, path=tool_env()["PATH"])
    if tool == "texmacs" and not found and not os.environ.get("OPENTEX_ONLY_PATH"):  # its installers leave the PATH alone
        apps = [Path("/Applications"), Path.home() / "Applications"] if sys.platform == "darwin" else []
        places = [a / "TeXmacs.app/Contents/MacOS/TeXmacs" for a in apps]
        if sys.platform == "win32":
            roots = {os.environ.get(v) for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")} - {None}
            places = [Path(r) / sub / "bin/texmacs.exe" for r in sorted(roots) for sub in ("TeXmacs", "Programs/TeXmacs")]
        found = next((str(p) for p in places if p.is_file()), None)
    return found


def program(tool: str) -> str | None:
    """What to start for a tool: TeXmacs in the background."""
    found = which(tool)
    return without_dock_icon(found) if found and tool == "texmacs" else found


def find_tools() -> dict[str, str | None]:
    return {t: which(t) for t in TOOLS}


def _has_perl(latexmk: str | None) -> bool:
    return bool(latexmk) and (Path(latexmk).parents[2] / "tlpkg" / "tlperl").is_dir()


def resolve_backend(requested: str, engine: str) -> str | None:
    """Pick a backend that is installed. None if nothing usable is found."""
    if requested == "latexmk" and which("latexmk") and which(engine):
        return "latexmk"
    if requested == "tectonic" and which("tectonic"):
        return "tectonic"
    if requested == "engine" and which(engine):
        return "engine"
    # "auto", or the requested backend is missing: take the best one installed.
    # MiKTeX's latexmk is a Perl script; without Perl run the engine directly. TeX Live brings its own.
    if which("latexmk") and which(engine) and (sys.platform != "win32" or which("perl") or _has_perl(which("latexmk"))):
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
    unsettled: bool = False  # a quick run, after which references or the contents want a whole one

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
        permits: set[str] | None = None,
        packages: bool | None = None,
        live: bool = False,
    ):
        self.project = project
        self.engine = engine or project.effective_engine()
        self.requested = backend or project.meta.backend
        self.on_output = on_output
        self.timeout = timeout
        self.permits = Settings.load().permitted(project.root) if permits is None else set(permits)
        self.plain = project.meta.format == "plain"
        self._source = project.meta.main  # what the engine is given: the main file, or its knitted copy
        self._knit_dir: Path | None = None
        self._notes: list[Diagnostic] = []
        self._proc: subprocess.Popen | None = None
        self._cancel = threading.Event()
        self._output: list[str] = []
        self.packages = Settings.load().fetch_packages if packages is None else packages
        self._again = False
        self._fault: Fault | None = None  # the first program for the PDF that did not run
        self._last_run = 0
        self.live = live  # someone is typing: a single run of TeX will do, if there has been a whole one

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
        exe = program(args[0]) or args[0]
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
            self._emit(tr("Could not start {args}: {error}", args=args[0], error=e))
            self._blame(Fault(args[0], exe, error=e))
            return -1
        timer = threading.Timer(self.timeout, self.cancel)
        timer.start()
        try:
            assert self._proc.stdout is not None
            for line in self._proc.stdout:
                self._emit(line.rstrip("\n"))
            code = self._proc.wait()
            if ended_at_once(code):
                self._blame(Fault(args[0], exe, code=code))
            return code
        finally:
            timer.cancel()

    def _blame(self, fault: Fault) -> None:
        if fault.tool in MAKERS and not self._cancel.is_set():
            self._fault = self._fault or fault

    def _not_started(self, tool: str) -> list[Diagnostic]:
        """To be asked when there is neither a new PDF nor a new log."""
        said = "\n".join(self._output)
        if self._cancel.is_set() or not (self._fault or sign(said)):
            return []
        fault = self._fault or Fault(tool, which(tool) or tool)
        return [Diagnostic("error", explain(fault, said), code="no-start")]

    def _tex_env(self) -> dict:
        env = tool_env()
        dirs = ([str(self._knit_dir)] if self._knit_dir else []) + [str(self.project.root)]
        for var in ("BIBINPUTS", "BSTINPUTS", "TEXINPUTS"):
            # A trailing separator = also search the defaults.
            env[var] = os.pathsep.join([*dirs, env.get(var, "")])
        return env

    # ── R code and scripts ──

    def _knit(self, build: Path) -> None:
        """Run the R chunks (<<…>>=) of the sources through knitr, into <build>/knit."""
        files = []
        for rel in self.project.files():
            if rel.endswith(SOURCE_SUFFIXES) and (rel.endswith((".Rnw", ".Rtex")) or RX_CHUNK.search(self.project.read_text(rel))):
                files.append(rel)
        if not files:
            return
        if "r" not in self.permits:
            msg = tr("This document contains R code, which was not run. Allow it with “Compile embedded R code” in the project popover.")
            self._notes.append(Diagnostic("warning", msg, file=files[0], code="r-not-permitted"))
            return
        if not which("Rscript"):
            self._notes.append(
                Diagnostic("error", tr("This document contains R code, but R (Rscript) was not found."), file=files[0], code="no-r")
            )
            return
        # Written with the hidden build files even when the others sit beside the sources.
        out = self.project.root / TMP_DIR / "knit"
        code = (
            "a <- commandArgs(TRUE); knitr::opts_knit$set(base.dir = a[3], root.dir = a[4]); "
            "knitr::opts_chunk$set(fig.path = 'figure/'); invisible(knitr::knit(a[1], a[2], quiet = TRUE))"
        )
        for rel in files:
            dest = out / Path(rel).with_suffix(".tex")
            dest.parent.mkdir(parents=True, exist_ok=True)
            (out / "figure").mkdir(exist_ok=True)
            n = len(self._output)
            if self._run(["Rscript", "-e", code, str(self.project.root / rel), str(dest), str(out), str(self.project.root)], out) != 0:
                why = "\n".join(self._output[n + 1 :][-6:]).strip()
                self._notes.append(Diagnostic("error", tr("The R code failed: {why}", why=why), file=rel, code="r-failed"))
                continue
            if rel == self.project.meta.main:
                self._source = str(dest)
        self._knit_dir = out

    def _scripts(self, stage: str, build: Path, pdf: Path, ok: bool | None = None) -> None:
        if "scripts" not in self.permits or not scripts_supported():
            return
        env = tool_env()
        env.update(
            OPENTEX_PROJECT=str(self.project.root), OPENTEX_MAIN=self.project.meta.main, OPENTEX_BUILD=str(build), OPENTEX_PDF=str(pdf)
        )
        if ok is not None:
            env["OPENTEX_OK"] = "1" if ok else "0"
        for script in find_scripts(stage):
            code = self._run(["bash", str(script)], self.project.root, env)
            if code != 0 and not self._cancel.is_set():
                self._notes.append(
                    Diagnostic(
                        "warning", tr("The script {name} ended with exit code {code}.", name=script.name, code=code), code="script-failed"
                    )
                )

    # ── backends ──

    def _prepare_build_dir(self) -> Path:
        build = self.project.build_dir
        build.mkdir(parents=True, exist_ok=True)
        if build != self.project.root and not (build / ".gitignore").exists():
            (build / ".gitignore").write_text("*\n", encoding="utf-8")
        # \include{chapters/x} writes chapters/x.aux into the output folder: mirror subfolders.
        for rel in self.project.files():
            parent = Path(rel).parent
            if str(parent) != ".":
                (build / parent).mkdir(parents=True, exist_ok=True)
        return build

    def _fetch_missing(self, build: Path, asked: set[str]) -> bool:
        """With TinyTeX: get the packages this run did not find. True if there is reason to run again."""
        if not self.packages or self._cancel.is_set() or not tinytex.is_ours(which(PLAIN[self.engine] if self.plain else self.engine)):
            return False
        log = self._read(build / f"{Path(self.project.meta.main).stem}.log")
        wanted = tinytex.missing(log + "\n" + "\n".join(self._output[self._last_run :]))
        if wanted and not asked:
            texts = (self.project.read_text(f) for f in self.project.files() if f.endswith((*SOURCE_SUFFIXES, ".sty", ".cls")))
            wanted += tinytex.absent("\n".join(texts))
        wanted = [w for w in dict.fromkeys(wanted) if w not in asked]
        if not wanted:
            return False
        asked.update(wanted)
        try:
            packages = [p for p in tinytex.search(wanted, self._emit, self._cancel.is_set) if "=" + p not in asked]
            if not packages:
                return False
            asked.update("=" + p for p in packages)
            tinytex.add(packages, self._emit, self._cancel.is_set)
        except tinytex.TinyTexError as e:
            if not self._cancel.is_set():
                self._emit(str(e))
                why = tr("Is there an internet connection?") if tinytex.can_fetch() else tr("Install wget: TeX's package manager needs it.")
                self._notes.append(
                    Diagnostic("warning", tr("A LaTeX package is missing and could not be fetched. {why}", why=why), code="no-package")
                )
            return False
        return True

    def _latexmk(self, build: Path) -> None:
        flag = {"pdflatex": "-pdf", "xelatex": "-xelatex", "lualatex": "-lualatex"}.get(self.engine, "-pdf")
        args = ["latexmk", flag, "-f", "-interaction=nonstopmode", "-file-line-error", "-synctex=1", f"-outdir={build}"]
        if self.project.meta.bib_tool == "none":
            args.append("-bibtex-")
        if self._again:
            args.append("-g")  # there is a new package: it cannot know
        if "shell" in self.permits:
            args.append("-shell-escape")
        args.append(self._source)
        self._run(args, self.project.root, self._tex_env())

    def _tectonic(self, build: Path) -> None:
        args = ["tectonic", "--outdir", str(build), "--synctex", "--keep-logs", "--keep-intermediates"]
        if "shell" in self.permits:
            args += ["-Z", "shell-escape"]
        args.append(self._source)
        self._run(args, self.project.root)

    def _engine(self, build: Path) -> None:
        main = self.project.meta.main
        stem = Path(main).stem
        exe = PLAIN.get(self.engine, "pdftex") if self.plain else self.engine
        args = [exe, "-synctex=1", "-interaction=nonstopmode", "-file-line-error", f"-output-directory={build}"]
        if "shell" in self.permits:
            args.append("-shell-escape")
        args.append(self._source)
        env = self._tex_env()
        root = str(self.project.root)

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

    # ── while typing ──

    def _can_hurry(self, build: Path, backend: str) -> bool:
        stem = Path(self.project.meta.main).stem
        whole = all((build / f"{stem}.{x}").is_file() for x in ("aux", "pdf"))
        return self.live and whole and backend in ("latexmk", "engine") and self._source == self.project.meta.main and bool(which(self._exe()))

    def _exe(self) -> str:
        return PLAIN.get(self.engine, "pdftex") if self.plain else self.engine

    def _hurry(self, build: Path) -> bool:
        """One run. True if it leaves something to a whole compile: references, the contents, the bibliography."""
        before = self._traces(build)
        args = [self._exe(), "-synctex=1", "-interaction=nonstopmode", "-file-line-error", f"-output-directory={build}"]
        if "shell" in self.permits:
            args.append("-shell-escape")
        self._run([*args, self._source], self.project.root, self._tex_env())
        return self._traces(build) != before

    @staticmethod
    def _traces(build: Path) -> dict[str, bytes]:
        """What TeX writes down for its next run."""
        kinds = {".aux", ".toc", ".lof", ".lot", ".out", ".idx", ".bcf", ".nav"}
        found = {}
        for f in build.rglob("*"):
            if f.suffix in kinds:
                try:
                    found[str(f)] = hashlib.sha256(f.read_bytes()).digest()
                except OSError:
                    pass
        return found

    # ── not TeX ──

    def _typst(self, build: Path, pdf: Path) -> list[Diagnostic]:
        n = len(self._output)
        root = self.project.root
        self._run(["typst", "compile", "--root", str(root), "--diagnostic-format", "short", self.project.meta.main, str(pdf)], root)
        diags: list[Diagnostic] = []
        for line in self._output[n + 1 :]:
            m = RX_TYPST.match(line)
            if m:
                file = m["file"].replace("\\", "/") if m["file"] else None
                diags.append(Diagnostic(m["kind"], m["text"], file=file, line=int(m["line"]) if m["line"] else None, code="typst"))
        return diags

    def _texmacs(self, build: Path, pdf: Path) -> list[Diagnostic]:
        root = self.project.root
        code = self._run(
            ["texmacs", "-s", "-c", str(root / self.project.meta.main), str(pdf), "-q"],
            root,
            {**tool_env(), "QT_QPA_PLATFORM": "offscreen"},
        )
        if code != 0 and not self._cancel.is_set():
            return [
                Diagnostic(
                    "error",
                    tr("TeXmacs ended with exit code {code}. See the output.", code=code),
                    file=self.project.meta.main,
                    code="texmacs",
                )
            ]
        return []

    def texmacs_pdf(self) -> Path:
        """Where the PDF goes, with nothing there now."""
        pdf = self._prepare_build_dir() / f"{Path(self.project.meta.main).stem}.pdf"
        pdf.unlink(missing_ok=True)
        return pdf

    def _run_other(self, fmt: str) -> CompileResult:
        t0 = time.time()
        name, site = {"typst": ("Typst", "typst.app/open-source"), "texmacs": ("GNU TeXmacs", "www.texmacs.org")}[fmt]
        if not which(fmt):
            msg = tr("{name} was not found on this computer. Install it ({site}), then compile again.", name=name, site=site)
            return CompileResult(False, None, message=msg, diagnostics=[Diagnostic("error", msg, code="no-tool")])
        build = self._prepare_build_dir()
        pdf = build / f"{Path(self.project.meta.main).stem}.pdf"
        if fmt == "texmacs":  # it may report success without having written anything
            pdf.unlink(missing_ok=True)
        old = pdf.stat().st_mtime_ns if pdf.is_file() else None
        self._scripts("pre", build, pdf)
        diags = getattr(self, "_" + fmt)(build, pdf)
        fresh = pdf.is_file() and pdf.stat().st_mtime_ns != old
        if not fresh and self._fault:
            diags = self._not_started(fmt)
        errors = any(d.severity == "error" for d in diags)
        if not fresh and not errors and not self._cancel.is_set():
            diags.append(
                Diagnostic("error", tr("{name} made no PDF. See the output.", name=name), file=self.project.meta.main, code="no-pdf")
            )
        ok = fresh and not errors and not self._cancel.is_set()
        if not self._cancel.is_set():
            self._scripts("post", build, pdf, ok)
        res = CompileResult(
            ok, fmt, pdf if pdf.is_file() else None, None, "\n".join(self._output), "\n".join(self._output), self._notes + diags,
            time.time() - t0, self._cancel.is_set(),
        )  # fmt: skip
        if res.cancelled:
            res.message = tr("Compile cancelled.")
        elif any(d.code == "no-start" for d in res.diagnostics):
            res.message = tr("{name} failed to launch. The problems say why, and what to do.", name=NAMES.get(res.backend, "TeX"))
        elif not fresh:
            res.message = tr("No PDF was produced. See the problems and the raw log.")
        elif res.errors:
            res.message = ntr("Compiled with {n} error.", "Compiled with {n} errors.", len(res.errors))
        else:
            res.message = tr(
                "Compiled in {seconds}s with {tool}", seconds=f"{res.duration:.1f}", tool="TeXmacs" if fmt == "texmacs" else fmt
            )
        return res

    @staticmethod
    def _stamp(p: Path) -> int | None:
        return p.stat().st_mtime_ns if p.is_file() else None

    @staticmethod
    def _read(p: Path) -> str:
        try:
            return p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    # ── entry point ──

    def run(self) -> CompileResult:
        if self.project.meta.format in ("typst", "texmacs"):
            return self._run_other(self.project.meta.format)
        t0 = time.time()
        if self.plain:
            backend = "engine" if which(PLAIN.get(self.engine, "pdftex")) else None
        else:
            backend = resolve_backend(self.requested, self.engine)
        if backend is None:
            msg = tr(
                "No TeX installation found. Let OpenTeX set one up (Settings → Compiler, or `opentex install-tex`), "
                "or install TeX Live, MacTeX, MiKTeX or Tectonic."
            )
            return CompileResult(False, None, message=msg, diagnostics=[Diagnostic("error", msg, code="no-tex")])
        build = self._prepare_build_dir()
        stem = Path(self.project.meta.main).stem
        pdf = build / f"{stem}.pdf"
        before = set(self.project.files())
        self._scripts("pre", build, pdf)
        self._knit(build)
        asked: set[str] = set()
        old_log = self._stamp(build / f"{stem}.log")
        hurried = self._can_hurry(build, backend)
        old = pdf.stat().st_mtime_ns if hurried else 0
        unsettled = self._hurry(build) if hurried else False
        while not hurried:
            self._last_run = len(self._output)
            getattr(self, "_" + backend)(build)
            if len(asked) > 200 or not self._fetch_missing(build, asked):
                break
            self._again = True
        new = set(self.project.files()) - before
        self.project.record_generated({f for f in new if not f.endswith((*SOURCE_SUFFIXES, ".bib", ".sty", ".cls"))})

        log = self._read(build / f"{stem}.log")
        extra = "\n".join(self._read(p) for p in (build / f"{stem}.blg",) if p.is_file())
        if backend == "tectonic" or not log:
            log = log + "\n" + "\n".join(self._output)
        files = self.project.files()
        diags = parse_latex_log(log + ("\n" + extra if extra else ""), files, self.project.meta.main)
        diags = self._notes + diags
        fresh = pdf.is_file() and (pdf.stat().st_mtime_ns != old if hurried else pdf.stat().st_mtime >= t0 - 1)
        if backend == "latexmk" and not hurried and pdf.is_file():  # nothing has changed since it was made
            fresh |= any(line.startswith("Latexmk: All targets") and line.endswith("are up-to-date") for line in self._output)
        dead = not fresh and self._stamp(build / f"{stem}.log") == old_log and self._not_started(backend if backend == "tectonic" else self._exe())
        if dead:  # what the log says is from an earlier run
            diags, log = self._notes + dead, "\n".join(self._output)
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
            unsettled=unsettled,
        )
        if res.cancelled:
            res.message = tr("Compile cancelled.")
        elif any(d.code == "no-start" for d in res.diagnostics):
            res.message = tr("{name} failed to launch. The problems say why, and what to do.", name=NAMES.get(res.backend, "TeX"))
        elif not fresh:
            res.message = tr("No PDF was produced. See the problems and the raw log.")
        elif res.errors:
            res.message = ntr("Compiled with {n} error.", "Compiled with {n} errors.", len(res.errors))
        else:
            tool = self._exe() if self.plain or hurried or backend == "engine" else backend
            res.message = tr("Compiled in {seconds}s with {tool}", seconds=f"{res.duration:.1f}", tool=tool)
        if not res.cancelled:
            self._scripts("post", build, pdf, res.ok)
            res.diagnostics += [n for n in self._notes if n not in res.diagnostics]
            res.output = "\n".join(self._output)
        return res


def earlier_result(project: Project) -> CompileResult | None:
    """What the log of the last TeX run says, for a project that is only just being opened."""
    pdf = project.pdf_path()
    log = Compiler._read(pdf.with_suffix(".log"))
    if not log or not pdf.is_file():
        return None
    log += "\n" + Compiler._read(pdf.with_suffix(".blg"))
    found = parse_latex_log(log, project.files(), project.meta.main)
    return CompileResult(not any(d.severity == "error" for d in found), None, pdf=pdf, log=log, diagnostics=found)


def compile_project(project: Project, **kw) -> CompileResult:
    return Compiler(project, **kw).run()
