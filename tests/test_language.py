"""The languages of the interface, and the pieces of the window that came with them."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

from opentex.core import i18n

ROOT = Path(__file__).resolve().parent.parent
FILES = sorted((ROOT / "src/opentex/data/languages").glob("*.po"))


@pytest.fixture(autouse=True)
def english():
    yield
    i18n.use("en")


@pytest.mark.skipif(not (ROOT / "scripts").is_dir(), reason="the sources only")
def test_template_is_up_to_date():
    done = subprocess.run([sys.executable, str(ROOT / "scripts/messages.py"), "--check"], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize("po", FILES, ids=lambda f: f.stem)
def test_placeholders(po):
    texts, head = i18n.parse(po.read_text(encoding="utf-8"))
    assert head["Language"] == po.stem and head["X-Language-Name"]
    for text, said in texts.items():
        if "<p>" in text:  # the help pages, with TeX's braces
            continue
        for one in said if isinstance(said, list) else [said]:
            assert set(re.findall(r"\{\w*\}", one)) <= set(re.findall(r"\{\w*\}", text)) | {"{n}"}, text


@pytest.mark.skipif(not (ROOT / "scripts").is_dir(), reason="the sources only")
def test_updating_keeps_what_translators_wrote(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import messages

    head = '# Translators: Ada\nmsgid ""\nmsgstr ""\n"Language: xx\\n"\n"X-Generator: Weblate 5\\n"\n'
    wrapped = '#: a.py b.py\nmsgid ""\n"A long "\n"text"\nmsgstr ""\n"Ein langer "\n"Text"\n'
    unsure = '# a remark\n#, fuzzy\n#| msgid "Opn"\nmsgid "Open"\nmsgstr "Offen"\n'
    old = "\n".join([head, wrapped, unsure, 'msgid "Gone"\nmsgstr "Weg"\n'])
    found = {"A long text": (None, {"a.py"}), "Open": (None, {"a.py"}), "New": (None, {"a.py"}), "{n} file": ("{n} files", {"a.py"})}
    assert messages.differences(old, found) == (["New", "{n} file"], ["Gone"])
    new = messages.merged(old, found)
    assert all(part in new for part in (head, wrapped, unsure)) and "Gone" not in new
    assert messages.differences(new, found) == ([], []) and messages.merged(new, found) == new
    texts, _ = i18n.parse(new)
    assert texts == {"A long text": "Ein langer Text"}  # neither the unsure nor the empty ones


def test_translating(own_german):
    assert i18n.tr("Settings") == "Settings" and i18n.ntr("{n} error", "{n} errors", 2) == "2 errors"
    i18n.use("de")
    assert i18n.tr("Settings") == "Einstellungen" and i18n.tr("Source at {size} pt", size=14) == "Quelltext in 14 pt"
    assert [i18n.ntr("{n} warning", "{n} warnings", n) for n in (0, 1, 2)] == ["0 Warnungen", "1 Warnung", "2 Warnungen"]
    assert i18n.tr("No such text") == "No such text"
    i18n._texts["Hi {name}"] = "Hallo {nmae}"  # a slip of the translator
    assert i18n.tr("Hi {name}", name="Ada") == "Hi Ada"
    assert i18n.best(["de-AT", "en"]) == "de" and i18n.best(["fr-FR"]) == "en" and i18n.best(["fr", "de"]) == "de"
    i18n.use("../de")
    assert i18n.language() == "en"


def test_reader():
    texts, head = i18n.parse(
        'msgid ""\nmsgstr ""\n"Language: xx\\n"\n\n#, fuzzy\nmsgid "a"\nmsgstr "b"\n\nmsgid "c"\nmsgstr ""\n\nmsgid ""\n"d\\n"\n"\\"e\\""\nmsgstr "f"\n'
    )
    assert head == {"Language": "xx"} and texts == {'d\n"e"': "f"}
