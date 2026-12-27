"""Files that are only online: OneDrive, iCloud Drive, Dropbox, and others show every file, but bring its content only once
somebody reads it. That takes as long as the network takes, and can fail. So nothing reads one while a window waits for it."""

from __future__ import annotations

import errno
import os
import time
from pathlib import Path
from typing import Iterable

DATALESS = 0x40000000  # macOS: SF_DATALESS in st_flags
RECALL = 0x00400000 | 0x00001000  # Windows: FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS and _OFFLINE
SLOW = {errno.ETIMEDOUT, errno.EDEADLK, errno.EAGAIN, errno.EINTR}  # what is worth another try


def away(path: str | Path) -> bool:
    """Whether the content is not on this computer. Asking does not fetch it."""
    try:
        st = os.stat(path)
    except OSError:
        return False
    return bool(getattr(st, "st_flags", 0) & DATALESS or getattr(st, "st_file_attributes", 0) & RECALL)


def fetch(path: str | Path, tries: int = 3, pause: float = 2.0) -> None:
    """Have the content brought here, however long it takes. Raises what the last try did."""
    for n in range(1, tries + 1):
        try:
            with open(path, "rb") as f:
                while f.read(1 << 20):
                    pass
            return
        except OSError as e:
            if n == tries or e.errno not in SLOW:
                raise
            time.sleep(pause * n)


def bring(paths: Iterable[Path]) -> None:
    """Those of `paths` that are away."""
    for p in paths:
        if away(p):
            fetch(p, tries=2, pause=0.5)
