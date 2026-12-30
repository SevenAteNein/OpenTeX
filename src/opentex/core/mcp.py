"""An MCP server: a way for AI programs on this computer to ask OpenTeX about the open project.

MCP, the Model Context Protocol, is JSON-RPC over HTTP here. Its newest revision has no sessions, and every request says who
asks; the older ones, which most programs speak, begin with `initialize`. Both work at the same address.

Only this computer can reach it (127.0.0.1), the address contains a secret, and requests that a web page sends are refused.
What it can do is up to the `Tool`s it is given; this module knows nothing about the window."""

from __future__ import annotations

import hmac
import json
import secrets
import sys
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable

MODERN = ("2026-07-28",)
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")  # the newest first
PORT = 47391
PORTS = 10  # so many are tried, one after another: more than one OpenTeX can be open
MOST = 8 << 20  # bytes of a request
RECENT = 600  # seconds after its last request that a program counts as connected
SESSIONS = 64
META = "io.modelcontextprotocol/"
LOCAL = ("127.0.0.1", "localhost", "[::1]")


@dataclass
class Tool:
    name: str
    title: str
    description: str
    run: Callable[[dict], str]  # the arguments have been checked against `needs` and `takes`; raises ToolError
    needs: dict[str, str] = field(default_factory=dict)  # argument: what it is
    takes: dict[str, str] = field(default_factory=dict)  # those that can be left out
    changes: bool = False  # files, that is
    numbers: tuple[str, ...] = ()  # which of the arguments are whole numbers

    def schema(self) -> dict:
        kind = lambda n: "integer" if n in self.numbers else "string"  # noqa: E731
        every = {**self.needs, **self.takes}
        shape = {"type": "object", "properties": {n: {"type": kind(n), "description": d} for n, d in every.items()}, "additionalProperties": False}
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "inputSchema": {**shape, "required": list(self.needs)} if self.needs else shape,
            "annotations": {"title": self.title, "readOnlyHint": not self.changes, "destructiveHint": self.changes, "openWorldHint": False},
        }

    def check(self, given: object) -> dict:
        if not isinstance(given, dict):
            raise ToolError("The arguments have to be an object.")
        every = {**self.needs, **self.takes}
        for name in self.needs:
            if name not in given:
                raise ToolError(f"The argument {name!r} is missing.")
        for name, value in given.items():
            if name not in every:
                raise ToolError(f"There is no argument {name!r}. These are known: {', '.join(every) or 'none'}.")
            if name in self.numbers:
                if not isinstance(value, int) or isinstance(value, bool):
                    raise ToolError(f"The argument {name!r} has to be a whole number.")
            elif not isinstance(value, str):
                raise ToolError(f"The argument {name!r} has to be a text.")
        return given


    def example(self) -> dict:
        """A call as it goes over the wire"""
        given = {n: 1 if n in self.numbers else "…" for n in self.needs}
        return {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": self.name, "arguments": given}}


class ToolError(Exception):
    """What the program that asked is told, so that it can do better."""


class _Refused(Exception):
    def __init__(self, status: int, code: int, message: str, data: dict | None = None):
        super().__init__(message)
        self.status, self.error = status, {"code": code, "message": message, **({"data": data} if data else {})}


@dataclass
class Client:
    name: str
    version: str
    seen: float


class Server:
    """`changed` is called, in some thread, when a program has come, asked, or gone."""

    def __init__(self, tools: list[Tool], token: str, version: str, about: str, changed: Callable[[], None] = lambda: None, port: int = PORT, absent: dict[str, str] | None = None):
        self.tools = {t.name: t for t in tools}
        self.absent = absent or {}  # tools that there could be, and why there are none now
        self.token, self.version, self.about, self.changed, self.port = token, version, about, changed, port
        self._sessions: dict[str, Client] = {}
        self._others: dict[tuple[str, str], Client] = {}  # of the newest protocol, which has no sessions
        self._lock = threading.Lock()
        self._http: ThreadingHTTPServer | None = None

    def start(self) -> None:
        """Raises OSError if no port is free."""
        for n in range(PORTS):
            try:
                self._http = _Http(("127.0.0.1", self.port + n if self.port else 0), _Handler)
                break
            except OSError:
                if n == PORTS - 1:
                    raise
        self._http.owner = self
        self.port = self._http.server_address[1]
        threading.Thread(target=self._http.serve_forever, kwargs={"poll_interval": 0.2}, name="opentex-mcp", daemon=True).start()

    def stop(self) -> None:
        http, self._http = self._http, None
        if http:
            http.shutdown()
            http.server_close()

    @property
    def running(self) -> bool:
        return self._http is not None

    @property
    def path(self) -> str:
        return f"/mcp/{self.token}"

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self.port}{self.path}"

    def clients(self) -> list[Client]:
        """The programs that have asked something lately, the last one first."""
        since = time.time() - RECENT
        with self._lock:
            found: dict[tuple[str, str], Client] = {}
            for c in [*self._sessions.values(), *self._others.values()]:
                key = (c.name, c.version)
                if c.seen >= since and (key not in found or found[key].seen < c.seen):
                    found[key] = Client(c.name, c.version, c.seen)
        return sorted(found.values(), key=lambda c: -c.seen)

    def guide(self) -> str:
        """For a program that has no MCP client, only a way to send requests: all that it needs, in one answer."""
        first = next(iter(self.tools.values()))
        lines = [
            f"OpenTeX {self.version}: an MCP server (JSON-RPC 2.0 over HTTP).", "", self.about, "",
            "If you have MCP tools, use those. If not, POST a request to this same address. No session is needed. For example:", "",
            f"curl -s {self.address} -H 'Content-Type: application/json' -d '{json.dumps(first.example())}'", "",
            "import json, http.client",
            "def opentex(tool, **arguments):",
            f"    c = http.client.HTTPConnection('127.0.0.1', {self.port}, timeout=120)",
            "    body = {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': tool, 'arguments': arguments}}",
            f"    c.request('POST', '{self.path}', json.dumps(body), {{'Content-Type': 'application/json'}})",
            "    said = json.loads(c.getresponse().read())",
            "    return said['error']['message'] if 'error' in said else said['result']['content'][0]['text']",
            f"print(opentex({first.name!r}))", "",
            "The method is always tools/call; the name of the tool goes into params. The tools:", "",
        ]  # fmt: skip
        for t in self.tools.values():
            args = ", ".join([*t.needs, *(f"[{n}]" for n in t.takes)])
            lines.append(f"- {t.name}({args}): {t.description}")
        lines += [f"- {name}: not available now. {why}" for name, why in self.absent.items()]
        return "\n".join(lines) + "\n"

    # ── what is asked ──

    def answer(self, asked: dict, modern: bool) -> dict:
        """The result of one request."""
        method, params = asked["method"], asked.get("params") or {}
        if not isinstance(params, dict):
            raise _Refused(400, -32602, "The parameters have to be an object")
        extra = {"_meta": {META + "serverInfo": self._me()}, "resultType": "complete"} if modern else {}
        fresh = {"ttlMs": 60000, "cacheScope": "private"} if modern else {}
        if method == "server/discover" and modern:
            return {**extra, **fresh, "supportedVersions": list(MODERN), "capabilities": {"tools": {}}, "instructions": self.about}
        if method in ("ping", "initialized") and not modern:  # the second is a notification, which some send as a request
            return {}
        if method == "tools/list":
            return {**extra, **fresh, "tools": [t.schema() for t in self.tools.values()]}
        if method == "tools/call":
            tool = self.tools.get(params["name"]) if isinstance(params.get("name"), str) else None
            if tool is None and params.get("name") in self.absent:
                return {**extra, "content": [{"type": "text", "text": self.absent[params["name"]]}], "isError": True}
            if tool is None:
                raise _Refused(400 if modern else 200, -32602, f"Unknown tool: {str(params.get('name'))[:100]}. There are: {', '.join(self.tools)}")
            try:
                text, wrong = tool.run(tool.check(params.get("arguments") or {})), False
            except ToolError as e:
                text, wrong = str(e), True
            return {**extra, "content": [{"type": "text", "text": text}], "isError": wrong}
        said = f"Unknown method: {str(method)[:100]}"
        if method in self.tools or method in self.absent:  # who writes the requests by hand easily takes one for the other
            known = self.tools.get(method)
            call = json.dumps({k: v for k, v in known.example().items() if k in ("method", "params")}, ensure_ascii=False) if known else ""
            said = f"{method} is a tool, not a method. Send {call}" if known else self.absent[method]
        raise _Refused(404 if modern else 200, -32601, said)

    def begin(self, params: object) -> tuple[dict, str]:
        """`initialize`, of the older protocols: the result, and the new session."""
        params = params if isinstance(params, dict) else {}
        wanted = params.get("protocolVersion")
        session = secrets.token_urlsafe(24)
        with self._lock:
            self._sessions[session] = _client(params.get("clientInfo"))
            for old in sorted(self._sessions, key=lambda s: self._sessions[s].seen)[:-SESSIONS]:
                del self._sessions[old]
        self.changed()
        version = wanted if wanted in LEGACY else LEGACY[0]
        return {"protocolVersion": version, "capabilities": {"tools": {}}, "serverInfo": self._me(), "instructions": self.about}, session

    def end(self, session: str) -> bool:
        with self._lock:
            known = self._sessions.pop(session, None)
        if known:
            self.changed()
        return bool(known)

    def goes_on(self, session: str) -> bool:
        with self._lock:
            known = self._sessions.get(session)
            if known:
                known.seen = time.time()
        if known:
            self.changed()
        return bool(known)

    def met(self, info: object) -> None:
        c = _client(info)
        with self._lock:
            self._others[c.name, c.version] = c
            for old in sorted(self._others, key=lambda k: self._others[k].seen)[:-SESSIONS]:
                del self._others[old]
        self.changed()

    def _me(self) -> dict:
        return {"name": "opentex", "title": "OpenTeX", "version": self.version}


def _client(info: object) -> Client:
    """What it says about itself, which can be anything: for showing it, never for trusting it."""
    info = info if isinstance(info, dict) else {}
    name, version = (" ".join("".join(c if c.isprintable() else " " for c in str(info.get(k) or "")).split())[:60] for k in ("name", "version"))
    return Client(name, version, time.time())


class _Http(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False
    allow_reuse_address = sys.platform != "win32"  # there, it would let two servers have the same port
    owner: Server

    def handle_error(self, request, client_address) -> None:
        pass  # somebody hung up


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "OpenTeX", ""
    timeout = 60

    def log_message(self, *_a) -> None:
        pass

    def _send(self, status: int, body: object = None, session: str = "", allow: str = "") -> None:
        data = b"" if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8", "replace")
        self.send_response(status)
        if data:
            self.send_header("Content-Type", "application/json")
        if session:
            self.send_header("Mcp-Session-Id", session)
        if allow:
            self.send_header("Allow", allow)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _may(self) -> bool:
        """No web page (it sends its origin, or the name of its own site), and only who knows the secret."""
        owner = self.server.owner
        host = self.headers.get("Host", "")
        name, _, port = host.rpartition(":")
        if self.headers.get("Origin") is not None or name not in LOCAL or port != str(owner.port):
            self.close_connection = True
            self._send(403)
            return False
        if not hmac.compare_digest(self.path.split("?")[0].encode("utf-8", "replace"), owner.path.encode()):
            self.close_connection = True
            self._send(404)
            return False
        return True

    def do_GET(self) -> None:  # noqa: N802
        if not self._may():
            return
        if "text/event-stream" in self.headers.get("Accept", ""):  # an MCP client asks for a stream, which there is none of
            return self._send(405, allow="POST, DELETE")
        data = self.server.owner.guide().encode("utf-8", "replace")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_DELETE(self) -> None:  # noqa: N802
        if self._may():
            self._send(200 if self.server.owner.end(self.headers.get("Mcp-Session-Id", "")) else 404)

    def do_POST(self) -> None:  # noqa: N802
        if not self._may():
            return
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            size = -1
        if not 0 <= size <= MOST:
            self.close_connection = True
            return self._send(411 if size < 0 else 413)
        if self.headers.get_content_type() != "application/json":
            self.rfile.read(size)
            return self._send(415)
        try:
            asked = json.loads(self.rfile.read(size).decode("utf-8"))
        except (ValueError, RecursionError):
            return self._send(400, _error(None, {"code": -32700, "message": "This is not JSON"}))
        if isinstance(asked, list):  # 2025-03-26 has them
            if not 0 < len(asked) <= 50 or any(isinstance(a, dict) and a.get("method") == "initialize" for a in asked):
                return self._send(400, _error(None, {"code": -32600, "message": "This batch is not valid"}))
            answers = [self._one(a) for a in asked]
            said = [body for _status, body, _session in answers if body is not None]
            return self._send(200, said) if said else self._send(202)
        status, body, session = self._one(asked)
        self._send(status, body, session)

    def _one(self, asked: object) -> tuple[int, dict | None, str]:
        """Status, body, and a new session."""
        ident = asked.get("id") if isinstance(asked, dict) else None
        try:
            return self._take(asked, ident)
        except _Refused as e:
            return e.status, _error(ident, e.error), ""
        except Exception as e:  # noqa: BLE001
            return 500, _error(ident, {"code": -32603, "message": type(e).__name__}), ""

    def _take(self, asked: object, ident: object) -> tuple[int, dict | None, str]:
        owner: Server = self.server.owner
        if not isinstance(asked, dict) or asked.get("jsonrpc") != "2.0" or isinstance(ident, (dict, list, bool)):
            raise _Refused(400, -32600, "This is no JSON-RPC request")
        if "method" not in asked and ("result" in asked or "error" in asked):
            return 202, None, ""  # an answer, though nothing was asked
        method, params = asked.get("method"), asked.get("params")
        if not isinstance(method, str):
            raise _Refused(400, -32600, "The method is missing")
        meta = params.get("_meta") if isinstance(params, dict) else None
        version = meta.get(META + "protocolVersion") if isinstance(meta, dict) else None
        header = self.headers.get("MCP-Protocol-Version")
        if version is not None or header in MODERN or method == "server/discover":
            self._check_modern(method, params, meta, version, header)
            if ident is None:
                return 202, None, ""
            owner.met(meta.get(META + "clientInfo"))
            return 200, {"jsonrpc": "2.0", "id": ident, "result": owner.answer(asked, True)}, ""
        if method == "initialize" and ident is not None:
            result, session = owner.begin(params)
            return 200, {"jsonrpc": "2.0", "id": ident, "result": result}, session
        if header is not None and header not in LEGACY:
            raise _Refused(400, -32022, "This version of the protocol is not known", {"supported": [*MODERN, *LEGACY], "requested": header[:40]})
        session = self.headers.get("Mcp-Session-Id")
        if session is None:  # by hand, without a client: the secret in the address is what counts
            owner.met(None)
        elif not owner.goes_on(session):
            raise _Refused(404, -32600, "This session is over: begin with initialize")
        if ident is None:
            return 202, None, ""
        return 200, {"jsonrpc": "2.0", "id": ident, "result": owner.answer(asked, False)}, ""

    def _check_modern(self, method: str, params: object, meta: object, version: object, header: str | None) -> None:
        if not isinstance(meta, dict) or not isinstance(version, str) or not isinstance(meta.get(META + "clientCapabilities"), dict):
            raise _Refused(400, -32602, f"_meta has to say {META}protocolVersion and {META}clientCapabilities")
        if version not in MODERN:
            raise _Refused(400, -32022, "This version of the protocol is not known", {"supported": [*MODERN, *LEGACY], "requested": version[:40]})
        name = params.get("name") if method == "tools/call" and isinstance(params, dict) else None
        if header != version or self.headers.get("Mcp-Method") != method or (method == "tools/call" and self.headers.get("Mcp-Name") != name):
            raise _Refused(400, -32020, "The headers MCP-Protocol-Version, Mcp-Method, and Mcp-Name have to say the same as the request")


def _error(ident: object, error: dict) -> dict:
    return {"jsonrpc": "2.0", **({} if ident is None else {"id": ident}), "error": error}
