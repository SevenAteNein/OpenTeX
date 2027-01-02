"""Compile a project with the TeX installed on this machine.

Backends:

* ``latexmk``  – TeX Live / MacTeX / MiKTeX through latexmk (runs BibTeX/Biber
  and makeindex as needed). The default when available.
* ``tectonic`` – the self-contained Tectonic engine (downloads packages on demand).
* ``engine``   – runs pdflatex/xelatex/lualatex directly, then BibTeX or Biber,
  makeindex, and reruns until cross-references settle.

e-TeX and Omega (as Aleph) write DVI, which dvipdfmx turns into the PDF.

Output goes to ``<project>/.tmp`` so the source folder stays clean, or beside the
sources when the project turns that off. Documents in plain TeX always run the
engine directly. ConTeXt, Typst, and TeXmacs documents go to their own programs.

Shell escape, embedded code, and the user's scripts need a permission that is stored in
the user's settings for that folder, never in the project.
"""

from __future__ import annotations

import glob
import hashlib
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import cloud, embedded, pandoc, textfile, tinytex
from .background import without_dock_icon
from .i18n import ntr, tr
from .latex import comment_out_magic
from .logparser import Diagnostic, parse_latex_log
from .notstarted import NAMES, Fault, ended_at_once, explain, sign
from .places import Finder
from .project import SOURCE_SUFFIXES, TMP_DIR, Project, is_text_file
from .scripts import find_scripts, scripts_supported
from .settings import Settings
from .todos import comment_out_todos

BACKENDS = ("auto", "latexmk", "tectonic", "engine")
TOOLS = (
    "latexmk",
    "tectonic",
    "pdflatex",
    "xelatex",
    "lualatex",
    "latex",
    "etex",
    "aleph",
    "dvipdfmx",
    "context",
    "bibtex",
    "biber",
    "makeindex",
    "synctex",
    "kpsewhich",
    "Rscript",
    "python3",
    "racket",
    "scribble",
    "maple",
    "wolframscript",
    "sage",
    "typst",
    "pandoc",
    "texmacs",
)
MAKERS = ("latexmk", "tectonic", "pdflatex", "xelatex", "lualatex", "pdftex", "xetex", "luatex", "latex", "etex", "aleph", "lamed",
          "dvipdfmx", "context", "typst", "texmacs")  # of the PDF  # fmt: skip
PLAIN = {"pdflatex": "pdftex", "xelatex": "xetex", "lualatex": "luatex", "etex": "etex", "omega": "aleph"}
BY_DVI = {"etex": "latex", "omega": "lamed"}  # what they are called when they read LaTeX
SCRIBBLE = (  # its style file, without the packages it would load
    "\\begingroup\\makeatletter\\@for\\x:=packageGraphicx,packageHyperref,renewrmdefault,packageRelsize,packageAmsmath,packageMathabx,packageWasysym,"
    "packageTxfonts,packageTextcomp,packageFramed,packageHyphenat,packageColor,doHypersetup,packageTocstyle,packageCJK\\do"
    "{\\expandafter\\let\\csname\\x\\endcsname\\relax}\\input{scribble/scribble.tex}\\makeatother\n"
)
CODE = ("r", "sympy", "scribble", "maple", "wolfram")  # permissions to run what is embedded in a document
MAY_RUN = ("shell", *CODE)  # what nobody else may cause here
# Packages for graphics and links assume dvips otherwise.
DVIPDFMX = "".join(f"\\PassOptionsToPackage{{dvipdfmx}}{{{p}}}" for p in ("graphics", "graphicx", "color", "xcolor", "hyperref", "geometry"))
DVIPDFMX += "\\def\\pgfsysdriver{pgfsys-dvipdfmx.def}"
RX_TYPST = re.compile(r"^(?:(?P<file>.+?):(?P<line>\d+):\d+: )?(?P<kind>error|warning): (?P<text>.*)$")
RX_CHUNK = re.compile(r"^[^\S\n]*<<.*>>=", re.M)
RX_SAGETEX = re.compile(r"^[^%\n]*\\(?:usepackage|RequirePackage)\s*(?:\[[^\]]{0,5000}\])?\s*\{[^}]{0,2000}\bsagetex\b", re.M)
RX_PYTHONTEX = re.compile(r"^[^%\n]*\\(?:usepackage|RequirePackage)\s*(?:\[[^\]]{0,5000}\])?\s*\{[^}]{0,2000}\bpythontex\b", re.M)
RX_LOST_FONT = re.compile(r"error:.{0,2000}\(type ?\d\w*\): cannot (?:find|open)[^']*''|error:.{0,2000}\(ttf font\): cannot (?:find|open)[^']*''")
RX_CONTEXT = re.compile(r"^(?:tex|lua|mp) error\s*> (?:\w+ error )?on line (?P<line>\d+) in file (?P<file>.+?): (?P<text>.*)$")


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
            *sorted(glob.glob("/Applications/Racket v*/bin"), reverse=True),
            "/Library/Frameworks/Maple.framework/Versions/Current/bin",
            *(f"/Applications/{name}.app/Contents/MacOS" for name in ("Wolfram", "Mathematica", "Wolfram Engine")),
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
            os.path.join(pf, "Racket"),
            *sorted(glob.glob(os.path.join(pf, r"Maple *\bin.X86_64_WINDOWS")), reverse=True),
            os.path.join(pf, r"Wolfram Research\WolframScript"),
            *sorted(glob.glob(os.path.join(pf, r"Wolfram Research\*\*\wolframscript.exe\..")), reverse=True),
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
    if tool == "pandoc" and not found:
        found = pandoc.own()  # an own installation wins
    return found


def first_of(*tools: str) -> str | None:
    """The first of these that is installed: some have another name on Windows."""
    return next((t for t in tools if which(t)), None)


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
    if engine in BY_DVI:
        engine = BY_DVI[engine]
        if not which(engine):
            return None
        requested = "auto" if requested == "tectonic" else requested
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


def _sagetex_sum(code: str) -> str:
    """What SageTeX writes at the end of its results: of which code they are."""
    quiet = (" _st_.goboom", "print('SageT", " _st_.current_tex_line", "_st_.current_tex_line")
    return "%" + hashlib.md5("".join(x for x in code.splitlines(True) if not x.startswith(quiet)).encode()).hexdigest() + "%"


MOST_LINES = 500_000  # that a program may write: the longest books need some ten thousand
MOST_LOG = 6_000_000  # bytes


def end(p: subprocess.Popen) -> None:
    """A program and all that it has started: latexmk alone would leave a TeX behind that goes on for ever."""
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, creationflags=0x08000000, timeout=20)
        else:
            os.killpg(p.pid, signal.SIGTERM)
            threading.Timer(2, _surely, [p.pid]).start()
    except (OSError, subprocess.SubprocessError):
        try:
            p.terminate()
        except OSError:
            pass


def _surely(group: int) -> None:
    try:
        os.killpg(group, signal.SIGKILL)
    except OSError:  # it is gone already
        pass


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
        if not project.main_path.is_file():
            project.decide()  # it may have come, or got its name, since the project was opened
        try:
            cloud.bring([project.main_path])
        except OSError:  # TeX says what it cannot read
            pass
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
            end(p)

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
        kwargs: dict = {"start_new_session": True}  # so that it ends with all that it has started
        if sys.platform == "win32":
            kwargs = {"creationflags": 0x08000000}  # CREATE_NO_WINDOW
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
        if self._cancel.is_set():  # just while it was being started
            end(self._proc)
        timer = threading.Timer(self.timeout, self.cancel)
        timer.daemon = True
        timer.start()
        try:
            assert self._proc.stdout is not None
            n = 0
            for line in iter(lambda: self._proc.stdout.readline(100_000), ""):
                n += 1
                if n > MOST_LINES:
                    self._endless(Path(exe).stem)
                    break
                self._emit(line.rstrip("\n"))
            self._proc.stdout.close()
            code = self._proc.wait()
            if ended_at_once(code):
                self._blame(Fault(args[0], exe, code=code))
            return code
        except BaseException:  # Ctrl+C on the command line
            end(self._proc)
            raise
        finally:
            timer.cancel()

    def _endless(self, tool: str) -> None:
        end(self._proc)
        why = tr(
            "{tool} was stopped: it had written more than half a million lines, and would have gone on. Probably a command in the document calls itself without an end.",
            tool=tool,
        )
        self._emit(why)
        self._notes.append(Diagnostic("error", why, code="endless"))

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
        self._knit_dir = None
        files = []
        for rel in self.project.files():
            if rel.endswith(SOURCE_SUFFIXES) and (rel.endswith((".Rnw", ".Rtex")) or RX_CHUNK.search(self._read(self.project.root / rel))):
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

    # ── Racket, Scribble, Maple, Wolfram, Python, and SageMath ──

    def _embed(self) -> None:
        """Run the code that core/embedded.py knows, and put copies with its results into <build>/knit."""
        texts = {}
        for rel in self.project.files():
            if rel.endswith(SOURCE_SUFFIXES):
                knitted = self._knit_dir / Path(rel).with_suffix(".tex") if self._knit_dir else None
                texts[rel] = self._read(knitted) if knitted and knitted.is_file() else self._read(self.project.root / rel)
        pieces = embedded.find(texts, self.project.meta.main)
        if not pieces:
            return
        out = self.project.root / TMP_DIR / "knit"
        out.mkdir(parents=True, exist_ok=True)
        ran: set[str] = set()
        results: dict[int, str] = {}
        for language in embedded.LANGUAGES:
            ours = [p for p in pieces if p.language == language]
            if not ours:
                continue
            if language in self.permits:
                ran.add(language)
                getattr(self, "_run_" + language)(pieces, out, results)
                continue
            if language == "maple":
                msg = tr("This document contains Maple code, which was not run. Allow it with “Compile embedded Maple code” in the project popover.")
            elif language == "wolfram":
                msg = tr(
                    "This document contains Wolfram code, which was not run. Allow it with “Compile embedded Wolfram Mathematica code” "
                    "in the project popover."
                )
            else:
                msg = tr(
                    "This document contains Scribble or Racket code, which was not run. Allow it with “Compile embedded "
                    "Scribble(/Racket) code” in the project popover."
                )
            self._notes.append(Diagnostic("warning", msg, file=ours[0].file, line=ours[0].line, code=f"{language}-not-permitted"))
        for n, p in enumerate(pieces):
            if p.kind in ("racketcode", "maplecode", "wolframcode") and p.result is not None:
                results[n] = self._result_file(out, n, p.result)
        needs = "\\usepackage{graphicx}\\usepackage{relsize}\\usepackage{textcomp}\\usepackage{framed}\\usepackage{xcolor}"
        links = any(p.kind == "scribble" and re.search(r"\\(?:href|hyper\w+)\b", p.result or "") for p in pieces)
        needs += "\\usepackage{hyperref}" if links else ""
        preamble = needs if any(p.kind == "scribble" and p.result is not None for p in pieces) else ""
        for rel, text in embedded.weave(texts, pieces, ran, results, preamble).items():
            dest = out / Path(rel).with_suffix(".tex")
            dest.parent.mkdir(parents=True, exist_ok=True)
            textfile.write(dest, text, self.project.encoding(), like=self.project.root / rel)
            if rel == self.project.meta.main:
                self._source = str(dest)
        self._knit_dir = out

    def _hide_magic(self) -> None:
        """Lines such as `!TEX program = …` at the beginning, or `#TODO …`, without a %: TeX gets a copy that has one."""
        ours = self._knit_dir is None
        out = self.project.root / TMP_DIR / "magic" if ours else self._knit_dir
        for rel in self.project.files():
            if not rel.endswith(SOURCE_SUFFIXES):
                continue
            dest = out / Path(rel).with_suffix(".tex")
            text = self._read(dest if not ours and dest.is_file() else self.project.root / rel)
            fixed = comment_out_todos(comment_out_magic(text))
            if fixed != text:
                dest.parent.mkdir(parents=True, exist_ok=True)
                textfile.write(dest, fixed, self.project.encoding(), like=self.project.root / rel)
                self._knit_dir = out
                if rel == self.project.meta.main:
                    self._source = str(dest)
            elif ours:
                dest.unlink(missing_ok=True)  # from an earlier run

    @staticmethod
    def _result_file(out: Path, n: int, text: str) -> str:
        (out / f"embedded-{n}.tex").write_text(text + "\n", encoding="utf-8", newline="")
        return f"embedded-{n}"

    def _failed(self, language: str, errors: list[tuple[str, int, str]]) -> None:
        for file, line, why in errors:
            msg = {
                "maple": lambda: tr("The Maple code failed: {why}", why=why),  # noqa: B023
                "wolfram": lambda: tr("The Wolfram code failed: {why}", why=why),  # noqa: B023
            }.get(language, lambda: tr("The Racket code failed: {why}", why=why))()  # noqa: B023
            self._notes.append(Diagnostic("error", msg, file=file, line=line, code=f"{language}-failed"))

    def _run_scribble(self, pieces: list, out: Path, results: dict[int, str]) -> None:
        racket = [p for p in pieces if p.kind in ("racketcode", "racket")]
        texts = [(n, p) for n, p in enumerate(pieces) if p.kind == "scribble"]
        first = min((p for p in pieces if p.language == "scribble"), key=pieces.index)
        if not which("racket") or (texts and not which("scribble")):
            msg = tr("This document contains Scribble or Racket code, but Racket was not found. It is free: {site}", site="racket-lang.org")
            self._notes.append(Diagnostic("error", msg, file=first.file, line=first.line, code="no-racket"))
            return
        if racket:
            script, places = embedded.racket_script(pieces)
            (out / "racket.rkt").write_text(script, encoding="utf-8", newline="")
            n = len(self._output)
            code = self._run(["racket", str(out / "racket.rkt")], self.project.root)
            said = "\n".join(self._output[n + 1 :])
            embedded.take_results(said, pieces)
            if code != 0:
                self._failed("scribble", embedded.racket_errors(said, places, pieces))
        if not texts:
            return
        for n, p in texts:
            (out / f"scribble-{n}.scrbl").write_text(embedded.scribble_source(p), encoding="utf-8", newline="")
        made = out / "scribble"
        n = len(self._output)
        names = [str(out / f"scribble-{n}.scrbl") for n, _ in texts]
        code = self._run(["scribble", "--quiet", "--latex-section", "1", "--dest", str(made), *names], self.project.root)
        said = "\n".join(self._output[n + 1 :])
        if code != 0:
            m = re.search(r"scribble-(\d+)\.scrbl:(\d+):\d*:?\s*(.*)", said)
            p = pieces[int(m[1])] if m and int(m[1]) < len(pieces) else first
            self._failed("scribble", [(p.file, p.line + (int(m[2]) - 1 if m else 0), (m and m[3]) or said.strip().split("\n")[0])])
            return
        for n, p in texts:
            p.result = self._read(made / f"scribble-{n}.tex")
            # Its macros change LaTeX's tables: they must not outlive the piece.
            around = SCRIBBLE + "%s\n\\par\\endgroup"
            results[n] = self._result_file(out, n, around.replace("%s", p.result))

    def _run_maple(self, pieces: list, out: Path, results: dict[int, str]) -> None:
        tool = first_of("maple", "cmaple")
        if not tool:
            first = next(p for p in pieces if p.language == "maple")
            msg = tr("This document contains Maple code, but Maple was not found.")
            self._notes.append(Diagnostic("error", msg, file=first.file, line=first.line, code="no-maple"))
            return
        (out / "maple.mpl").write_text(embedded.maple_script(pieces), encoding="utf-8", newline="")
        n = len(self._output)
        self._run([tool, "-q", str(out / "maple.mpl")], self.project.root)
        self._take("maple", pieces, n)

    def _run_wolfram(self, pieces: list, out: Path, results: dict[int, str]) -> None:
        tool = first_of("wolframscript", "WolframKernel", "MathKernel", "wolfram", "math")
        if not tool:
            first = next(p for p in pieces if p.language == "wolfram")
            msg = tr("This document contains Wolfram code, but neither Mathematica nor the Wolfram Engine was found.")
            self._notes.append(Diagnostic("error", msg, file=first.file, line=first.line, code="no-wolfram"))
            return
        script = out / "wolfram.wl"
        script.write_text(embedded.wolfram_script(pieces), encoding="utf-8", newline="")
        n = len(self._output)
        self._run([tool, *(("-file",) if "script" in tool.lower() else ("-noprompt", "-script")), str(script)], self.project.root)
        self._take("wolfram", pieces, n)

    def _take(self, language: str, pieces: list, since: int) -> None:
        """What a program that goes on after errors printed."""
        said = "\n".join(self._output[since + 1 :])
        embedded.take_results(said, pieces)
        errors = getattr(embedded, f"{language}_errors")(pieces)
        if not errors and embedded.MARK not in said:  # it did not even begin: no licence, for example
            first = next(p for p in pieces if p.language == language)
            errors = [(first.file, first.line, next((x.strip() for x in reversed(said.splitlines()) if x.strip()), "?"))]
        self._failed(language, errors)

    def _pythontex(self, build: Path) -> bool:
        """Python by way of the package pythontex. True if there are results that TeX has not seen yet."""
        rel = self._that_loads(RX_PYTHONTEX)
        stem = Path(self.project.meta.main).stem
        if rel is None or self._cancel.is_set():
            return False
        if "sympy" not in self.permits:
            msg = tr(
                "This document contains Python code, which was not run. Allow it with “Compile embedded SageMath and SymPy-compliant "
                "Python code” in the project popover."
            )
            self._notes.append(Diagnostic("warning", msg, file=rel, code="sympy-not-permitted"))
            return False
        if not (build / f"{stem}.pytxcode").is_file():
            return False
        python, script = which(first_of("python3", "python") or "python3"), self._pythontex_script()
        if not python or not script:
            msg = tr("This document contains Python code, but Python was not found.") if script else tr("The program pythontex was not found. It belongs to the LaTeX package of that name.")
            self._notes.append(Diagnostic("error", msg, file=rel, code="no-python"))
            return False
        made = build / f"pythontex-files-{re.sub(' ', '-', stem)}"

        def state() -> dict[str, bytes]:
            return {f.name: f.read_bytes() for f in made.glob("*") if f.suffix in (".pytxmcr", ".pytxpyg", ".stdout", ".stderr")}

        before, n = state(), len(self._output)
        interpreters = f"python:{python}" + (f", sage:{sage}" if (sage := which("sage")) else "")
        code = self._run([python, script, "--interpreter", interpreters, stem], build)
        said = "\n".join(self._output[n + 1 :])
        self._python_errors(said, code, rel)
        return state() != before

    def _sagetex(self, build: Path) -> bool:
        """SageMath by way of its own package. True if there are results that TeX has not seen yet."""
        rel = self._that_loads(RX_SAGETEX)
        if rel is None or self._cancel.is_set():
            return False
        if "sympy" not in self.permits:
            msg = tr(
                "This document contains SageMath code, which was not run. Allow it with “Compile embedded SageMath and SymPy-compliant "
                "Python code” in the project popover."
            )
            self._notes.append(Diagnostic("warning", msg, file=rel, code="sympy-not-permitted"))
            return False
        stem = Path(self.project.meta.main).stem
        code, results = build / f"{stem}.sagetex.sage", build / f"{stem}.sagetex.sout"
        if not code.is_file():
            return False
        if not which("sage"):
            msg = tr("This document contains SageMath code, but SageMath was not found. It is free: {site}", site="sagemath.org")
            self._notes.append(Diagnostic("error", msg, file=rel, code="no-sage"))
            return False
        if results.is_file() and _sagetex_sum(self._read(code)) in self._read(results):  # of the same code
            return False
        before, n = results.read_bytes() if results.is_file() else b"", len(self._output)
        status = self._run(["sage", code.name], build)
        if status != 0:
            said = "\n".join(self._output[n + 1 :])
            m = re.search(r"Error in Sage code on line (\d+)", said)
            words = [x.strip() for x in said.splitlines() if x.strip() and not x.startswith("****")]
            why = words[-1] if words else str(status)
            self._notes.append(Diagnostic("error", tr("The SageMath code failed: {why}", why=why), file=rel, line=int(m[1]) if m else None, code="sympy-failed"))
        return results.is_file() and results.read_bytes() != before

    def _that_loads(self, package: re.Pattern) -> str | None:
        return next((f for f in self.project.files() if f.endswith(SOURCE_SUFFIXES) and package.search(self._read(self.project.root / f))), None)

    def _pythontex_script(self) -> str | None:
        n = len(self._output)
        self._run(["kpsewhich", "--format=texmfscripts", "pythontex.py"], self.project.root)
        found = next((line.strip() for line in self._output[n + 1 :] if line.strip().endswith("pythontex.py")), None)
        return found if found and Path(found).is_file() else None

    def _python_errors(self, said: str, code: int, rel: str) -> None:
        if m := re.search(r"No module named '?(sympy|pygments)", said):
            msg = tr("Python lacks a module that this document needs: {name}. Install it with: {command}", name=m[1], command=f"python3 -m pip install {m[1]}")
            self._notes.append(Diagnostic("error", msg, file=rel, code="no-python-module"))
            return
        lines = said.splitlines()
        for i, line in enumerate(lines):
            m = re.search(r"\* PythonTeX (?:stderr|code error)[^\n]*?on line (\d+)", line)
            if m:
                block = []
                for more in lines[i + 1 :]:
                    if more and not more.startswith(" "):
                        break
                    block.append(more.strip())
                why = next((b for b in reversed(block) if b), "")
                self._notes.append(Diagnostic("error", tr("The Python code failed: {why}", why=why), file=rel, line=int(m[1]), code="sympy-failed"))
        if code != 0 and not any(n.code == "sympy-failed" for n in self._notes):
            why = next((x.strip() for x in reversed(lines) if x.strip()), str(code))
            self._notes.append(Diagnostic("error", tr("The Python code failed: {why}", why=why), file=rel, code="sympy-failed"))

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
            texts = (self._read(self.project.root / f) for f in self.project.files() if f.endswith((*SOURCE_SUFFIXES, ".sty", ".cls")))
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

    def _lost_font(self) -> bool:
        """LuaTeX remembers fonts by the names of their files, with the place where it saw them, seen from the project then.
        Where another project has the same font in a folder of another name, it looks there and finds nothing. True if it
        has been made to forget the fonts of this one, and can try again."""
        if self._cancel.is_set() or not any(RX_LOST_FONT.search(line) for line in self._output[self._last_run :]):
            return False
        n = len(self._output)
        for var in ("TEXMFCACHE", "TEXMFVAR"):
            self._run(["kpsewhich", "-progname=lualatex", f"-var-value={var}"], self.project.root)
        places = [Path(p) for line in self._output[n:] if not line.startswith("$") for p in line.strip().split(os.pathsep) if p]
        ours = {re.sub(r"[^a-z0-9]+", "-", Path(f).stem.lower()) for f in self.project.files() if f.lower().endswith((".otf", ".ttf", ".ttc"))}
        forgotten = False
        for place in dict.fromkeys(places):
            for f in place.glob("luatex-cache/generic*/fonts/*/*.lu[ac]"):
                if re.sub(r"[^a-z0-9]+", "-", f.stem) in ours:
                    try:
                        f.unlink()  # it makes it anew
                        forgotten = True
                    except OSError:
                        pass
        return forgotten

    def _latexmk(self, build: Path) -> None:
        flag = {"pdflatex": "-pdf", "xelatex": "-xelatex", "lualatex": "-lualatex"}.get(self.engine, "-pdf")
        by_dvi = []
        if self.engine in BY_DVI:
            flag = "-pdfdvi"
            by_dvi = ["-e", f"$latex = q({self._exe()} %O %P);", "-e", "$dvipdf = q(dvipdfmx %O -o %D %S);", f"-usepretex={DVIPDFMX}"]
        args = ["latexmk", flag, *by_dvi, "-f", "-interaction=nonstopmode", "-file-line-error", "-synctex=1", f"-outdir={build}"]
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
        exe = self._exe()
        args = [exe, *([] if self.engine == "omega" else ["-synctex=1"]), "-interaction=nonstopmode", "-file-line-error"]
        args.append(f"-output-directory={build}")
        if "shell" in self.permits:
            args.append("-shell-escape")
        if self.engine in BY_DVI and not self.plain:
            args += [f"-jobname={stem}", f"{DVIPDFMX}\\input{{{Path(self._source).as_posix()}}}"]
        else:
            args.append(self._source)
        env = self._tex_env()
        root = str(self.project.root)

        aux = build / f"{stem}.aux"
        known = self._read(aux)
        self._run(args, self.project.root, env)
        if self.plain:  # nothing there says that the references have changed
            for _ in range(3):
                if self._read(aux) == known:
                    break
                known = self._read(aux)
                self._run(args, self.project.root, env)
        bib = self.project.meta.bib_tool
        ran_bib = False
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
        if self.engine in BY_DVI and (build / f"{stem}.dvi").is_file():
            self._run(["dvipdfmx", "-o", str(build / f"{stem}.pdf"), str(build / f"{stem}.dvi")], self.project.root, env)

    # ── while typing ──

    def _can_hurry(self, build: Path, backend: str) -> bool:
        stem = Path(self.project.meta.main).stem
        whole = all((build / f"{stem}.{x}").is_file() for x in ("aux", "pdf"))
        return self.live and whole and backend in ("latexmk", "engine") and self.engine not in BY_DVI and self._source == self.project.meta.main and bool(which(self._exe()))

    def _exe(self) -> str:
        return PLAIN.get(self.engine, "pdftex") if self.plain else BY_DVI.get(self.engine, self.engine)

    def _need(self, tool: str, package: str) -> None:
        """TinyTeX has some programs in packages of their own."""
        if not which(tool) and self.packages and tinytex.is_ours(which("pdftex")):
            try:
                tinytex.add([package], self._emit, self._cancel.is_set)
            except tinytex.TinyTexError as e:
                self._emit(str(e))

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
        places = pdf.with_suffix(".synctex")
        finder = None
        if not self._cancel.is_set():
            finder = Finder(program("typst") or "typst", root, self.project.meta.main, self.project.files(), tool_env())
        old, t0 = self._stamp(pdf), time.time()
        self._run(["typst", "compile", "--root", str(root), "--diagnostic-format", "short", self.project.meta.main, str(pdf)], root)
        diags: list[Diagnostic] = []
        for line in self._output[n + 1 :]:
            m = RX_TYPST.match(line)
            if m:
                file = m["file"].replace("\\", "/") if m["file"] else None
                diags.append(Diagnostic(m["kind"], m["text"], file=file, line=int(m["line"]) if m["line"] else None, code="typst"))
        if finder and self._stamp(pdf) == old:
            finder.stop()
        elif finder:
            found = finder.result(max(10.0, 4 * (time.time() - t0)), self._cancel.is_set)
            if found:
                places.write_text(found, encoding="utf-8")
            else:  # an older one would point to the wrong places
                places.unlink(missing_ok=True)
        return diags

    def _context(self, build: Path, pdf: Path) -> list[Diagnostic]:
        root, main = self.project.root, self.project.root / self.project.meta.main
        env = tool_env()
        for var in ("TEXINPUTS", "BIBINPUTS"):  # the sandbox lets it read what is in the first
            env[var] = os.pathsep.join([str(root), env.get(var, "")])
        # Its documents can start programs, by Lua too: in the sandbox they cannot.
        safe = [] if "shell" in self.permits else ["--sandbox"]
        args = ["context", *safe, "--synctex", f"--path={root},{main.parent}", str(main)]
        n = len(self._output)
        code = self._run(args, build, env)
        if code != 0 and "unknown script" in "\n".join(self._output[n:]):  # its list of files has never been made
            self._run(["mtxrun", "--generate"], build, env)
            n = len(self._output)
            code = self._run(args, build, env)
        if code != 0 and not self._cancel.is_set() and self._context_errors(n):
            # It stopped at the first error. In this mode it goes on to the end, but writes no SyncTeX.
            n = len(self._output)
            self._run(["context", *safe, "--batchmode", *args[1 + len(safe) :]], build, env)
        return self._context_errors(n)

    def _context_errors(self, since: int) -> list[Diagnostic]:
        found: dict[tuple, Diagnostic] = {}
        root = self.project.root.as_posix()
        for line in self._output[since:]:
            if m := RX_CONTEXT.match(line):
                file = m["file"].replace("\\", "/")
                file = os.path.normpath(file).replace("\\", "/")
                file = file[len(root) + 1 :] if file.startswith(root + "/") else file
                found.setdefault((file, m["line"], m["text"]), Diagnostic("error", m["text"], file=file, line=int(m["line"]), code="context"))
        return list(found.values())

    def _texmacs(self, build: Path, pdf: Path) -> list[Diagnostic]:
        root = self.project.root
        main, env = root / self.project.meta.main, {**tool_env(), "QT_QPA_PLATFORM": "offscreen"}
        code = 0
        if re.search(rb"<\\?(?:bibliography|table-of-contents|the-index|the-glossary|list-of-figures|list-of-tables|bib-list|cite|cite-detail)[*|]", main.read_bytes() if main.is_file() else b""):
            # These are made from the pages, and then change them: set it, collect them, and again, now that all are in their place.
            into, out = (f'(system->url "{Path(p).as_posix()}")'.replace("\\", "") for p in (main, pdf))
            again = f"(generate-all-aux) (update-current-buffer) (print-to-file {out})"
            script = f"(begin (load-buffer {into}) (print-to-file {out}) {again} {again} (quit-TeXmacs))"
            code = self._run(["texmacs", "-s", "-x", script], root, env)
        if not pdf.is_file() and not self._cancel.is_set():
            code = self._run(["texmacs", "-s", "-c", str(main), str(pdf), "-q"], root, env)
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
        name, site = {"typst": ("Typst", "typst.app/open-source"), "texmacs": ("GNU TeXmacs", "www.texmacs.org"),
                      "context": ("ConTeXt", "contextgarden.net")}[fmt]  # fmt: skip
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
        syn = pdf.with_suffix(".synctex")
        ok = fresh and not errors and not self._cancel.is_set()
        if not self._cancel.is_set():
            self._scripts("post", build, pdf, ok)
        res = CompileResult(
            ok, fmt, pdf if pdf.is_file() else None, syn if fmt in ("context", "typst") and syn.is_file() else None, "\n".join(self._output), "\n".join(self._output), self._notes + diags,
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
                "Compiled in {seconds}s with {tool}", seconds=f"{res.duration:.1f}", tool={"texmacs": "TeXmacs", "context": "ConTeXt"}.get(fmt, fmt)
            )
        return res

    @staticmethod
    def _stamp(p: Path) -> int | None:
        return p.stat().st_mtime_ns if p.is_file() else None

    def _read(self, p: Path) -> str:
        return _said(p, self.project.encoding())

    # ── entry point ──

    def run(self) -> CompileResult:
        if not self.project.main_path.is_file():
            msg = tr("The main document, {main}, does not exist.", main=self.project.meta.main)
            hint = tr("Right-click a file in Files, and choose “Set as main document”.")
            return CompileResult(False, None, message=msg, diagnostics=[Diagnostic("error", f"{msg} {hint}", code="no-main")])
        for rel in self.project.files():  # TeX does not wait as long for a drive as this does
            if is_text_file(rel) and cloud.away(self.project.root / rel) and not self._cancel.is_set():
                try:
                    cloud.bring([self.project.root / rel])
                except OSError:  # nor will the others come
                    break
        if self.project.meta.format in ("typst", "texmacs", "context"):
            return self._run_other(self.project.meta.format)
        t0 = time.time()
        if self.engine in BY_DVI:
            self._need("dvipdfmx", "dvipdfmx")
            if self.engine == "omega":
                self._need("aleph", "aleph")
                if not which(self._exe()) and (which("pdftex") or not self.plain):
                    msg = tr("Omega (Aleph) was not found on this computer. TeX Live has it in its package “aleph”.")
                    if not self.plain:
                        msg = tr("Omega can no longer read LaTeX: that needs newer commands than it has. Choose Plain TeX as the document’s format, or another TeX distribution.")
                    return CompileResult(False, None, message=msg, diagnostics=[Diagnostic("error", msg, code="no-omega")])
        if self.plain:
            backend = "engine" if which(self._exe()) else None
        else:
            backend = resolve_backend(self.requested, self.engine)
        if backend is None:
            msg = tr(
                "No TeX installation found. Let OpenTeX set one up (Settings → Compiler, or `opentex install-tex`), "
                "or install TeX Live, MacTeX, MiKTeX, or Tectonic."
            )
            return CompileResult(False, None, message=msg, diagnostics=[Diagnostic("error", msg, code="no-tex")])
        build = self._prepare_build_dir()
        stem = Path(self.project.meta.main).stem
        pdf = build / f"{stem}.pdf"
        before = set(self.project.files())
        self._scripts("pre", build, pdf)
        self._knit(build)
        self._embed()
        self._hide_magic()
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
        if self._lost_font():
            self._again = True
            getattr(self, "_" + backend)(build)
        if any([self._pythontex(build), self._sagetex(build)]):
            self._again = True
            getattr(self, "_" + backend)(build)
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


def _said(log: Path, encoding: str = "") -> str:
    try:
        if (size := log.stat().st_size) > MOST_LOG:  # of a document without an end: how it began, and how it ended
            with log.open("rb") as f:
                first = f.read(MOST_LOG // 2)
                f.seek(size - MOST_LOG // 2)
                return textfile.decode(first + b"\n[...]\n" + f.read(), encoding)
        return textfile.read(log, encoding)
    except OSError:
        return ""


def earlier_result(project: Project) -> CompileResult | None:
    """What the log of the last TeX run says, for a project that is only just being opened."""
    pdf = project.pdf_path()
    log = _said(pdf.with_suffix(".log"))
    if not log or not pdf.is_file():
        return None
    log += "\n" + _said(pdf.with_suffix(".blg"))
    found = parse_latex_log(log, project.files(), project.meta.main)
    return CompileResult(not any(d.severity == "error" for d in found), None, pdf=pdf, log=log, diagnostics=found)


def compile_project(project: Project, **kw) -> CompileResult:
    return Compiler(project, **kw).run()
