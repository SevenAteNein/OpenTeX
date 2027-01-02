"""Co-working: several people edit one project over the network, live.

One OpenTeX hosts and the others join it. The host orders all edits (operational transformation, core/ot.py) and everybody
compiles their own copy.

The protocol is length-prefixed JSON, over one of two kinds of connection:
iroh (net.py), encrypted and reachable from anywhere, or plain TCP within a local
network or a VPN such as Tailscale. OpenTeX does not encrypt the latter, so the
host then listens on one address of the user's choosing only. Either way a guest
needs the invitation's code: both sides prove that they know it (HMAC over fresh
nonces) and it never crosses the network.

Nothing a peer sends can name a file outside the project, a hidden file, or a
latexmkrc (which latexmk would run); see `shareable`.
"""

from __future__ import annotations

import base64
import binascii
import contextlib
import hashlib
import hmac
import ipaddress
import json
import re
import secrets
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median_low
from time import monotonic, time

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QAbstractSocket, QHostAddress, QNetworkInterface, QTcpServer, QTcpSocket

from opentex.core import dialogue, ot, sessions, textfile
from opentex.core.comments import clean_text
from opentex.core.i18n import N, tr
from opentex.core.merge import merge, union
from opentex.core.project import IGNORED_DIRS, Project, is_text_file
from opentex.core.provenance import LARGEST, is_id

from . import net
from .signal_bars import LOST

VERSION = 1
CAN = ["files"]  # what this one understands, and older ones do not: files that are renamed or removed, and changed options
PORT = 6969
MAX_FILE = 20 * 1024 * 1024
MAX_FRAME = 40 * 1024 * 1024
MAX_GREETING = 4096  # until a peer has proved that it was invited
MAX_GUESTS = 16
MAX_FILES = 5000
MAX_SAID, KEEP_SAID = 4000, 500  # length of a chat message, number of them kept
ANYWHERE = "anywhere"  # the address that means iroh
PING_MS, SILENCE_PINGS = 5000, 12
FAREWELL_MS = 2000  # as long may the other side take to read our last message
QUIET = 4  # pings without a sign of life: no connection, as far as anybody can tell. OpenTeX before 0.22 pings every 15 seconds
COLOURS = ("#ff7a90", "#4cc9f0", "#f9c74f", "#80ed99", "#c77dff", "#ff9f1c")


# ───────────────────────────── helpers ─────────────────────────────


def shareable(rel) -> bool:
    """Whether `rel` is a file name that may cross the network, in either direction."""
    if not isinstance(rel, str) or not 0 < len(rel) <= 400 or re.search(r'[\\:*?"<>|\x00-\x1f]', rel):
        return False
    parts = rel.split("/")
    if any(not p or p.startswith(".") or p.endswith((" ", ".")) or p in IGNORED_DIRS for p in parts):
        return False
    return parts[-1].lower() not in ("latexmkrc", dialogue.FILE)  # the one runs code, the other is private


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
    """[(address, description)] this machine could host on, the best first."""
    found = [(-1, ANYWHERE, tr("Anywhere, encrypted"))] if net.available() else []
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
                found.append((0, text, tr("Tailscale only: {text}", text=text)))
            else:
                tunnel = bool(flags & QNetworkInterface.IsPointToPoint)  # other VPNs last
                found.append((1 + tunnel, text, tr("This network only, not encrypted: {text}", text=text)))
    return [(a, d) for _, a, d in sorted(found)]


def parse_invitation(text: str) -> tuple[str, int, str] | None:
    m = re.fullmatch(r"\s*(?:opentex://)?([\w.-]+):(\d{1,5})/([\w-]{8,64})/?\s*", text)
    return (m[1], int(m[2]), m[3]) if m and 0 < int(m[2]) < 65536 else None


def _mac(code: str, who: str, *nonces: str) -> str:
    return hmac.new(code.encode(), "|".join((who, *nonces)).encode(), hashlib.sha256).hexdigest()


def _name(value) -> str:
    return re.sub(r"[\x00-\x1f\x7f]", "", str(value or "")).strip()[:40]


class TcpWire(QObject):
    """Bytes in both directions over one TCP connection (see net.IrohWire)."""

    got = Signal(object)
    lost = Signal(str)

    def __init__(self, sock: QTcpSocket, parent=None):
        super().__init__(parent)
        # Let the other side hang up once it has read the last message. Windows throws away what it has not read yet
        # when we close while something of theirs is still on its way.
        self.patient = False
        self.sock = sock
        sock.setParent(self)
        sock.readyRead.connect(self._read)
        sock.disconnected.connect(self._lost)

    def start(self) -> None:
        pass  # Qt keeps what arrives until it is read

    def _read(self) -> None:
        self.got.emit(self.sock.readAll().data())

    def _lost(self) -> None:
        self.lost.emit(tr("The connection was closed."))

    def write(self, data: bytes) -> None:
        if self.sock.state() == QAbstractSocket.ConnectedState:
            self.sock.write(data)

    def end(self) -> None:
        self.sock.flush()
        if not self.patient:
            self.sock.disconnectFromHost()
            return

        def hang_up(sock=self.sock) -> None:
            with contextlib.suppress(RuntimeError):  # Qt has deleted it already
                sock.disconnectFromHost()

        QTimer.singleShot(FAREWELL_MS, hang_up)

    def route(self) -> str:
        return ""


class Link(QObject):
    """JSON messages over a wire."""

    message = Signal(dict)
    closed = Signal(str)
    measured = Signal()  # `ping` may be another

    def __init__(self, wire: TcpWire | net.IrohWire, parent=None):
        super().__init__(parent)
        self.wire = wire
        wire.setParent(self)
        self.limit = MAX_GREETING
        self._buf = bytearray()
        self._silent = 0
        self.patience = SILENCE_PINGS
        self._done = False
        self._sent: dict[int, float] = {}  # pings on their way
        self._count = 0
        self._took: list[int] = []  # the last ones, in milliseconds
        wire.got.connect(self._read)
        wire.lost.connect(self.close)
        wire.start()
        self._ping = QTimer(self, interval=PING_MS, timeout=self._tick)
        self._ping.start()

    def send(self, **msg) -> None:
        if not self._done:
            data = json.dumps(msg, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "surrogatepass")
            self.wire.write(len(data).to_bytes(4, "big") + data)

    def _tick(self) -> None:
        self._silent += 1
        if self._silent > self.patience:
            self.close(tr("The other side stopped answering."))
        else:
            self.measure()
            self.measured.emit()

    def measure(self) -> None:
        self._count += 1
        self._sent[self._count] = monotonic()
        self._sent.pop(self._count - SILENCE_PINGS, None)
        self.send(t="ping", n=self._count)  # who does not know `n` takes it for a sign of life, and does not answer

    def ping(self) -> int | None:
        """Milliseconds there and back; LOST without a sign of life, None if the other side does not answer pings."""
        return LOST if self._silent >= QUIET or self._done else median_low(self._took) if self._took else None

    def _answered(self, n) -> None:
        began = self._sent.pop(n, None) if isinstance(n, int) else None
        if began is not None:
            self._took = [*self._took[-2:], round(1000 * (monotonic() - began))]
            if len(self._took) < 3:
                self.measure()  # at once: whoever has just joined is busy, and the first answer is late
            self.measured.emit()

    def _read(self, data: bytes) -> None:
        was, self._silent = self._silent, 0
        if was >= QUIET:
            self.measured.emit()
        if self._done:
            return
        self._buf += data
        while not self._done and len(self._buf) >= 4:
            n = int.from_bytes(self._buf[:4], "big")
            if n > self.limit:
                self.close(tr("The other side sent something too large."))
                return
            if len(self._buf) < 4 + n:
                return
            raw = bytes(self._buf[4 : 4 + n])
            del self._buf[: 4 + n]
            try:
                msg = json.loads(raw.decode("utf-8", "surrogatepass"))
                if not isinstance(msg, dict):
                    raise ValueError("not an object")
                if msg.get("t") == "ping":
                    if isinstance(msg.get("n"), int):
                        self.send(t="pong", n=msg["n"])
                elif msg.get("t") == "pong":
                    self._answered(msg.get("n"))
                else:
                    self.message.emit(msg)
            except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
                self.close(tr("The other side sent something unreadable."))
                return

    def close(self, why: str = "") -> None:
        if self._done:
            return
        self._done = True
        self._ping.stop()
        self.wire.end()
        self.closed.emit(why)


@dataclass
class Peer:
    id: int
    name: str
    file: str = ""
    pos: int = 0
    line: int = 0
    person: str = ""  # Settings.person; the host knows it, if their OpenTeX can sync
    ms: int | None = None  # to the host and back; see Link.ping

    @property
    def colour(self) -> str:
        return COLOURS[self.id % len(COLOURS)]

    def public(self) -> dict:
        return {"id": self.id, "name": self.name, "file": self.file, "pos": self.pos, "line": self.line}


@dataclass
class Said:
    name: str
    colour: str  # empty for oneself
    text: str
    when: float


# ───────────────────────────── session ─────────────────────────────


class Session(QObject):
    """What host and guest have in common. `texts` is the agreed state of every text file."""

    edited = Signal(str, list)  # file, operation: somebody else changed a text
    replaced = Signal(str)  # file: its content in `texts` or on disk is new as a whole
    author: Peer | None = None  # who did what `edited` or `replaced` is just telling
    peers_changed = Signal()
    ended = Signal(str)
    moved = Signal(str, str)  # file, its new name: the workspace renames it on the disk
    removed = Signal(str)  # file: the workspace puts it into the trash
    optioned = Signal(dict)  # the host's main document, engine, format, and bibliography
    noted = Signal(dict)  # somebody else's change to the comments (core/comments.py)
    said = Signal()  # there is a new message in `chat`
    measured = Signal()  # the pings are new
    synced = Signal()  # everybody's provenance is here, or was sent
    reachable = Signal()  # hosting: the invitation is ready

    hosting = False

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self.name = _name(name) or (tr("Host") if self.hosting else tr("Guest"))
        self.project: Project | None = None
        self.texts: dict[str, str] = {}
        self.others: dict[int, Peer] = {}
        self.address = ""
        self.chat: list[Said] = []
        self.person = ""
        self.share = ""  # the project's id (core/provenance.py); empty: the host's OpenTeX cannot sync
        self.node: net.Node | None = None  # with iroh
        self._stamps: dict[str, tuple] = {}
        self._over = False
        self.failed = False  # it ended, and nobody wanted that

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
            return {"text": normal(textfile.decode(raw, self.project.encoding()))}
        return {"b64": base64.b64encode(raw).decode()}

    def write(self, rel: str, data: bytes) -> bool:
        path = inside(self.project.root, rel)
        if path is None:
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        self._stamps[rel] = self._stamp(rel)
        return True

    def _bytes(self, rel: str) -> bytes:
        """A text that is shared, in the encoding that its file has here"""
        if self.project is None:
            return self.texts[rel].encode("utf-8", "replace")
        path = inside(self.project.root, rel)
        return textfile.encode(self.texts[rel], path.read_bytes() if path and path.is_file() else None, self.project.encoding())[0]

    def write_text(self, rel: str) -> None:
        self.write(rel, self._bytes(rel))

    def _accept_file(self, msg: dict) -> str | None:
        """Store a file that a peer sent. Returns its name if it was acceptable."""
        rel = msg.get("f")
        if not shareable(rel):
            return None
        if isinstance(msg.get("text"), str) and is_text_file(rel) and len(msg["text"]) <= MAX_FILE:
            self.texts[rel] = normal(msg["text"])
            data = self._bytes(rel)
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

    # ── names ──

    def _rename(self, rel: str, to: str) -> None:
        """What is known about a file goes on under its new name."""
        for known in (self.texts, self._stamps):
            if rel in known:
                known[to] = known.pop(rel)
        for p in self.others.values():
            if p.file == rel:
                p.file = to

    def settled(self, rel: str) -> None:
        """This file was written, renamed, or removed by what the session itself has told."""
        if self.project is not None and (self.project.root / rel).is_file():
            self._stamps[rel] = self._stamp(rel)
        else:
            self._stamps.pop(rel, None)

    def move(self, rel: str, to: str) -> bool:
        """Somebody here gives a file another name. Whether that can be done here at once; else it happens when the host has agreed"""
        raise NotImplementedError

    def remove(self, rel: str) -> bool:
        """The same for a file that goes"""
        raise NotImplementedError

    # ── for the two ends to fill in ──

    def local_text(self, rel: str, text: str) -> None:
        raise NotImplementedError

    def _share_file(self, rel: str, content: dict) -> None:
        raise NotImplementedError

    def set_presence(self, rel: str, pos: int, line: int) -> None:
        raise NotImplementedError

    def note(self, action: dict) -> None:
        """Tell the others about a change to the comments."""
        raise NotImplementedError

    def say(self, text: str) -> None:
        raise NotImplementedError

    def sync(self) -> None:
        """Everybody gets the host's provenance, which has what everybody did."""
        raise NotImplementedError

    def route(self, peer_id: int) -> str:
        """How this machine reaches that peer: "direct", "relayed", or ""."""
        return ""

    def ping(self) -> int | None:
        """How good this side's own connection is: the host has one to every guest, and the best of them tells."""
        known = [p.ms for p in self.others.values() if p.ms is not None]
        return min((ms for ms in known if ms >= 0), default=LOST if known else None)

    def _hear(self, peer: Peer | None, text: str) -> None:
        self.chat.append(Said(peer.name if peer else self.name, peer.colour if peer else "", text, time()))
        del self.chat[:-KEEP_SAID]
        self.said.emit()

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
    names: dict[str, str] = field(default_factory=dict)  # old → new: renamed files that the guest may still call by the old name
    seat: str = ""  # the same when somebody comes back after the connection was lost
    able: bool = False  # knows that files can be renamed and removed


class Host(Session):
    hosting = True

    def __init__(self, project: Project, name: str, address: str, port: int = PORT, relay: str = "", parent=None, before: dict | None = None):
        """`before`: what sessions.hosted() says, to go on with an invitation that the others have already"""
        super().__init__(name, parent)
        self.project = project
        before = before or {}
        self.again = bool(before)
        self.code = str(before.get("code") or secrets.token_urlsafe(12))
        self.key = bytes.fromhex(before["key"]) if before.get("key") else sessions.new_key()
        self.where = address
        self.run = secrets.token_hex(6)  # tells guests whether this is still the same, with all that it knew
        self.me = Peer(0, self.name)
        self.history: dict[str, list[ot.Op]] = {}
        self.accepted: dict[tuple[str, str], int] = {}  # (seat, file) → how many changes have arrived from there
        self._guests: list[_Guest] = []
        self._next = 1
        # The workspace, which keeps the comments, fills these in.
        self.comments = lambda: []  # what a new guest gets to see
        self.author_of = lambda _id: None  # who wrote a comment that guests can see
        self.log = lambda: []  # the provenance for the others, and the texts in it
        self.past = lambda _hash: None
        self.accept = lambda _action: False  # carry out a guest's action; whether it was in order
        self._survey = QTimer(self, interval=PING_MS, timeout=self._tell_pings)
        self._survey.start()
        self._sync_timer = QTimer(self, interval=300, singleShot=True, timeout=self.sync)  # two who press at once
        self.invitation = ""
        self.server: QTcpServer | None = None
        if address == ANYWHERE:
            self.node = net.Node(relay, self)
            self.node.key = self.key
            self.node.online.connect(self._online)
            self.node.failed.connect(self._end)
            self.node.connected.connect(self._iroh_guest)
        else:
            self._listen(address, int(before.get("port") or port))
            self.remember()
        for rel in self._files():
            self._stamps[rel] = self._stamp(rel)
            if is_text_file(rel):
                content = self._read_file(rel)
                if content:
                    self.texts[rel] = content["text"]

        if self.node:
            self.node.listen()

    def _listen(self, address: str, port: int) -> None:
        self.server = QTcpServer(self)
        self.server.newConnection.connect(self._tcp_guests)
        for p in [port] if port == 0 else range(port, port + 10):
            if self.server.listen(QHostAddress(address), p):
                break
        else:
            raise OSError(self.server.errorString())
        self.address = f"{address}:{self.server.serverPort()}"
        self.invitation = f"opentex://{self.address}/{self.code}"

    def _online(self, key: str, relay: str) -> None:
        self.address = f"{key[:10]}…"
        self.invitation = f"opentex://{key}{'@' + relay if relay else ''}/{self.code}"
        self.remember()
        self.reachable.emit()

    def remember(self) -> None:
        """So that the invitation still counts after OpenTeX was closed. `leave` forgets it"""
        sessions.keep_hosted(self.project.root, address=self.where, code=self.code, key=self.key.hex(), port=self.server.serverPort() if self.server else 0)

    def _active(self) -> list[_Guest]:
        return [g for g in self._guests if g.peer]

    # ── connections ──

    def _tcp_guests(self) -> None:
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            if len(self._guests) >= MAX_GUESTS * 2:
                sock.abort()
                sock.deleteLater()
            else:
                self._connected(TcpWire(sock))

    def _iroh_guest(self, parts) -> None:
        wire = net.IrohWire(self.node, parts)
        if self._over or len(self._guests) >= MAX_GUESTS * 2:
            wire.setParent(self)
            wire.end()
        else:
            self._connected(wire)

    def _connected(self, wire) -> None:
        g = _Guest(Link(wire, self), secrets.token_hex(16))
        self._guests.append(g)
        g.link.message.connect(lambda m, g=g: self._message(g, m))
        g.link.closed.connect(lambda _why, g=g: self._gone(g))
        g.link.measured.connect(lambda g=g: self._measured(g))
        QTimer.singleShot(10000, g.link, lambda g=g: g.peer or g.link.close("No greeting."))
        g.link.send(t="hello", v=VERSION, nonce=g.nonce, can=CAN)

    def _gone(self, g: _Guest) -> None:
        if g in self._guests:
            self._guests.remove(g)
        # Its signal handlers hold on to this session. Once that is over they may be all that does, and
        # deleting the link would then delete the session from within: they go together instead.
        if not self._over:
            g.link.deleteLater()
        if g.peer:
            self.others.pop(g.peer.id, None)
            self._tell_peers()

    def _measured(self, g: _Guest) -> None:
        if g.peer and not self._over:
            g.peer.ms = g.link.ping()
            self.measured.emit()

    def _tell_pings(self) -> None:
        """Guests are connected to the host only: how good the others' connections are, it has to tell them."""
        for g in self._active():
            g.link.send(t="pings", ms=[[p.id, p.ms] for p in self.others.values() if p.id != g.peer.id and p.ms is not None])

    def _tell_peers(self) -> None:
        everyone = [self.me, *self.others.values()]
        for g in self._active():
            g.link.send(t="peers", peers=[p.public() for p in everyone if p.id != g.peer.id])
        self.peers_changed.emit()

    def _message(self, g: _Guest, m: dict) -> None:
        kind = m.get("t")
        if g.peer is None:
            nonce = str(m.get("nonce", ""))
            good = kind == "auth" and hmac.compare_digest(
                _mac(self.code, "guest", g.nonce, nonce), str(m.get("mac", "")).encode("ascii", "replace").decode()
            )
            if not good or len(self._active()) >= MAX_GUESTS:
                g.link.send(t="no", why=N("The invitation is not valid any more.") if not good else N("The session is full."))
                g.link.close()
                return
            g.able = "files" in (m.get("can") or ())
            g.seat = str(m.get("seat") or "")[:64]
            self._welcome(g, nonce, _name(m.get("name")) or tr("Guest"))
        elif kind == "op":
            self._guest_op(g, m)
        elif kind == "file":
            self._guest_file(g, m)
        elif kind == "move":
            rel, to = g.names.get(m.get("f"), m.get("f")), m.get("to")
            if self._has(rel) and shareable(to) and is_text_file(rel) == is_text_file(to) and inside(self.project.root, to) and not self._has(to):
                self._move(rel, to, g)
                self.author = g.peer
                self.moved.emit(rel, to)
        elif kind == "moved":  # they know it
            g.names.pop(m.get("f"), None)
        elif kind == "remove":
            rel = g.names.get(m.get("f"), m.get("f"))
            if self._has(rel):
                self._remove(rel, g)
                self.author = g.peer
                self.removed.emit(rel)
        elif kind == "at":
            self._place(g.peer, m)
            for other in self._active():
                if other is not g:
                    other.link.send(t="at", **g.peer.public())
            self.peers_changed.emit()
        elif kind == "note":
            self._guest_note(g, m.get("a"))
        elif kind == "who" and is_id(m.get("id")):
            g.peer.person = m["id"]
            for old in self._active():  # the same person came back before the lost connection was noticed
                if old is not g and old.peer.person == m["id"] and old.link._silent >= 2:
                    old.link.close()
            self.peers_changed.emit()
        elif kind == "sync":
            if not self._sync_timer.isActive():
                self._sync_timer.start()
        elif kind == "want":
            for h in m["h"][:MAX_FILES]:
                text = self.past(h)
                if text is not None:
                    g.link.send(t="past", h=h, z=base64.b64encode(zlib.compress(text.encode("utf-8", "replace"))).decode())
            g.link.send(t="logged")
        elif kind == "say":
            text = clean_text(m.get("text"), MAX_SAID).strip()
            if text:
                self._pass_on(g, t="say", by=g.peer.id, text=text)
                self._hear(g.peer, text)

    def _pass_on(self, author: _Guest | None, **msg) -> None:
        for g in self._active():
            if g is not author:
                g.link.send(**msg)

    def _guest_note(self, g: _Guest, action) -> None:
        """Guests write under their own name and delete only what carries it."""
        if not isinstance(action, dict):
            return
        do = action.get("do")
        if do == "add":
            c = action["c"]
            if not shareable(c.get("file")):
                return
            action = {"do": do, "c": {**c, "author": g.peer.name, "private": False, "replies": []}}
        elif do == "reply":
            action = {"do": do, "id": action["id"], "r": {**action["r"], "author": g.peer.name}}
        elif do == "delete" and self.author_of(action.get("id")) != g.peer.name:
            return
        if self.accept(action):
            self._pass_on(g, t="note", a=action)

    def note(self, action: dict) -> None:
        self._pass_on(None, t="note", a=action)

    def say(self, text: str) -> None:
        text = clean_text(text, MAX_SAID).strip()
        if text:
            self._pass_on(None, t="say", by=0, text=text)
            self._hear(None, text)

    def sync(self) -> None:
        if self._over:
            return
        log = self.log()
        for g in self._active():
            if g.peer.person:
                g.link.send(t="log", now=time(), log=log)
        self.synced.emit()

    def route(self, peer_id: int) -> str:
        return next((g.link.wire.route() for g in self._active() if g.peer.id == peer_id), "")

    def _welcome(self, g: _Guest, nonce: str, name: str) -> None:
        g.link.limit = MAX_FRAME
        meta = self.project.meta
        g.link.send(
            t="welcome", mac=_mac(self.code, "host", nonce, g.nonce), project=meta.name, main=meta.main, engine=meta.engine,
            format=meta.format, bib=meta.bib_tool, share=self.share, run=self.run,
        )  # fmt: skip
        self.scan(self.texts)  # anything new on disk
        for rel in self._files():
            self._send_file(g, rel)
        g.link.send(t="notes", notes=self.comments())
        g.link.send(t="synced")
        g.peer = Peer(self._next, name)
        self._next += 1
        self.others[g.peer.id] = g.peer
        self._tell_peers()
        g.link.measure()

    def _send_file(self, g: _Guest, rel: str, content: dict | None = None, by: int = 0) -> None:
        if rel in self.texts:
            g.epochs[rel] = g.epochs.get(rel, 0) + 1
            g.link.send(t="file", f=rel, text=self.texts[rel], rev=len(self.history.get(rel, [])), epoch=g.epochs[rel], by=by, n=self.accepted.get((g.seat, rel), 0))
        else:
            content = content or self._read_file(rel)
            if content:
                g.link.send(t="file", f=rel, by=by, **content)

    # ── names ──

    def _has(self, rel) -> bool:
        return shareable(rel) and (rel in self.texts or (path := inside(self.project.root, rel)) is not None and path.is_file())

    def _move(self, rel: str, to: str, author: _Guest | None) -> None:
        self._rename(rel, to)
        for seat, its in [k for k in self.accepted if k[1] == rel]:
            self.accepted[seat, to] = self.accepted.pop((seat, its))
        if rel in self.history:
            self.history[to] = self.history.pop(rel)
        else:
            self.history.pop(to, None)
        for g in self._active():
            if not g.able:
                self._send_file(g, to)  # they get it as a new file
                continue
            if rel in g.epochs:
                g.epochs[to] = g.epochs[rel]
            g.names = {**{old: to if new == rel else new for old, new in g.names.items()}, rel: to}
            g.link.send(t="moved", f=rel, to=to, by=author.peer.id if author else 0)

    def _remove(self, rel: str, author: _Guest | None) -> None:
        for known in (self.texts, self.history, self._stamps):
            known.pop(rel, None)
        for g in self._active():
            if g.able:
                g.link.send(t="removed", f=rel, by=author.peer.id if author else 0)

    def move(self, rel: str, to: str) -> bool:
        if not self._over and shareable(rel) and shareable(to):
            self._move(rel, to, None)
        return True

    def remove(self, rel: str) -> bool:
        if not self._over and shareable(rel):
            self._remove(rel, None)
        return True

    def tell_options(self) -> None:
        meta = self.project.meta
        for g in self._active():
            if g.able:
                g.link.send(t="options", main=meta.main, engine=meta.engine, format=meta.format, bib=meta.bib_tool)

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
        rel = g.names.get(m.get("f"), m.get("f"))
        if rel not in self.texts or m.get("epoch") != g.epochs.get(rel):
            return  # made on a text that was replaced since
        history = self.history.setdefault(rel, [])
        try:
            op, rev = ot.check(m.get("op")), int(m["rev"])
            if not 0 <= rev <= len(history):
                raise ot.OpError("unknown revision")
            for past in history[rev:]:
                op, _ = ot.transform(op, past)
            if len(self.texts[rel]) + sum(len(s) if isinstance(s, str) else min(s, 0) for s in op) > MAX_FILE:
                raise ot.OpError("too large")
            self.accepted[g.seat, rel] = self.accepted.get((g.seat, rel), 0) + 1
            self._commit(rel, op, g)
        except ot.OpError:
            self._send_file(g, rel)  # start this file afresh
            return
        self.author = g.peer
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
                self._send_file(other, rel, by=g.peer.id)
        self.author = g.peer
        self.replaced.emit(rel)

    def _share_file(self, rel: str, content: dict) -> None:
        for g in self._active():
            self._send_file(g, rel, content)

    def set_presence(self, rel: str, pos: int, line: int) -> None:
        self.me.file, self.me.pos, self.me.line = rel, pos, line
        for g in self._active():
            g.link.send(t="at", **self.me.public())

    def leave(self, for_now: bool = False) -> None:
        """`for_now`: OpenTeX or the project is closed. Who has the invitation can come back when it is open again"""
        if self._over:
            return
        self._over = True
        if for_now:
            self.remember()
        else:
            sessions.end_hosted(self.project.root)
        self._survey.stop()
        if self.server:
            self.server.close()
        for g in list(self._guests):
            g.link.send(t="no", why=tr("The host has closed the project for now.") if for_now else tr("The host ended the session."), later=for_now)
            g.link.wire.patient = True
            g.link.close()
        if self.node:
            self.node.close()
        self.others.clear()


# ───────────────────────────── guest ─────────────────────────────


@dataclass
class _Doc:
    rev: int
    epoch: int
    sent: ot.Op | None = None  # on its way to the host
    waiting: ot.Op | None = None  # made since
    count: int = -1  # how many changes the host has from us, with the one on its way; less than 0: it does not say
    base: str = ""  # what the host has, as far as we know: without the two


class Then:
    """A session of another day: what Guest.come_back wants to know of it"""

    later = False

    def __init__(self) -> None:
        self.docs: dict[str, _Doc] = {}
        self.info: dict = {"run": "?"}


class Guest(Session):
    ready = Signal(dict)  # everything has arrived: the project's details

    def __init__(self, invitation: str, name: str, relay: str = "", direct: list[str] = (), parent=None, person: str = ""):
        super().__init__(name, parent)
        self.person = person or secrets.token_hex(8)
        near, far = parse_invitation(invitation), net.parse_anywhere(invitation)
        if not near and not far:
            raise ValueError(tr("That is not a complete OpenTeX invitation. Copy all of it; only the opentex:// at the start can be left out."))
        self.adopt = lambda _log, _later: []  # take the host's provenance; returns the texts that are missing
        self.receive = lambda _hash, _text: None
        self.notes: list[dict] = []  # the comments there were when we joined
        self.invitation = invitation
        self.docs: dict[str, _Doc] = {}
        self.blobs: dict[str, bytes] = {}  # files that arrive before the project folder exists
        self.info: dict = {}
        self._nonce = secrets.token_hex(16)
        self._host_nonce = ""
        self._refused = False  # the host said goodbye
        self.seat = secrets.token_hex(8)
        self.later = False  # the host has said goodbye, and will be back
        self.able = False  # the host knows that files can be renamed and removed
        self.link: Link | None = None
        if far:
            key, via, self.code = far
            self.address = f"{key[:10]}…"
            self.node = net.Node(relay, self)
            self.node.failed.connect(self._end)
            self.node.connected.connect(self._iroh_host)
            self.node.dial(key, via, direct)
        else:
            host, port, self.code = near
            self.address = f"{host}:{port}"
            sock = QTcpSocket()
            self._linked(TcpWire(sock))
            sock.errorOccurred.connect(lambda _e: self.link.close(tr("Could not connect: {errorstring}", errorstring=sock.errorString())))
            sock.connectToHost(host, port)
            QTimer.singleShot(12000, self, self._impatient)

    def _iroh_host(self, parts) -> None:
        wire = net.IrohWire(self.node, parts)
        if self._over:
            wire.setParent(self)
            wire.end()
            return
        self._linked(wire)
        QTimer.singleShot(12000, self, self._impatient)

    def _linked(self, wire) -> None:
        self.link = Link(wire, self)
        self.link.patience = SILENCE_PINGS // 2  # a guest can come back: better soon
        self.link.message.connect(self._message)
        self.link.closed.connect(self._end)
        self.link.measured.connect(self._measured)

    def _measured(self) -> None:
        if 0 in self.others and not self._over:
            self.others[0].ms = self.link.ping()
            self.measured.emit()

    def ping(self) -> int | None:
        return self.link.ping() if self.link else None

    def _impatient(self) -> None:
        if not self.info:
            self.link.close(tr("The host did not answer."))

    def _end(self, why: str) -> None:
        self.failed = self.failed or not (self._over or self._refused)
        super()._end(why)
        if self.node:
            self.node.close()

    def route(self, _peer_id: int) -> str:
        return self.link.wire.route() if self.link else ""

    def come_back(self, project: Project, before: Guest, here) -> dict[str, str]:
        """Into the copy that was made when `before` joined. `here(rel)`: its text here now. → the texts with the changes of both"""
        self.project = project
        made = {}
        for rel, theirs in self.texts.items():
            mine, doc = here(rel), before.docs.get(rel)
            if mine is not None and not before.later and before.info.get("run") != self.info.get("run"):
                # The host's OpenTeX ended without a word, perhaps before it had saved everything
                if (both := union(normal(mine), theirs)) != normal(mine) or both != theirs:
                    made[rel] = both
                continue
            if doc and doc.sent and 0 <= doc.count == self.docs[rel].count:  # it did arrive, only the answer did not
                doc.base, doc.sent = ot.apply(doc.sent, doc.base), None
            if mine is None:
                self.write_text(rel)
            elif (both := merge(doc.base if doc else "", normal(mine), theirs)) != normal(mine) or both != theirs:
                made[rel] = both
        for rel, data in self.blobs.items():
            path = inside(project.root, rel)
            if path and (not path.is_file() or path.read_bytes() != data):
                self.write(rel, data)
        self.blobs.clear()
        return made

    def remember(self) -> None:
        """What the host had last, for when we come back"""
        if self.project is not None and self.docs:
            sessions.keep_joined(self.code, self.project.root, self.seat)
            sessions.snapshot(self.project.history_dir, self.code, str(self.info.get("run", "")), self.later, {rel: d.base for rel, d in self.docs.items()})

    def last_time(self, folder: Path) -> Guest | None:
        """What `remember` has kept in this copy, as if it were that session"""
        known = sessions.last_seen(folder, self.code)
        if known is None:
            return None
        then = Then()
        run, then.later, texts = known
        then.info = {"run": run}
        then.docs = {rel: _Doc(0, 0, base=text) for rel, text in texts.items()}
        return then

    def gone_since(self, before: Guest, here) -> list[str]:
        """Files that the others have removed or renamed meanwhile, and that nobody has changed here"""
        if not before.later and before.info.get("run") != self.info.get("run"):
            return []
        return [rel for rel, doc in before.docs.items() if rel not in self.texts and here(rel) is not None and normal(here(rel)) == doc.base]

    def settle(self, project: Project) -> None:
        """Write what arrived into the new project folder."""
        self.project = project
        for rel in sorted(self.texts, key=lambda r: r != project.meta.main):
            self.write_text(rel)
        for rel, data in self.blobs.items():
            self.write(rel, data)
        self.blobs.clear()

    def _message(self, m: dict) -> None:
        kind = m.get("t")
        if kind == "no":
            self.later = bool(m.get("later"))  # it will be back
            self._refused = not self.later
            self.link.close(tr(_name(m.get("why"))) or tr("The host refused."))
        elif not self.info:
            if kind == "hello":
                if m.get("v") != VERSION:
                    self.link.close(tr("The host runs an incompatible version of OpenTeX."))
                    return
                self._host_nonce = str(m.get("nonce", ""))
                self.able = "files" in (m.get("can") or ())
                self.link.send(t="auth", can=CAN, seat=self.seat, nonce=self._nonce, mac=_mac(self.code, "guest", self._host_nonce, self._nonce), name=self.name)
            elif kind == "welcome":
                if not hmac.compare_digest(
                    _mac(self.code, "host", self._nonce, self._host_nonce).encode(), str(m.get("mac", "")).encode("utf-8", "replace")
                ):
                    self.link.close(tr("The host could not prove that the invitation is its own."))
                    return
                self.link.limit = MAX_FRAME
                self.info = m
                if is_id(m.get("share")):
                    self.share = m["share"]
                    self.link.send(t="who", id=self.person)
        elif kind == "notes":
            self.notes = [n for n in m["notes"] if isinstance(n, dict) and shareable(n.get("file"))]
        elif kind == "note":
            a = m["a"]
            if isinstance(a, dict) and (a.get("do") != "add" or shareable(a["c"].get("file"))):
                self.noted.emit(a)
        elif kind == "say":
            text = clean_text(m.get("text"), MAX_SAID).strip()
            if text:
                self._hear(self.others.get(int(m["by"])) or Peer(0, tr("Somebody")), text)
        elif kind == "log":
            if self.project is not None and isinstance(m["log"], list):
                self.link.send(t="want", h=self.adopt(m["log"], time() - float(m["now"])))
        elif kind == "past":
            opened = zlib.decompressobj()
            try:
                data = opened.decompress(base64.b64decode(m["z"], validate=True), 4 * LARGEST)
            except (binascii.Error, zlib.error):
                return
            if opened.eof:
                self.receive(str(m["h"]), data.decode("utf-8", "replace"))
        elif kind == "logged":
            self.synced.emit()
        elif kind == "pings":
            for i, ms in m["ms"][: MAX_GUESTS + 1]:
                if i in self.others and i != 0:
                    self.others[i].ms = max(LOST, int(ms))
            self.measured.emit()
        elif kind == "synced":
            self.link.measure()
            self.ready.emit(self.info)
        elif kind == "file":
            self._file(m)
        elif kind == "op":
            self._remote_op(m)
        elif kind == "ack":
            self._ack(m)
        elif kind in ("moved", "removed"):
            self._renamed(m, m.get("f"), m.get("to") if kind == "moved" else None)
        elif kind == "options":
            self.info = {**self.info, **{k: m[k] for k in ("main", "engine", "format", "bib") if isinstance(m.get(k), str)}}
            self.optioned.emit(self.info)
        elif kind == "peers":
            before, self.others = self.others, {}
            for d in m["peers"][: MAX_GUESTS + 1]:
                p = Peer(int(d["id"]), _name(d["name"]))
                self._place(p, d)
                p.ms = before[p.id].ms if p.id in before else self.link.ping() if p.id == 0 else None
                self.others[p.id] = p
            self.peers_changed.emit()
        elif kind == "at" and int(m["id"]) in self.others:
            self._place(self.others[int(m["id"])], m)
            self.peers_changed.emit()

    def _file(self, m: dict) -> None:
        if len(self.docs) + len(self.blobs) >= MAX_FILES and m.get("f") not in self.docs:
            return
        rel = self._accept_file(m)
        if rel is None:
            return
        if rel in self.texts:
            self.docs[rel] = _Doc(int(m["rev"]), int(m["epoch"]), base=self.texts[rel], count=int(m.get("n", -1)))
        elif self.project is None:
            self.blobs[rel] = base64.b64decode(m["b64"])
        if self.project is not None:
            self.author = self.others.get(int(m.get("by", 0)))
            self.replaced.emit(rel)

    def _renamed(self, m: dict, rel, to) -> None:
        if not shareable(rel) or to is not None and not shareable(to):
            return
        if to is not None:
            self._rename(rel, to)
            for known in (self.docs, self.blobs):
                if rel in known:
                    known[to] = known.pop(rel)
            self.link.send(t="moved", f=rel)  # from here on, what we send has the new name
        else:
            for known in (self.texts, self.docs, self.blobs, self._stamps):
                known.pop(rel, None)
        if self.project is not None:
            self.author = self.others.get(int(m.get("by", 0)))
            self.moved.emit(rel, to) if to is not None else self.removed.emit(rel)

    def move(self, rel: str, to: str) -> bool:
        if not self.able or self._over or not shareable(rel) or not shareable(to):
            return True  # only here
        self.link.send(t="move", f=rel, to=to)
        return False

    def remove(self, rel: str) -> bool:
        if not self.able or self._over or not shareable(rel):
            return True
        self.link.send(t="remove", f=rel)
        return False

    def _send(self, rel: str, d: _Doc) -> None:
        d.count += d.count >= 0
        self.link.send(t="op", f=rel, rev=d.rev, epoch=d.epoch, op=d.sent)

    def _remote_op(self, m: dict) -> None:
        rel = m.get("f")
        d = self.docs.get(rel)
        if d is None:
            return
        try:
            op = ot.check(m.get("op"))
            d.base = ot.apply(op, d.base)
            if d.sent:
                d.sent, op = ot.transform(d.sent, op)
            if d.waiting:
                d.waiting, op = ot.transform(d.waiting, op)
            self.texts[rel] = ot.apply(op, self.texts[rel])
        except ot.OpError:
            self.link.close(tr("The copies of the project drifted apart. Join again."))
            return
        d.rev += 1
        self._shift_carets(rel, op, int(m.get("by", 0)))
        self.author = self.others.get(int(m.get("by", 0)))
        self.edited.emit(rel, op)

    def _ack(self, m: dict) -> None:
        d = self.docs.get(m.get("f"))
        if d is None or m.get("epoch") != d.epoch or d.sent is None:
            return
        d.rev += 1
        d.base = ot.apply(d.sent, d.base)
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

    def sync(self) -> None:
        self.link.send(t="sync")

    def set_presence(self, rel: str, pos: int, line: int) -> None:
        self.link.send(t="at", file=rel, pos=pos, line=line)

    def note(self, action: dict) -> None:
        self.link.send(t="note", a=action)

    def say(self, text: str) -> None:
        text = clean_text(text, MAX_SAID).strip()
        if text:
            self.link.send(t="say", text=text)
            self._hear(None, text)

    def leave(self, for_now: bool = False) -> None:
        self._over = True
        if self.link:
            self.link.close()
        if self.node:
            self.node.close()
        self.others.clear()
