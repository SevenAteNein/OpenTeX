"""The text of a page in the PDF view: what is selected with the mouse, and where a passage of the source is printed."""

from __future__ import annotations

import re
import unicodedata

from PySide6.QtCore import QRectF

_SIGNS = str.maketrans({"–": "-", "—": "-", "−": "-", "‐": "-", "’": "'", "‘": "'", "“": '"', "”": '"', "„": '"', "«": '"', "»": '"', "`": "'", "\u00ad": ""})


def _norm(s: str) -> str:
    return re.sub(r"[\s-]+", "", unicodedata.normalize("NFKC", s).translate(_SIGNS).replace("''", '"'))


def printed(source: str) -> str:
    """Roughly what a passage of a source looks like once it is set: without commands, comments, and braces"""
    s = re.sub(r"(?<!\\)%.*|//.*$", "", source, flags=re.M)
    s = re.sub(r"\\(?:label|ref|eqref|cite\w*|cref|Cref|footnote|includegraphics|vspace|hspace|input)\*?(?:\[[^\]]*\])*\{[^{}]*\}", " ", s)
    s = re.sub(r"\\(?:begin|end)\{[^{}]*\}(?:\[[^\]]*\])?", " ", s)
    s = re.sub(r"\\([%&$#_{}])", r"\1", s)
    s = re.sub(r"\\[A-Za-z]+\*?\s?|(?<!\\)[{}$~]|\\.", lambda m: " " if m[0] == "~" else "", s)
    return " ".join(s.split())


FIRST = 100  # words


def passage(source: str, line: int, said: str) -> tuple[int, int] | None:
    """Where in a source, near a line, stands what was read in the PDF: with the commands that are in between"""
    words = [w for w in re.findall(r"\w+", unicodedata.normalize("NFKC", re.sub(r"-\n(?=\w)", "", said))) if w]
    if not words:
        return None
    begin = 0
    for _ in range(line - 1):
        begin = source.find("\n", begin) + 1 or begin

    def follow(at: int, more: list[str]) -> tuple[int, int]:
        met = 0
        for w in more:
            k = source.find(w, at, at + 120)
            if k >= 0:
                at, met = k + len(w), met + 1
        return at, met

    best = None
    first = words[1:FIRST]  # enough to tell where it is, also when whole chapters are selected
    for m in re.compile(rf"(?<!\w){re.escape(words[0])}").finditer(source, max(0, begin - 6000), begin + 6000 + len(words[0])):
        at, met = follow(m.end(), first)
        score = (-met, abs(m.start() - begin))
        if met + 1 > 0.7 * (len(first) + 1) and (best is None or score < best[0]):
            best = (score, m.start(), at)
    if best and len(words) > FIRST:
        return best[1], follow(best[2], words[FIRST:])[0]
    return best[1:] if best else None


def wanted(what: str, case: bool) -> str:
    """What is searched for, as `PageText.signs` has it"""
    return _norm(what) if case else _norm(what).lower()


class PageText:
    def __init__(self, chars: list[tuple[float, float, float, float, str, int]]):
        """Each: its place, the sign, and the number of its line"""
        self.chars = chars
        kept: list[int] = []
        said = []
        for n, (*_, c, _line) in enumerate(chars):
            for k in _norm(c):
                said.append(k)
                kept.append(n)
        self._said, self._kept = "".join(said), kept
        self._low = "".join(k.lower() if len(k.lower()) == 1 else k for k in said)
        self.signs = (self._said, self._low)

    def at(self, x: float, y: float) -> int | None:
        """Before which sign the pointer is: in the nearest line, the nearest gap"""
        if not self.chars:
            return None
        lines: dict[int, list[int]] = {}
        for n, c in enumerate(self.chars):
            lines.setdefault(c[5], []).append(n)

        def far(ns: list[int]) -> float:
            top, end = min(self.chars[n][1] for n in ns), max(self.chars[n][3] for n in ns)
            left, right = min(self.chars[n][0] for n in ns), max(self.chars[n][2] for n in ns)
            return 3 * max(0, top - y, y - end) + max(0, left - x, x - right)

        ns = lines[min(lines, key=lambda k: far(lines[k]))]
        for n in ns:
            if x < (self.chars[n][0] + self.chars[n][2]) / 2:
                return n
        return ns[-1] + 1

    def over(self, x: float, y: float) -> bool:
        return any(c[0] - 1 <= x <= c[2] + 1 and c[1] <= y <= c[3] for c in self.chars)

    def rects(self, a: int, b: int) -> list[QRectF]:
        """One for each line"""
        out: dict[int, list[float]] = {}
        for x0, y0, x1, y1, _c, line in self.chars[a:b]:
            r = out.get(line)
            out[line] = [min(r[0], x0), min(r[1], y0), max(r[2], x1), max(r[3], y1)] if r else [x0, y0, x1, y1]
        return [QRectF(x0, y0, x1 - x0, y1 - y0) for x0, y0, x1, y1 in out.values()]

    def text(self, a: int, b: int) -> str:
        out, last = "", None
        for *_, c, line in self.chars[a:b]:
            if last is not None and line != last:
                out = out.rstrip(" ") + "\n"
            out += c
            last = line
        return out

    def find(self, what: str, case: bool = False) -> list[tuple[int, int]]:
        """Where it is printed, whatever the line breaks, hyphens, and ligatures"""
        want = wanted(what, case)
        if not want:
            return []
        said = self._said if case else self._low
        out, at = [], said.find(want)
        while at >= 0 and len(out) < 500:
            out.append((self._kept[at], self._kept[at + len(want) - 1] + 1))
            at = said.find(want, at + len(want))
        return out
