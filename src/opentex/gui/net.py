"""Connections to anywhere, through iroh (https://www.iroh.computer).

Both sides connect outwards, so nobody has to open a port. iroh encrypts from
end to end and prefers a direct path; where the two networks do not allow one, a
relay passes the encrypted packets on. The host's address is a key made for this
one session, and the connection proves that whoever answers holds it.

iroh is asynchronous, Qt is not: everything asynchronous here runs in one
background thread and reports to the window's thread through signals.
"""

from __future__ import annotations

import asyncio
import atexit
import base64
import binascii
import importlib.util
import re
import threading
from collections import deque

from PySide6.QtCore import QObject, Qt, Signal

from opentex.core.i18n import tr

PROTOCOL = b"opentex/co-working/1"
NO_RELAY = "none"  # only for peers whose addresses are known (the tests)
ONLINE_S, DIAL_S, GREET_S, FAREWELL_S = 25, 25, 10, 3
READ = 64 * 1024


def available() -> bool:
    return importlib.util.find_spec("iroh") is not None


def parse_anywhere(text: str) -> tuple[str, str, str] | None:
    """(key, relay or "", code) of `opentex://key@relay/code`, also without the first part."""
    m = re.fullmatch(r"\s*(?:opentex://)?([\w-]{43})(?:@([A-Za-z0-9.-]+(?::\d{1,5})?))?/([\w-]{8,64})/?\s*", text, re.ASCII)
    return (m[1], m[2] or "", m[3]) if m else None


def relay_host(url: str) -> str | None:
    """The host of a relay's https address; None if it is not one."""
    m = re.fullmatch(r"\s*(?:https://)?([A-Za-z0-9.-]+(?::\d{1,5})?)/?\s*", url)
    return m[1] if m else None


# ───────────────────────────── the thread ─────────────────────────────

_loop: asyncio.AbstractEventLoop | None = None
_busy: set = set()  # endpoints being closed: waited for when the app quits


def _run(coro):
    global _loop, _post
    if _loop is None:
        _post = _Post()  # here, in the window's thread
        _loop = asyncio.new_event_loop()
        threading.Thread(target=_loop.run_forever, name="opentex-iroh", daemon=True).start()
        atexit.register(farewell)
    return asyncio.run_coroutine_threadsafe(coro, _loop)


def farewell() -> None:
    """Before the program ends: let the others know that this one is gone."""
    if _loop is None:
        return
    for f in list(_busy):
        try:
            f.result(FAREWELL_S + 1)
        except Exception:  # noqa: BLE001 - quitting anyway
            pass
    _loop.call_soon_threadsafe(_loop.stop)


class _Post(QObject):
    """Takes what the background thread has to say to the window's thread. Only an empty signal crosses over, from an
    object that is always there: sending Python objects straight from the other thread crashed Qt now and then."""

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
        self._ringing = False  # first: whatever comes from now on rings again
        for _ in range(len(self._mail)):
            who, signal, args = self._mail.popleft()
            try:
                getattr(who, signal).emit(*args)
            except RuntimeError:  # the window is gone
                pass


_post: _Post | None = None


def _tell(who: QObject, signal: str, *args) -> None:
    _post.put(who, signal, args)


# ───────────────────────────── connections ─────────────────────────────


class IrohWire(QObject):
    """Bytes in both directions over one iroh connection (see collab.TcpWire)."""

    got = Signal(object)
    lost = Signal(str)

    def __init__(self, node: Node, parts, parent=None):
        super().__init__(parent)
        node.wires.append(self)
        self.conn, self._send, self._recv = parts
        self._queue: asyncio.Queue = asyncio.Queue()
        self._ended = False
        self._writing = _run(self._write())

    def start(self) -> None:
        """Begin to read, now that somebody listens to `got`."""
        _run(self._read())

    def write(self, data: bytes) -> None:
        if not self._ended:
            _loop.call_soon_threadsafe(self._queue.put_nowait, data)

    def end(self) -> None:
        """Send what is still waiting, then close."""
        if not self._ended:
            self._ended = True
            _loop.call_soon_threadsafe(self._queue.put_nowait, None)
            # Somebody who does not read must not keep the connection open.
            _loop.call_soon_threadsafe(_loop.call_later, 4 * FAREWELL_S, self.conn.close, 0, b"bye")
            _busy.add(self._writing)
            self._writing.add_done_callback(_busy.discard)

    def route(self) -> str:
        """How the bytes travel right now: "direct", "relayed", or "" if unknown."""
        for p in self.conn.paths():
            if p.is_selected:
                return "relayed" if p.is_relay else "direct"
        return ""

    async def _read(self) -> None:
        try:
            while data := await self._recv.read(READ):
                _tell(self, "got", bytes(data))
        except Exception:  # noqa: BLE001 - iroh's errors all mean the same here
            pass
        _tell(self, "lost", tr("The connection was closed."))

    async def _write(self) -> None:
        try:
            while (data := await self._queue.get()) is not None:
                await self._send.write_all(data)
            await self._send.finish()
            await asyncio.wait_for(self._send.stopped(), FAREWELL_S)  # until everything has arrived
        except Exception:  # noqa: BLE001
            pass
        self.conn.close(0, b"bye")


class Node(QObject):
    """One end: either accepts connections (`listen`) or makes one (`dial`)."""

    online = Signal(str, str)  # key, relay host: can be reached now
    failed = Signal(str)
    connected = Signal(object)  # what IrohWire needs

    def __init__(self, relay: str = "", parent=None):
        super().__init__(parent)
        self.relay = relay
        self.key: bytes | None = None  # of an address that is to be the same as before
        self.direct: list[str] = []
        self._ep = None
        self._closed = False
        self._task = None
        self.wires: list[IrohWire] = []

    def listen(self) -> None:
        self._task = _run(self._listen())

    def dial(self, key: str, relay: str, direct: list[str] = ()) -> None:
        self._task = _run(self._dial(key, relay, list(direct)))

    def close(self) -> None:
        """Close once the connections have said goodbye."""
        if self._closed:
            return
        self._closed = True
        for w in self.wires:
            w.end()
        if self._task:
            f = _run(self._close())
            _busy.add(f)
            f.add_done_callback(_busy.discard)

    # ── in the background thread ──

    async def _bind(self, accept: bool):
        import iroh

        opts = {"preset": iroh.preset_n0()}
        if self.relay == NO_RELAY:
            opts = {"preset": iroh.preset_minimal(), "relay_mode": iroh.RelayMode.disabled()}
        elif self.relay:
            opts["relay_mode"] = iroh.RelayMode.custom_from_urls([f"https://{self.relay}/"])
        if accept:
            opts["alpns"] = [PROTOCOL]
            if self.key:
                opts["secret_key"] = self.key  # the address that it had before
        self._ep = await iroh.Endpoint.bind(iroh.EndpointOptions(**opts))
        return self._ep

    async def _listen(self) -> None:
        try:
            ep = await self._bind(True)
            if self.relay != NO_RELAY:
                await asyncio.wait_for(ep.online(), ONLINE_S)
            addr = ep.addr()
            self.direct = addr.direct_addresses()
            key = base64.urlsafe_b64encode(ep.id().to_bytes()).decode().rstrip("=")
            _tell(self, "online", key, relay_host(addr.relay_url() or "") or "")
        except asyncio.TimeoutError:
            _tell(self, "failed", tr("No relay answered. Is this computer connected to the internet?"))
            return
        except Exception as e:  # noqa: BLE001 - includes a library that does not load
            _tell(self, "failed", tr("iroh could not start: {error}", error=e))
            return
        waiting = set()
        while not self._closed:
            try:
                incoming = await ep.accept_next()
            except Exception:  # noqa: BLE001
                break
            if incoming is None:
                break
            if len(waiting) < 32:
                t = asyncio.create_task(self._greet(incoming))
                waiting.add(t)
                t.add_done_callback(waiting.discard)

    async def _greet(self, incoming) -> None:
        async def go():
            conn = await (await incoming.accept()).connect()
            bi = await conn.accept_bi()
            send, recv = bi.send(), bi.recv()
            await recv.read_exact(1)
            return conn, send, recv

        try:
            parts = await asyncio.wait_for(go(), GREET_S)
        except Exception:  # noqa: BLE001 - not somebody we know
            return
        _tell(self, "connected", parts)

    async def _dial(self, key: str, relay: str, direct: list[str]) -> None:
        try:
            import iroh

            ep = await self._bind(False)
            try:
                who = iroh.EndpointId.from_bytes(base64.urlsafe_b64decode(key + "="))
            except (binascii.Error, iroh.IrohError):
                _tell(self, "failed", tr("The invitation is not complete."))
                return
            addr = iroh.EndpointAddr(who, f"https://{relay}/" if relay else None, direct)
            conn = await asyncio.wait_for(ep.connect(addr, PROTOCOL), DIAL_S)
            bi = await conn.open_bi()
            send, recv = bi.send(), bi.recv()
            await send.write_all(b"!")  # a stream only opens on the other side once it carries something
        except ImportError:
            _tell(self, "failed", tr("This copy of OpenTeX was installed without iroh, which this invitation needs."))
        except Exception:  # noqa: BLE001
            _tell(self, "failed", tr("The host cannot be reached. Is it still sharing, and are both computers online?"))
        else:
            _tell(self, "connected", (conn, send, recv))

    async def _close(self) -> None:
        for w in self.wires:
            try:
                await asyncio.wait_for(asyncio.wrap_future(w._writing), FAREWELL_S + 1)
            except Exception:  # noqa: BLE001
                pass
        if not self._task.done():
            self._task.cancel()
        if self._ep:
            await self._ep.close()
