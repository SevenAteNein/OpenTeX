"""TeX is there but does not run: what that means, why it may be, and what to do about it."""

from __future__ import annotations

import errno
import re
from dataclasses import dataclass
from pathlib import Path

from . import tinytex
from .i18n import tr

NAMES = {"typst": "Typst", "texmacs": "GNU TeXmacs", "context": "ConTeXt"}
RX_LIBRARY = re.compile(
    r"dyld.{0,2000}: (?:Library not loaded|Symbol not found)|error while loading shared libraries|version `GLIBC\S*' not found"
)
RX_FORMAT = re.compile(r"can't find the format file")
# Each shell has its own words for it: dash, bash, and zsh.
_TEX = r"(?:latexmk|tectonic|(?:pdf|xe|lua)?(?:la)?tex|etex|aleph|dvipdfmx|context)(?:\.exe)?"
RX_SCRIPT = re.compile(
    rf"bad interpreter|env: .{0,2000}No such file|\b{_TEX}: (?:command )?not found|command not found: {_TEX}\b|cannot execute: required file not found"
)
RX_DENIED = re.compile(rf"\b{_TEX}: Permission denied|permission denied: \S*{_TEX}\b")
RX_FOREIGN = re.compile(r"Exec format error|cannot execute binary file|Bad CPU type")
SIGNS = (RX_LIBRARY, RX_FORMAT, RX_SCRIPT, RX_FOREIGN, RX_DENIED)
WINDOWS = 0xC0000000  # from here on, Windows ended the program
NO_LIBRARY = (0xC0000135, 0xC0000138, 0xC0000139)


@dataclass
class Fault:
    tool: str
    path: str
    error: OSError | None = None
    code: int = 0

    @property
    def said(self) -> str:
        if self.error:
            return str(self.error)
        return f"exit code {self.code if self.code < WINDOWS else hex(self.code)}"


def ended_at_once(code: int) -> bool:
    """An exit code of the system's or the shell's, not of TeX's."""
    return code < 0 or code in (126, 127) or code >= WINDOWS


def sign(output: str) -> str:
    """The line in which a program between us and TeX, such as latexmk, reports that TeX does not run."""
    return next((line.strip() for line in output.splitlines() if any(rx.search(line) for rx in SIGNS)), "")


def _cause(fault: Fault, line: str) -> str:
    e = fault.error
    if e and (e.errno in (errno.ENOEXEC, 86) or getattr(e, "winerror", None) in (193, 216)) or RX_FOREIGN.search(line):
        return tr("It was made for another kind of computer, or its file is damaged.")
    if e and e.errno in (errno.EACCES, errno.EPERM) or RX_DENIED.search(line):
        return tr("The system does not allow it to run: its permissions are wrong, or a security program such as an antivirus blocks it.")
    if e and e.errno == errno.ENOENT or RX_SCRIPT.search(line):
        return tr("It was moved or removed, or it is a script and the program that runs it, such as Perl, is missing.")
    if fault.code in NO_LIBRARY or RX_LIBRARY.search(line):
        return tr("A library that it needs is missing, or it needs a newer version of your system.")
    if RX_FORMAT.search(line):
        return tr("Its installation is incomplete: the format file, which TeX loads first, is missing.")
    if fault.code == -9:
        return tr("The system ended it at once: its file may be damaged or not trusted, or there was too little memory.")
    return tr("It ended at once, before it had read your document.")


def explain(fault: Fault, output: str) -> str:
    """Paragraphs, the first being the title and the last what to pass on. `Commands` and *menus* are marked."""
    line = sign(output)
    name = NAMES.get(fault.tool, "TeX")
    command = "`" + (f'"{fault.path}"' if " " in fault.path else fault.path) + " --version`"
    steps = [
        tr("Compile again. An update or a virus scan may have been in the way."),
        tr(
            "Open a terminal and run: {command}\nIf that fails too, the problem is {name}, not OpenTeX.",
            command=command,
            name=name,
        ),
    ]
    if tinytex.is_ours(fault.path):
        steps.append(
            tr("Set TeX up anew: delete the folder {folder}, then compile. OpenTeX will offer to install it again.", folder=tinytex.root())
        )
    else:
        steps.append(tr("Update {name}, or install it again.", name=name))
    if name == "TeX":
        steps.append(tr("Until then, choose another backend in *Settings → Compiler*, if you have one."))
    return "\n\n".join(
        [
            tr("{name} failed to launch…", name=name),
            tr(
                "{name} is the program that turns your source into a PDF. It is installed, but your computer could not run it ({tool}), "
                "so nothing was compiled. The cause is not a mistake in your document.",
                name=name,
                tool=f"`{Path(fault.path).name}`",
            ),
            tr("Likely cause: {cause}", cause=_cause(fault, line)),
            tr("What you can do:") + "\n" + "\n".join(f"{n}. {s}" for n, s in enumerate(steps, 1)),
            tr("If you ask for help, include this:") + f"\n`{line or fault.said}`",
        ]
    )
