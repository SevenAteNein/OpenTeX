import os
import sys

import pytest

from opentex.core.compiler import Compiler
from opentex.core.notstarted import Fault, explain, sign
from opentex.core.project import create_project

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="its stand-ins for TeX are shell scripts")
# By its path: a shell that cannot run the first pdflatex of the PATH takes the next, a real one.
LATEXMK = '#!/bin/sh\nfor a; do :; done\n"${0%/*}/pdflatex" $a\nexit 12\n'
KINDS = {
    "foreign": (b"\x7fELF\x02\x01\x01" + b"\0" * 200, "another kind of computer"),
    "script": (b"#!/nowhere/perl\n", "such as Perl"),
    "library": (b"#!/bin/sh\necho 'dyld[7]: Library not loaded: @rpath/libz.dylib'\nkill -6 $$\n", "library"),
    "killed": (b"#!/bin/sh\nkill -9 $$\n", "ended it at once"),
    "format": (b"#!/bin/sh\necho \"I can't find the format file \\`pdflatex.fmt'!\"\nexit 1\n", "format file"),
}


@pytest.fixture
def tex(tmp_path, monkeypatch):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    monkeypatch.setenv("OPENTEX_ONLY_PATH", "1")
    monkeypatch.setenv("PATH", os.pathsep.join([str(bin_), "/bin", "/usr/bin"]))

    def put(name, data):
        (bin_ / name).write_bytes(data if isinstance(data, bytes) else data.encode())
        (bin_ / name).chmod(0o755)

    return put


@pytest.mark.parametrize("kind", KINDS)
def test_says_why_tex_did_not_start(tmp_path, tex, kind):
    data, cause = KINDS[kind]
    tex("pdflatex", data)
    p = create_project(tmp_path, "p", "blank")
    old = p.build_dir / "main.log"
    old.parent.mkdir(exist_ok=True)
    old.write_text("! Undefined control sequence.\nl.3 \\old\n")  # an earlier run's: it says nothing about this one
    r = Compiler(p, backend="engine", packages=False).run()
    assert not r.ok and [d.code for d in r.errors] == ["no-start"]
    text = r.errors[0].message
    assert cause in text and "--version" in text and "not a mistake in your document" in text
    assert r.message.startswith("TeX failed to launch.")


def test_says_so_through_latexmk(tmp_path, tex):
    tex("pdflatex", b"#!/nowhere/perl\n")
    tex("latexmk", LATEXMK)
    r = Compiler(create_project(tmp_path, "p", "blank"), backend="latexmk", packages=False).run()
    assert r.backend == "latexmk" and [d.code for d in r.errors] == ["no-start"]


def test_other_failures_are_not_blamed_on_the_start(tmp_path, tex):
    crash = "#!/bin/sh\nfor a; do case $a in -output-directory=*) d=${a#*=};; esac; done\necho '! Emergency stop.' >$d/main.log\n%s\n"
    p = create_project(tmp_path, "p", "blank")
    for end in ("kill -11 $$", "exit 1"):
        tex("pdflatex", crash % end)
        r = Compiler(p, backend="engine", packages=False).run()
        assert not r.ok and "no-start" not in [d.code for d in r.diagnostics]


def test_typst_too(tmp_path, tex):
    tex("typst", b"#!/nowhere/typst\n")
    p = create_project(tmp_path, "p", "blank")
    p.meta.format = "typst"
    r = Compiler(p).run()
    assert [d.code for d in r.errors] == ["no-start"] and r.message.startswith("Typst failed to launch.")


@pytest.mark.parametrize(
    "line, cause",
    [
        ("sh: 1: pdflatex: not found", "such as Perl"),  # dash
        ("sh: line 1: /opt/tex/bin/xelatex: cannot execute: required file not found", "such as Perl"),  # bash 5.2
        ("sh: /opt/tex/bin/pdflatex: /nowhere/perl: bad interpreter: No such file or directory", "such as Perl"),  # bash before it
        ("zsh:1: command not found: lualatex", "such as Perl"),
        ("sh: 1: pdflatex: Permission denied", "does not allow it to run"),
        ("sh: 1: pdflatex: Exec format error", "another kind of computer"),
        ("pdflatex: error while loading shared libraries: libz.so.1: cannot open shared object file", "library"),
    ],
)
def test_the_words_of_each_shell(line, cause):
    said = f"$ latexmk main.tex\n{line}\nLatexmk: Errors"
    assert sign(said) == line and cause in explain(Fault("pdflatex", "/opt/tex/bin/pdflatex"), said)


def test_what_tex_says_itself_is_no_sign():
    for line in ("! LaTeX Error: File `none.sty' not found.", "sh: 1: biber: not found", "LaTeX Warning: Citation `a' undefined"):
        assert not sign(line)


def test_the_report_in_the_issues_tab():
    pytest.importorskip("PySide6")
    from opentex.gui.launchreport import launch_report

    shown = launch_report(
        "TeX failed to launch…\n\nRun `a <b> * c *`\nor see *Settings → Compiler*.\n\nInclude this:\n`dyld: x`", "<b>Error</b>"
    )
    assert "<b>Error</b>" in shown and "align='center'" in shown and shown.count("align='right'") == 1
    assert ">a &lt;b&gt; * c *</span>" in shown and "<i>Settings → Compiler</i>" in shown
    assert shown.index("align='right'") < shown.index("Include this:")
