"""Writing in GNU TeXmacs, inside OpenTeX's window.

The real TeXmacs runs without a window of its own. A small Scheme script
(data/texmacs-bridge.scm) connects it to this process over the loopback
interface: keys, clicks, and menu choices go there; the caret, the menus, and the
typeset pages come back. TeXmacs itself is not modified.
"""

from __future__ import annotations

import json
import secrets
import subprocess
import sys
import time
from importlib.resources import files
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTemporaryDir, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QGuiApplication, QKeySequence, QPainter
from PySide6.QtNetwork import QHostAddress, QTcpServer
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QFileDialog,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QStackedLayout,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from opentex.core.compiler import program, tool_env
from opentex.core.i18n import tr
from opentex.core.tree import clean_texmacs

from .pdfview import _Renderer
from .pinch import Pinch
from .shade import Shades
from .widgets import Menu

UNIT = 600 * 256 / 72  # TeXmacs' lengths per PDF point
GAP = 14
SHIFT = 256  # as TeXmacs counts the keys that are held with a mouse button: from the caret to here
UP, DOWN = 9.5, 3.5  # the caret above and below the baseline, in points
KEYS = {
    Qt.Key_Return: "return", Qt.Key_Enter: "return", Qt.Key_Tab: "tab", Qt.Key_Backtab: "S-tab", Qt.Key_Backspace: "backspace",
    Qt.Key_Delete: "delete", Qt.Key_Escape: "escape", Qt.Key_Left: "left", Qt.Key_Right: "right", Qt.Key_Up: "up", Qt.Key_Down: "down",
    Qt.Key_Home: "home", Qt.Key_End: "end", Qt.Key_PageUp: "pageup", Qt.Key_PageDown: "pagedown", Qt.Key_Insert: "insert",
    Qt.Key_Space: "space",
}  # fmt: skip
KEYS.update({getattr(Qt, f"Key_F{i}"): f"F{i}" for i in range(1, 13)})
MOVES = {"left", "right", "up", "down", "home", "end", "pageup", "pagedown", "escape"}
MODIFIERS = {
    int(Qt.Key_Shift), int(Qt.Key_Control), int(Qt.Key_Alt), int(Qt.Key_Meta), int(Qt.Key_AltGr), int(Qt.Key_CapsLock),
}  # fmt: skip


def key_name(key: int, text: str, mods: Qt.KeyboardModifier, mac: bool = sys.platform == "darwin") -> str:
    """What TeXmacs calls a key, or "" for one that is not for it."""
    if int(key) in MODIFIERS:
        return ""
    ctrl, alt, meta = (bool(mods & m) for m in (Qt.ControlModifier, Qt.AltModifier, Qt.MetaModifier))
    prefix = ("M-" if ctrl else "") + ("C-" if meta else "") if mac else ("C-" if ctrl else "") + ("M-" if meta else "")
    name = KEYS.get(key, "")
    if name:
        shift = "S-" if mods & Qt.ShiftModifier and name not in ("space", "S-tab") else ""
        return prefix + ("A-" if alt else "") + shift + name
    if text and text.isprintable() and not ctrl and not meta:
        return text  # Alt may have made another character of it
    if 33 <= int(key) <= 126 and (prefix or alt):
        char = chr(int(key))
        return prefix + ("A-" if alt else "") + (char if mods & Qt.ShiftModifier else char.lower())
    return ""


def scheme(x) -> str:
    if isinstance(x, str):
        return '"' + x.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "").replace("\n", " ") + '"'
    return str(x)


def _joined(pieces: list) -> str:
    return "".join("\n" if p is True else p for p in pieces)


class Engine(QObject):
    """One TeXmacs process with one document."""

    said = Signal(list)
    ended = Signal(str)

    def __init__(self, path: Path, parent=None):
        super().__init__(parent)
        self.path = path
        self.ready = False
        self.over = False
        self._secret = secrets.token_hex(16)
        self._buf = b""
        self._socket = None
        self._server = QTcpServer(self)
        self._server.newConnection.connect(self._connected)
        self._process: subprocess.Popen | None = None
        self.dir = QTemporaryDir()  # only this user can read it
        self._watch = QTimer(self, interval=500, timeout=self._look)
        self._late = QTimer(self, singleShot=True, interval=60000, timeout=lambda: self._end(tr("TeXmacs did not answer.")))

    def start(self) -> None:
        exe = program("texmacs")
        if not exe:
            self._end(tr("GNU TeXmacs was not found. It is free: www.texmacs.org"))
            return
        if not self._server.listen(QHostAddress.LocalHost, 0):
            self._end(self._server.errorString())
            return
        bridge = files("opentex") / "data" / "texmacs-bridge.scm"
        script = Path(self.dir.filePath("start.scm"))
        script.write_text(
            f"(define opentex-port {self._server.serverPort()})\n(define opentex-secret {scheme(self._secret)})\n(define opentex-file {scheme(self.path.as_posix())})\n(load {scheme(Path(str(bridge)).as_posix())})\n",
            encoding="utf-8",
        )
        env = tool_env()
        for name in ("QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "QT_QPA_PLATFORMTHEME", "QT_STYLE_OVERRIDE"):  # meant for our Qt
            env.pop(name, None)
        env["QT_QPA_PLATFORM"] = "offscreen"
        kwargs = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
        try:
            self._process = subprocess.Popen(
                [exe, "-s", str(self.path), "-x", f"(load {scheme(script.as_posix())})"], cwd=self.path.parent, env=env,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kwargs,
            )  # fmt: skip
        except OSError as e:
            self._end(tr("TeXmacs did not start: {error}", error=e))
            return
        self._watch.start()
        self._late.start()

    def _look(self) -> None:
        if self._process and self._process.poll() is not None:
            self._end(tr("TeXmacs has stopped."))

    def _end(self, why: str) -> None:
        if self.over:
            return
        self.over = True
        self.ready = False
        self._watch.stop()
        self._late.stop()
        self._server.close()
        if self._process and self._process.poll() is None:
            self._process.kill()
        self.ended.emit(why)

    def _connected(self) -> None:
        while s := self._server.nextPendingConnection():
            if self._socket:
                s.abort()
                continue
            s.readyRead.connect(lambda s=s: self._read(s))

    def _read(self, s) -> None:
        if self._socket is None:  # it says the secret first
            if not s.canReadLine():
                if s.bytesAvailable() > 200:
                    s.abort()
                return
            if not secrets.compare_digest(bytes(s.readLine()).strip(), self._secret.encode()):
                s.abort()
                return
            self._socket = s
            self._server.close()
        if s is not self._socket:
            return
        self._buf += bytes(s.readAll())
        *lines, self._buf = self._buf.split(b"\n")
        for line in lines:
            try:
                message = json.loads(line.decode("utf-8", "replace"))
            except ValueError:
                continue
            if message and message[0] == "hello":
                self.ready = True
                self._late.stop()
            self.said.emit(message)

    def send(self, name: str, *args) -> None:
        if self._socket and not self.over:
            self._socket.write(("(" + " ".join([name, *map(scheme, args)]) + ")\n").encode())
            self._socket.flush()

    def wait(self, kind: str, ms: int, about=None) -> list | None:
        """Wait for one kind of message, without letting anything else in the window happen. What it is `about`
        tells it from a late answer to an earlier question."""
        got: list = []
        catch = lambda m: got.append(m) if m and m[0] == kind and about in (None, *m[1:2]) else None  # noqa: E731
        self.said.connect(catch)
        until = time.monotonic() + ms / 1000
        while not got and not self.over and self._socket and (left := until - time.monotonic()) > 0:
            if not self._socket.waitForReadyRead(max(1, min(100, int(left * 1000)))) and self._process.poll() is not None:
                break
        self.said.disconnect(catch)
        return got[0] if got else None

    def stop(self) -> None:
        if self.over:
            return
        self.over = True
        self._watch.stop()
        self._late.stop()
        self._server.close()
        if self._socket:
            self._socket.write(b"(quit)\n")
            self._socket.flush()
            self._socket.waitForBytesWritten(200)
        if self._process:
            try:
                self._process.wait(1.5 if self._socket else 0)
            except subprocess.TimeoutExpired:
                self._process.kill()
                self._process.wait()
        self.dir.remove()


class Canvas(QAbstractScrollArea):
    """The pages, the caret, and the selection; keys and clicks go to TeXmacs."""

    typed = Signal()  # something that may have changed the document
    zoomed = Signal()
    comment_wanted = Signal()
    comment_entered = Signal(str)  # the comment whose passage was clicked, or ""

    def __init__(self, engine: Engine, colours, parent=None):
        super().__init__(parent)
        self.engine = engine
        self.setFrameShape(QAbstractScrollArea.NoFrame)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_InputMethodEnabled)
        self.viewport().setCursor(Qt.IBeamCursor)
        self.set_colors(colours)
        self._pose: tuple | None = None  # another scale, left edge, and upper edge than those of now
        self._bar = None
        self._drawn_at = 0.0
        self.zoom = 0.0  # 0: as wide as the window allows
        self.count = 1
        self.size_pt = (595.27, 841.89)
        self.pages: dict[int, tuple[int, _Renderer]] = {}  # number → (version, PDF)
        self._images: dict[tuple, object] = {}
        self.shades = Shades(self)
        self.pinch = Pinch(self)
        self.pinch.zoomed.connect(lambda by, at: self.zoom_at(self.scale * by, at))
        self.pinch.ended.connect(lambda: self.set_zoom(self.zoom))
        self.pinch.tapped.connect(lambda _at: self.set_zoom(0))
        self._rows: list | None = None
        self.version = 1
        self._asked = False
        self.caret = (0.0, 0.0)
        self.selected = False
        self.ends: tuple = ()  # where the selection begins and ends
        self._pressed: QPointF | None = None  # where the button went down
        self._dragging = False
        self._pull = QTimer(self, interval=40, timeout=self._pulled)  # the mouse is beyond the edge: the page moves on
        self.marks: dict[str, tuple] = {}  # comment → (start, end, tool tip), the places in points
        self._entered = ""
        self._lit = True
        self._blink = QTimer(self, interval=530, timeout=self._blinks)
        self._blink.start()
        self._again = QTimer(self, singleShot=True, interval=350, timeout=self._settle)

    def set_colors(self, c) -> None:
        self.accent = QColor(c.accent)
        self.ground = QColor(c.panel if hasattr(c, "panel") else c.hover)
        self.viewport().setStyleSheet(f"background: {self.ground.name()};")

    # ── geometry ──

    @property
    def scale(self) -> float:
        if self._pose:
            return self._pose[0]
        fit = max(0.3, (self.viewport().width() - 2 * GAP) / self.size_pt[0])
        return self.zoom or min(fit, 1.6)

    def _left(self) -> float:
        if self._pose:
            return self._pose[1]
        w = self.size_pt[0] * self.scale
        return max(GAP, (self.viewport().width() - w) / 2) - self.horizontalScrollBar().value()

    def _top(self, i: int) -> float:
        first = self._pose[2] if self._pose else GAP - self.verticalScrollBar().value()
        return first + i * (self.size_pt[1] * self.scale + GAP)

    def _place(self, x: float, y: float) -> QPointF:
        """From TeXmacs' coordinates (points, all pages stacked) to the viewport's."""
        i = min(self.count - 1, max(0, int(y // self.size_pt[1])))
        return QPointF(self._left() + x * self.scale, self._top(i) + (y - i * self.size_pt[1]) * self.scale)

    def _point(self, p: QPointF) -> tuple[int, int]:
        step = self.size_pt[1] * self.scale + GAP
        y = p.y() + self.verticalScrollBar().value() - GAP
        i = min(self.count - 1, max(0, int(y // step)))
        inside = min(self.size_pt[1] - 1, max(0.0, (y - i * step) / self.scale))
        return round((p.x() - self._left()) / self.scale * UNIT), -round((i * self.size_pt[1] + inside) * UNIT)

    def fit(self) -> None:
        w, h = (round(v * self.scale) for v in self.size_pt)
        view = self.viewport().size()
        self.verticalScrollBar().setRange(0, max(0, GAP + self.count * (h + GAP) - view.height()))
        self.verticalScrollBar().setPageStep(view.height())
        self.verticalScrollBar().setSingleStep(40)
        self.horizontalScrollBar().setRange(0, max(0, w + 2 * GAP - view.width()))
        self.horizontalScrollBar().setPageStep(view.width())
        self._drawn_at = self.scale
        self.viewport().update()

    def resizeEvent(self, ev):  # noqa: N802
        """The page is as wide as there is room. What is at the upper edge stays there."""
        before, value = self._drawn_at, self.verticalScrollBar().value() - GAP
        self.fit()
        if before and before != self.scale and value > 0:
            i, inside = divmod(value, self.size_pt[1] * before + GAP)
            self.verticalScrollBar().setValue(round(GAP + i * (self.size_pt[1] * self.scale + GAP) + inside / before * self.scale))
        self._request()

    # ── while a sidebar comes or goes (motion.drawer) ──

    def pose(self, within: QWidget) -> tuple:
        """Where it is and how large its pages are."""
        view, bar = self.viewport(), self.verticalScrollBar()
        self._bar = bar.grab() if bar.isVisible() else None
        return QRectF(QRect(view.mapTo(within, QPoint(0, 0)), view.size())), self.scale, self._left(), self._top(0)

    def paint_between(self, p: QPainter, a: tuple, b: tuple, t: float) -> None:
        """On the way from one pose to another."""
        (x, y, w, h), *pose = (
            tuple(u + (v - u) * t for u, v in zip(m.getRect(), n.getRect(), strict=True)) if isinstance(m, QRectF) else m + (n - m) * t for m, n in zip(a, b, strict=True)
        )
        x, w = round(x), round(x + w) - round(x)
        p.save()
        p.translate(x, y)
        if self._bar:
            p.drawPixmap(w, 0, self._bar)
        p.setClipRect(QRectF(0, 0, w, h), Qt.IntersectClip)
        p.fillRect(QRectF(0, 0, w, h), self.ground)
        self._pose = tuple(pose)
        try:
            self._paint(p, QSize(w, round(h)))
        finally:
            self._pose = None
        self.shades.paint_in(p, QRect(0, 0, w, round(h)))
        p.restore()

    def set_zoom(self, z: float) -> None:
        self.zoom = z and max(0.3, min(5.0, z))
        self._images.clear()
        self.fit()
        self._request()
        self.zoomed.emit()

    def zoom_at(self, z: float, at: QPointF) -> None:
        """Zoom around a place in the viewport: what is there stays there."""
        step = self.size_pt[1] * self.scale + GAP
        i = min(self.count - 1, max(0, int((at.y() + self.verticalScrollBar().value() - GAP) // step)))
        x, y = (at.x() - self._left()) / self.scale, (at.y() - self._top(i)) / self.scale
        self.zoom = max(0.3, min(5.0, z))
        self.fit()
        for bar, off in (
            (self.horizontalScrollBar(), self._left() + x * self.scale - at.x()),
            (self.verticalScrollBar(), self._top(i) + y * self.scale - at.y()),
        ):
            bar.setValue(round(bar.value() + off))
        self.zoomed.emit()

    def scrollContentsBy(self, dx, dy):  # noqa: N802
        self.viewport().update()
        self._request()

    def visible(self, height: int = 0) -> list[int]:
        h, height = self.size_pt[1] * self.scale, height or self.viewport().height()
        return [i for i in range(self.count) if self._top(i) < height and self._top(i) + h > 0]

    # ── what TeXmacs says ──

    def on_state(self, m: list) -> None:
        _, x, y, _w, _h, count, _mode, selected, _path, _stamp = m
        before = self.caret
        self.caret = (x / UNIT, -y / UNIT)
        if count != self.count:
            self.count = max(1, count)
            self._rows = None
            self.fit()
        self.selected = bool(selected)
        self._lit = True
        self._blink.start()
        if self.caret != before and not self._pressed:
            self._reveal()
        self.viewport().update()
        QGuiApplication.inputMethod().update(Qt.ImCursorRectangle)
        self._request()

    def on_selection(self, spots: list) -> None:
        self.ends = tuple((spots[i] / UNIT, -spots[i + 1] / UNIT) for i in (0, 2)) if spots else ()
        self.viewport().update()

    def on_pages(self, first: int, last: int, file: str, version: int) -> None:
        self._asked = False
        path = Path(file)
        try:
            pdf = _Renderer(path.read_bytes())
        except Exception:  # noqa: BLE001 — a page that cannot be read now is asked for again with the next change
            pdf = None
        path.unlink(missing_ok=True)
        if pdf and pdf.page_count:
            size = pdf.page_size(0)
            if size != self.size_pt:
                self.size_pt = size
                self.fit()
            self.pages[first - 1] = (version, pdf)
            self._rows = None
            self._images = {k: v for k, v in self._images.items() if k[0] != first - 1}
            self.viewport().update()
        self._request()

    def changed(self) -> None:
        self.version += 1
        self._again.start()
        self.typed.emit()

    def _settle(self) -> None:
        """Numbers and references can follow a moment after the edit."""
        self.version += 1
        self._request()

    def _request(self) -> None:
        if self._asked or not self.engine.ready:
            return
        caret = int(self.caret[1] // self.size_pt[1])
        for i in sorted(self.visible(), key=lambda i: abs(i - caret)):
            if self.pages.get(i, (0,))[0] < self.version:
                self._asked = True
                self.engine.send("pages", i + 1, i + 1, Path(self.engine.dir.filePath(f"{i}.pdf")).as_posix(), self.version)
                return

    def _reveal(self) -> None:
        p = self._place(*self.caret)
        bar, h = self.verticalScrollBar(), self.viewport().height()
        if p.y() < 30:
            bar.setValue(round(bar.value() + p.y() - h * 0.3))
        elif p.y() > h - 30:
            bar.setValue(round(bar.value() + p.y() - h * 0.7))

    # ── painting ──

    def _blinks(self) -> None:
        self._lit = not self._lit
        p = self._place(*self.caret)
        self.viewport().update(round(p.x()) - 4, round(p.y() - 20 * self.scale), 8, round(40 * self.scale))

    def _lines(self) -> list[tuple[float, float, float, float]]:
        """All lines of text that were drawn, the pages stacked."""
        if self._rows is None:
            self._rows = []
            for i in sorted(self.pages):
                if i < self.count:
                    up = i * self.size_pt[1]
                    self._rows += [(a, b + up, c, d + up) for a, b, c, d in self.pages[i][1].lines(0)]
        return self._rows

    def _line_at(self, x: float, y: float) -> int | None:
        """The line that TeXmacs means by a caret position: it is a little off its baseline, more so before a gap."""
        near = [(abs(d - 2 - y), k) for k, (a, _, c, d) in enumerate(self._lines()) if a - 4 <= x <= c + 12 and -5 < y - (d - 3) < 12]
        return min(near)[1] if near else None

    def _caret(self) -> tuple[float, float]:
        """Top and bottom of the caret."""
        x, y = self.caret
        k = self._line_at(x, y)
        if k is None:
            return y - UP, y + DOWN
        _, top, _, bottom = self._lines()[k]
        return (top, bottom) if bottom - top >= 9 else (bottom - 11, bottom + 1)

    def _selection(self) -> list[QRectF]:
        """The selected part of each line, in points."""
        return self._between(*self.ends) if self.ends else []

    def _between(self, a: tuple[float, float], b: tuple[float, float]) -> list[QRectF]:
        """The part of each line from one place of the caret to another."""
        rows = self._lines()
        (x0, y0), (x1, y1) = sorted((a, b), key=lambda p: (round(p[1]), p[0]))
        first, last = self._line_at(x0, y0), self._line_at(x1, y1)
        if first is None or last is None or first == last:
            top, bottom = (y0 - UP, y1 + DOWN) if first is None else rows[first][1::2]
            return [QRectF(min(x0, x1), top, abs(x1 - x0), bottom - top)]
        parts = []
        for k in range(first, last + 1):
            a, b, c, d = rows[k]
            a, c = x0 if k == first else a, x1 if k == last else c
            parts.append(QRectF(a, b, max(0.0, c - a), d - b))
        return parts

    def set_marks(self, marks: dict[str, tuple]) -> None:
        self.marks = marks
        self.viewport().update()

    def _mark_at(self, pos: QPointF) -> str:
        """The innermost commented passage at a point of the viewport."""
        found = []
        for cid, (a, b, _tip) in self.marks.items():
            rects = self._between(a, b)
            if any(self._on_screen(r).contains(pos) for r in rects):
                found.append((sum(r.width() for r in rects), cid))
        return min(found)[1] if found else ""

    def _on_screen(self, r: QRectF) -> QRectF:
        a = self._place(r.x(), r.y())
        return QRectF(a.x(), a.y(), r.width() * self.scale, r.height() * self.scale)

    def viewportEvent(self, ev):  # noqa: N802
        if ev.type() == QEvent.ToolTip:
            cid = self._mark_at(QPointF(ev.pos()))
            if cid:
                QToolTip.showText(ev.globalPos(), self.marks[cid][2], self)
            else:
                QToolTip.hideText()
            return True
        return super().viewportEvent(ev)

    def contextMenuEvent(self, ev):  # noqa: N802
        menu = Menu(self)
        menu.addAction(tr("Comment…"), self.comment_wanted.emit)
        menu.exec(ev.globalPos())
        menu.deleteLater()

    def paintEvent(self, ev):  # noqa: N802
        p = QPainter(self.viewport())
        self._paint(p, self.viewport().size())
        p.end()

    def _paint(self, p: QPainter, size: QSize) -> None:
        dpr = self.devicePixelRatioF()
        w, h = self.size_pt[0] * self.scale, self.size_pt[1] * self.scale
        for i in self.visible(size.height()):
            place = QRectF(self._left(), self._top(i), w, h)
            p.fillRect(place, Qt.white)
            if i in self.pages:
                key = (i, round(self.scale * dpr, 4))
                if self.pinch.active or self._pose:  # stretched until the fingers rest, or the sidebar
                    key = next((k for k in self._images if k[0] == i), key)
                    p.setRenderHint(QPainter.SmoothPixmapTransform)
                if key not in self._images:
                    self._images = {k: v for k, v in self._images.items() if k[0] != i}  # of another size
                    self._images[key] = self.pages[i][1].render(0, self.scale * dpr)
                img = self._images[key]
                p.drawImage(place, img, QRectF(img.rect()))
        shade = QColor(self.accent)
        for cid, (a, b, _tip) in self.marks.items():
            shade.setAlpha(90 if cid == self._entered else 45)
            for r in self._between(a, b):
                p.fillRect(self._on_screen(r), shade)
        shade.setAlpha(70)
        for r in self._selection():
            p.fillRect(self._on_screen(r), shade)
        if self._lit and self.hasFocus() and self.engine.ready:
            c = self._place(*self.caret)
            top, bottom = self._caret()
            p.fillRect(QRectF(c.x() - 0.75, c.y() + (top - self.caret[1]) * self.scale, 1.8, (bottom - top) * self.scale), self.accent)

    # ── keys and mouse ──

    SHORTCUTS = (
        (QKeySequence.Undo, "undo"), (QKeySequence.Redo, "redo"), (QKeySequence.Cut, "cut"), (QKeySequence.Copy, "copy"),
        (QKeySequence.Paste, "paste"), (QKeySequence.SelectAll, "all"), (QKeySequence.Bold, "bold"), (QKeySequence.Italic, "italic"),
    )  # fmt: skip

    def event(self, ev):
        if ev.type() == QEvent.ShortcutOverride:
            plain = not ev.modifiers() & (Qt.ControlModifier | Qt.MetaModifier | Qt.AltModifier)
            if plain or any(ev.matches(k) for k, _ in self.SHORTCUTS):
                ev.accept()
                return True
        return super().event(ev)

    def focusNextPrevChild(self, _next):  # noqa: N802
        return False  # Tab is TeXmacs'

    def do(self, what: str) -> None:
        if what == "paste":
            self.insert_text(QGuiApplication.clipboard().text())
        elif what in ("bold", "italic"):
            self.engine.send("with", what)
            self.changed()
        else:
            self.engine.send(what)
            if what in ("undo", "redo", "cut"):
                self.changed()

    def insert_text(self, text: str) -> None:
        paragraphs = [" ".join(p.split()) for p in text.replace("\r", "").split("\n\n")]
        for i, part in enumerate(p for p in paragraphs if p):
            if i:
                self.engine.send("key", "return")
            self.engine.send("insert", part)
        self.changed()

    def keyPressEvent(self, ev):  # noqa: N802
        for keys, what in self.SHORTCUTS:
            if ev.matches(keys):
                self.do(what)
                return
        name = key_name(ev.key(), ev.text(), ev.modifiers())
        if not name:
            ev.ignore()
            return
        moves = name.split("-")[-1] in MOVES
        self.engine.send("key", name)
        if not moves:
            self.changed()

    def inputMethodEvent(self, ev):  # noqa: N802
        if ev.commitString():
            self.engine.send("key", *ev.commitString())
            self.changed()
        ev.accept()

    def inputMethodQuery(self, q):  # noqa: N802
        if q == Qt.ImEnabled:
            return True
        if q == Qt.ImCursorRectangle:
            c = self._place(*self.caret)
            return QRectF(c.x(), c.y() - UP * self.scale, 2, (UP + DOWN) * self.scale).toRect()
        return super().inputMethodQuery(q)

    def _mouse(self, kind: str, at: QPointF, buttons: int) -> None:
        """TeXmacs' own window tells dragging from moving. The names are those it uses then."""
        self.engine.send("mouse", kind, *self._point(at), buttons)

    def mousePressEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.LeftButton:
            self._pressed, self._dragging = ev.position(), False
            self._mouse("press-left", ev.position(), 1 + SHIFT * bool(ev.modifiers() & Qt.ShiftModifier))

    def mouseMoveEvent(self, ev):  # noqa: N802
        if self._pressed is None:
            return
        if not self._dragging:
            if (ev.position() - self._pressed).manhattanLength() < QGuiApplication.styleHints().startDragDistance() / 2:
                return
            self._dragging = True
            self._mouse("start-drag-left", self._pressed, 1)
        self._at = ev.position()
        self._mouse("dragging-left", self._at, 1)
        if self.viewport().rect().contains(self._at.toPoint()):
            self._pull.stop()
        elif not self._pull.isActive():
            self._pull.start()

    def _pulled(self) -> None:
        h, y = self.viewport().height(), self._at.y()
        by = min(0.0, y) + max(0.0, y - h)
        bar = self.verticalScrollBar()
        before = bar.value()
        bar.setValue(round(before + max(-60.0, min(60.0, by / 2))))
        if bar.value() != before:
            self._mouse("dragging-left", QPointF(self._at.x(), max(1.0, min(h - 1.0, y))), 1)

    def mouseReleaseEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.LeftButton:
            dragged, self._pressed, self._dragging = self._dragging, None, False
            self._pull.stop()
            self._mouse("end-drag-left" if dragged else "release-left", ev.position(), 0)
            if not dragged:
                self.enter(self._mark_at(ev.position()))

    def enter(self, cid: str) -> None:
        if cid != self._entered:
            self._entered = cid
            self.viewport().update()
            self.comment_entered.emit(cid)

    def mouseDoubleClickEvent(self, ev):  # noqa: N802
        self._pressed = None
        self._mouse("double-left", ev.position(), 0)


class TexmacsPage(QWidget):
    failed = Signal(str)
    edited = Signal()
    saved = Signal()
    exported = Signal(str)
    began = Signal()
    stopped = Signal()
    bar_changed = Signal()  # the toolbar has something else to show
    font_wanted = Signal(bool)  # for the whole document?
    text_read = Signal()  # `text` and `spots` are new
    passage = Signal(int, int)  # what a new comment is about, in `text`
    comment_wanted = Signal()
    comment_entered = Signal(str)

    MENUS = ("Insert", "Focus", "Format", "Document", "Go", "Tools")  # as TeXmacs calls them; "Edit" is in the window's own

    def __init__(self, path: Path, colours, fresh: bool = False, parent=None):
        super().__init__(parent)
        self.path = path
        self.colours = colours
        self.fresh = fresh  # just translated: number the references first
        self.stamp: tuple = ()  # the file, as this page last read or wrote it
        self.modified = False
        self._edits = 0  # TeXmacs does not say reliably whether there is something to save
        self.text: str | None = None  # what TeXmacs last said the document says, without the markup
        self.spots: dict[str, list] = {}  # comment → its passage in `text`, and where that begins and ends on the pages
        self._text_stamp = -1
        self.font = ("", "", "")  # family, style, and size at the caret
        self.setObjectName("page")
        self.setAttribute(Qt.WA_StyledBackground, True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.body = QStackedLayout()
        lay.addLayout(self.body, 1)
        self.body.addWidget(self._message_page())
        self.engine: Engine | None = None
        self.canvas: Canvas | None = None
        self.start()

    def _message_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(40, 40, 40, 40)
        lay.setSpacing(14)
        lay.addStretch(1)
        self.title, self.note = QLabel(), QLabel()
        self.title.setObjectName("windowTitle")
        self.note.setObjectName("muted")
        for lab in (self.title, self.note):
            lab.setAlignment(Qt.AlignCenter)
            lab.setWordWrap(True)
            lay.addWidget(lab)
        self.button = QPushButton(tr("Try again"))
        self.button.setObjectName("primary")
        self.button.clicked.connect(self.start)
        lay.addWidget(self.button, 0, Qt.AlignHCenter)
        lay.addStretch(1)
        return w

    @property
    def live(self) -> bool:
        return bool(self.engine and self.engine.ready)

    def start(self) -> None:
        self.title.setText(tr("Starting GNU TeXmacs…"))
        self.note.setText(tr("The first time, this can take a while: it looks at all your fonts."))
        self.button.hide()
        self.body.setCurrentIndex(0)
        if self.canvas:
            self.body.removeWidget(self.canvas)
            self.canvas.deleteLater()
        if self.engine:
            self.engine.deleteLater()
        self.stamp = self.file_stamp()
        self.modified = False
        self.spots = {}
        self.engine = Engine(self.path, self)
        self.canvas = Canvas(self.engine, self.colours)
        self.body.addWidget(self.canvas)
        self.canvas.typed.connect(self._typed)
        self.canvas.comment_wanted.connect(self.comment_wanted)
        self.canvas.comment_entered.connect(self.comment_entered)
        self.engine.said.connect(self._heard)
        self.engine.ended.connect(self._ended)
        QTimer.singleShot(0, self, self.engine.start)
        self.bar_changed.emit()

    def _typed(self) -> None:
        self._edits += 1
        self.modified = True
        self.edited.emit()

    def _ended(self, why: str) -> None:
        self.title.setText(why)
        self.note.setText(tr("What was saved last is in the file.") if self.modified else "")
        self.modified = False
        self.button.show()
        self.body.setCurrentIndex(0)
        self.bar_changed.emit()
        self.stopped.emit()

    def _heard(self, m: list) -> None:
        kind = m[0]
        if kind == "hello":
            self.body.setCurrentWidget(self.canvas)
            self.bar_changed.emit()
            if self.isVisible():
                self.canvas.setFocus()
            if self.fresh:
                self.fresh = False
                self.act("update")
            self.began.emit()
        elif kind == "state":
            self.canvas.on_state(m)
        elif kind == "pages":
            self.canvas.on_pages(*m[1:5])
        elif kind == "font":
            self.font = tuple(m[1:4])
            self.bar_changed.emit()
        elif kind == "text":
            self._text_stamp, self.text = m[1], _joined(m[2])
            self.spots = {s[0]: s[1:] for s in m[3]}
            self.text_read.emit()
        elif kind == "passage":
            self.text = _joined(m[3])
            self.passage.emit(*sorted(m[1:3]))
        elif kind == "selection":
            self.canvas.on_selection(m[1])
        elif kind == "choose-font":
            QTimer.singleShot(0, self, lambda: self.font_wanted.emit(m[1]))
        elif kind == "copied" and m[1]:
            QGuiApplication.clipboard().setText(m[1])
        elif kind == "copied-as" and m[2]:
            QGuiApplication.clipboard().setText(clean_texmacs(m[2]).strip("\n") if m[1] == "latex" else m[2])
        elif kind == "clipboard":  # to be read in the format that was chosen
            text = QGuiApplication.clipboard().text().replace("\r", "")
            if text.strip():
                self.act("pasted", *text.rstrip("\n").split("\n"))
        elif kind == "saved":
            self.modified = not m[2] or m[1] != self._edits
            if not m[2]:
                self.failed.emit(tr("TeXmacs could not save {name}.", name=self.path.name))
            self.stamp = self.file_stamp()
            self.saved.emit()
        elif kind == "exported":
            self.exported.emit(m[1])
        elif kind == "ask":
            QTimer.singleShot(0, self, lambda: self._ask(m[1:]))
        elif kind == "file":
            QTimer.singleShot(0, self, lambda: self._file(*m[1:3]))
        elif kind == "window":
            self.failed.emit(tr("TeXmacs shows this only in a window of its own: open the document in TeXmacs for it."))
        elif kind == "error":
            if m[1] == "pages":
                self.canvas._asked = False
            else:
                self.failed.emit(tr("TeXmacs could not do that here."))

    def act(self, name: str, *args) -> None:
        if self.live:
            self.engine.send(name, *args)
            self.canvas.changed()
            self.canvas.setFocus()

    # ── comments ──

    def read_text(self) -> None:
        if self.live:
            self.engine.send("text")

    def set_spots(self, spots: list[tuple[str, int, int]]) -> None:
        """Have TeXmacs follow these passages of `text`. If that is an old text by now, it only says the new one."""
        self.engine.send("marks", self._text_stamp, *(x for s in spots for x in s))

    def begin_comment(self) -> None:
        if self.live:
            self.engine.send("passage")

    def go_to_spot(self, cid: str) -> None:
        self.act("show", cid)
        self.canvas.enter(cid)

    def page_of(self, cid: str) -> int | None:
        s = self.spots.get(cid)
        return int(-s[3] / UNIT // self.canvas.size_pt[1]) + 1 if s else None

    # ── questions ──

    def _ask(self, questions: list) -> None:
        answers = []
        for q in questions:
            prompt, kind, given = q[0], q[1] if len(q) > 1 else "", [g for g in q[2:] if g]
            prompt = prompt.rstrip(":")
            if kind == "question" and given:
                text, ok = QInputDialog.getItem(self, "GNU TeXmacs", prompt, given, 0, False)
            elif kind == "password":
                text, ok = QInputDialog.getText(self, "GNU TeXmacs", prompt, QLineEdit.Password)
            else:
                text, ok = QInputDialog.getText(self, "GNU TeXmacs", prompt, text=given[0] if given else "")
            if not ok:
                return
            answers.append(text)
        self.act("answer", *answers)

    def _file(self, title: str, kind: str) -> None:
        save = title.lower().startswith(("save", "export"))
        pick = QFileDialog.getSaveFileName if save else QFileDialog.getOpenFileName
        images = tr("Images (*.png *.jpg *.jpeg *.svg *.pdf *.eps *.gif);;All files (*)")
        name, _ = pick(self, title, str(self.path.parent), images if kind == "image" else "")
        if name:
            self.act("answer", name)

    # ── TeXmacs' fonts and menus ──

    def ask_fonts(self) -> list | None:
        """Here, in the whole document, and all there are with their styles."""
        self.engine.send("fonts")
        return self.engine.wait("fonts", 10000)

    def _entries(self, n: int) -> list:
        self.engine.send("menu", n)
        m = self.engine.wait("menu", 4000, n)
        return m[2] if m else []

    def fill_top(self, menu: QMenu, name: str) -> None:
        menu.clear()
        top = next((e for e in self._entries(0) if e[0] == "sub" and e[1] == name), None) if self.live else None
        if top:
            self._fill(menu, top[3])
        self._never_empty(menu)

    @staticmethod
    def _never_empty(menu: QMenu) -> None:
        """Qt would not open an empty one, and it would look broken."""
        if menu.isEmpty():
            menu.addAction(tr("Nothing here now")).setEnabled(False)

    def _open_sub(self, menu: QMenu, n: int) -> None:
        if not any(a.isEnabled() for a in menu.actions()):  # not yet, or TeXmacs was too busy
            self._fill(menu, n)
            self._never_empty(menu)

    HERE = ("Undo", "Redo", "Copy", "Cut", "Paste", "Search", "Replace", "Spell", "Preferences", "Image")

    def edit_entries(self, parent: QWidget) -> list[QAction]:
        """What TeXmacs' Edit menu has beyond that of the window, for the place of the caret."""
        top = next((e for e in self._entries(0) if e[0] == "sub" and e[1] == "Edit"), None) if self.live else None
        names = {
            "Redo": tr("Redo another branch"), "Clear": tr("Clear"), "Correct": tr("Correct the formula"),
            "Copy to": tr("Copy to"), "Cut to": tr("Cut to"), "Paste from": tr("Paste from"),
        }  # fmt: skip
        found = []
        for e in self._entries(top[3]) if top else []:
            if e[0] == "sub" and e[1] != "Preferences":  # filled now: the system's menu bar would show it empty
                sub = Menu(names.get(e[1], e[1]).replace("&", "&&"), parent)
                self._fill(sub, e[3])
                sub.menuAction().setEnabled(e[2])
                found.append(sub.menuAction())
            elif e[0] == "item" and e[1] not in self.HERE:
                a = QAction(names.get(e[1], e[1]).replace("&", "&&"), parent)
                a.setEnabled(e[2])
                a.triggered.connect(lambda _=False, k=e[3]: self.act("run", k))
                found.append(a)
        return found

    def _fill(self, menu: QMenu, n: int) -> None:
        menu.clear()
        for e in self._entries(n):
            if e[0] == "sep":
                menu.addSeparator()
            elif e[0] == "head":
                menu.addSection(e[1])
            elif e[0] == "sub":
                sub = menu.addMenu(e[1].replace("&", "&&"))
                sub.setEnabled(e[2])
                sub.aboutToShow.connect(lambda sub=sub, k=e[3]: self._open_sub(sub, k))
                sub.menuAction().setEnabled(e[2])
            elif e[0] == "item" and e[1] != "Image":  # that only goes to TeXmacs' own clipboard
                a = menu.addAction(e[1].replace("&", "&&"))
                a.setEnabled(e[2])
                if e[4]:
                    a.setCheckable(True)
                    a.setChecked(True)
                a.triggered.connect(lambda _=False, k=e[3]: self.act("run", k))

    # ── the file ──

    def file_stamp(self) -> tuple:
        try:
            st = self.path.stat()
            return st.st_mtime_ns, st.st_size
        except OSError:
            return ()

    def follow_file(self) -> bool:
        """Read the file again if something else wrote it. False: that would lose what was typed here."""
        if not self.live or self.file_stamp() in ((), self.stamp):
            return True
        if self.modified:
            return False
        self.engine.stop()
        self.start()
        return True

    def save(self, wait: bool = False) -> None:
        if self.live and self.modified:
            self.engine.send("save", self._edits)
            if wait:
                # On its first start TeXmacs can be busy for long. Giving up would lose what was typed.
                self.engine.wait("saved", 90000)

    def export(self, pdf: Path) -> None:
        self.engine.send("export", pdf.as_posix())

    def set_colors(self, colours) -> None:
        self.colours = colours
        if self.canvas:
            self.canvas.set_colors(colours)

    def shutdown(self) -> None:
        self.save(wait=True)
        if self.engine:
            self.engine.stop()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(700, 700)
