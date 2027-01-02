"""Two people have changed the same text without seeing each other: one text with the changes of both.

Nothing that somebody wrote is lost. Where both changed the same words in different ways, both versions are there, one after the other."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

Hunk = tuple  # (from, to, what is there instead), in places of the text that both began with


def _hunks(old: list[str], new: list[str]) -> list[tuple[int, int, int, int]]:
    a = 0
    while a < min(len(old), len(new)) and old[a] == new[a]:
        a += 1
    b = 0
    while b < min(len(old), len(new)) - a and old[-1 - b] == new[-1 - b]:
        b += 1
    x, y = old[a : len(old) - b], new[a : len(new) - b]
    return [(a + i, a + j, a + k, a + n) for what, i, j, k, n in SequenceMatcher(None, x, y, autojunk=False).get_opcodes() if what != "equal"]


def changes(old: str, new: str) -> list[Hunk]:
    """What to replace in `old` to get `new`: by lines first, and by words in those that are different"""
    a, b = old.splitlines(keepends=True), new.splitlines(keepends=True)
    at = [0]
    for line in a:
        at.append(at[-1] + len(line))
    out: list[Hunk] = []
    for i, j, k, n in _hunks(a, b):
        was, now = "".join(a[i:j]), "".join(b[k:n])
        x, y = re.findall(r"\w+|\s|[^\w\s]", was), re.findall(r"\w+|\s|[^\w\s]", now)
        if not x or not y or len(x) * len(y) > 4_000_000:
            out.append((at[i], at[j], now))
            continue
        places = [0]
        for word in x:
            places.append(places[-1] + len(word))
        out += [(at[i] + places[p], at[i] + places[q], "".join(y[r:s])) for p, q, r, s in _hunks(x, y)]
    return out


def merge(base: str, mine: str, theirs: str) -> str:
    """`base`: what both began with"""
    if mine == theirs or mine == base:
        return theirs
    if theirs == base:
        return mine
    a, b = changes(base, mine), changes(base, theirs)
    out: list[str] = []
    at = i = k = 0
    while i < len(a) or k < len(b):
        start = min(h[0] for h in (*a[i : i + 1], *b[k : k + 1]))
        end = start
        first, other = i, k
        fresh = lambda h: h[0] == h[1] == start  # noqa: E731, B023 - something new before this place
        if i < len(a) and fresh(a[i]) or k < len(b) and fresh(b[k]):  # that says nothing about what stands there
            while i < len(a) and fresh(a[i]):
                i += 1
            while k < len(b) and fresh(b[k]):
                k += 1
        else:
            grown = True
            while grown:  # everything that overlaps
                grown = False
                while i < len(a) and (a[i][0] < end or a[i][0] == start):
                    end, i, grown = max(end, a[i][1]), i + 1, True
                while k < len(b) and (b[k][0] < end or b[k][0] == start):
                    end, k, grown = max(end, b[k][1]), k + 1, True
        out.append(base[at:start])
        x, y = _with(base, start, end, a[first:i]), _with(base, start, end, b[other:k])
        was = base[start:end]
        if i == first or x == y or x == was:
            out.append(y)
        elif k == other or y == was:
            out.append(x)
        elif x.startswith(y) or y.startswith(x) or min(len(x), len(y)) > 11 and (x in y or y in x):  # the one has seen the other
            out.append(max(x, y, key=len))
        else:
            out += [x, y]
        at = end
    return "".join([*out, base[at:]])


def union(mine: str, theirs: str) -> str:
    """Both, where nobody knows what both began with: nothing that only one of them has is taken for deleted. Lines that differ in
    more than what was added are there twice."""
    a, b = mine.splitlines(keepends=True), theirs.splitlines(keepends=True)
    out, at = [], 0
    for i, j, k, n in _hunks(a, b):
        was, now = "".join(a[i:j]), "".join(b[k:n])
        words = changes(was, now) if was and now else []
        if was and now and all(x == y or not said for x, y, said in words):  # only added here and taken away there
            whole, last = [], 0
            for x, _, said in words:
                whole += [was[last:x], said]
                last = x
            was, now = "".join([*whole, was[last:]]), ""
        elif was and now and not was.endswith("\n"):
            was += "\n"
        out += ["".join(a[at:i]), was, now]
        at = j
    return "".join([*out, *a[at:]])


def _with(base: str, start: int, end: int, hunks: list[Hunk]) -> str:
    out, at = [], start
    for i, j, said in hunks:
        out += [base[at:i], said]
        at = j
    return "".join([*out, base[at:end]])
