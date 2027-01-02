"""What the background threads have to say to the window's thread"""

from __future__ import annotations

from collections import deque

from PySide6.QtCore import QObject, Qt, Signal


class _Post(QObject):
    """Takes what the background thread has to say to the window's thread. Only an empty signal crosses over, from an
    object that is always there: sending Python objects straight from the other thread crashed Qt now and then, and so did a signal
    from a window that was being deleted just then."""

    rung = Signal()

    def __init__(self):
        super().__init__()
        self._mail: deque = deque()
        self._ringing = False
        self.rung.connect(self._open, Qt.QueuedConnection)

    def put(self, who: QObject, signal: str, args: tuple) -> None:
        self._mail.append((who, signal, args))
        if not self._ringing:
            self._ringing = True
            self.rung.emit()

    def _open(self) -> None:
        if not self._mail:
            return
        who, signal, args = self._mail.popleft()
        self._ringing = False  # first: whatever comes from now on rings again
        if self._mail:  # the next ones do not wait for this one, which may open a dialog
            self._ringing = True
            self.rung.emit()
        try:
            getattr(who, signal).emit(*args)
        except RuntimeError:  # the window is gone
            pass


_post = _Post()


def tell(who: QObject, signal: str, *args) -> None:
    """Have `who` emit its signal, in the window's thread. Nothing happens if it is gone by then."""
    _post.put(who, signal, args)
