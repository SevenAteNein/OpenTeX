"""What Qt leaves to be done for the system: the window's buttons within OpenTeX's own title row (macOS and
Windows), and its name in the Dock.

All of it is decoration. Elsewhere, and if macOS answers differently one day, these do nothing."""

from __future__ import annotations

import ctypes
import ctypes.util
import platform
import subprocess
import sys
from ctypes import c_bool, c_char_p, c_long, c_ulong, c_void_p
from functools import cache
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication

MAC, WINDOWS = "cocoa", "windows"
BUTTONS = {MAC: 90, WINDOWS: 144}  # the width that the window's buttons need
ROW = 50  # the height of the title row, where OpenTeX shows none of its own
TITLE_HIDDEN = 1  # NSWindowTitleHidden
SPACING, LEFT = 23, 19  # of the three buttons on macOS


class _Rect(ctypes.Structure):
    _fields_ = [(k, ctypes.c_double) for k in ("x", "y", "w", "h")]


_TIMER = ctypes.CFUNCTYPE(None, c_void_p, c_void_p)
_kept: dict = {}


class _Point(ctypes.Structure):
    _fields_ = [(k, ctypes.c_double) for k in ("x", "y")]


@cache
def _objc():
    ctypes.CDLL("/System/Library/Frameworks/AppKit.framework/AppKit")
    lib = ctypes.CDLL(ctypes.util.find_library("objc"))
    lib.objc_getClass.restype = lib.sel_registerName.restype = c_void_p
    lib.objc_getClass.argtypes = lib.sel_registerName.argtypes = [c_char_p]
    return lib


def _entry(returns, machine: str) -> str:
    """Intel Macs have a function of its own for answers that do not fit into two registers, such as a rectangle.
    With the usual one, the program crashes."""
    large = isinstance(returns, type) and issubclass(returns, ctypes.Structure) and ctypes.sizeof(returns) > 16
    return "objc_msgSend_stret" if large and machine == "x86_64" else "objc_msgSend"


def _send(obj, selector: str, *args, types=(), returns=c_void_p):
    lib = _objc()
    call = ctypes.CFUNCTYPE(returns, c_void_p, c_void_p, *types)((_entry(returns, platform.machine()), lib))
    return call(obj, lib.sel_registerName(selector.encode()), *args)


def _class(name: str):
    return _objc().objc_getClass(name.encode())


def _string(s: str):
    return _send(_class("NSString"), "stringWithUTF8String:", s.encode(), types=(c_char_p,))


def _native() -> bool:
    return sys.platform == "darwin" and QGuiApplication.platformName() == MAC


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


@cache
def composited() -> bool:
    """Whether windows can be translucent. On X11, that needs a program of its own, which not everyone runs."""
    if QGuiApplication.platformName() != "xcb":
        return True
    try:
        name = "X11"  # not as a literal in the call: PyInstaller would take the library along
        x = ctypes.CDLL(ctypes.util.find_library(name) or f"lib{name}.so.6")
        x.XOpenDisplay.restype, x.XOpenDisplay.argtypes = c_void_p, [c_char_p]
        x.XDefaultScreen.argtypes = x.XCloseDisplay.argtypes = [c_void_p]
        x.XInternAtom.restype, x.XInternAtom.argtypes = c_ulong, [c_void_p, c_char_p, ctypes.c_int]
        x.XGetSelectionOwner.restype, x.XGetSelectionOwner.argtypes = c_ulong, [c_void_p, c_ulong]
        display = x.XOpenDisplay(None)
        if not display:
            return True
        try:
            return bool(x.XGetSelectionOwner(display, x.XInternAtom(display, b"_NET_WM_CM_S%d" % x.XDefaultScreen(display), 0)))
        finally:
            x.XCloseDisplay(display)
    except (OSError, AttributeError):
        return True


def extend(window) -> str:
    """Before a window is shown: let it reach up behind its buttons, without a bar of the system's. Needs
    Qt 6.9. Returns the platform where that is so, else nothing."""
    platform = QGuiApplication.platformName()
    if platform not in BUTTONS or not hasattr(Qt, "ExpandedClientAreaHint"):
        return ""
    window.setWindowFlag(Qt.ExpandedClientAreaHint)
    window.setWindowFlag(Qt.NoTitleBarBackgroundHint)
    window.setAttribute(Qt.WA_ContentsMarginsRespectsSafeArea, False)
    return platform


def place_buttons(window, height: int) -> None:
    """macOS: the three buttons in the middle of a title row of this height. The system puts them back
    whenever it lays out the window, so this is for every change of its size or state."""
    if not _native() or window.isFullScreen():
        return
    try:
        win = _send(int(window.winId()), "window")
        _send(win, "setTitlebarAppearsTransparent:", True, types=(c_bool,), returns=None)  # Qt asks for it, but too early
        _send(win, "setTitleVisibility:", TITLE_HIDDEN, types=(c_long,), returns=None)
        buttons = [_send(win, "standardWindowButton:", i, types=(c_ulong,)) for i in range(3)]
        if not all(buttons):
            return
        holder = _send(_send(buttons[0], "superview"), "superview")  # clips, and takes the clicks
        frame = _send(win, "frame", returns=_Rect)
        _send(holder, "setFrame:", _Rect(0, frame.h - height, frame.w, height), types=(_Rect,), returns=None)
        for i, b in enumerate(buttons):
            size = _send(b, "frame", returns=_Rect)
            _send(b, "setFrameOrigin:", _Point(LEFT + i * SPACING, (height - size.h) / 2), types=(_Point,), returns=None)
    except (OSError, AttributeError, ValueError):
        pass


def hide_bar(window) -> None:
    """macOS: a window without its title and its three buttons, which still has round corners, a shadow, and edges to
    pull at. For every change of its size or state, as with `place_buttons`."""
    if not _native():
        return
    try:
        win = _send(int(window.winId()), "window")
        _send(win, "setTitlebarAppearsTransparent:", True, types=(c_bool,), returns=None)
        _send(win, "setTitleVisibility:", TITLE_HIDDEN, types=(c_long,), returns=None)
        button = _send(win, "standardWindowButton:", 0, types=(c_ulong,))
        if button:  # what holds them would take the clicks on what is below
            _send(_send(_send(button, "superview"), "superview"), "setHidden:", True, types=(c_bool,), returns=None)
    except (OSError, AttributeError, ValueError):
        pass


def drop_apples_feedback(title: str) -> None:
    """macOS puts “Send … Feedback to Apple” on top of the Help menu as it opens. What people have to say about
    OpenTeX would not reach us there, and the menu has an entry of our own."""
    if not _native():
        return

    def drop(_timer, _info):
        try:
            bar = _send(_send(_class("NSApplication"), "sharedApplication"), "mainMenu")
            item = _send(bar, "itemWithTitle:", _string(title), types=(c_void_p,))
            menu = item and _send(item, "submenu")
            if not menu:
                return
            entries = [_send(menu, "itemAtIndex:", i, types=(c_long,)) for i in range(_send(menu, "numberOfItems", returns=c_long))]
            apples = _objc().sel_registerName(b"_openFeedbackAssistant:")
            for i, entry in enumerate(entries):
                if _send(entry, "action") == apples:
                    for gone in entries[i : i + 2]:  # its line, too
                        if gone == entry or _send(gone, "isSeparatorItem", returns=c_bool):
                            _send(gone, "setHidden:", True, types=(c_bool,), returns=None)
        except (OSError, AttributeError, ValueError):
            pass

    try:
        cf = ctypes.CDLL(ctypes.util.find_library("CoreFoundation"))
        cf.CFRunLoopGetMain.restype = cf.CFRunLoopTimerCreate.restype = c_void_p
        cf.CFRunLoopTimerCreate.argtypes = [c_void_p, ctypes.c_double, ctypes.c_double, c_ulong, c_long, _TIMER, c_void_p]
        cf.CFRunLoopAddTimer.argtypes = [c_void_p] * 3
        cf.CFRelease.argtypes = [c_void_p]
        _kept["drop"] = _TIMER(drop)  # for as long as the timer may call it
        timer = cf.CFRunLoopTimerCreate(None, 0.0, 0.0, 0, 0, _kept["drop"], None)
        # An open menu has a run loop mode of its own, in which Qt's timers wait.
        cf.CFRunLoopAddTimer(cf.CFRunLoopGetMain(), timer, c_void_p.in_dll(cf, "kCFRunLoopCommonModes"))
        cf.CFRelease(timer)
    except (OSError, AttributeError, ValueError):
        pass


def only_buttons(window) -> None:
    """Windows: Qt would write the title and the icon over our row, and a QWidget always asks for them. So
    this is for the window itself, once it is there. Windows keeps thinking it has a caption, which it wants
    for snapping, for its animations, and to leave the taskbar free."""
    handle = window.windowHandle()
    if QGuiApplication.platformName() != WINDOWS or handle is None:
        return
    from ctypes import windll

    keep = Qt.Window | Qt.CustomizeWindowHint | Qt.WindowMinimizeButtonHint | Qt.WindowMaximizeButtonHint
    handle.setFlags(keep | Qt.WindowCloseButtonHint | Qt.ExpandedClientAreaHint | Qt.NoTitleBarBackgroundHint)
    hwnd, style, caption = c_void_p(int(window.winId())), -16, 0x00C80000  # GWL_STYLE, WS_CAPTION | WS_SYSMENU
    windll.user32.SetWindowLongW(hwnd, style, windll.user32.GetWindowLongW(hwnd, style) | caption)
    windll.user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x37)  # stay where it is, but look at the frame again


def asks_what_is_here(message) -> bool:
    """Windows wants to know which part of the window the mouse is over (WM_NCHITTEST)."""
    from ctypes import wintypes

    return wintypes.MSG.from_address(int(message)).message == 0x0084


def match_buttons(app, dark: bool | None) -> None:
    """Windows: the buttons in a colour that shows on ours. None: as the system has it."""
    hints = app.styleHints()
    if app.platformName() == WINDOWS and hasattr(hints, "setColorScheme"):
        hints.setColorScheme(Qt.ColorScheme.Unknown if dark is None else Qt.ColorScheme.Dark if dark else Qt.ColorScheme.Light)


def reduced_motion() -> bool:
    if not _native():
        return False
    try:
        return bool(_send(_send(_class("NSWorkspace"), "sharedWorkspace"), "accessibilityDisplayShouldReduceMotion", returns=c_bool))
    except (OSError, AttributeError, ValueError):
        return False


def reveal(path: Path) -> None:
    """Show a file in Finder or Explorer, selected in its folder; elsewhere the folder. A folder itself is opened."""
    if path.is_dir():
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
    elif sys.platform == "darwin":
        QProcess.startDetached("/usr/bin/open", ["-R", str(path)])
    elif sys.platform == "win32":
        subprocess.Popen(f'explorer /select,"{path}"')  # it wants the quotation marks just there
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
