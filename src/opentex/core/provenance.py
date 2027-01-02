"""Who did what to a project's texts: `.opentex/provenance/`.

`log.json` lists the actions, `objects/` holds the texts before and after each, by their hash. What somebody writes in a
file without a long pause is one entry. Where several people write at once, each entry has only its author's changes:
it keeps the operation that takes them back (core/ot.py), and what the others write moves that operation along.

This stays on the computer it was made on, and knows what happened while the project was open here. People who co-work
can sync: the host's log, which has everybody's changes, then replaces what the others noted down themselves. Only what
happened since the project was first shared is passed on (`share.json`): what was deleted before is nobody's business.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import os
import re
import secrets
import shutil
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import cloud, ot, textfile
from .project import Project, detect_main_file, is_text_file

KEEP = 400  # entries
PAUSE = 600  # seconds without a change, after which the next one is another entry
LARGEST = 2_000_000  # bytes; larger texts are data
OTHER = "*"  # instead of a hash: a file that is not text
EDITED, CREATED, DELETED, RENAMED, RESTORED, OUTSIDE = "edited", "created", "deleted", "renamed", "restored", "outside"
ACTIONS = (EDITED, CREATED, DELETED, RENAMED, RESTORED, OUTSIDE)


@dataclass
class Author:
    name: str  # "" if the user of this computer has not given one
    mine: bool = False
    colour: str = ""
    person: str = ""  # Settings.person of somebody else


@dataclass
class Entry:
    id: str
    who: str
    mine: bool
    colour: str
    action: str
    began: float
    ended: float
    files: list[list] = field(default_factory=list)  # [name, hash before | None, hash after | None]
    added: int = 0  # characters
    removed: int = 0
    note: str = ""
    person: str = ""
    synced: bool = False  # from the log of the host


@dataclass
class _Open:
    """An entry that still grows, and how its author's changes are taken back."""

    entry: Entry
    undo: ot.Op


def normal(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:32]


def _entry(d: dict) -> Entry:
    e = Entry(**{k: d[k] for k in Entry.__dataclass_fields__ if k in d})
    if e.action not in ACTIONS or not all(isinstance(n, str) and len(row) == 3 for row in e.files for n in row[:1]):
        raise ValueError(e.action)
    return e


RX_HASH, RX_COLOUR, RX_ID = re.compile(r"[0-9a-f]{32}"), re.compile(r"#[0-9a-fA-F]{6}"), re.compile(r"[0-9a-f]{8,32}")


def is_id(value) -> bool:
    return isinstance(value, str) and bool(RX_ID.fullmatch(value))


def _foreign(d: dict, may: Callable[[str], bool], later: float) -> Entry:
    """An entry that came over the network, or an error."""
    rows = []
    for name, *pair in d["files"]:
        if not may(name) or len(pair) != 2 or not all(h in (None, OTHER) or RX_HASH.fullmatch(h) for h in pair):
            raise ValueError(name)
        rows.append([name, *pair])
    began, ended = float(d["began"]) + later, float(d["ended"]) + later
    ended = max(began, ended) if ended > began - 1 else ended  # 0.7.11 could be off by a moment
    if d["action"] not in ACTIONS or not rows or not is_id(d["id"]) or not (math.isfinite(began) and 0 < began <= ended < 1e11):
        raise ValueError(d["action"])
    line = lambda s, n: re.sub(r"[\x00-\x1f\x7f]", "", str(s or ""))[:n]  # noqa: E731
    return Entry(
        d["id"], line(d["who"], 40), False, d["colour"] if RX_COLOUR.fullmatch(d["colour"]) else "", d["action"], began, ended, rows,
        max(0, int(d["added"])), max(0, int(d["removed"])), line(d["note"], 200), d["person"] if is_id(d["person"]) else "", True,
    )  # fmt: skip


class Provenance:
    def __init__(self, project: Project):
        self.p = project
        self.entries: list[Entry] = []
        self.texts: dict[str, str] = {}  # the texts as they were last seen
        self._stamps: dict[str, tuple] = {}
        self._open: dict[tuple, _Open] = {}
        self._new: dict[str, str] = {}  # texts that are not stored yet
        self._offered: dict[str, str | None] = {}  # what the others may ask for; the text where it could go meanwhile
        self._wanted: set[str] = set()
        self._last = 0.0
        self._ahead: list[tuple[Entry, str]] = []
        self._changed = False
        self.share, self.since = self._shared()
        self._load()
        known = {name: after for e in self.entries for name, _before, after in e.files}
        for rel in self._files():
            text = self._read(rel)
            if text is None:
                continue
            before = known.get(rel)
            if before not in (None, OTHER, _hash(text)):  # while the project was closed
                was = self.text(before)
                if was is not None:
                    self.texts[rel] = was
                    self.wrote(rel, text, Author(""), OUTSIDE)
                    continue
            self.texts[rel] = text

    # ── what happens ──

    @property
    def dir(self) -> Path:  # the project may be moved
        return self.p.meta_dir / "provenance"

    def wrote(self, rel: str, text: str, by: Author, action: str = EDITED) -> None:
        """`rel` has this text now, through `by`."""
        text = normal(text)
        old = self.texts.get(rel)
        if old == text or not is_text_file(rel) or len(text) > LARGEST:
            return
        if old is None:
            self._single(CREATED if action == EDITED else action, by, [[rel, None, self._put(text)]], len(text))
            self.texts[rel] = text
            return
        self._grow(rel, ot.diff(old, text), text, by, action)

    def operated(self, rel: str, op: ot.Op, by: Author) -> bool:
        """Somebody's operation on the text as it was last seen. False if it does not fit that."""
        old = self.texts.get(rel)
        if old is None or ot.base_len(op) != len(old):
            return False
        self._grow(rel, op, ot.apply(op, old), by, EDITED)
        return True

    def _grow(self, rel: str, op: ot.Op, text: str, by: Author, action: str) -> None:
        now, mine = self._now(), (by.name, by.mine, action, rel)
        for key, o in list(self._open.items()):
            if key[-1] != rel:
                continue
            if now - o.entry.ended > PAUSE:
                self._close(key)
            elif key != mine:
                o.undo = ot.transform(o.undo, op)[0]
        o = self._open.get(mine)
        if o is None:
            old = self.texts[rel]
            o = self._open[mine] = _Open(self._begin(action, by, [[rel, None, None]]), [len(old)] if old else [])
        o.undo = ot.compose(ot.inverse(op, self.texts[rel]), o.undo)
        o.entry.ended = max(now, o.entry.began)
        self.texts[rel] = text
        self._changed = True

    def deleted(self, names: list[str], by: Author) -> None:
        rows = []
        for rel in names:
            self._close_file(rel)
            text = self.texts.pop(rel, None)
            rows.append([rel, OTHER if text is None else self._put(text), None])
        if rows:
            self._single(DELETED, by, rows)

    def added(self, names: list[str], by: Author) -> None:
        rows = []
        for rel in names:
            text = self._read(rel) if is_text_file(rel) else None
            if text is not None:
                self.texts[rel] = text
            rows.append([rel, None, OTHER if text is None else self._put(text)])
        if rows:
            self._single(CREATED, by, rows)

    def renamed(self, names: list[tuple[str, str]], by: Author) -> None:
        rows = []
        for old, new in names:
            self._close_file(old)
            text = self.texts.pop(old, None)
            mark = OTHER if text is None else self._put(text)
            if text is not None:
                self.texts[new] = text
            rows += [[old, mark, None], [new, None, mark]]
        if rows:
            self._single(RENAMED, by, rows)

    def restored(self, note: str, by: Author) -> None:
        """All files were replaced at once."""
        for rel in list(self.texts):
            self._close_file(rel)
        was, self.texts = self.texts, {}
        rows = []
        for rel in self._files():
            text = self._read(rel)
            if text is not None:
                self.texts[rel] = text
        for rel in sorted(was.keys() | self.texts.keys()):
            a, b = was.get(rel), self.texts.get(rel)
            if a != b:
                rows.append([rel, None if a is None else self._put(a), None if b is None else self._put(b)])
        if rows:
            self._single(RESTORED, by, rows, note=note)

    def scan(self, busy: set[str], by: Author) -> None:
        """Find what other programs did. `busy`: files whose newest text is in an editor and not on the disk."""
        seen = set()
        for rel in self._files():
            seen.add(rel)
            if rel in busy or not self._stamp_changed(rel):
                continue
            text = self._read(rel)
            if text is not None:
                self.wrote(rel, text, by, OUTSIDE)
        gone = [rel for rel in self.texts if rel not in seen and rel not in busy and not (self.p.root / rel).exists()]
        if gone:
            self.deleted(gone, by)
            self.entries[-1].action = OUTSIDE

    # ── entries ──

    def _begin(self, action: str, by: Author, rows: list[list]) -> Entry:
        now = self._now()
        e = Entry(secrets.token_hex(6), by.name, by.mine, by.colour, action, now, now, rows, person=by.person)
        self.entries.append(e)
        self._changed = True
        return e

    def _single(self, action: str, by: Author, rows: list[list], added: int = 0, note: str = "") -> None:
        e = self._begin(action, by, rows)
        e.added, e.note = added, note

    def _settle(self, o: _Open) -> None:
        """Write down what an open entry amounts to by now."""
        e = o.entry
        after = self.texts[e.files[0][0]]
        before = ot.apply(o.undo, after)
        e.files[0][1:] = [self._put(before), self._put(after)]
        e.added = sum(-s for s in o.undo if isinstance(s, int) and s < 0)
        e.removed = sum(len(s) for s in o.undo if isinstance(s, str))

    def _close(self, key: tuple) -> None:
        self._settle(self._open.pop(key))

    def _close_file(self, rel: str) -> None:
        for key in [k for k in self._open if k[-1] == rel]:
            self._close(key)

    def _now(self) -> float:
        """Never the same twice: some clocks are coarse, and what came first must stay first."""
        now = time.time()
        if 0 <= self._last - now < 1:
            now = self._last + 1e-6
        self._last = now
        return now

    def list(self) -> list[Entry]:
        """The newest first; without what was taken back again."""
        for o in self._open.values():
            self._settle(o)
        # Turned round afterwards: of two at the same moment (some clocks are coarse), the later one is still first.
        return sorted((e for e in self.entries if any(a != b for _n, a, b in e.files)), key=lambda e: e.ended)[::-1]

    # ── syncing ──

    def _shared(self) -> tuple[str, float]:
        try:
            d = json.loads((self.dir / "share.json").read_text(encoding="utf-8"))
            return (d["id"], float(d["since"])) if is_id(d["id"]) else ("", 0.0)
        except (OSError, ValueError, KeyError, TypeError):
            return "", 0.0

    def shared_as(self, share: str = "") -> str:
        """The project's id among those who share it. The host makes it once, the others get it."""
        if self.share and share in ("", self.share):
            return self.share
        for key in list(self._open):  # what comes is an entry of its own: this one began before
            self._close(key)
        self.share, self.since = (share, 0.0) if share else (secrets.token_hex(8), self._now())
        self.dir.mkdir(parents=True, exist_ok=True)
        self.p.keep_out_of_git("provenance/")
        (self.dir / "share.json").write_text(json.dumps({"id": self.share, "since": self.since}) + "\n", encoding="utf-8")
        return self.share

    def offer(self, name: str, person: str, colour: str, may: Callable[[str], bool]) -> list[dict]:
        """The log for the others. `name`, `person`, `colour`: whom they know the user of this computer as."""
        out, hashes = [], set()
        growing = {h for o in self._open.values() for h in (self._settle(o) or o.entry.files[0][1:])}
        for e in self.list():
            rows = [row for row in e.files if may(row[0])]
            if e.began < self.since or not rows:
                continue
            d = {**asdict(e), "files": rows}
            if e.mine:
                d.update(who=name, person=person, colour=colour)
            del d["mine"], d["synced"]
            out.append(d)
            hashes |= {h for _n, *pair in rows for h in pair if h not in (None, OTHER)}
        self._offered = {h: self.text(h) if h in growing else None for h in hashes}
        return out

    def offered(self, h) -> str | None:
        if not isinstance(h, str) or h not in self._offered:
            return None
        text = self._offered[h]
        return self.text(h) if text is None else text

    def adopt(self, found: list, me: Author, may: Callable[[str], bool], later: float = 0.0) -> list[str]:
        """Take the host's log. `later`: how far this computer's clock is ahead. Returns the texts that are missing.

        The host knows of all that was written here. What it is not told are deletions and new names."""
        entries: dict[str, Entry] = {}
        for d in reversed(found[:KEEP]):  # the newest comes first
            try:
                e = _foreign(d, may, later)
            except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
                continue
            e.mine = bool(me.person) and e.person == me.person
            entries[e.id] = e
        for key in list(self._open):
            self._close(key)
        own = [e for e in self.entries if not e.synced and e.action in (DELETED, RENAMED) and e.id not in entries]
        self.entries = sorted([*own, *entries.values()], key=lambda e: e.began)
        self._changed = True
        self._ahead.clear()
        last = {name: h for e in sorted(self.entries, key=lambda e: e.ended) for name, _before, h in e.files}
        for rel, text in list(self.texts.items()):  # what was typed here while the log was on its way
            h = last.get(rel)
            if h not in (None, OTHER, _hash(text)):
                now = self._now()
                e = Entry(secrets.token_hex(6), me.name, True, "", EDITED, now, now, [[rel, h, self._put(text)]], person=me.person)
                self._ahead.append((e, text))
        hashes = {h for e in entries.values() for _n, *pair in e.files for h in pair if h not in (None, OTHER)}
        self._wanted = {h for h in hashes if h not in self._new and not self._object(h).exists()}
        self._catch_up()
        return sorted(self._wanted)

    def _catch_up(self) -> None:
        """Note what was typed meanwhile, as soon as the text it was typed into is here."""
        for item in list(self._ahead):
            e, text = item
            was = self.text(e.files[0][1])
            if was is not None:
                self._ahead.remove(item)
                op = ot.diff(was, text)
                e.added = sum(len(x) for x in op if isinstance(x, str))
                e.removed = sum(-x for x in op if isinstance(x, int) and x < 0)
                self.entries.append(e)
                self._changed = True

    def receive(self, h: str, text: str) -> None:
        if h in self._wanted and len(text) <= LARGEST and _hash(text) == h:
            self._wanted.discard(h)
            self._new[h] = text
            self._changed = True
            self._catch_up()

    # ── the texts ──

    def _files(self) -> list[str]:
        made = set(self.p.generated())
        return [f for f in self.p.files() if is_text_file(f) and f not in made]

    def _stamp_changed(self, rel: str) -> bool:
        try:
            st = (self.p.root / rel).stat()
        except OSError:
            return False
        return self._stamps.get(rel) != (st.st_mtime_ns, st.st_size)

    def _read(self, rel: str) -> str | None:
        path = self.p.root / rel
        try:
            st = path.stat()
            if st.st_size > LARGEST or cloud.away(path):
                return None
            text = normal(textfile.read(path, self.p.encoding()))
        except OSError:
            return None
        self._stamps[rel] = (st.st_mtime_ns, st.st_size)
        return text

    def _put(self, text: str) -> str:
        h = _hash(text)
        if not self._object(h).exists():
            self._new[h] = text
        return h

    def _object(self, h: str) -> Path:
        return self.dir / "objects" / f"{h}.gz"

    def text(self, h: str | None) -> str | None:
        """The text with this hash; None where there was no text, or it is lost."""
        if h in (None, OTHER):
            return None
        if h in self._new:
            return self._new[h]
        try:
            return gzip.decompress(self._object(h).read_bytes()).decode("utf-8", "replace")
        except (OSError, EOFError):
            return None

    # ── the whole project at one time ──

    def state(self, entry: Entry, after: bool) -> dict[str, str | None]:
        """What the files that ever changed held right before or after an entry; None: they were not there."""
        order = sorted(self.entries, key=lambda e: e.ended)
        at = next(i for i, e in enumerate(order) if e is entry)
        out: dict[str, str | None] = {}
        for e in reversed(order[at + 1 :]):
            out.update({name: before for name, before, _after in e.files})
        for e in order[:at]:
            out.update({name: now for name, _before, now in e.files})
        out.update({name: now if after else before for name, before, now in entry.files})
        return out

    def materialise(self, state: dict[str, str | None], dest: Path) -> Project:
        """A copy of the project with its texts as they were then. What is not text is as it is now."""
        made = set(self.p.generated())
        for rel in self.p.files():
            if rel in made or (rel in state and state[rel] is None):
                continue
            to = dest / rel
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.p.root / rel, to)
        for rel, h in state.items():
            text = self.text(h)
            to = dest / rel
            if text is not None and dest.resolve() in to.resolve().parents:
                to.parent.mkdir(parents=True, exist_ok=True)
                textfile.write(to, text, self.p.encoding(), like=self.p.root / rel)
        copy = Project(dest)
        meta = asdict(self.p.meta)
        copy.meta = type(self.p.meta).from_dict(meta)
        copy.meta.hide_temp = True
        if not copy.main_path.is_file():
            copy.meta.main = detect_main_file(dest) or copy.meta.main
        copy.save_meta()
        return copy

    # ── keeping ──

    def _load(self) -> None:
        path = self.dir / "log.json"
        try:
            found = json.loads(path.read_text(encoding="utf-8"))
        except OSError:
            return
        except ValueError:  # keep it rather than overwrite it
            path.replace(path.with_name(f"log-unreadable-{int(time.time())}.json"))
            return
        for d in found if isinstance(found, list) else []:
            try:
                self.entries.append(_entry(d))
            except (ValueError, KeyError, TypeError, AttributeError):
                continue

    def save(self) -> None:
        if not self._changed:
            return
        now = time.time()
        for key, o in list(self._open.items()):
            if now - o.entry.ended > PAUSE:
                self._close(key)
        kept = self.list()[: KEEP - 1]
        stored = {e.id for e in kept}
        alive = {o.entry.id for o in self._open.values()}  # taken back for now, but it may grow again
        self.entries = sorted((e for e in self.entries if e.id in stored | alive), key=lambda e: e.began)
        objects = self.dir / "objects"
        objects.mkdir(parents=True, exist_ok=True)
        self.p.keep_out_of_git("provenance/")
        used = {h for e in kept for _n, *pair in e.files for h in pair if h not in (None, OTHER)}
        for h in used & self._new.keys():
            tmp = self._object(h).with_suffix(".tmp")
            tmp.write_bytes(gzip.compress(self._new[h].encode("utf-8", "replace"), 6, mtime=0))
            os.replace(tmp, self._object(h))
        self._new.clear()
        for old in objects.glob("*.gz"):
            if old.stem not in used:
                old.unlink(missing_ok=True)
        tmp = self.dir / "log.tmp"
        tmp.write_text(json.dumps([asdict(e) for e in self.entries if e.id in stored], ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, self.dir / "log.json")
        self._changed = False
