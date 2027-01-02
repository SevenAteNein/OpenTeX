import random

from opentex.core.merge import changes, merge, union


def test_both_changes_are_there():
    base = "One line.\nAnother line with words.\nThe end.\n"
    assert merge(base, base.replace("One", "1"), base.replace("end", "END")) == "1 line.\nAnother line with words.\nThe END.\n"
    assert merge(base, base.replace("with words", "with many words"), base.replace("Another", "A second")) == "One line.\nA second line with many words.\nThe end.\n"
    assert merge(base, base, "x") == "x" and merge(base, "x", base) == "x" and merge(base, "x", "x") == "x"


def test_the_same_change_is_made_once():
    base = "a b c\n"
    assert merge(base, "a new b c\n", "a new b c\nmore\n") == "a new b c\nmore\n"
    # What was sent, and arrived, though nobody said so any more; and what was typed after it
    assert merge("Text. ", "Text. Sent and typed on", "Text. Sent") == "Text. Sent and typed on"


def test_writing_beside_something_is_no_change_of_it():
    base = "First. Second. Third.\n"
    assert merge(base, "First. New. Second. Third.\n", "Second. Third.\n") == "New. Second. Third.\n" == merge(base, "Second. Third.\n", "First. New. Second. Third.\n")
    assert merge(base, "First. New. Second. Third.\n", "First. Third.\n") == "First. New. Third.\n"


def test_different_words_in_one_place_are_both_kept():
    said = merge("the red house\n", "the green house\n", "the blue house\n")
    assert "green" in said and "blue" in said and "red" not in said


def test_nothing_is_lost():
    rng = random.Random(2)
    for n in range(400):
        base = "".join(rng.choice(["word", " ", "\n", "ä", ".", "other"]) for _ in range(rng.randint(0, 60)))

        def edit(text, marks):
            for m in marks:
                i = rng.randint(0, len(text))
                text = text[:i] + m + text[i + rng.choice([0, 0, 0, 3]) :]
            return text

        mine, theirs = edit(base, ["〈1〉", "〈2〉"]), edit(base, ["〈3〉", "〈4〉"])
        both = merge(base, mine, theirs)
        for m in "1234":
            whole = f"〈{m}〉"
            assert both.count(whole) >= (whole in (mine if m in "12" else theirs)), (n, base, mine, theirs, both)
        text = base
        for i, j, said in reversed(changes(base, mine)):
            text = text[:i] + said + text[j:]
        assert text == mine


def test_a_large_document_does_not_take_long():
    import time

    base = "".join(f"Line {n} of a long document with some words in it.\n" for n in range(20000))
    began = time.time()
    both = merge(base, base.replace("Line 77 ", "My line 77 "), base.replace("Line 19000 ", "Their line 19000 "))
    assert "My line 77 " in both and "Their line 19000 " in both and time.time() - began < 5


def test_without_a_common_beginning_nothing_is_deleted():
    assert union("One. Two. Three.\n", "One. Three.\n") == "One. Two. Three.\n" == union("One. Three.\n", "One. Two. Three.\n")
    said = union("One. Two. Three.\n", "One. Three.\nFour.\n")
    assert all(w in said for w in ("One.", "Two.", "Three.", "Four."))
    assert union("a\n", "a\n") == "a\n" and union("", "x") == "x" and union("x", "") == "x"
    said = union("The red house.\n", "The green house.\n")
    assert "red" in said and "green" in said
