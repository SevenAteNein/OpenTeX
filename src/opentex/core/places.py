"""Where each line of a Typst document is in its PDF.

TeX writes that down itself, as SyncTeX. Typst does not, but it can tell where an element of the document has ended up. So
a copy of the sources, in a folder of its own, gets marks that take no room and print nothing, and Typst is asked for their
places. The answer is written as SyncTeX, which all that links a source to its PDF can read already.

The PDF is made from the sources as they are; no mark ever gets into it. mobile/web/src/places.js does the same on tablets,
and tests/marks.json is there for both: what one of them changes, the other has to follow."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .synctex import SP_PER_BP

APART = 24  # characters between two marks in a line, so that each printed line of a long paragraph has one
TEXT, START, BLOCK, HEADING, END = range(5)  # within a paragraph, at its beginning, before something else, in a heading, after the text of a line

# At the top of each file. The size has to be asked for up there: below, `text` may be a name of the document's own.
HEAD = (
    "#let opentex-at(n) = context [#metadata((n, text.size.pt()))<opentex-at>];"
    "#let opentex-start(n) = [#h(0pt)#opentex-at(n)];"  # within a paragraph even where one begins: then its place is the baseline
    "#let opentex-end(n) = [#opentex-at(n)#h(0pt)];"  # and at its end
    '#let opentex-head(n) = metadata("opentex:" + str(n));\n'  # a heading or a list is one only at the beginning of a line
)
# At the end of the main file. Headings are asked themselves, as the table of contents repeats their marks.
TAIL = """
#let opentex-in(c) = if c.func() == metadata { if type(c.value) == str and c.value.starts-with("opentex:") { int(c.value.slice(8)) } } else if c.has("children") { c.children.map(opentex-in).find(v => v != none) }
#let opentex-place(e) = { let p = e.location().position(); (p.page, p.x.pt(), p.y.pt()) }
#context [#metadata((if type(page.width) == length { page.width.pt() } else { 0 }, page.columns, query(<opentex-at>).map(m => (..m.value, ..opentex-place(m))), query(heading).map(h => (opentex-in(h.body), 0, ..opentex-place(h))).filter(h => h.at(0) != none)))<opentex-map>]
"""
SELECTOR = "<opentex-map>"

_STATEMENT = re.compile(r"(let|set|show|import|include)\b(?!-)")
_CONTROL = re.compile(r"(if|for|while|context|return)\b(?!-)")
_SILENT = re.compile(r"#(let|set|show|import|include|return|break|continue|pagebreak|colbreak|v|counter|state|metadata)\b(?!-)")
_NAME = re.compile(r"[^\W\d][\w-]*")
_ITEM = re.compile(r"(?:[-+]|\d+\.)[ \t]+(?=\S)")
_TITLE = re.compile(r"=+[ \t]+(?=\S)")
_TERM = re.compile(r"/[ \t]+(?=[^\s:])")


@dataclass(frozen=True)
class Mark:
    file: int
    line: int  # 1-based
    kind: int


def mark(text: str, file: int, marks: list[Mark], careful: bool = False, dollars: list[int] | None = None) -> str:
    """The text with a mark at each line that prints something; what they stand for is added to `marks`.

    `careful`: only outside of all brackets, and not in headings, for documents that look into their own contents.
    `dollars` gets the places where formulas begin and end, in turn."""
    dollars = [] if dollars is None else dollars
    out: list[str] = []
    # What encloses the place: "[" text, "(" and "{" code, "$" a formula, "#" code after a hash, "!" a statement up to its line's end
    stack: list[str] = []
    since: list[int] = []  # in which lines the brackets around text began
    blank = True  # the text here begins a paragraph
    writing = -1  # how deep in brackets the text is that this line began with
    done = 0  # up to here it is in `out`
    last = -APART  # where the last mark of this line is
    line = 1
    i, n = 0, len(text)

    def put(at: int, kind: int) -> None:
        nonlocal done, last
        name = {TEXT: "at", START: "start", BLOCK: "at", HEADING: "head", END: "end"}[kind]
        out.append(text[done:at] + f"#opentex-{name}({len(marks)});")
        marks.append(Mark(file, line, kind))
        done = last = at

    def skip(to: int) -> None:
        nonlocal i, line
        line += text.count("\n", i, to)
        i = to

    def until(sign: str, start: int) -> int:
        k = text.find(sign, start)
        return n if k < 0 else k + len(sign)

    def words() -> bool:
        return not stack or stack[-1] == "["

    def enter(bracket: str) -> None:
        nonlocal i, blank
        stack.append(bracket)
        if bracket == "[":
            since.append(line)
            blank = True
        i += 1

    def leave() -> None:
        nonlocal i, blank
        if stack and stack.pop() == "[":
            blank = since.pop() != line  # after a longer one, a paragraph begins as a rule
        i += 1

    def begin() -> None:
        """At the beginning of a line of text."""
        nonlocal i, blank, last, writing
        while i < n and text[i] in " \t":
            i += 1
        last = i
        rest = text[i : i + 200].split("\n", 1)[0].rstrip()
        if not rest or rest.startswith(("//", "/*")):
            blank = blank or not rest
            return
        if rest[0] in "]<":
            return
        allowed = not careful or not stack
        if m := _TITLE.match(rest):
            i += m.end()
            if allowed and not careful:
                put(i, HEADING)
            blank = True
            return
        m = _ITEM.match(rest)
        while m:
            i += m.end()
            blank = True
            rest = rest[m.end() :]
            m = _ITEM.match(rest)
        if m := _TERM.match(rest):
            i += m.end()
            if allowed:
                put(i, TEXT)
                writing = len(stack)
            blank = False
        elif rest[0] == "#" or rest[0] == "$" or rest.startswith("```"):
            if allowed and not _SILENT.match(rest):
                put(i, BLOCK if blank else TEXT)
            blank = True
        else:
            if allowed:
                put(i, START if blank else TEXT)
                writing = len(stack)
            blank = False

    def finish() -> None:
        """At the end of a line."""
        nonlocal writing
        while stack and stack[-1] in "#!?":
            stack.pop()
        if writing == len(stack) and words() and i > last and (text[i - 1].isalnum() or text[i - 1] in ".,;:!?)]*_`$”“’"):
            put(i, END)
        writing = -1

    begin()
    while i < n:
        c = text[i]
        two = text[i : i + 2]
        inside = stack[-1] if stack else "["
        if two == "//":
            k = text.find("\n", i)
            i = n if k < 0 else k
        elif two == "/*":
            depth, k = 1, i + 2
            while k < n and depth:
                pair = text[k : k + 2]
                depth += (pair == "/*") - (pair == "*/")
                k += 2 if pair in ("/*", "*/") else 1
            skip(k)
        elif c == "`" and inside != "$":
            k = i
            while k < n and text[k] == "`":
                k += 1
            ticks = k - i
            skip(k if ticks == 2 else until("`" * ticks, k))
        elif inside in "[$" and c == "\\":
            skip(min(n, i + 2)) if text[i + 1 : i + 2] != "\n" else skip(i + 1)
        elif c == "\n":
            finish()
            skip(i + 1)
            last = i - APART
            if words():
                begin()
        elif inside == "[":
            if c == "h" and (m := re.compile(r"https?://[^\s\]\[]*").match(text, i)):
                i = m.end()
                writing = writing if text[i : i + 1] != "\n" else -1  # the address would go on
            elif c == "[":
                enter("[")
            elif c == "]":
                leave()
            elif c == "$":
                stack.append("$")
                dollars.append(i)
                i += 1
            elif c == "#":
                i += 1
                if text[i : i + 1] in ("(", "{", "["):
                    stack.append("#")
                    enter(text[i])
                elif text[i : i + 1] == '"':
                    stack.append("#")
                elif m := _STATEMENT.match(text, i):
                    stack.append("!")
                    i = m.end()
                elif m := _CONTROL.match(text, i):
                    stack.append("?")
                    i = m.end()
                elif m := _NAME.match(text, i):
                    stack.append("#")
                    i = m.end()
            elif (
                c == " " and i - last >= APART and not careful and text[i - 1].isalnum() and text[i + 1 : i + 2].isalpha()
                and not (stack and stack[-1] != "[")
            ):  # fmt: skip
                i += 1
                put(i, TEXT)
            else:
                i += 1
        elif inside == "$":
            if c == "$":
                stack.pop()
                dollars.append(i)
                i += 1
            elif c == '"':
                skip(_string(text, i))
            else:
                i += 1
        elif inside == "#":  # after a name or a bracket: does the code go on?
            m = _NAME.match(text, i + 1) if c == "." else None
            if m:
                i = m.end()
            elif c in "([":
                enter(c)
            elif c == '"':
                skip(_string(text, i))
                stack.pop()
            else:
                stack.pop()
                i += c == ";"
        else:  # code
            if c == '"':
                skip(_string(text, i))
            elif c in "([{":
                compared = text[max(0, i - 4) : i].rstrip().endswith(("==", "!=", " in"))
                enter(c)
                if c == "[" and i - last >= APART and not careful and not compared:  # a table's cell, a caption
                    begin()
            elif c == "$":
                stack.append("$")
                dollars.append(i)
                i += 1
            elif c in ")]}":
                while stack and stack[-1] in "!?":  # it ends with what it is in
                    stack.pop()
                leave()
                if c != ")" and stack and stack[-1] == "?" and not re.compile(r"\s*(else\b|[\[{])").match(text, i):
                    stack.pop()
            elif c == ";" and inside in "!?":
                stack.pop()
                i += 1
            else:
                i += 1
    finish()
    return HEAD + "".join(out) + text[done:]


def _string(text: str, at: int) -> int:
    m = re.compile(r'"(?:\\.|[^"\\])*"?', re.S).match(text, at)
    return m.end() if m else at + 1


def _in_order(at: list, marks: list[Mark]) -> list:
    """Without what is no place in the text: page heads, and captions where they are listed at the front."""
    pages: dict[tuple[int, int], set[int]] = {}
    first: dict[int, int] = {}
    for k, (number, _size, page, _x, y) in enumerate(at):
        pages.setdefault((number, int(y)), set()).add(page)
        first.setdefault(number, k)
    kept = []
    later: set[int] = set()
    begins: dict[int, int] = {}  # for each file, the smallest mark that comes for the first time after this place
    for k in range(len(at) - 1, -1, -1):
        number, file = at[k][0], marks[at[k][0]].file
        listed = number in later and begins.get(file, number) < number
        if not listed and len(pages[number, int(at[k][4])]) < 3:
            kept.append(at[k])
        later.add(number)
        if first[number] == k:
            begins[file] = min(begins.get(file, number), number)
    return kept[::-1]


def synctex(found: list, marks: list[Mark], files: list[str]) -> str:
    """What Typst has answered, as SyncTeX: a box for each mark, up to the next one or the end of the printed line."""
    width, columns, at, heads = found
    rows = []  # mark, page, x, baseline, size
    for number, size, page, x, y in _in_order(at, marks):
        m = marks[number]
        before = rows[-1] if rows else None
        within = before and before[1] == page and abs(before[3] - y) < 1  # then it is in the middle of a line after all
        rows.append((m, page, x, y + 0.7 * size if m.kind == BLOCK and not within else y, size))
    boxes: dict[int, list[tuple]] = {}

    def box(page: int, m: Mark, x: float, to: float, y: float, size: float) -> None:
        if to - x <= 0.5:
            return
        here = boxes.setdefault(page, [])
        tag, line, x0, y0, w, h, d = here[-1] if here else (0, 0, 0.0, 0.0, 0.0, 0.0, 0.0)
        if (tag, line) == (m.file + 1, m.line) and abs(y0 - y) < 1 and abs(x0 + w - x) < 1:  # it goes on
            here[-1] = (tag, line, x0, y0, to - x0, h, d)
        else:
            here.append((m.file + 1, m.line, x, y, to - x, 0.8 * size, 0.25 * size))

    left = min((r[2] for r in rows), default=0.0)
    whole = max(width - 2 * left, 100.0)
    gap = 0.04 * whole if columns > 1 else 0.0  # Typst's own, unless the document says otherwise
    each = (whole - gap * (columns - 1)) / columns
    others: dict[int, set[float]] = {}  # columns that the document has made in its text: from the foot of one to the top of the next
    for a, b in zip(rows, rows[1:]):  # noqa: B905
        if a[1] == b[1] and b[0].kind != TEXT and b[3] < a[3] - 2 * a[4] and b[2] > left + 50:
            others.setdefault(a[1], set()).add(b[2])

    pitch: dict[int, float] = {}  # from one printed line to the next, by page
    for a, b in zip(rows, rows[1:]):  # noqa: B905
        if a[1] == b[1] and a[0].line == b[0].line and b[0].kind in (TEXT, END) and b[3] - a[3] > 0.9 * a[4]:
            pitch[a[1]] = min(pitch.get(a[1], b[3] - a[3]), b[3] - a[3])

    def column(page: int, x: float) -> tuple[float, float]:
        k = max(0, min(columns - 1, int((x - left + gap / 2) // (each + gap))))
        begin = left + k * (each + gap)
        end = max(begin + each, x + 2)
        for other in others.get(page, ()):
            if x + 20 < other:
                end = min(end, other - 5)
            else:
                begin = max(begin, other)
        return min(begin, x), end

    for k, (m, page, x, y, size) in enumerate(rows):
        after = rows[k + 1] if k + 1 < len(rows) else None
        if m.kind == END or after and after[1] == page and abs(after[2] - x) < 0.5 and abs(after[3] - y) < 1:
            continue  # nothing is printed between the two
        if after and after[1] == page and abs(after[3] - y) < 1 and after[2] > x:
            box(page, m, x, after[2], y, size)
            continue
        box(page, m, x, column(page, x)[1], y, size)
        if not after or after[0].kind not in (TEXT, END) or after[0].file != m.file:
            continue
        down = after[3] - y
        lines = round(down / pitch.get(page, down or 1)) if after[1] == page and after[0].line == m.line and column(page, x)[0] == column(page, after[2])[0] else 0
        for n in range(1, lines if lines < 5 else 0):  # printed lines between the two, in a narrow column; a footnote is further away
            begin, end = column(page, x)
            box(page, m, begin, end, y + down * n / lines, size)
        box(after[1], m, column(after[1], after[2])[0], after[2], after[3], after[4])  # that printed line begins with what this mark is for
    seen: set[int] = set()
    for number, _size, page, x, y in heads:
        if number not in seen:
            seen.add(number)
            box(page, marks[number], x, column(page, x)[1], y + 10, 14)

    def sp(points: float) -> int:
        return int(points * SP_PER_BP + 0.5)

    out = ["SyncTeX Version:1", *(f"Input:{k + 1}:{f}" for k, f in enumerate(files))]
    out += ["Magnification:1000", "Unit:1", "X Offset:0", "Y Offset:0", "Content:"]
    for page in sorted(boxes):
        out.append(f"{{{page}")
        for tag, number, x, y, w, h, d in boxes[page]:
            out += [f"({tag},{number}:{sp(x)},{sp(y)}:{sp(w)},{sp(h)},{sp(d)}", ")"]
        out.append(f"}}{page}")
    return "\n".join([*out, "Postamble:", ""])


class Finder:
    """Asks Typst for the places, beside the run that makes the PDF. Whatever goes wrong here, the PDF is not touched by it."""

    def __init__(self, exe: str, root: Path, main: str, files: list[str], env: dict | None = None):
        self._exe, self._root, self._main, self._env = exe, root, main, env
        self._files = files
        self._proc: subprocess.Popen | None = None
        self._stopped = False
        self._found: str | None = None
        self._thread = threading.Thread(target=self._work, daemon=True)
        self._thread.start()

    def result(self, seconds: float, cancelled: Callable[[], bool] = lambda: False) -> str | None:
        """The SyncTeX, or None: not known."""
        waited = 0.0
        while self._thread.is_alive() and waited < seconds and not cancelled():
            self._thread.join(0.05)
            waited += 0.05
        self.stop()
        return None if cancelled() else self._found

    def stop(self) -> None:
        self._stopped = True
        p = self._proc
        if p and p.poll() is None:
            try:
                p.terminate()
            except OSError:
                pass

    def _work(self) -> None:
        try:
            for careful in (False, True):
                if self._found is None and not self._stopped:
                    self._found = self._ask(careful)
        except Exception:  # noqa: BLE001 — a link less, not a document less
            self._found = None

    def _ask(self, careful: bool) -> str | None:
        marks: list[Mark] = []
        typ = [f for f in self._files if f.endswith(".typ")]
        with tempfile.TemporaryDirectory(prefix="opentex-places-") as folder:
            for f in self._files:
                to = Path(folder) / f
                to.parent.mkdir(parents=True, exist_ok=True)
                if f in typ:
                    text = (self._root / f).read_text(encoding="utf-8-sig")
                    to.write_text(mark(text, typ.index(f), marks, careful) + (TAIL if f == self._main else ""), encoding="utf-8")
                else:
                    _lend(self._root / f, to)
            ask = ["query", "--root", folder, str(Path(folder) / self._main), SELECTOR, "--field", "value", "--one"]
            said = self._run(ask, folder)
            if said is None and not self._stopped:  # newer versions have another command for it
                said = self._run(["eval", "--root", folder, f"query({SELECTOR}).first().value", "--in", str(Path(folder) / self._main)], folder)
        return synctex(json.loads(said), marks, typ) if said else None

    def _run(self, args: list[str], folder: str) -> str | None:
        kwargs: dict = {"creationflags": 0x08000000} if sys.platform == "win32" else {}  # CREATE_NO_WINDOW
        self._proc = subprocess.Popen(
            [self._exe, *args], cwd=folder, env=self._env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **kwargs
        )
        if self._stopped:
            self._proc.kill()
        said, _ = self._proc.communicate()
        return said.decode("utf-8") if self._proc.returncode == 0 else None


def _lend(file: Path, to: Path) -> None:
    """Pictures and data are only read: a link will do where the system allows one."""
    for way in (os.symlink, os.link, shutil.copyfile):
        try:
            way(file.resolve(), to)
            return
        except OSError:
            to.unlink() if to.is_symlink() else None
