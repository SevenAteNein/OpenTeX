"""What Qt leaves to be done on macOS: OpenTeX's name in the Dock, and the window's buttons within its own title row.

All of it is decoration. Elsewhere, and if macOS answers differently one day, these do nothing."""

from __future__ import annotations

import ctypes
import ctypes.util
import sys
from ctypes import c_bool, c_char_p, c_long, c_void_p
from functools import cache

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

LIGHTS = 90  # the width that the three buttons need
ROW = 52  # the height of the title row, where OpenTeX shows none of its own
UNIFIED, HIDDEN = 3, 1  # NSWindowToolbarStyleUnified, NSWindowTitleHidden


@cache
def _objc():
    ctypes.CDLL("/System/Library/Frameworks/AppKit.framework/AppKit")
    lib = ctypes.CDLL(ctypes.util.find_library("objc"))
    lib.objc_getClass.restype = lib.sel_registerName.restype = c_void_p
    lib.objc_getClass.argtypes = lib.sel_registerName.argtypes = [c_char_p]
    return lib


def _send(obj, selector: str, *args, types=(), returns=c_void_p):
    lib = _objc()
    call = ctypes.CFUNCTYPE(returns, c_void_p, c_void_p, *types)(("objc_msgSend", lib))
    return call(obj, lib.sel_registerName(selector.encode()), *args)


def _class(name: str):
    return _objc().objc_getClass(name.encode())


def _string(s: str):
    return _send(_class("NSString"), "stringWithUTF8String:", s.encode(), types=(c_char_p,))


def _native() -> bool:
    return sys.platform == "darwin" and QGuiApplication.platformName() == "cocoa"


def name_app(name: str) -> None:
    """Before the application starts: its name in the menu bar, where Python runs it without a bundle."""
    if sys.platform != "darwin":
        return
    try:
        info = _send(_send(_class("NSBundle"), "mainBundle"), "infoDictionary")
        if info:
            _send(info, "setObject:forKey:", _string(name), _string("CFBundleName"), types=(c_void_p, c_void_p))
    except (OSError, AttributeError, ValueError):
        pass


def name_in_dock(name: str) -> None:
    """Once it runs: the Dock takes the name from the program file, which is Python's, unless told."""
    if not _native():
        return
    try:
        bundle = _send(_send(_class("NSBundle"), "mainBundle"), "bundleIdentifier")
        if bundle and _send(_send(bundle, "lowercaseString"), "UTF8String", returns=c_char_p).endswith(b".opentex"):
            return  # OpenTeX.app
        services = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        this = services._LSGetCurrentApplicationASN
        this.restype, this.argtypes = c_void_p, []
        put = services._LSSetApplicationInformationItem
        put.restype, put.argtypes = ctypes.c_int, [ctypes.c_int, c_void_p, c_void_p, c_void_p, c_void_p]
        put(-2, this(), c_void_p.in_dll(services, "_kLSDisplayNameKey"), _string(name), None)
    except (OSError, AttributeError, ValueError):
        pass


def extend(window) -> bool:
    """Before a window is shown: let it reach up behind its buttons. Needs Qt 6.9."""
    if not (_native() and hasattr(Qt, "ExpandedClientAreaHint")):
        return False
    window.setWindowFlag(Qt.ExpandedClientAreaHint)
    window.setWindowFlag(Qt.NoTitleBarBackgroundHint)
    window.setAttribute(Qt.WA_ContentsMarginsRespectsSafeArea, False)
    return True


def centre_buttons(window) -> None:
    """An empty toolbar makes macOS put the three buttons in the middle of a higher title row. In full
    screen they are gone, and the toolbar would cover ours."""
    try:
        win = _send(int(window.winId()), "window")
        bar = None
        if not window.isFullScreen():
            bar = _send(_send(_class("NSToolbar"), "alloc"), "initWithIdentifier:", _string("opentex"), types=(c_void_p,))
        _send(win, "setToolbar:", bar, types=(c_void_p,), returns=None)
        if bar:
            _send(bar, "release", returns=None)
            _send(win, "setToolbarStyle:", UNIFIED, types=(c_long,), returns=None)
            _send(win, "setTitleVisibility:", HIDDEN, types=(c_long,), returns=None)
    except (OSError, AttributeError, ValueError):
        pass


def reduced_motion() -> bool:
    if not _native():
        return False
    try:
        return bool(_send(_send(_class("NSWorkspace"), "sharedWorkspace"), "accessibilityDisplayShouldReduceMotion", returns=c_bool))
    except (OSError, AttributeError, ValueError):
        return False
