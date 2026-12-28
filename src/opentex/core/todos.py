"""To-dos in a source: `#TODO` or `#TO-DO`, usually in a comment, with what is to be done after it on the same line.
The tablet app's todos.js has to say the same about tests/todos.json."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .latex import mask_latex

_TODO = re.compile(r"(?<![\\\w&#])#TO-?DO(?![\w-])[ \t]*[:.–—-]*[ \t]*((?:(?!(?<![\\\w&#])#TO-?DO(?![\w-]))[^\n])*)")
_BARE = re.compile(r"^[ \t]*(?=#TO-?DO(?![\w-]))", re.M)


@dataclass(frozen=True)
class Todo:
    line: int
    start: int  # of the passage from the # on, in code points
    end: int
    text: str  # what is to be done; may be empty


def find_todos(source: str) -> list[Todo]:
    out, line, at = [], 1, 0
    for m in _TODO.finditer(source):
        line += source.count("\n", at, m.start())
        at = m.start()
        said = re.split(r"\*/|-->", m[1], maxsplit=1)[0].rstrip()  # the end of a comment
        end = m.start(1) + len(said) if said else m.start() + len(m[0][: m.start(1) - m.start()].rstrip())
        out.append(Todo(line, m.start(), end, said))
    return out


def comment_out_todos(source: str) -> str:
    """Put a % before lines that begin with a to-do: TeX would stop at the #. What is verbatim stays, and no line moves."""
    if "#TO" not in source or not _BARE.search(source):
        return source
    shown = mask_latex(source)
    return _BARE.sub(lambda m: "%" + m[0] if shown[m.end()] == "#" else m[0], source)
