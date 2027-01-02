"""AI assistant panel: ask about the open file, explain a selection, fix compile errors.

Answers are shown, never applied automatically: copy what you want to keep.
"""

from __future__ import annotations

import html
import re
import threading
import time

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from opentex.ai import client as ai
from opentex.core import dialogue
from opentex.core.i18n import tr
from opentex.core.logparser import Diagnostic
from opentex.core.provenance import Author

from .post import tell

MAX_CONTEXT = 24000


class _Bridge(QObject):
    done = Signal(int, str, bool)  # which conversation, the answer or the error, and which of the two


class AIPanel(QWidget):
    def __init__(self, host, parent=None):
        super().__init__(parent)
        self.host = host  # MainWindow
        self.setObjectName("sidePanel")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.history: list[dict] = []
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(True)
        self.input = QPlainTextEdit()
        self.input.setObjectName("plain")
        self.input.setPlaceholderText(tr("Ask about this document… (Ctrl+Enter to send)"))
        self.input.setMaximumHeight(90)
        self.status = QLabel()
        self.status.setObjectName("muted")
        send = QPushButton(tr("Send"))
        send.setObjectName("primary")
        send.clicked.connect(self.send)
        explain = QPushButton(tr("Explain selection"))
        explain.clicked.connect(self.explain)
        fix = QPushButton(tr("Fix errors"))
        fix.clicked.connect(self.fix_errors)
        clear = QPushButton(tr("Clear"))
        clear.clicked.connect(self.clear)
        row = QHBoxLayout()
        for b in (explain, fix, clear):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(send)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)  # like the command palette, which has the same place
        lay.setSpacing(10)
        lay.addWidget(self.view, 1)
        lay.addWidget(self.status)
        lay.addWidget(self.input)
        lay.addLayout(row)
        self.bridge = _Bridge()
        self.bridge.done.connect(self._done)
        self.busy = False
        self._talk = 0  # counts the conversations: an answer to an earlier one comes too late
        self._topic = ""  # of this one, until it has been written down
        self._render()

    def keyPressEvent(self, ev):  # noqa: N802
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter) and ev.modifiers() & (Qt.ControlModifier | Qt.MetaModifier):
            self.send()
            return
        super().keyPressEvent(ev)

    def _config(self) -> ai.AIConfig:
        s = self.host.settings
        return ai.AIConfig(s.ai_provider, s.ai_base_url, s.ai_model, ai.get_key(s.ai_provider))

    def _context(self) -> str:
        ws = self.host.workspace
        if not ws or not ws.current_editor():
            return ""
        ed = ws.current_editor()
        text = ed.toPlainText()
        if len(text) > MAX_CONTEXT:
            line = ed.current_line()
            lines = text.splitlines()
            lo = max(0, line - 200)
            text = "\n".join(lines[lo : lo + 400])
        return f"Current file `{ws.current_rel()}` (cursor on line {ed.current_line()}):\n```latex\n{text}\n```\n"

    def ask(self, prompt: str, context: str | None = None, topic: str = "") -> None:
        """`context`: what goes with the first question; None is the open file."""
        if not prompt.strip():
            return
        if self.busy:
            self.status.setText(tr("Wait for the answer first, or clear the conversation."))
            return
        content = prompt
        if not any(m["role"] == "user" for m in self.history):
            content = (self._context() if context is None else context) + "\n" + prompt
            self._topic = topic or prompt.strip().split("\n")[0][:80]
        self.history.append({"role": "user", "content": content, "shown": prompt})
        self._render()
        self.busy = True
        self.status.setText(tr("Asking {ai_model}…", ai_model=self.host.settings.ai_model))
        cfg = self._config()
        msgs = [{"role": m["role"], "content": m["content"]} for m in self.history if m["role"] != "error"]
        talk = self._talk

        def work():
            try:
                tell(self.bridge, "done", talk, ai.chat(cfg, msgs), True)
            except Exception as e:  # noqa: BLE001
                tell(self.bridge, "done", talk, str(e), False)

        threading.Thread(target=work, daemon=True).start()

    def _done(self, talk: int, text: str, ok: bool):
        if talk != self._talk:
            return
        self.busy = False
        self.status.setText("" if ok else tr("The request failed; check Settings → AI."))
        if ok:
            self.history.append({"role": "assistant", "content": text, "shown": text})
            self._keep()
            if not self.host.settings.ai_active:
                self.host.activate_ai()
        else:
            self.history.pop()
            self.history.append({"role": "error", "content": text, "shown": text})
        self._render()

    def _keep(self) -> None:
        """Write the last question and its answer into the project."""
        ws, s = self.host.workspace, self.host.settings
        if not ws or not s.ai_dialogue:
            return
        who = (tr("You"), f"{tr('Assistant')} ({s.ai_model})")
        new = dialogue.passage(self.history[-2]["shown"], self.history[-1]["shown"], who, self._topic, time.strftime("%Y-%m-%d %H:%M"))
        try:
            ws.add_to_file(dialogue.FILE, lambda old: dialogue.joined(old, new, tr("Conversations with the AI assistant")), Author(s.ai_model, person="ai"))
            self._topic = ""
        except (OSError, UnicodeError) as e:
            self.status.setText(tr("The conversation could not be saved: {error}", error=e))

    def explain_issue(self, d: Diagnostic) -> None:
        """A new conversation about one entry of the Issues."""
        ws = self.host.workspace
        if self.busy:
            self.status.setText(tr("Wait for the answer first, or clear the conversation."))
            return
        self.clear()
        place = f"{d.file}:{d.line}" if d.file and d.line else (d.file or "")
        context = f"What TeX said:\n```\n{(d.context or d.raw or d.message)[:2000]}\n```\n"
        text = ws.text_around(d.file, d.line) if ws and d.file else ""
        if text:
            context += f"`{d.file}`, with line numbers:\n```latex\n{text}\n```\n"
        question = tr("Explain this message, what causes it, and how to solve it:") + f"\n`{d.message}`" + (f" ({place})" if place else "")
        self.ask(question, context, f"{d.message[:80]} ({place})" if place else d.message[:80])

    def send(self):
        q = self.input.toPlainText().strip()
        if q:
            self.input.clear()
            self.ask(q)

    def explain(self):
        ws = self.host.workspace
        ed = ws.current_editor() if ws else None
        sel = ed.textCursor().selectedText().replace("\u2029", "\n") if ed else ""
        if not sel:
            self.status.setText(tr("Select some LaTeX first."))
            return
        self.ask(tr("Explain what this LaTeX does, briefly:\n```latex\n{sel}\n```", sel=sel))

    def fix_errors(self):
        ws = self.host.workspace
        res = ws.last_result if ws else None
        if not res or not res.errors:
            self.status.setText(tr("No compile errors to fix. Compile first."))
            return
        errs = "\n".join(f"- {d.file}:{d.line}: {d.message}\n{(d.context or '')[:400]}" for d in res.errors[:10])
        self.ask(
            tr(
                "The document fails to compile with these errors:\n{errs}\nExplain the cause of each and give the corrected LaTeX.",
                errs=errs,
            )
        )

    def clear(self):
        self.history = []
        self._talk += 1
        self.busy = False
        self.status.setText("")
        self._render()

    def _render(self):
        if not self.history:
            self.view.setHtml(
                tr(
                    "<p>Ask questions about the open file, explain a selection, or get help with compile "
                    "errors. Configure a provider in Settings → AI: a local model through Ollama works without a key.</p>"
                    "<p>Nothing is sent until you ask.</p>"
                )
            )
            return
        parts = []
        for m in self.history:
            who = {"user": tr("You"), "assistant": tr("Assistant"), "error": tr("Error")}[m["role"]]
            body = html.escape(m["shown"])
            body = re.sub(
                r"```(?:\w+)?\n(.*?)```",
                lambda mm: f"<pre style='background:rgba(127,127,127,.15);padding:6px'>{mm.group(1)}</pre>",
                body,
                flags=re.S,
            )
            body = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", body).replace("\n", "<br>")
            parts.append(f"<p><b>{who}</b><br>{body}</p>")
        self.view.setHtml("".join(parts))
        self.view.verticalScrollBar().setValue(self.view.verticalScrollBar().maximum())
