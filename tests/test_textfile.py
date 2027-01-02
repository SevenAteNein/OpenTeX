"""Documents that are not in UTF-8 keep their encoding, their line endings, and everything else that OpenTeX does not change."""

import os

import pytest

from opentex.core import textfile
from opentex.core.project import create_project


@pytest.mark.parametrize(
    "option,encoding,word",
    [
        ("latin1", "latin_1", "Größe"), ("ansinew", "cp1252", "“Größe” – 5 €"), ("latin9", "iso8859_15", "Œuvre €"), ("applemac", "mac_roman", "Größe"),
        ("cp1251", "cp1251", "Привет"), ("koi8-r", "koi8_r", "Привет"), ("utf8", "utf_8", "Größe 😀"),
    ],
)  # fmt: skip
def test_it_stays_what_it_says(tmp_path, option, encoding, word):
    f = tmp_path / "main.tex"
    text = f"\\documentclass{{article}}\n\\usepackage[{option}]{{inputenc}}\n{word}\n"
    f.write_bytes(text.encode(encoding))
    assert textfile.read(f) == text
    assert textfile.write(f, text + "x\n") == ("", "") and f.read_bytes() == (text + "x\n").encode(encoding)


def test_without_a_word_about_it(tmp_path):
    f = tmp_path / "a.tex"
    for data in ("für – “x”\n".encode("cp1252"), b"caf\xe9 \x81\xff\n", "für\n".encode(), b"\xef\xbb\xbff\xc3\xbcr\n", "für\n".encode("utf-16"), b"one\r\ntwo\r\n", b"one\r\ntwo\n"):
        f.write_bytes(data)
        text = textfile.read(f)
        textfile.write(f, text + "x")
        assert textfile.read(f) == text + "x"
        if b"two\n" not in data:
            x = "x".encode("utf-16-le") if data[:2] == b"\xff\xfe" else b"x"
            assert f.read_bytes() == data + x


def test_the_first_umlaut_of_a_latin_1_document(tmp_path):
    f = tmp_path / "a.tex"
    text = "\\usepackage[latin1]{inputenc}\n"
    f.write_bytes(text.encode())
    textfile.write(f, text + "ä")
    assert f.read_bytes() == text.encode() + b"\xe4"
    (tmp_path / "chapter.tex").write_bytes(b"plain\n")
    textfile.write(tmp_path / "chapter.tex", "ä", "latin_1")  # which its main document says
    assert (tmp_path / "chapter.tex").read_bytes() == b"\xe4"


def test_a_letter_that_it_does_not_have(tmp_path):
    f = tmp_path / "a.tex"
    f.write_bytes("für\n".encode("latin-1"))
    assert textfile.write(f, "für ж\n") == ("cp1252", "ж") and f.read_bytes() == "für ж\n".encode()
    assert textfile.write(f, "a\ud83d") == ("", "\ud83d") and f.read_bytes() == b"a?"  # half of an emoji


def test_a_full_disk_takes_nothing(tmp_path, monkeypatch):
    f = tmp_path / "a.tex"
    f.write_bytes(b"old\n")
    write, tried = type(f).write_bytes, []

    def full(self, data):
        if not tried:
            tried.append(write(self, b""))
            raise OSError(28, "No space left on device")
        return write(self, data)

    monkeypatch.setattr(type(f), "write_bytes", full)
    with pytest.raises(OSError):
        textfile.write(f, "new and longer")
    assert f.read_bytes() == b"old\n"


def test_a_project_in_latin_1(tmp_path):
    p = create_project(tmp_path, "Old", "blank")
    (p.root / "main.tex").write_bytes("\\documentclass{article}\n\\usepackage[latin1]{inputenc}\n\\begin{document}\\input{b}\\end{document}\n".encode("latin-1"))
    (p.root / "b.tex").write_bytes(b"x\n")
    p.write_text("b.tex", "Größe\n")
    assert (p.root / "b.tex").read_bytes() == "Größe\n".encode("latin-1") and p.read_text("b.tex") == "Größe\n"


@pytest.mark.skipif(os.name == "nt", reason="Links need rights there")
def test_a_link_stays_one(tmp_path):
    (tmp_path / "real.json").write_text("{}")
    (tmp_path / "link.json").symlink_to(tmp_path / "real.json")
    textfile.whole(tmp_path / "link.json", "[]")
    assert (tmp_path / "link.json").is_symlink() and (tmp_path / "real.json").read_text() == "[]" and not list(tmp_path.glob(".*"))
