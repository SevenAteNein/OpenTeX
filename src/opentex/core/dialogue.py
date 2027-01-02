"""What was talked about with the AI assistant, as a Markdown file in the project."""

from __future__ import annotations

import re

FILE = "chatbot-dialogue.md"


def _quoted(text: str) -> str:
    """A question as a quotation, so that it can be told from the answer."""
    return "\n".join(f"> {line}".rstrip() for line in text.strip().split("\n"))


def passage(question: str, answer: str, who: tuple[str, str], topic: str = "", when: str = "") -> str:
    """One question and its answer. `who`: the names of the two; `topic`: of a conversation that begins with it."""
    heading = f"## {re.sub(chr(92) + 's+', ' ', topic).strip()}\n\n{when}\n\n" if topic else ""
    fences = len(re.findall(r"^[^\S\n]*```", answer, re.M)) % 2  # an answer that was cut off must not swallow the next ones
    end = "\n```" if fences else ""
    return f"{heading}**{who[0]}**\n\n{_quoted(question)}\n\n**{who[1]}**\n\n{answer.strip()}{end}\n"


def joined(before: str, new: str, title: str) -> str:
    """The whole file, after `new`."""
    return (before.rstrip() if before.strip() else f"# {title}") + "\n\n" + new
