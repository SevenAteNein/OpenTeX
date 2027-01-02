"""Comments on passages of a project's files.

They live beside the project's other details in `.opentex/`, never in the LaTeX
sources: shared ones in `comments.json`, those "only for me" in
`comments-private.json`, which git ignores and co-working never sends.

A comment remembers where its passage is (in code points) and what it says. The
position follows edits made in OpenTeX; after any other change the passage is
found again by its words.
"""

from __future__ import annotations

import json
import math
import os
import re
import secrets
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import ot
from .project import Project

SHARED, PRIVATE = "comments.json", "comments-private.json"
MAX_TEXT, MAX_QUOTE, MAX_COMMENTS, MAX_REPLIES = 10_000, 2_000, 2_000, 200


@dataclass
class Reply:
    id: str
    author: str
    text: str
    created: float


@dataclass
class Comment:
    id: str
    file: str
    start: int
    end: int
    quote: str  # the passage; empty for a comment on the whole file
    author: str
    text: str
    created: float
    resolved: bool = False
    private: bool = False
    replies: list[Reply] = field(default_factory=list)

    @property
    def lost(self) -> bool:
        """The passage was deleted."""
        return bool(self.quote) and self.start == self.end


def new_id() -> str:
    return secrets.token_hex(8)


def clean_text(value, limit: int = MAX_TEXT) -> str:
    if not isinstance(value, str):
        raise ValueError("not a text")
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f\ud800-\udfff]", "", value.replace("\r\n", "\n"))[:limit]


def _id(value) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{8,32}", value):
        raise ValueError("not an id")
    return value


def _when(value) -> float:
    now = time.time()
    good = type(value) in (int, float) and math.isfinite(value) and 0 <= value <= now + 86400
    return float(value) if good else now


def _reply(d) -> Reply:
    return Reply(_id(d["id"]), clean_text(d.get("author", ""), 40), clean_text(d["text"]), _when(d.get("created")))


def comment_from(d) -> Comment:
    """A comment from JSON of any origin; ValueError, KeyError, or TypeError if it is not one."""
    start, end = d["start"], d["end"]
    if type(start) is not int or type(end) is not int or not 0 <= start <= end < 2**31:
        raise ValueError("not a passage")
    file = d["file"]
    if not isinstance(file, str) or not 0 < len(file) <= 400:
        raise ValueError("not a file name")
    return Comment(
        _id(d["id"]), file, start, end, clean_text(d.get("quote", ""), MAX_QUOTE), clean_text(d.get("author", ""), 40), clean_text(d["text"]),
        _when(d.get("created")), d.get("resolved") is True, d.get("private") is True, [_reply(r) for r in list(d.get("replies", []))[:MAX_REPLIES]],
    )  # fmt: skip


def locate(text: str, start: int, quote: str, reach: int | None = None) -> tuple[int, int] | None:
    """The occurrence of `quote` nearest to `start`, no further than `reach` away."""
    if not quote:
        return None
    start, first, last = max(0, start), 0, len(text)
    if reach is not None:  # the rest of a long text does not matter
        first, last = max(0, start - reach), start + reach + len(quote)
    after = text.find(quote, start, last)
    before = text.rfind(quote, first, start + len(quote))
    found = [i for i in (before, after) if i >= 0 and (reach is None or abs(i - start) <= reach)]
    if not found:
        return None
    i = min(found, key=lambda i: abs(i - start))
    return i, i + len(quote)


class Comments:
    """A project's comments. Every change is an action (a dict), which is also what co-workers send each other."""

    def __init__(self, project: Project):
        self.project = project
        self.all: dict[str, Comment] = {}
        for name in (SHARED, PRIVATE):
            path = self.dir / name
            try:
                entries = json.loads(path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                continue
            except (OSError, ValueError):
                self._set_aside(path)
                continue
            for d in entries if isinstance(entries, list) else []:
                try:
                    c = comment_from(d)
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
                c.private = name == PRIVATE
                self.all[c.id] = c

    @property
    def dir(self) -> Path:  # the project may be moved
        return self.project.meta_dir

    @staticmethod
    def _set_aside(path: Path) -> None:
        """Keep an unreadable file (say, one with merge conflicts) rather than overwrite it."""
        try:
            path.replace(path.with_name(f"{path.stem}-unreadable-{int(time.time())}.json"))
        except OSError:
            pass

    def save(self) -> None:
        for name, private in ((SHARED, False), (PRIVATE, True)):
            path = self.dir / name
            entries = [asdict(c) for c in self.all.values() if c.private == private]
            if not entries and not path.exists():
                continue
            self.dir.mkdir(exist_ok=True)
            if private:
                self.project.keep_out_of_git(name)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(entries, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            os.replace(tmp, path)

    def of(self, file: str) -> list[Comment]:
        return sorted((c for c in self.all.values() if c.file == file), key=lambda c: (c.start, c.created))

    # ── changes ──

    @staticmethod
    def add(file: str, start: int, end: int, quote: str, author: str, text: str, private: bool = False) -> dict:
        c = Comment(
            new_id(), file, start, min(end, start + MAX_QUOTE), quote[:MAX_QUOTE], author, clean_text(text), time.time(), private=private
        )
        return {"do": "add", "c": asdict(c)}

    @staticmethod
    def reply(comment_id: str, author: str, text: str) -> dict:
        return {"do": "reply", "id": comment_id, "r": asdict(Reply(new_id(), author, clean_text(text), time.time()))}

    @staticmethod
    def resolve(comment_id: str, on: bool) -> dict:
        return {"do": "resolve", "id": comment_id, "on": on}

    @staticmethod
    def delete(comment_id: str) -> dict:
        return {"do": "delete", "id": comment_id}

    def apply(self, action: dict) -> bool:
        """Carry out an action. False if it is malformed or changes nothing."""
        try:
            do = action["do"]
            if do == "add":
                c = comment_from(action["c"])
                if c.id in self.all or len(self.all) >= MAX_COMMENTS:
                    return False
                self.all[c.id] = c
                return True
            c = self.all.get(_id(action["id"]))
            if c is None:
                return False
            if do == "reply":
                r = _reply(action["r"])
                if len(c.replies) >= MAX_REPLIES or any(r.id == x.id for x in c.replies):
                    return False
                c.replies.append(r)
            elif do == "resolve":
                if c.resolved == (action["on"] is True):
                    return False
                c.resolved = not c.resolved
            elif do == "delete":
                del self.all[c.id]
            else:
                return False
            return True
        except (ValueError, KeyError, TypeError, AttributeError):
            return False

    def adopt(self, notes: list[dict], text_of) -> None:
        """Take over the comments of a project that is being joined."""
        texts: dict[str, str | None] = {}
        for d in notes:
            if self.apply({"do": "add", "c": d}):
                c = self.all[d["id"]]
                c.private = False
                if c.file not in texts:
                    texts[c.file] = text_of(c.file)
                if texts[c.file] is not None or not c.file.endswith(".tm"):  # that is placed once TeXmacs has it open
                    self.place(c, texts[c.file] or "")

    def shareable(self, author: str) -> list[dict]:
        """What a co-worker who joins gets to see. `author` signs what was written without a name."""
        out = []
        for c in self.all.values():
            if not c.private:
                d = asdict(c)
                for part in (d, *d["replies"]):
                    part["author"] = part["author"] or author
                out.append(d)
        return out

    # ── passages ──

    def place(self, c: Comment, text: str) -> None:
        """Find the passage in a text that may have changed in unknown ways."""
        # A short passage ("the") is only looked for nearby: elsewhere it is probably another one.
        hit = locate(text, c.start, c.quote, None if len(c.quote) >= 12 else 2000)
        if hit:
            c.start, c.end = hit
        elif c.quote:
            c.start = c.end = min(c.start, len(text))
        else:
            c.start = c.end = 0

    def moved(self, c: Comment, start: int, end: int, text: str) -> bool:
        """Take over where the editor says the passage is now. True if anything changed."""
        if not c.quote:
            return False
        if end <= start:  # deleted, unless undo has just brought it back
            start, end = locate(text, start, c.quote, len(c.quote) + 1) or (start, start)
        end = min(end, start + MAX_QUOTE)
        quote = text[start:end] or c.quote
        changed = (start, end, quote) != (c.start, c.end, c.quote)
        c.start, c.end, c.quote = start, end, quote
        return changed

    def shift(self, file: str, op: ot.Op, text: str) -> bool:
        """Follow an edit to a file that is not open. `text` is the text after it."""
        return any([self.moved(c, ot.move(c.start, op), ot.move(c.end, op), text) for c in self.of(file)])

    def renamed(self, old: str, new: str) -> bool:
        """A file or folder has a new name."""
        hit = [c for c in self.all.values() if c.file == old or c.file.startswith(old + "/")]
        for c in hit:
            c.file = new + c.file[len(old) :]
        return bool(hit)
