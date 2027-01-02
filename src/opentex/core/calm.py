r"""So that no text, however strange, takes for ever.

`\\\[.*?\\\]` looks for the end of a formula from each `\[` on. If there is none, it reads the whole rest of the document, and
does so again for the next one: a file with ten thousand of them would keep a computer busy for hours."""

from __future__ import annotations

import functools
import re

MANY = 30  # fewer do no harm
_SIGNS = (("\\[", "\\]"), ("\\(", "\\)"), ("/*", "*/"))
_HIDES = 0xF1000  # a character from here on stands for one that is hidden
_HIDDEN = re.compile("[\U000F1000-\U000F107F]")


def calm(text: str) -> str:
    """The same text, as long as it was, but with everything hidden that is opened many times and never closed"""
    names = set(re.findall(r"\\begin\{([^{}\n]{1,60})\}", text))
    for opens, closes in (*_SIGNS, *((f"\\begin{{{n}}}", f"\\end{{{n}}}") for n in names)):
        last = text.rfind(closes)
        rest = last + len(closes) if last >= 0 else 0
        if text.count(opens, rest) <= MANY:
            continue
        at = len("\\begin") - 1 if opens.startswith("\\b") else 1
        text = text[:rest] + text[rest:].replace(opens, opens[:at] + chr(_HIDES + ord(opens[at])) + opens[at + 1 :])
    return text


def back(said):
    """What was hidden is there again, in a text or in what is made of texts."""
    if isinstance(said, str):
        return _HIDDEN.sub(lambda m: chr(ord(m[0]) - _HIDES), said)
    if isinstance(said, dict):
        return {k: back(v) for k, v in said.items()}
    if isinstance(said, (list, tuple)):
        return type(said)(back(x) for x in said)
    return said


def calmly(f):
    """For a function that reads a whole document, and gives back another"""

    @functools.wraps(f)
    def g(text: str, *more, **named):
        if _HIDDEN.search(text):
            return f(text, *more, **named)
        quiet = calm(text)
        return f(text, *more, **named) if quiet == text else back(f(quiet, *more, **named))

    return g


def spans(text: str, opens: re.Pattern, closes) -> list[tuple[int, int]]:
    """From where to where each passage goes that begins with `opens` and ends with what `closes` says for it, as `opens.*?closes`
    finds them"""
    out, at, gone = [], 0, set()
    while m := opens.search(text, at):
        end = closes(m)
        to = -1 if end in gone else text.find(end, m.end())
        if to < 0:
            gone.add(end)
            at = m.start() + 1
        else:
            at = to + len(end)
            out.append((m.start(), at))
    return out


def without(text: str, places: list[tuple[int, int]], instead: str = " ") -> str:
    out, at = [], 0
    for a, b in places:
        out += [text[at:a], instead]
        at = b
    return "".join([*out, text[at:]])
