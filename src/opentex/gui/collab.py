"""Co-working: several people edit one project over the network, live.

One OpenTeX hosts and the others join it directly; there is no server in between.
The host orders all edits (operational transformation, core/ot.py) and everybody
compiles their own copy.

The protocol is length-prefixed JSON over TCP. A guest needs the invitation's
code: both sides prove that they know it (HMAC over fresh nonces) and it never
crosses the network. The connection itself is not encrypted, so the host listens
on one address of the user's choosing only, a Tailscale address (whose traffic
is encrypted) if there is one.

Nothing a peer sends can name a file outside the project, a hidden file or a
latexmkrc (which latexmk would run); see `shareable`.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import ipaddress
import json
import re
import secrets
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QAbstractSocket, QHostAddress, QNetworkInterface, QTcpServer, QTcpSocket

from opentex.core import ot
from opentex.core.project import IGNORED_DIRS, Project, is_text_file

VERSION = 1
PORT = 6969
MAX_FILE = 20 * 1024 * 1024
MAX_FRAME = 40 * 1024 * 1024
MAX_GREETING = 4096  # until a peer has proved that it was invited
MAX_GUESTS = 16
MAX_FILES = 5000
PING_MS, SILENCE_PINGS = 15000, 4
COLOURS = ("#ff7a90", "#4cc9f0", "#f9c74f", "#80ed99", "#c77dff", "#ff9f1c")


# ───────────────────────────── helpers ─────────────────────────────


def shareable(rel) -> bool:
    """Whether `rel` is a file name that may cross the network, in either direction."""
    if not isinstance(rel, str) or not 0 < len(rel) <= 400 or re.search(r'[\\:*?"<>|\x00-\x1f]', rel):
        return False
    parts = rel.split("/")
    if any(not p or p.startswith(".") or p.endswith((" ", ".")) or p in IGNORED_DIRS for p in parts):
        return False
    return parts[-1].lower() != "latexmkrc"


def inside(root: Path, rel: str) -> Path | None:
    """The path of `rel` in the project, unless a symbolic link leads out of it."""
    p = root / rel
    try:
        return p if p.resolve().is_relative_to(root.resolve()) else None
    except OSError:
        return None


def normal(text: str) -> str:
    """Text as the editor holds it."""
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\u2029", "\n").replace("\0", "")


def addresses() -> list[tuple[str, str]]:
    """[(address, description)] this machine could host on, Tailscale first."""
    found = []
    for iface in QNetworkInterface.allInterfaces():
        flags = iface.flags()
        if not (flags & QNetworkInterface.IsUp) or flags & QNetworkInterface.IsLoopBack:
            continue
        for entry in iface.addressEntries():
            text = entry.ip().toString()
            try:
                ip = ipaddress.ip_address(text)
            except ValueError:
                continue
            if ip.version != 4 or ip.is_link_local:
                continue
            if ip in ipaddress.ip_network("100.64.0.0/10"):
                found.append((0, text, "Tailscale, encrypted"))
            else:
                tunnel = bool(flags & QNetworkInterface.IsPointToPoint)  # other VPNs last
                found.append((1 + tunnel, text, f"{iface.humanReadableName()}, not encrypted"))
    return [(a, d) for _, a, d in sorted(found)]


def parse_invitation(text: str) -> tuple[str, int, str] | None:
    m = re.fullmatch(r"\s*opentex://([\w.-]+):(\d{1,5})/([\w-]{8,64})/?\s*", text)
    return (m[1], int(m[2]), m[3]) if m and 0 < int(m[2]) < 65536 else None


def _mac(code: str, who: str, *nonces: str) -> str:
    return hmac.new(code.encode(), "|".join((who, *nonces)).encode(), hashlib.sha256).hexdigest()


def _name(value) -> str:
    return re.sub(r"[\x00-\x1f\x7f]", "", str(value or "")).strip()[:40]


class Link(QObject):
    """JSON messages over one socket."""

    message = Signal(dict)
    closed = Signal(str)

    def __init__(self, sock: QTcpSocket, parent=None):
        super().__init__(parent)
        self.sock = sock
        sock.setParent(self)
        self.limit = MAX_GREETING
        self._buf = bytearray()
        self._silent = 0
        self._done = False
        sock.readyRead.connect(self._read)
        sock.disconnected.connect(lambda: self.close("The connection was closed."))
        self._ping = QTimer(self, interval=PING_MS, timeout=self._tick)
        self._ping.start()

    def send(self, **msg) -> None:
        if not self._done and self.sock.state() == QAbstractSocket.ConnectedState:
            data = json.dumps(msg, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "surrogatepass")
            self.sock.write(len(data).to_bytes(4, "big") + data)

    def _tick(self) -> None:
        self._silent += 1
        if self._silent > SILENCE_PINGS:
            self.close("The other side stopped answering.")
        else:
            self.send(t="ping")

    def _read(self) -> None:
        self._silent = 0
        self._buf += self.sock.readAll().data()
        while not self._done and len(self._buf) >= 4:
            n = int.from_bytes(self._buf[:4], "big")
            if n > self.limit:
                self.close("The other side sent something too large.")
                return
            if len(self._buf) < 4 + n:
                return
            raw = bytes(self._buf[4 : 4 + n])
            del self._buf[: 4 + n]
            try:
                msg = json.loads(raw.decode("utf-8", "surrogatepass"))
                if not isinstance(msg, dict):
                    raise ValueError("not an object")
                if msg.get("t") != "ping":
                    self.message.emit(msg)
            except (ValueError, KeyError, TypeError, RecursionError):
                self.close("The other side sent something unreadable.")
                return

    def close(self, why: str = "") -> None:
        if self._done:
            return
        self._done = True
        self._ping.stop()
        self.sock.disconnectFromHost()
        self.closed.emit(why)


@dataclass
class Peer:
    id: int
    name: str
    file: str = ""
    pos: int = 0
    line: int = 0

    @property
    def colour(self) -> str:
        return COLOURS[self.id % len(COLOURS)]

    def public(self) -> dict:
        return {"id": self.id, "name": self.name, "file": self.file, "pos": self.pos, "line": self.line}


# ───────────────────────────── session ─────────────────────────────


class Session(QObject):
    """What host and guest have in common. `texts` is the agreed state of every text file."""

    edited = Signal(str, list)  # file, operation: somebody else changed a text
    replaced = Signal(str)  # file: its content in `texts` or on disk is new as a whole
    peers_changed = Signal()
    ended = Signal(str)

    hosting = False

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self.name = _name(name) or ("Host" if self.hosting else "Guest")
        self.project: Project | None = None
        self.texts: dict[str, str] = {}
        self.others: dict[int, Peer] = {}
        self.address = ""
        self._stamps: dict[str, tuple] = {}
        self._over = False

    # ── files on disk ──

    def _stamp(self, rel: str) -> tuple:
        try:
            st = (self.project.root / rel).stat()
            return st.st_mtime_ns, st.st_size
        except OSError:
            return ()

    def _files(self) -> list[str]:
        made = set(self.project.generated())
        return [f for f in self.project.files() if f not in made and shareable(f) and inside(self.project.root, f)][:MAX_FILES]

    def _read_file(self, rel: str) -> dict | None:
        """The content of a file as message fields; None if it is too large or unreadable."""
        try:
            raw = (self.project.root / rel).read_bytes()
        except OSError:
            return None
        if len(raw) > MAX_FILE:
            return None
        if is_text_file(rel):
            return {"text": normal(raw.decode("utf-8", errors="replace"))}
        return {"b64": base64.b64encode(raw).decode()}

    def write(self, rel: str, data: bytes) -> bool:
        path = inside(self.project.root, rel)
        if path is None:
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        self._stamps[rel] = self._stamp(rel)
        return True

    def write_text(self, rel: str) -> None:
        self.write(rel, self.texts[rel].encode("utf-8", "replace"))

    def _accept_file(self, msg: dict) -> str | None:
        """Store a file that a peer sent. Returns its name if it was acceptable."""
        rel = msg.get("f")
        if not shareable(rel):
            return None
        if isinstance(msg.get("text"), str) and is_text_file(rel) and len(msg["text"]) <= MAX_FILE:
            self.texts[rel] = normal(msg["text"])
            data = self.texts[rel].encode("utf-8", "replace")
        elif isinstance(msg.get("b64"), str) and not is_text_file(rel):
            try:
                data = base64.b64decode(msg["b64"], validate=True)
            except (binascii.Error, ValueError):
                return None
            if len(data) > MAX_FILE:
                return None
        else:
            return None
        if self.project is not None and not self.write(rel, data):
            self.texts.pop(rel, None)
            return None
        return rel

    def scan(self, open_files) -> None:
        """Pick up files that changed or appeared on disk, other than those open in an editor."""
        if self.project is None or self._over:
            return
        for rel in self._files():
            stamp = self._stamp(rel)
            if rel in open_files and rel in self.texts:
                self._stamps[rel] = stamp
                continue
            if self._stamps.get(rel) == stamp:
                continue
            self._stamps[rel] = stamp
            content = self._read_file(rel)
            if content is None:
                continue
            if rel in self.texts:
                self.local_text(rel, content["text"])
            else:
                if "text" in content:
                    self.texts[rel] = content["text"]
                self._share_file(rel, content)

    # ── for the two ends to fill in ──

    def local_text(self, rel: str, text: str) -> None:
        raise NotImplementedError

    def _share_file(self, rel: str, content: dict) -> None:
        raise NotImplementedError

    def set_presence(self, rel: str, pos: int, line: int) -> None:
        raise NotImplementedError

    def leave(self) -> None:
        raise NotImplementedError

    def _end(self, why: str) -> None:
        if not self._over:
            self._over = True
            self.others.clear()
            self.ended.emit(why)

    def _place(self, peer: Peer, msg: dict) -> None:
        peer.file = msg.get("file") if shareable(msg.get("file")) else ""
        peer.pos = max(0, int(msg.get("pos", 0)))
        peer.line = max(0, int(msg.get("line", 0)))

    def _shift_carets(self, rel: str, op: ot.Op, author: int | None) -> None:
        for p in self.others.values():
            if p.file == rel and p.id != author:
                p.pos = ot.move(p.pos, op)


# ───────────────────────────── host ─────────────────────────────


@dataclass
class _Guest:
    link: Link
    nonce: str
    peer: Peer | None = None  # set once authenticated
    epochs: dict[str, int] = field(default_factory=dict)


class Host(Session):
    hosting = True

    def __init__(self, project: Project, name: str, address: str, port: int = PORT, parent=None):
        super().__init__(name, parent)
        self.project = project
        self.code = secrets.token_urlsafe(12)
        self.me = Peer(0, self.name)
        self.history: dict[str, list[ot.Op]] = {}
        self._guests: list[_Guest] = []
        self._next = 1
        self.server = QTcpServer(self)
        self.server.newConnection.connect(self._connected)
        for p in [port] if port == 0 else range(port, port + 10):
            if self.server.listen(QHostAddress(address), p):
                break
        else:
            raise OSError(self.server.errorString())
        self.address = f"{address}:{self.server.serverPort()}"
        for rel in self._files():
            self._stamps[rel] = self._stamp(rel)
            if is_text_file(rel):
                content = self._read_file(rel)
                if content:
                    self.texts[rel] = content["text"]

    @property
    def invitation(self) -> str:
        return f"opentex://{self.address}/{self.code}"

    def _active(self) -> list[_Guest]:
        return [g for g in self._guests if g.peer]

    # ── connections ──

    def _connected(self) -> None:
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            if len(self._guests) >= MAX_GUESTS * 2:
                sock.abort()
                sock.deleteLater()
                continue
            g = _Guest(Link(sock, self), secrets.token_hex(16))
            self._guests.append(g)
            g.link.message.connect(lambda m, g=g: self._message(g, m))
            g.link.closed.connect(lambda _why, g=g: self._gone(g))
            QTimer.singleShot(10000, g.link, lambda g=g: g.peer or g.link.close("No greeting."))
            g.link.send(t="hello", v=VERSION, nonce=g.nonce)

    def _gone(self, g: _Guest) -> None:
        if g in self._guests:
            self._guests.remove(g)
        g.link.deleteLater()
        if g.peer:
            self.others.pop(g.peer.id, None)
            self._tell_peers()

    def _tell_peers(self) -> None:
        everyone = [self.me, *self.others.values()]
        for g in self._active():
            g.link.send(t="peers", peers=[p.public() for p in everyone if p.id != g.peer.id])
        self.peers_changed.emit()

    def _message(self, g: _Guest, m: dict) -> None:
        kind = m.get("t")
        if g.peer is None:
            nonce = str(m.get("nonce", ""))
            good = kind == "auth" and hmac.compare_digest(_mac(self.code, "guest", g.nonce, nonce), str(m.get("mac", "")).encode("ascii", "replace").decode())
            if not good or len(self._active()) >= MAX_GUESTS:
                g.link.send(t="no", why="The invitation is not valid any more." if not good else "The session is full.")
                g.link.close()
                return
            self._welcome(g, nonce, _name(m.get("name")) or "Guest")
        elif kind == "op":
            self._guest_op(g, m)
        elif kind == "file":
            self._guest_file(g, m)
        elif kind == "at":
            self._place(g.peer, m)
            for other in self._active():
                if other is not g:
                    other.link.send(t="at", **g.peer.public())
            self.peers_changed.emit()

    def _welcome(self, g: _Guest, nonce: str, name: str) -> None:
        g.link.limit = MAX_FRAME
        meta = self.project.meta
        g.link.send(
            t="welcome", mac=_mac(self.code, "host", nonce, g.nonce), project=meta.name, main=meta.main, engine=meta.engine,
            format=meta.format, bib=meta.bib_tool,
        )  # fmt: skip
        self.scan(self.texts)  # anything new on disk
        for rel in self._files():
            self._send_file(g, rel)
        g.link.send(t="synced")
        g.peer = Peer(self._next, name)
        self._next += 1
        self.others[g.peer.id] = g.peer
        self._tell_peers()

    def _send_file(self, g: _Guest, rel: str, content: dict | None = None) -> None:
        if rel in self.texts:
            g.epochs[rel] = g.epochs.get(rel, 0) + 1
            g.link.send(t="file", f=rel, text=self.texts[rel], rev=len(self.history.get(rel, [])), epoch=g.epochs[rel])
        else:
            content = content or self._read_file(rel)
            if content:
                g.link.send(t="file", f=rel, **content)

    # ── edits ──

    def _commit(self, rel: str, op: ot.Op, author: _Guest | None) -> None:
        self.texts[rel] = ot.apply(op, self.texts[rel])
        self.history.setdefault(rel, []).append(op)
        self._shift_carets(rel, op, author.peer.id if author else None)
        for g in self._active():
            if g is author:
                g.link.send(t="ack", f=rel, epoch=g.epochs[rel])
            else:
                g.link.send(t="op", f=rel, op=op, by=author.peer.id if author else 0)

    def local_text(self, rel: str, text: str) -> None:
        if rel not in self.texts or self._over:
            return
        op = ot.diff(self.texts[rel], normal(text))
        if op:
            self._commit(rel, op, None)

    def _guest_op(self, g: _Guest, m: dict) -> None:
        rel = m.get("f")
        if rel not in self.texts or m.get("epoch") != g.epochs.get(rel):
            return  # made on a text that was replaced since
        history = self.history.setdefault(rel, [])
        try:
            op, rev = ot.check(m.get("op")), int(m["rev"])
            if not 0 <= rev <= len(history):
                raise ot.OpError("unknown revision")
            for past in history[rev:]:
                op, _ = ot.transform(op, past)
            if len(self.texts[rel]) + sum(len(s) for s in op if isinstance(s, str)) > MAX_FILE:
                raise ot.OpError("too large")
            self._commit(rel, op, g)
        except ot.OpError:
            self._send_file(g, rel)  # start this file afresh
            return
        self.edited.emit(rel, op)

    def _guest_file(self, g: _Guest, m: dict) -> None:
        rel = m.get("f")
        if not shareable(rel):
            return
        if rel in self.texts:
            self._send_file(g, rel)  # it exists already: the host's copy stands
            return
        if len(self._files()) >= MAX_FILES or self._accept_file(m) is None:
            return
        for other in self._active():
            if other is not g or rel in self.texts:
                self._send_file(other, rel)
        self.replaced.emit(rel)

    def _share_file(self, rel: str, content: dict) -> None:
        for g in self._active():
            self._send_file(g, rel, content)

    def set_presence(self, rel: str, pos: int, line: int) -> None:
        self.me.file, self.me.pos, self.me.line = rel, pos, line
        for g in self._active():
            g.link.send(t="at", **self.me.public())

    def leave(self) -> None:
        self._over = True
        self.server.close()
        for g in list(self._guests):
            g.link.send(t="no", why="The host ended the session.")
            g.link.sock.flush()
            g.link.close()
        self.others.clear()


# ───────────────────────────── guest ─────────────────────────────


@dataclass
class _Doc:
    rev: int
    epoch: int
    sent: ot.Op | None = None  # on its way to the host
    waiting: ot.Op | None = None  # made since


class Guest(Session):
    ready = Signal(dict)  # everything has arrived: the project's details

    def __init__(self, invitation: str, name: str, parent=None):
        super().__init__(name, parent)
        got = parse_invitation(invitation)
        if not got:
            raise ValueError("That is not an OpenTeX invitation (opentex://address:port/code).")
        host, port, self.code = got
        self.address = f"{host}:{port}"
        self.docs: dict[str, _Doc] = {}
        self.blobs: dict[str, bytes] = {}  # files that arrive before the project folder exists
        self.info: dict = {}
        self._nonce = secrets.token_hex(16)
        self._host_nonce = ""
        sock = QTcpSocket()
        self.link = Link(sock, self)
        self.link.message.connect(self._message)
        self.link.closed.connect(self._end)
        sock.errorOccurred.connect(lambda _e: self.link.close(f"Could not connect: {sock.errorString()}"))
        sock.connectToHost(host, port)
        QTimer.singleShot(12000, self, lambda: self.info or self.link.close("The host did not answer."))

    def settle(self, project: Project) -> None:
        """Write what arrived into the new project folder."""
        self.project = project
        for rel in self.texts:
            self.write_text(rel)
        for rel, data in self.blobs.items():
            self.write(rel, data)
        self.blobs.clear()

    def _message(self, m: dict) -> None:
        kind = m.get("t")
        if kind == "no":
            self.link.close(_name(m.get("why")) or "The host refused.")
        elif not self.info:
            if kind == "hello":
                if m.get("v") != VERSION:
                    self.link.close("The host runs an incompatible version of OpenTeX.")
                    return
                self._host_nonce = str(m.get("nonce", ""))
                self.link.send(t="auth", nonce=self._nonce, mac=_mac(self.code, "guest", self._host_nonce, self._nonce), name=self.name)
            elif kind == "welcome":
                if not hmac.compare_digest(_mac(self.code, "host", self._nonce, self._host_nonce).encode(), str(m.get("mac", "")).encode("utf-8", "replace")):
                    self.link.close("The host could not prove that the invitation is its own.")
                    return
                self.link.limit = MAX_FRAME
                self.info = m
        elif kind == "synced":
            self.ready.emit(self.info)
        elif kind == "file":
            self._file(m)
        elif kind == "op":
            self._remote_op(m)
        elif kind == "ack":
            self._ack(m)
        elif kind == "peers":
            self.others = {}
            for d in m["peers"][: MAX_GUESTS + 1]:
                p = Peer(int(d["id"]), _name(d["name"]))
                self._place(p, d)
                self.others[p.id] = p
            self.peers_changed.emit()
        elif kind == "at" and int(m["id"]) in self.others:
            self._place(self.others[int(m["id"])], m)
            self.peers_changed.emit()

    def _file(self, m: dict) -> None:
        if len(self.docs) + len(self.blobs) >= MAX_FILES:
            return
        rel = self._accept_file(m)
        if rel is None:
            return
        if rel in self.texts:
            self.docs[rel] = _Doc(int(m["rev"]), int(m["epoch"]))
        elif self.project is None:
            self.blobs[rel] = base64.b64decode(m["b64"])
        if self.project is not None:
            self.replaced.emit(rel)

    def _send(self, rel: str, d: _Doc) -> None:
        self.link.send(t="op", f=rel, rev=d.rev, epoch=d.epoch, op=d.sent)

    def _remote_op(self, m: dict) -> None:
        rel = m.get("f")
        d = self.docs.get(rel)
        if d is None:
            return
        try:
            op = ot.check(m.get("op"))
            if d.sent:
                d.sent, op = ot.transform(d.sent, op)
            if d.waiting:
                d.waiting, op = ot.transform(d.waiting, op)
            self.texts[rel] = ot.apply(op, self.texts[rel])
        except ot.OpError:
            self.link.close("The copies of the project drifted apart. Join again.")
            return
        d.rev += 1
        self._shift_carets(rel, op, int(m.get("by", 0)))
        self.edited.emit(rel, op)

    def _ack(self, m: dict) -> None:
        d = self.docs.get(m.get("f"))
        if d is None or m.get("epoch") != d.epoch or d.sent is None:
            return
        d.rev += 1
        d.sent, d.waiting = d.waiting, None
        if d.sent:
            self._send(m["f"], d)

    def local_text(self, rel: str, text: str) -> None:
        d = self.docs.get(rel)
        if d is None or self._over:
            return
        text = normal(text)
        op = ot.diff(self.texts[rel], text)
        if not op:
            return
        self.texts[rel] = text
        self._shift_carets(rel, op, None)
        if d.sent is None:
            d.sent = op
            self._send(rel, d)
        else:
            d.waiting = ot.compose(d.waiting, op) if d.waiting else op

    def _share_file(self, rel: str, content: dict) -> None:
        self.link.send(t="file", f=rel, **content)  # the host answers with the agreed text

    def set_presence(self, rel: str, pos: int, line: int) -> None:
        self.link.send(t="at", file=rel, pos=pos, line=line)

    def leave(self) -> None:
        self._over = True
        self.link.sock.flush()
        self.link.close()
        self.others.clear()
