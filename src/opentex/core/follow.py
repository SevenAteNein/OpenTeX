"""Where a file or folder is now that somebody else has renamed or moved.

Linux and macOS tell where an open file has gone, wherever that is. On Windows, holding it open would keep others from renaming
it, but its number on the disk opens it again, wherever it is. Where the system does not say, that number is looked for near the
old place."""

from __future__ import annotations

import os
import sys
from pathlib import Path

F_GETPATH = 50  # of macOS


class Followed:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._fd: int | None = None
        self._key: tuple[int, int] | None = None
        self.grasp(self.path)

    def grasp(self, path: Path) -> None:
        """It is at `path`. Programs often replace a file by a new one of the same name."""
        self.path = Path(path)
        try:
            s = os.stat(self.path)
            key = (s.st_dev, s.st_ino)
            if key == self._key:
                return
            self.let_go()
            self._key = key
            if sys.platform != "win32":
                self._fd = os.open(self.path, os.O_RDONLY | getattr(os, "O_CLOEXEC", 0))
        except OSError:
            pass

    def let_go(self) -> None:
        fd, self._fd = self._fd, None
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass

    def __del__(self):
        self.let_go()

    def _is(self, path: Path) -> bool:
        try:
            s = os.stat(path)
        except (OSError, ValueError):
            return False
        return (s.st_dev, s.st_ino) == self._key

    def where(self, around: list[Path] | tuple = ()) -> Path | None:
        """Its place now; None if it is gone. `around`: folders to look through where the system does not know"""
        if self._is(self.path):
            return self.path
        if self._fd is not None:
            try:
                if os.fstat(self._fd).st_nlink == 0:
                    return None
                if sys.platform == "darwin":
                    import fcntl

                    found = Path(os.fsdecode(fcntl.fcntl(self._fd, F_GETPATH, bytes(1024)).rstrip(b"\0")))
                else:
                    found = Path(os.readlink(f"/proc/self/fd/{self._fd}"))
                if self._is(found):
                    return None if _in_trash(found) else found
            except (OSError, ImportError, ValueError):
                pass
        elif sys.platform == "win32" and self._key and (found := _by_number(self.path.anchor, self._key[1])) and self._is(found):
            return None if _in_trash(found) else found
        for folder in (self.path.parent, *around):
            try:
                for p in Path(folder).iterdir():
                    if self._is(p):
                        return p
            except OSError:
                continue
        return None


def _by_number(drive: str, number: int) -> Path | None:
    """Windows: where on this drive the file or folder with this number is"""
    import ctypes
    from ctypes import wintypes

    class Id(ctypes.Structure):  # FILE_ID_DESCRIPTOR: its second half is for longer numbers
        _fields_ = [("size", wintypes.DWORD), ("kind", wintypes.DWORD), ("number", ctypes.c_ulonglong), ("rest", ctypes.c_ulonglong)]

    if not 0 < number < 1 << 64:
        return None
    k = ctypes.WinDLL("kernel32")
    k.CreateFileW.restype = k.OpenFileById.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k.OpenFileById.argtypes = [wintypes.HANDLE, ctypes.POINTER(Id), wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    k.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    bad, look, share, folders = wintypes.HANDLE(-1).value, 0x80, 7, 0x02000000  # only its properties, and nobody is kept from it
    root = k.CreateFileW(drive, look, share, None, 3, folders, None)
    if root in (None, bad):
        return None
    try:
        h = k.OpenFileById(root, ctypes.byref(Id(ctypes.sizeof(Id), 0, number, 0)), look, share, None, folders)
        if h in (None, bad):
            return None
        try:
            name = ctypes.create_unicode_buffer(32768)
            if not k.GetFinalPathNameByHandleW(h, name, len(name), 0):
                return None
        finally:
            k.CloseHandle(h)
    finally:
        k.CloseHandle(root)
    said = name.value
    return Path("\\\\" + said[8:] if said.startswith("\\\\?\\UNC\\") else said[4:] if said.startswith("\\\\?\\") else said)


def _in_trash(path: Path) -> bool:
    return any(part in (".Trash", ".Trashes", "$Recycle.Bin") or part.startswith(".Trash-") for part in path.parts) or any(part.lower() == "$recycle.bin" for part in path.parts) or "/Trash/files/" in path.as_posix()


def newest_like(root: Path, files: list[str], open_: set[str], rel: str, text: str) -> str | None:
    """The file that has taken the place of `rel`, which is gone: of the same kind, not open, newer than the others, and
    saying much the same"""
    import difflib

    suffix = Path(rel).suffix
    its = [f for f in files if f.endswith(suffix) and f not in open_]
    its.sort(key=lambda f: -_born(root / f))
    for f in its[:5]:
        try:
            other = (root / f).read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
        except OSError:
            continue
        if other == text or difflib.SequenceMatcher(None, other[:6000], text[:6000], autojunk=False).quick_ratio() > 0.9 and abs(len(other) - len(text)) < 0.3 * max(len(text), 1):
            return f
    return None


def _born(path: Path) -> float:
    try:
        s = path.stat()
    except OSError:
        return 0
    return max(s.st_mtime, s.st_ctime)
