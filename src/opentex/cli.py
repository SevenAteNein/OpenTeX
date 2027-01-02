"""Command line: `opentex` opens the app; subcommands work without a GUI.

opentex [PATH]                     open the app (optionally a project, .tex, or .zip)
opentex new NAME [-t TEMPLATE]     create a project from a template
opentex templates                  list templates
opentex compile [PATH]             compile a project and print the problems
opentex import FILE.zip            import an archive as a new project
opentex update                     install the newest version
opentex relaunch                   save, close, and start OpenTeX again, after asking
opentex export [PATH] -o OUT.zip   export a project's sources (or OUT.tar, .tar.gz,
                                   .tar.bz2, .tar.xz), or its document: .pdf .svg .epub .odt .docx .pptx
                                   .html .xhtml .xml .yaml .mml .asciimath .fodt .dbk .tei
opentex doctor                     show the TeX tools OpenTeX can use
opentex install-tex                set up TinyTeX, for those without a TeX
opentex install-desktop-entry      add OpenTeX to the app menu and docks (Linux, BSD) or to Applications (macOS)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from opentex import APP_NAME, VERSION, __version__

_COMMANDS = ("new", "templates", "compile", "import", "parse", "export", "doctor", "gui", "install-tex", "install-desktop-entry", "update", "relaunch", "recognize")


def _projects_dir(arg: str | None) -> Path:
    if arg:
        return Path(arg)
    from opentex.core.settings import Settings

    return Path(Settings.load().projects_dir)


def cmd_templates(_a) -> int:
    from opentex.core.templates import list_templates

    for t in list_templates():
        print(f"{t.id:<14} {t.engine:<9} {t.name} — {t.description}")
    return 0


def cmd_new(a) -> int:
    from opentex.core.project import create_project

    p = create_project(_projects_dir(a.dir), a.name, a.template)
    print(p.root)
    return 0


def cmd_compile(a) -> int:
    from opentex.core import cloud
    from opentex.core.compiler import compile_project
    from opentex.core.project import META_DIR, META_FILE, OTHER_FORMATS, TEX, Project, format_of

    target = Path(a.path).resolve()
    root = target.parent if target.is_file() else target
    cloud.bring([root / META_DIR / META_FILE])  # its settings may be only online
    project = Project(root)
    if target.is_file() and target.suffix in (".tex", *OTHER_FORMATS):
        project.meta.main = target.relative_to(project.root).as_posix()
        project.meta.format = format_of(target, project.meta.format if project.meta.format in TEX else "latex")
    if a.engine:
        project.meta.engine = a.engine
    on_output = (lambda line: print(line, file=sys.stderr)) if a.verbose else None
    res = compile_project(project, backend=a.backend, on_output=on_output, packages=False if a.offline else None)
    if a.json:
        print(
            json.dumps(
                {
                    "ok": res.ok,
                    "backend": res.backend,
                    "pdf": str(res.pdf) if res.pdf else None,
                    "duration": round(res.duration, 2),
                    "message": res.message,
                    "diagnostics": [{k: v for k, v in d.to_dict().items() if k != "raw"} for d in res.diagnostics],
                },
                indent=2,
                default=str,
            )
        )
    else:
        for d in res.diagnostics:
            if d.severity == "badbox" and not a.all:
                continue
            loc = f"{d.file}:{d.line}: " if d.file and d.line else (f"{d.file}: " if d.file else "")
            print(f"{loc}{d.severity}: {d.message}")
        print(res.message)
        if res.pdf:
            print(res.pdf)
    return 0 if res.ok else 1


def cmd_import(a) -> int:
    from opentex.core.zipio import import_zip

    p = import_zip(a.zip, _projects_dir(a.dir), a.name)
    print(p.root)
    return 0


def cmd_export(a) -> int:
    from opentex.core.project import Project
    from opentex.core.zipio import archive_of, export_archive

    p = Project(a.path)
    if a.output and (a.format or not archive_of(a.output)):
        from opentex.core.exports import export
        from opentex.core.translate import TranslateError

        try:
            made = export(p, a.output, a.format or "")
        except TranslateError as e:
            print(e, file=sys.stderr)
            return 1
        print(made.path)
        if made.lost:
            print("left out: " + ", ".join(made.lost), file=sys.stderr)
        return 0
    out = export_archive(p, a.output or f"{p.name}.zip", include_pdf=a.pdf)
    print(out)
    return 0


def cmd_recognize(a) -> int:
    """For core/ocr.py, which runs it several times at once"""
    from opentex.core.ocr import work_on

    work_on(Path(a.pdf), Path(a.out), [int(n) for n in a.pages.split(",")], a.languages, Path(a.data))
    return 0


def cmd_parse(a) -> int:
    from opentex.core.ocr import OF_LOCALE
    from opentex.core.parse import ParseError, parse
    from opentex.core.settings import Settings

    try:
        made = parse(a.file, a.dir or Settings.load().projects_dir, lambda what, share: what and print(f"{share:4.0%} {what}", file=sys.stderr),
                     languages=[OF_LOCALE.get(x.strip(), x.strip()) for x in a.ocr.split(",")] if a.ocr else ())
    except (ParseError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    for note in made.notes:
        print(f"look at this: {note}", file=sys.stderr)
    print(made.root)
    return 0


def cmd_doctor(_a) -> int:
    from opentex.core.compiler import find_tools, resolve_backend
    from opentex.core.paths import config_dir

    print(f"{APP_NAME} {VERSION} on Python {sys.version.split()[0]} ({sys.platform})")
    tools = find_tools()
    for name, path in tools.items():
        print(f"  {'✓' if path else '✗'} {name:<10} {path or '-'}")
    for eng in ("pdflatex", "xelatex", "lualatex", "etex"):
        print(f"  auto backend for {eng}: {resolve_backend('auto', eng) or 'none'}")
    try:
        import PySide6

        print(f"  ✓ PySide6 {PySide6.__version__}")
    except ImportError:
        print("  ✗ PySide6 (needed for the app; the CLI works without it)")
    try:
        from opentex.gui.pdfview import pdf_backend_available

        print(f"  PDF rendering: {pdf_backend_available() or 'unavailable (install PyMuPDF)'}")
    except ImportError:
        pass
    print(f"  config: {config_dir()}")
    from importlib import resources

    print(f"  Noctalia template: {resources.files('opentex') / 'data' / 'noctalia' / 'opentex.json'}")
    if not (tools["latexmk"] or tools["pdflatex"] or tools["tectonic"]):
        print(
            "\nNo TeX found. `opentex install-tex` sets up a small one (TinyTeX), or install TeX Live, MacTeX (macOS),\n"
            "MiKTeX (Windows) or Tectonic."
        )
        return 1
    return 0


def cmd_install_tex(_a) -> int:
    from opentex.core import tinytex

    last = ""

    def say(what: str, _how: float) -> None:
        nonlocal last
        if what != last:
            print(what, end="\n" if not sys.stdout.isatty() else "\033[K\r", flush=True)
            last = what

    already = tinytex.installed()
    try:
        where = tinytex.install(say)
    except tinytex.TinyTexError as e:
        print(f"\n{e}", file=sys.stderr)
        return 1
    print(f"\nTinyTeX {'was already' if already else 'is'} in {where}")
    return 0


def cmd_install_desktop_entry(_a) -> int:
    from opentex.core.desktop import install_desktop_entry
    from opentex.core.macapp import install_app

    print(install_app() if sys.platform == "darwin" else install_desktop_entry(force=True))
    return 0


def cmd_update(a) -> int:
    from opentex.core import relaunch
    from opentex.core import updates as u
    from opentex.core.settings import Settings

    way = u.find_way()
    try:
        version = u.newest(way)
        if not version or not u.is_newer(version):
            print(f"{APP_NAME} {VERSION} is the newest version.")
            return 0
        if not u.is_tested(way, version):
            print(f"{APP_NAME} {version} has not passed its tests yet. This is {VERSION}. Try again later.")
            return 0
        print(f"{APP_NAME} {version} is available. This is {VERSION}.")
        if a.check:
            return 0
        if way.flake:
            folder = u.find_flake(Settings.load().update_flake)
            print("It is part of your own flake. To update it:\n")
            print(u.flake_script(way, folder or Path("/path/to/your/flake")))
            return 1
        if not way.alone:
            print("Update it with what installed it: " + ("git pull" if way.kind == u.SOURCE else "your package manager"))
            return 1
        said = [""]

        def say(text: str) -> None:
            if text != said[0]:
                print(text)
                said[0] = text

        if sys.platform == "win32":  # this very program is in the way
            question = f"{APP_NAME} has to close for it. Save all open documents, close it, and start it again afterwards?"
            again, projects = relaunch.yes(question if relaunch.open_ones() else f"Start {APP_NAME} afterwards?"), []
            if way.kind == u.APP:
                u.install(way, version, say)
            if again:
                projects = relaunch.close_all()
            restart = [*u.restart_command(way), *(["gui", projects[0]] if projects and projects[0] else [])]
            u.finish_on_windows(way, restart if again else None)
            print(f"It goes on once this command has ended. The log: {u.log_file()}")
            return 0
        command = u.install(way, version, say)
        print(f"{APP_NAME} {version} is installed.")
        relaunch.offer(command)
        return 0
    except relaunch.StillOpen:
        print(f"{APP_NAME} is still open. Close it, then try again.", file=sys.stderr)
        return 1
    except u.UpdateError as e:
        print(e, file=sys.stderr)
        return 1


def cmd_relaunch(_a) -> int:
    from opentex.core import relaunch
    from opentex.core.macapp import _command

    relaunch.offer([sys.executable] if getattr(sys, "frozen", False) else _command())
    return 0


def cmd_gui(a) -> int:
    try:
        from opentex.gui.app import leave, run
    except ImportError as e:
        if ".so" in str(e):  # PySide6 is there, a library of the system is not
            print(f"The desktop app needs a system library: {e}\nSee https://github.com/SevenAteNein/OpenTeX#how-to-install", file=sys.stderr)
        else:
            print(f"The desktop app needs PySide6 ({e}). Install it with: pip install 'opentex[gui]'", file=sys.stderr)
        return 1
    leave(run(open_path=getattr(a, "path", None)))


def build_parser() -> argparse.ArgumentParser:
    from opentex.core.exports import FORMATS

    ap = argparse.ArgumentParser(prog="opentex", description=f"{APP_NAME}: a local-first LaTeX studio.")
    # The version is the last word: the updates of older ones look for it there.
    ap.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    sub = ap.add_subparsers(dest="command")
    p = sub.add_parser("gui", help="open the app")
    p.add_argument("path", nargs="?")
    sub.add_parser("templates", help="list project templates")
    p = sub.add_parser("new", help="create a project from a template")
    p.add_argument("name")
    p.add_argument("-t", "--template", default="article")
    p.add_argument("-d", "--dir", help="parent folder (default: the projects folder from settings)")
    p = sub.add_parser("compile", help="compile a project")
    p.add_argument("path", nargs="?", default=".")
    p.add_argument("--offline", action="store_true", help="fetch no missing LaTeX packages (TinyTeX)")
    p.add_argument("-b", "--backend", choices=("auto", "latexmk", "tectonic", "engine"))
    p.add_argument("-e", "--engine", choices=("pdflatex", "xelatex", "lualatex", "etex", "omega"))
    p.add_argument("-v", "--verbose", action="store_true", help="stream the TeX output")
    p.add_argument("-a", "--all", action="store_true", help="include bad boxes")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p = sub.add_parser("import", help="import a .zip (e.g. from Overleaf)")
    p.add_argument("zip")
    p.add_argument("-n", "--name")
    p.add_argument("-d", "--dir")
    p = sub.add_parser("parse", help="make a LaTeX project of a PDF, .docx, .odt, .rtf, .epub, .html, .md, or (with LibreOffice) .doc file")
    p.add_argument("file")
    p.add_argument("-d", "--dir", help="where the project's folder goes")
    p.add_argument("--ocr", metavar="LANGUAGES", help="recognize the text of scanned pages in these, such as de,en")
    p = sub.add_parser("recognize")
    for name in ("pdf", "out", "--pages", "--languages", "--data"):
        p.add_argument(name)
    p = sub.add_parser("export", help="export a project as .zip, .tar, .tar.gz, .tar.bz2, or .tar.xz, or its document: .pdf, .svg, .docx, .html, .xml, … (see --format)")
    p.add_argument("path", nargs="?", default=".")
    p.add_argument("-o", "--output")
    p.add_argument("-f", "--format", choices=FORMATS, help="if the name's ending does not tell, as with .xml")
    p.add_argument("--pdf", action="store_true", help="include the compiled PDF")
    sub.add_parser("doctor", help="check the TeX installation")
    p = sub.add_parser("update", help="install the newest version of OpenTeX")
    p.add_argument("--check", action="store_true", help="only say whether there is one")
    sub.add_parser("relaunch", help="save what is open, close OpenTeX, and start it again, after asking")
    sub.add_parser("install-tex", help="set up TinyTeX, a small TeX Live, in your own folders")
    sub.add_parser("install-desktop-entry", help="add OpenTeX to the app menu and docks (Linux, BSD) or to Applications (macOS)")
    return ap


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    for stream in (sys.stdout, sys.stderr):  # a Windows console may not know ✓
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    # `opentex some/path` opens the app at that path.
    if argv and not argv[0].startswith("-") and argv[0] not in _COMMANDS:
        argv = ["gui", *argv]
    a = build_parser().parse_args(argv)
    handlers = {
        "templates": cmd_templates,
        "new": cmd_new,
        "compile": cmd_compile,
        "import": cmd_import,
        "parse": cmd_parse,
        "recognize": cmd_recognize,
        "export": cmd_export,
        "doctor": cmd_doctor,
        "gui": cmd_gui,
        "install-tex": cmd_install_tex,
        "update": cmd_update,
        "relaunch": cmd_relaunch,
        "install-desktop-entry": cmd_install_desktop_entry,
        None: cmd_gui,
    }
    return handlers[a.command](a)
