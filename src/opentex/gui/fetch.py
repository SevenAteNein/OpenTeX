"""Brings files that are only online, a few at a time, while the project is open."""

from __future__ import annotations

import threading
from collections import deque
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from opentex.core import cloud

AT_ONCE = 4
LOOK, TRY = 5000, 12  # look every five seconds whether a lost file has come by itself, and ask for it every twelfth time


class Fetcher(QObject):
    arrived = Signal(list)  # the files that have come since the last time, relative to the project
    failed = Signal(list)  # when nothing is left to do: those that did not come. Not again for the same ones
    _ended = Signal(str, int)

    def __init__(self, root: Path, parent=None):
        super().__init__(parent)
        self.root = root
        self.lost: set[str] = set()  # tried again once a minute, or when somebody asks for them
        self.why = 0  # the errno of the last one
        self._told: set[str] = set()
        self._looks = 0
        self._waiting: deque[str] = deque()
        self._running: set[str] = set()
        self._new: list[str] = []
        self._over = False
        self._ended.connect(self._end, Qt.QueuedConnection)
        self._tell = QTimer(self, singleShot=True, interval=400, timeout=self._say)  # not after each one of hundreds
        self._patience = QTimer(self, interval=LOOK, timeout=self._look)

    def __len__(self) -> int:
        return len(self._waiting) + len(self._running)

    def want(self, rel: str, now: bool = False) -> None:
        """`now`: somebody waits for it, so it comes first, and is tried again if it has failed."""
        if self._over or rel in self._running or (rel in self.lost and not now):
            return
        self.lost.discard(rel)
        if now:
            self._told.discard(rel)
        if rel in self._waiting:
            if not now:
                return
            self._waiting.remove(rel)
        self._waiting.appendleft(rel) if now else self._waiting.append(rel)
        self._go()

    def stop(self) -> None:
        self._over = True
        self._waiting.clear()
        self._tell.stop()
        self._patience.stop()

    def _go(self) -> None:
        while self._waiting and len(self._running) < AT_ONCE:
            rel = self._waiting.popleft()
            self._running.add(rel)
            threading.Thread(target=self._fetch, args=(rel,), name="opentex-fetch", daemon=True).start()

    def _fetch(self, rel: str) -> None:
        try:
            cloud.fetch(self.root / rel)
            error = 0
        except OSError as e:
            error = e.errno or -1
        try:
            self._ended.emit(rel, error)
        except RuntimeError:  # the project was closed meanwhile
            pass

    def _end(self, rel: str, error: int) -> None:
        self._running.discard(rel)
        if self._over:
            return
        if error:
            self.lost.add(rel)
            self.why = error
            if not self._patience.isActive():
                self._patience.start()
        else:
            self._new.append(rel)
            self._told.discard(rel)
        self._go()
        if not self._tell.isActive():
            self._tell.start()

    def _say(self) -> None:
        new, self._new = self._new, []
        if new:
            self.arrived.emit(new)
        if not len(self) and self.lost - self._told:
            self._told = set(self.lost)
            self.failed.emit(sorted(self.lost))

    def _look(self) -> None:
        self._looks += 1
        for rel in sorted(self.lost):
            if not (self.root / rel).exists():
                self.lost.discard(rel)
            elif not cloud.away(self.root / rel):
                self.lost.discard(rel)
                self._told.discard(rel)
                self._new.append(rel)
        if self._new and not self._tell.isActive():
            self._tell.start()
        if not self.lost:
            self._patience.stop()
        elif self._looks % TRY == 0:
            again = sorted(self.lost)
            self.lost.clear()
            for rel in again:
                self.want(rel)
