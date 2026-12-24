"""How the issues tab shows that TeX failed to launch (core/notstarted.py)."""

from __future__ import annotations

import html
import re

from .theme import mono_family


def _marked(text: str) -> str:
    """`Commands` in the source font, *menus* in italics."""
    parts = html.escape(text, quote=False).split("`")
    for i, part in enumerate(parts):
        if i % 2:
            parts[i] = f"<span style=\"font-family:'{mono_family()}'\">{part}</span>"
        else:
            parts[i] = re.sub(r"\*([^*\n]+)\*", r"<i>\1</i>", part)
    return "".join(parts).replace("\n", "<br>")


def launch_report(message: str, label: str) -> str:
    title, *body, last = message.split("\n\n")
    row = "<p style='margin: 0 0 12px 0'{}>{}</p>"
    return "".join(
        [
            row.format("", label),
            f"<p align='center' style='margin: 14px 0 14px 0; font-weight:600'>{_marked(title)}</p>",
            *(row.format("", _marked(p)) for p in body),
            row.format(" align='right'", _marked(last)),
        ]
    )
