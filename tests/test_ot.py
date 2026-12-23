import random

import pytest

from opentex.core import ot


def _edit(rng, text):
    a = rng.randint(0, len(text))
    b = rng.randint(a, min(len(text), a + 6))
    return text[:a] + "".join(rng.choice("abc\n𝔸é") for _ in range(rng.randint(0, 4))) + text[b:]


def test_diff_apply_compose_transform_agree():
    rng = random.Random(7)
    for _ in range(3000):
        text = "".join(rng.choice("abc\n𝔸é") for _ in range(rng.randint(0, 25)))
        left, right = _edit(rng, text), _edit(rng, text)
        a, b = ot.diff(text, left) or [n for n in [len(text)] if n], ot.diff(text, right) or [n for n in [len(text)] if n]
        assert ot.apply(a, text) == left
        a2, b2 = ot.transform(a, b)
        assert ot.apply(b2, left) == ot.apply(a2, right)
        c = ot.diff(left, _edit(rng, left))
        if c:
            assert ot.apply(ot.compose(a, c), text) == ot.apply(c, left)


def test_bad_operations_are_refused():
    with pytest.raises(ot.OpError):
        ot.apply([3], "ab")
    for bad in ("x", [True], [0], [1.5], [["a"]], None):
        with pytest.raises(ot.OpError):
            ot.check(bad)
    assert ot.move(5, [2, "abc", -1, 10]) == 7
