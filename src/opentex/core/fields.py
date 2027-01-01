"""Forms: what somebody fills in, on the screen or with a pen.

Fields that a PDF viewer fills in are hyperref's: \\TextField, \\CheckBox, and \\ChoiceMenu, within a Form. Those for a pen are
drawn: a line, a box to tick, a line to sign on, and a box for each letter, which programs that read handwriting (OCR) need. Typst
has only the latter. What is found here is what this module writes, and hyperref's commands however they are written."""

from __future__ import annotations

import re

from .assets import Asset, Edit, Options, Span, _argument, _optional, _pair
from .latex import mask_latex

FILLED = ("text", "check", "choice")  # in a PDF viewer
DRAWN = ("blank", "tick", "letters", "sign")
COMMANDS = {"text": "TextField", "check": "CheckBox", "choice": "ChoiceMenu"}
FORM = "\\AtBeginDocument{\\begin{Form}}\\AtEndDocument{\\end{Form}}  % around all fields of the form"
GREY = "0.6 0.6 0.6"
KEYS = {"name": "name", "width": "width", "height": "height", "most": "maxlen", "preset": "default", "about": "altname"}  # ours: hyperref's
_LENGTH = r"(?:[\d.]+\s*(?:cm|mm|in|pt|em|ex)|[\d.]*\\(?:linewidth|textwidth))"
_DRAWN = {
    "blank": re.compile(rf"\\underline\s*\{{\s*\\hspace\*?\s*\{{({_LENGTH})\}}\s*\}}"),
    "sign": re.compile(rf"\\parbox\[t\]\{{({_LENGTH})\}}\{{\\hrule\\vspace\{{3pt\}}\\small ([^{{}}]*(?:\{{[^{{}}]*\}}[^{{}}]*)*)\}}"),
    "letters": re.compile(rf"\{{\\fboxsep=0pt((?:\\framebox\[({_LENGTH})\]\{{\\rule\{{0pt\}}\{{{_LENGTH}\}}\}}\\kern-0\.4pt)+)\}}"),
    "tick": re.compile(r"\$\\(?:square|Box)\$|\\makebox\[0pt\]\[l\]\{\$\\square\$\}|\\\(\\square\\\)"),
}  # fmt: skip
_TYPST = {
    "blank": re.compile(r"#box\(width: ([\d.]+(?:cm|mm|in|pt|em|%)), height: 0\.9em, stroke: \(bottom: 0\.5pt\)\)"),
    "sign": re.compile(r"#box\(width: ([\d.]+(?:cm|mm|in|pt|em|%))\)\[#line\(length: 100%, stroke: 0\.5pt\)#v\(-0\.6em\)#text\(0\.85em\)\[([^\[\]]*)\]\]"),
    "letters": re.compile(r"#box\(grid\(columns: \(([\d.]+(?:cm|mm|in|pt|em)),\) \* (\d+), rows: 1\.7em, stroke: 0\.5pt\)\)"),
    "tick": re.compile(r"#box\(width: 0\.8em, height: 0\.8em, stroke: 0\.5pt\)"),
}  # fmt: skip


def envs(dialect: str) -> tuple[str, ...]:
    return DRAWN if dialect == "typst" else (*FILLED, *DRAWN)


def name_of(label: str, taken: set[str] = frozenset()) -> str:  # type: ignore[assignment]
    """A field's own name, which its data go by: of letters and digits only"""
    import unicodedata

    plain = unicodedata.normalize("NFKD", re.sub(r"\\[A-Za-z]+|[{}$]", "", label)).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40] or "field"
    name, n = base, 2
    while name in taken:
        name, n = f"{base}-{n}", n + 1
    return name


def make(env: str, v: dict, dialect: str = "latex") -> str:
    """The source of a field. `v`: label, name, width, height, most, boxes, choices, preset, required, about, count"""
    width, label = str(v.get("width") or ("4cm" if env in ("text", "choice", "blank") else "6cm")), str(v.get("label") or "")
    if dialect == "typst":
        return {
            "blank": f"#box(width: {width}, height: 0.9em, stroke: (bottom: 0.5pt))",
            "sign": f"#box(width: {width})[#line(length: 100%, stroke: 0.5pt)#v(-0.6em)#text(0.85em)[{label}]]",
            "letters": f"#box(grid(columns: (1.5em,) * {int(v.get('count') or 8)}, rows: 1.7em, stroke: 0.5pt))",
            "tick": "#box(width: 0.8em, height: 0.8em, stroke: 0.5pt)",
        }[env]
    if env == "blank":
        return f"\\underline{{\\hspace{{{width}}}}}"
    if env == "sign":
        return f"\\parbox[t]{{{width}}}{{\\hrule\\vspace{{3pt}}\\small {label}}}"
    if env == "tick":
        return "$\\square$"
    if env == "letters":
        return "{\\fboxsep=0pt" + "\\framebox[1.5em]{\\rule{0pt}{2.4ex}}\\kern-0.4pt" * max(1, min(60, int(v.get("count") or 8))) + "}"
    options = [] if env != "choice" else ["combo"]
    options.append(_pair("name", v.get("name") or name_of(label)))
    options.append(_pair("width", "1em" if env == "check" else width))
    for key in ("height", "most", "preset", "about"):
        if v.get(key):
            options += [*(["multiline"] if key == "height" else []), _pair(KEYS[key], str(v[key]))]
    if env == "text" and v.get("boxes") and v.get("most"):
        options.append("comb")
    if env == "check" and v.get("on"):
        options.append("checked")
    if v.get("required"):
        options.append("required")
    options.append(f"bordercolor={{{GREY}}}")
    code = f"\\{COMMANDS[env]}[{','.join(options)}]{{{label}}}"
    return code + (f"{{{','.join(split(v.get('choices') or ''))}}}" if env == "choice" else "")


def split(choices: str) -> list[str]:
    return [c.strip() for c in re.split(r"[,\n;]", choices) if c.strip()]


def find(text: str, dialect: str = "latex") -> list[Asset]:
    out = []

    def add(env: str, start: int, end: int, options=None, values=()) -> None:
        out.append(Asset("field", env, start, end, text.count("\n", 0, start) + 1, Span(start, end), options=options, values=tuple(values)))

    if dialect == "typst":
        from .assets_typst import mask_typst

        shown = mask_typst(text)
        for env, rx in _TYPST.items():
            for m in rx.finditer(shown if env != "sign" else text):
                add(env, *m.span(), None, [Span(*m.span(k)) for k in range(1, (m.re.groups or 0) + 1)])
        return sorted(out, key=lambda a: a.start)
    shown = mask_latex(text)
    for env, command in COMMANDS.items():
        for m in re.finditer(rf"\\{command}(?![A-Za-z])", shown):
            opt, end = _optional(shown, m.end())
            args = []
            for _ in range(2 if env == "choice" else 1):
                arg, end = _argument(shown, end)
                args.append(arg)
            if all(args):
                add(env, m.start(), end, Options(text, opt, m.end()), args)
    for env, rx in _DRAWN.items():
        for m in rx.finditer(shown):
            add(env, *m.span(), None, [Span(*m.span(k)) for k in range(1, (m.re.groups or 0) + 1)])
    return sorted(out, key=lambda a: a.start)


def values(text: str, a: Asset) -> dict:
    """What a field is, in the words of `make`"""
    if a.options is not None:
        o = a.options
        v = {ours: o.get(theirs) for ours, theirs in KEYS.items()}
        v.update(label=a.values[0].of(text).strip(), boxes="comb" in o.own, required="required" in o.own, on="checked" in o.own)
        if a.env == "choice":
            v["choices"] = ", ".join(split(a.values[1].of(text)))
        return v
    first = a.values[0].of(text) if a.values else ""
    if a.env == "letters":
        typst = text[a.start] == "#"
        return {"count": int(a.values[1].of(text)) if typst else first.count("\\framebox")}
    return {"width": first, "label": a.values[1].of(text) if a.env == "sign" else ""} if a.env != "tick" else {}


def title(text: str, a: Asset) -> str:
    v = values(text, a)
    said = re.sub(r"\\[A-Za-z]+\s*|[{}$]", "", v.get("label") or "").strip(" :")
    if said or a.options is not None:
        return said or v.get("name") or ""
    # What is drawn has its name before it, or behind it if it is ticked.
    line = text[text.rfind("\n", 0, a.start) + 1 : a.start]
    if a.env == "tick":
        line = text[a.end :].split("\n", 1)[0]
        line = re.split(r"\$|\\q?quad|#box", line)[0]
    else:
        line = re.split(r"\}\}|\$|\\q?quad|\)", line)[-1]
    return re.sub(r"\\[A-Za-z]+\s*|[{}$~]", " ", line).strip(" :")[-40:]


def change(text: str, a: Asset, key: str, value) -> list[Edit]:
    """One thing about a field"""
    if a.options is None:
        v = {**values(text, a), key: value}
        return [(a.start, a.end, make(a.env, v, "typst" if text[a.start] == "#" else "latex"))]
    if key == "label":
        return [(a.values[0].start, a.values[0].end, str(value).strip())]
    if key == "choices":
        return [(a.values[1].start, a.values[1].end, ",".join(split(str(value))))]
    if key == "height":
        return a.options.change({"height": value or None, "multiline": "true" if value else None})
    if key == "most":
        return a.options.change({"maxlen": str(value) if value else None, **({} if value else {"comb": None})})
    if key in ("boxes", "required", "on"):
        return a.options.change({{"boxes": "comb", "required": "required", "on": "checked"}[key]: "true" if value else None})
    return a.options.change({KEYS[key]: str(value).strip() or None})


def needs(text: str, its: list[Asset]) -> list[str]:
    """Packages, and "form" for what has to stand around the fields"""
    out = []
    if any(a.env in FILLED for a in its):
        out += ["hyperref", "form"]
    if any(a.env == "tick" for a in its):
        out.append("amssymb")
    return out
