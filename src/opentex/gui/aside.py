"""What takes long, beside the window instead of in front of it."""

from __future__ import annotations

import sys
import threading
from typing import Callable

from PySide6.QtCore import QObject, Signal

USUAL = sys.getswitchinterval()
TURN = 0.0005  # seconds after which the work lets the window have its turn; otherwise, Python takes ten times as long
BIG = 300_000  # characters: what is shorter is read at once, as nobody notices


class Aside(QObject):
    """One piece of work of each kind at a time. What is asked for meanwhile waits, and only the last of it is done."""

    _ready = Signal(object, object)

    def __init__(self, parent: QObject):
        super().__init__(parent)
        self._running: set = set()
        self._next: dict = {}
        self._over = False
        self._ready.connect(self._take)

    def run(self, kind, work: Callable[[], object], then: Callable[[object], None]) -> None:
        """`then` gets what `work` returns, in the window's thread. An error in `work` counts as nothing."""
        if kind in self._running:
            self._next[kind] = (work, then)
            return
        self._running.add(kind)
        sys.setswitchinterval(TURN)
        threading.Thread(target=self._do, args=(kind, work, then), daemon=True, name="opentex-aside").start()

    def busy(self) -> bool:
        return bool(self._running)

    def stop(self) -> None:
        self._over = True
        self._next.clear()

    def _do(self, kind, work, then) -> None:
        try:
            said = (True, work())
        except Exception:  # noqa: BLE001 - a text that cannot be read has no outline
            said = (False, None)
        try:
            self._ready.emit(kind, (then, *said))
        except RuntimeError:  # the window was closed meanwhile
            pass

    def _take(self, kind, said) -> None:
        self._running.discard(kind)
        if not self._running:
            sys.setswitchinterval(USUAL)
        then, fine, result = said
        if self._over:
            return
        if kind in self._next:
            self.run(kind, *self._next.pop(kind))
        if fine:
            then(result)
