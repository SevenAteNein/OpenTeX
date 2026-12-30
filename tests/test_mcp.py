"""The MCP server: who may talk to it, both generations of the protocol, and what the tools do to a project."""

import http.client
import json
import socket
import threading
import time

import pytest

from opentex.core.mcp import META, Server, Tool, ToolError

TOKEN = "secret"


@pytest.fixture(autouse=True)
def _can_listen():
    try:
        socket.create_server(("127.0.0.1", 0)).close()
    except OSError as e:  # in the sandbox of a Nix build on a Mac
        pytest.skip(f"cannot listen here: {e}")


def _tools():
    def fail(_a):
        raise ToolError("Try another one.")

    return [
        Tool("echo", "Echo", "Says it again.", lambda a: a["text"] * a.get("times", 1), {"text": "What"}, {"times": "How often"}, numbers=("times",)),
        Tool("fail", "Fail", "Fails.", fail),
        Tool("crash", "Crash", "Crashes.", lambda _a: 1 / 0),
    ]


@pytest.fixture
def server():
    s = Server(_tools(), TOKEN, "1.2 (3)", "About it", port=0, absent={"edit_file": "Ask first."})
    s.start()
    yield s
    s.stop()


def ask(server, body, method="POST", path=None, **headers):
    c = http.client.HTTPConnection("127.0.0.1", server.port, timeout=100)
    sent = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **{k.replace("_", "-"): v for k, v in headers.items()}}
    data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
    c.request(method, path or server.path, data, sent)
    r = c.getresponse()
    text = r.read()
    c.close()
    return r.status, json.loads(text) if text else None, r


def rpc(method, params=None, ident=1):
    return {"jsonrpc": "2.0", **({} if ident is None else {"id": ident}), "method": method, **({} if params is None else {"params": params})}


def begin(server, name="Tester", version="2025-06-18"):
    said = {"protocolVersion": version, "capabilities": {}, "clientInfo": {"name": name, "version": "7"}}
    status, body, r = ask(server, rpc("initialize", said))
    assert status == 200
    return body["result"], r.getheader("Mcp-Session-Id")


def modern(method, params=None, name=None, version="2026-07-28", **meta):
    meta = {META + "protocolVersion": version, META + "clientCapabilities": {}, META + "clientInfo": {"name": "New", "version": "1"}, **meta}
    headers = {"MCP_Protocol_Version": version, "Mcp_Method": method, **({"Mcp_Name": name} if name else {})}
    return rpc(method, {**(params or {}), "_meta": meta}), headers


def test_the_older_protocol(server):
    result, session = begin(server)
    assert result["protocolVersion"] == "2025-06-18" and result["serverInfo"]["name"] == "opentex" and "tools" in result["capabilities"]
    assert begin(server, version="1999-01-01")[0]["protocolVersion"] == "2025-11-25"
    know = {"Mcp_Session_Id": session, "MCP_Protocol_Version": "2025-06-18"}
    assert ask(server, rpc("notifications/initialized", ident=None), **know)[:2] == (202, None)
    tools = ask(server, rpc("tools/list"), **know)[1]["result"]["tools"]
    assert [t["name"] for t in tools] == ["echo", "fail", "crash"] and tools[0]["inputSchema"]["required"] == ["text"]
    assert tools[0]["inputSchema"]["properties"]["times"]["type"] == "integer" and tools[0]["annotations"]["readOnlyHint"]
    call = lambda n, a: ask(server, rpc("tools/call", {"name": n, "arguments": a}), **know)[1]  # noqa: E731
    assert call("echo", {"text": "ä", "times": 2})["result"] == {"content": [{"type": "text", "text": "ää"}], "isError": False}
    for wrong in ({}, {"text": 1}, {"text": "a", "times": True}, {"text": "a", "other": "b"}):
        assert call("echo", wrong)["result"]["isError"]
    assert call("fail", {})["result"]["content"][0]["text"] == "Try another one."
    assert call("crash", {})["error"]["code"] == -32603
    assert call("none", {})["error"]["code"] == -32602
    assert ask(server, rpc("ping"), **know)[1]["result"] == {}
    assert ask(server, rpc("resources/list"), **know)[1]["error"]["code"] == -32601
    assert ask(server, [rpc("ping", ident=4), rpc("notifications/x", ident=None)], **know)[1] == [{"jsonrpc": "2.0", "id": 4, "result": {}}]
    assert ask(server, None, "DELETE", **know)[0] == 200 and ask(server, rpc("ping"), **know)[0] == 404
    assert ask(server, rpc("ping"))[0] == 200  # whoever knows the secret needs no session


def test_programs_without_a_client(server):
    """They find the address, look at it, and take the wrong word for the right one."""
    c = http.client.HTTPConnection("127.0.0.1", server.port, timeout=20)
    c.request("GET", server.path)
    said = c.getresponse().read().decode()
    assert "echo(text, [times]): Says it again." in said and "edit_file: not available now. Ask first." in said and "About it" in said
    code = said[said.index("import json") : said.index("print(")]
    space = {}
    exec(code, space)  # noqa: S102 - our own words: they have to work as they stand
    assert space["opentex"]("echo", text="ä") == "ä"
    assert "argument 'text' is missing" in space["opentex"]("echo") and "There are: echo" in space["opentex"]("nothing")
    assert space["opentex"]("edit_file") == "Ask first."
    wrong = ask(server, rpc("echo", {"text": "a"}))[1]["error"]["message"]
    assert '"method": "tools/call"' in wrong and '"name": "echo"' in wrong
    assert ask(server, rpc("edit_file"))[1]["error"]["message"] == "Ask first."
    assert ask(server, rpc("initialized"))[1]["result"] == {}
    assert ask(server, rpc("tools/list"), Mcp_Session_Id="old")[0] == 404


def test_the_newest_protocol(server):
    body, headers = modern("server/discover")
    status, said, r = ask(server, body, **headers)
    assert status == 200 and said["result"]["supportedVersions"] == ["2026-07-28"] and r.getheader("Mcp-Session-Id") is None
    body, headers = modern("tools/list")
    result = ask(server, body, **headers)[1]["result"]
    assert result["resultType"] == "complete" and result["ttlMs"] and result["_meta"][META + "serverInfo"]["version"] == "1.2 (3)"
    body, headers = modern("tools/call", {"name": "echo", "arguments": {"text": "a"}}, "echo")
    assert ask(server, body, **headers)[1]["result"]["content"][0]["text"] == "a"
    assert ask(server, body, **{**headers, "Mcp_Name": "fail"})[1]["error"]["code"] == -32020
    body, headers = modern("tools/list", version="2099-01-01")
    status, said, _ = ask(server, body, **headers)
    assert status == 400 and said["error"]["code"] == -32022 and "2026-07-28" in said["error"]["data"]["supported"]
    body, headers = modern("no/such")
    assert ask(server, body, **headers)[0] == 404
    assert [(c.name, c.version) for c in server.clients()] == [("New", "1")]


def test_strangers_are_turned_away(server):
    good = rpc("initialize", {})
    assert ask(server, good, path="/mcp/wrong")[0] == 404 and ask(server, good, path="/")[0] == 404
    assert ask(server, good, Origin="https://evil.example")[0] == 403
    assert ask(server, good, Origin="null")[0] == 403
    assert ask(server, good, Host=f"evil.example:{server.port}")[0] == 403
    assert ask(server, b"{", Content_Type="text/plain")[0] == 415
    assert ask(server, b"{")[1]["error"]["code"] == -32700
    assert ask(server, None, "GET")[0] == 405 and ask(server, None, "GET", path="/mcp/wrong", Accept="*/*")[0] == 404
    assert not server.clients()


def test_who_is_connected(server, monkeypatch):
    begin(server, "One\n<b>")
    begin(server, "Two")
    begin(server, "Two")
    assert {c.name for c in server.clients()} == {"One <b>", "Two"} and len(server.clients()) == 2
    now = time.time()
    monkeypatch.setattr("opentex.core.mcp.time.time", lambda: now + 3600)
    assert server.clients() == []


def test_a_taken_port_is_no_trouble(server):
    other = Server(_tools(), TOKEN, "1", "", port=server.port)
    other.start()
    assert other.port != server.port and begin(other)[1]
    other.stop()
    assert not other.running


# ── in the window ──

pytest.importorskip("PySide6")

from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from opentex.core.project import create_project  # noqa: E402
from opentex.core.settings import Settings  # noqa: E402
from opentex.gui import app as gui  # noqa: E402
from opentex.gui.dialogs import SettingsForm  # noqa: E402


@pytest.fixture
def window(tmp_path, monkeypatch):
    a = QApplication.instance() or QApplication([])
    monkeypatch.setattr("opentex.core.mcp.PORT", 0)
    p = create_project(tmp_path, "Paper")
    (p.root / "main.tex").write_text("\\documentclass{article}\n\\begin{document}\n\\section{Än 𝔸}\nHello world\n\\end{document}\n", encoding="utf-8")
    w = gui.MainWindow(Settings(projects_dir=str(tmp_path), auto_compile=False), a)
    w.offer_tex = lambda *_: None
    w.show()
    w.open_project(str(p.root))
    yield w
    w.close()


def talk(w, do):
    """`do(call)` in a thread, as a program would, while the window goes on."""
    server, got = w.mcp.server, {}

    def run():
        try:
            session = begin(server)[1]
            call = lambda n, **a: ask(server, rpc("tools/call", {"name": n, "arguments": a}), Mcp_Session_Id=session)[1]["result"]  # noqa: E731
            got["it"] = do(lambda n, **a: (lambda r: (r["content"][0]["text"], r["isError"]))(call(n, **a)))
        except BaseException as e:  # noqa: BLE001
            got["error"] = e

    t = threading.Thread(target=run)
    t.start()
    until = time.time() + 60
    while t.is_alive() and time.time() < until:
        QTest.qWait(10)
    if "error" in got:
        raise got["error"]
    return got["it"]


def test_programs_read_the_project(window):
    w = window
    assert w.mcp.server is None
    w.settings.mcp_server = True
    w.mcp.follow()
    assert w.mcp.server.address.endswith(w.settings.mcp_token) and len(w.settings.mcp_token) >= 16
    w.ws.open_file("main.tex")
    outside = w.ws.project.root.parent / "secret.tex"
    outside.write_text("private")

    def do(call):
        assert "main document: main.tex" in call("project_info")[0]
        assert "you may change files: no. " in call("project_info")[0] and "pdfLaTeX: UTF-8" in call("project_info")[0]
        assert "Settings → AI" in call("write_file", path="main.tex", text="x")[0]
        assert "main.tex" in call("list_files")[0].split("\n")
        assert call("read_file", path="main.tex", start=3, end=4)[0] == "3\t\\section{Än 𝔸}\n4\tHello world"
        assert call("search", text="hello")[0] == "main.tex:4: Hello world"
        assert "(line 3)" in call("outline")[0]
        assert call("selection")[0].startswith("file: main.tex")
        for bad in ("../secret.tex", str(outside), ".opentex/project.json", "none.tex", "/etc/passwd"):
            assert call("read_file", path=bad)[1]
        return call("edit_file")[1] and "edit_file" not in w.mcp.server.tools

    assert talk(w, do)  # changing needs a permission of its own


def test_programs_change_the_project_only_if_they_may(window):
    w = window
    w.settings.mcp_server = w.settings.mcp_writes = True
    w.mcp.follow()
    root = w.ws.project.root

    def do(call):
        assert not call("edit_file", path="main.tex", old_text="𝔸}\nHello", new_text="B}\nGood morning,")[1]
        assert call("edit_file", path="main.tex", old_text="e", new_text="x")[1]
        assert not call("create_file", path="parts/one.tex", text="One\n")[1]
        for bad in ("main.tex", "../x.tex", "latexmkrc", ".opentex/x.tex", "a.png"):
            assert call("create_file", path=bad, text="x")[1]

    talk(w, do)
    assert "Än B}\nGood morning, world" in (root / "main.tex").read_text(encoding="utf-8")
    assert (root / "parts/one.tex").read_text() == "One\n"
    assert w.ws._distrusted
    ed = w.ws.open_file("main.tex")
    ed.undo()
    assert "Hello world" in ed.text()


def test_programs_write_a_whole_document(window):
    w = window
    w.settings.mcp_server = w.settings.mcp_writes = True
    w.mcp.follow()
    new = "\\documentclass{article}\n\\begin{document}\nAll new\n\\end{document}\n"

    def do(call):
        assert "you may change files: yes" in call("project_info")[0]
        assert call("write_file", path="main.tex", text=new) == ("Wrote main.tex, and saved it. The user can undo it.", False)
        assert call("write_file", path="parts/two.tex", text="Two\n")[0] == "Made parts/two.tex."
        assert call("write_file", path="../x.tex", text="x")[1] and call("set_engine", engine="rm")[1]
        assert "any Unicode" in call("set_engine", engine="xelatex")[0]

    talk(w, do)
    assert (w.ws.project.root / "main.tex").read_text() == new and w.ws.project.meta.engine == "xelatex"
    ed = w.ws.open_file("main.tex")
    ed.undo()
    assert "Hello world" in ed.text()


def test_the_title_for_the_dock(monkeypatch):
    monkeypatch.setattr("sys.platform", "linux")
    assert gui.title_of("Paper", False) == "OpenTeX (Paper)" and gui.title_of("Paper", True) == "OpenTeX (Paper*)"
    monkeypatch.setattr("sys.platform", "darwin")
    assert gui.title_of("Paper", False) == "Paper — OpenTeX"


def test_the_settings_show_the_address_and_who_is_there(window):
    form = SettingsForm(window.settings, [], window)
    assert form.mcp_state.isHidden() and form.mcp_writes.isHidden()
    form.mcp_on.box.setChecked(True)
    address = window.mcp.server.address
    assert address in form.mcp_state.text() and window.colors.accent in form.mcp_state.text() and not form.mcp_state.isHidden()
    talk(window, lambda _call: None)
    QTest.qWait(50)
    assert "Tester 7" in form.mcp_state.text()
    form.mcp_on.box.setChecked(False)
    assert window.mcp.server is None and form.mcp_state.isHidden()
    form.mcp_on.box.setChecked(True)
    assert window.mcp.server.address.rsplit("/", 1)[1] == address.rsplit("/", 1)[1]
    form.deleteLater()
