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
def test_files_are_up_to_date():
    done = subprocess.run([sys.executable, str(ROOT / "scripts/messages.py"), "--check"], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize("po", FILES, ids=lambda f: f.stem)
def test_placeholders(po):
    texts, head = i18n.parse(po.read_text(encoding="utf-8"))
    assert texts and head["Language"] == po.stem and head["X-Language-Name"]
    for text, said in texts.items():
        if "<p>" in text:  # the help pages, with TeX's braces
            continue
        for one in said if isinstance(said, list) else [said]:
            assert set(re.findall(r"\{\w*\}", one)) <= set(re.findall(r"\{\w*\}", text)) | {"{n}"}, text


def test_german_is_complete():
    pot = (ROOT / "src/opentex/data/languages/opentex.pot").read_text(encoding="utf-8")
    wanted = {i18n.parse(b + '\nmsgstr "x"')[0].popitem()[0] for b in re.findall(r'(?ms)^(msgid .*?)\n(?:msgid_plural|msgstr)', pot)[1:]}
    assert len(wanted) > 400 and wanted <= set(i18n.parse(FILES[0].read_text(encoding="utf-8"))[0])


def test_translating():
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
