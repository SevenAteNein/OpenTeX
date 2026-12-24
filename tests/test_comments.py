"""Comments and the passages they are about."""

import json

from opentex.core import ot
from opentex.core.comments import PRIVATE, SHARED, Comments, locate
from opentex.core.project import create_project


def _new(tmp_path):
    p = create_project(tmp_path, "Notes", "article")
    return p, Comments(p)


def _add(cs, text, quote, private=False, file="main.tex"):
    a = text.index(quote)
    action = cs.add(file, a, a + len(quote), quote, "Ada", "Why?", private)
    assert cs.apply(action)
    return cs.all[action["c"]["id"]]


def test_saved_and_private_apart(tmp_path):
    p, cs = _new(tmp_path)
    c, mine = _add(cs, "one two three", "two"), _add(cs, "one two three", "three", private=True)
    assert cs.apply(cs.reply(c.id, "Grace", "Because 𝔸.")) and cs.apply(cs.resolve(c.id, True))
    cs.save()
    assert mine.id not in (p.meta_dir / SHARED).read_text(encoding="utf-8") and mine.id in (p.meta_dir / PRIVATE).read_text(
        encoding="utf-8"
    )
    assert PRIVATE in (p.meta_dir / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert not [f for f in p.files() if "comment" in f]
    again = Comments(p)
    assert again.all == cs.all and again.all[c.id].replies[0].text == "Because 𝔸."
    assert [d["id"] for d in again.shareable("Ada")] == [c.id]
    assert again.apply(again.delete(c.id))
    again.save()
    assert list(Comments(p).all) == [mine.id]


def test_unreadable_file_is_kept(tmp_path):
    p, cs = _new(tmp_path)
    p.meta_dir.mkdir(exist_ok=True)
    (p.meta_dir / SHARED).write_text("<<<<<<< HEAD\n[")
    cs = Comments(p)
    _add(cs, "abc", "b")
    cs.save()
    assert [f.read_text(encoding="utf-8") for f in p.meta_dir.glob("comments-unreadable-*")] == ["<<<<<<< HEAD\n["]


def test_passages_are_found_again(tmp_path):
    _, cs = _new(tmp_path)
    old = "the cat. the cat sat on the mat."
    c = _add(cs, old, "cat sat on the mat")
    new = "Once, " + old
    cs.place(c, new)
    assert new[c.start : c.end] == "cat sat on the mat"
    # Edits made in OpenTeX change what the passage says.
    newer = new.replace("sat", "slept")
    assert cs.shift("main.tex", ot.diff(new, newer), newer)
    assert c.quote == newer[c.start : c.end] == "cat slept on the mat"
    # Deleted, and brought back by undo.
    gone = newer.replace(c.quote, "")
    cs.shift("main.tex", ot.diff(newer, gone), gone)
    assert c.lost and c.quote == "cat slept on the mat"
    cs.shift("main.tex", ot.diff(gone, newer), newer)
    assert newer[c.start : c.end] == "cat slept on the mat"
    assert locate("a b a b a", 4, "a") == (4, 5) and locate("a b", 0, "x") is None and locate("a......b", 0, "b", 3) is None


def test_renamed_files(tmp_path):
    _, cs = _new(tmp_path)
    c, d = _add(cs, "abc", "b", file="parts/one.tex"), _add(cs, "abc", "b", file="parts2/one.tex")
    assert cs.renamed("parts", "chapters") and (c.file, d.file) == ("chapters/one.tex", "parts2/one.tex")


def test_malformed_actions(tmp_path):
    _, cs = _new(tmp_path)
    good = cs.add("main.tex", 0, 1, "a", "Eve", "x")
    for change in ({"id": "../x"}, {"start": -1}, {"start": 5}, {"end": 1.5}, {"file": 3}, {"text": None}, {"replies": [1]}):
        assert not cs.apply({"do": "add", "c": {**good["c"], **change}})
    for bad in ({}, {"do": "x", "id": "00000000"}, {"do": "add"}, {"do": "add", "c": 3}, {"do": "delete", "id": [1]}):
        assert not cs.apply(bad)
    assert cs.apply({"do": "add", "c": {**good["c"], "created": float("nan"), "text": "a\x00b"}}) and not cs.apply(good)
    c = cs.all[good["c"]["id"]]
    assert c.text == "ab" and c.created > 0
    json.dumps(cs.shareable(""), allow_nan=False)
