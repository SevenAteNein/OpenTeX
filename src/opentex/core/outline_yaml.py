"""A document as YAML: what it is called, and its parts in order. Made from Pandoc's own description of it."""

from __future__ import annotations

import json
import re

_AROUND = {"Emph": "*", "Strong": "**", "Strikeout": "~~", "Superscript": "^", "Subscript": "~", "Underline": "", "SmallCaps": ""}
_PLAIN = re.compile(r"[^\W\d_](?:[\w ().,;/-]*[\w).])?")
_WORDS = {"y", "n", "yes", "no", "on", "off", "true", "false", "null", "none"}


def inline(parts: list) -> str:
    """Text with the marks that Markdown has for it, and formulas in TeX."""
    out = []
    for x in parts:
        kind, c = x["t"], x.get("c")
        if kind == "Str":
            out.append(c)
        elif kind in ("Space", "SoftBreak"):
            out.append(" ")
        elif kind == "LineBreak":
            out.append("\n")
        elif kind in _AROUND:
            out.append(_AROUND[kind] + inline(c) + _AROUND[kind])
        elif kind == "Quoted":
            out.append(("‘{}’" if c[0]["t"] == "SingleQuote" else "“{}”").format(inline(c[1])))
        elif kind == "Math":
            out.append(f"$${c[1].strip()}$$" if c[0]["t"] == "DisplayMath" else f"${c[1].strip()}$")
        elif kind == "Code":
            out.append(f"`{c[1]}`")
        elif kind == "Link":
            text, to = inline(c[1]), c[2][0]
            out.append(text if to.startswith("#") else to if text == to else f"[{text}]({to})")
        elif kind == "Image":
            out.append(f"![{inline(c[1])}]({c[2][0]})")
        elif kind == "Note":
            out.append(f" ({_text(c)})")
        elif kind in ("Cite", "Span"):
            out.append(inline(c[1]))
    return "".join(out)


def _text(parts: list) -> str:
    """Blocks as one text: in cells, notes, and captions."""
    return "\n".join(t for t in (_words(b) for b in parts) if t)


def _words(b: dict) -> str:
    kind, c = b["t"], b.get("c")
    if kind in ("Plain", "Para"):
        return inline(c).strip()
    if kind == "Header":
        return inline(c[2])
    if kind in ("BulletList", "OrderedList"):
        return "\n".join("- " + _text(item) for item in (c if kind == "BulletList" else c[1]))
    if kind == "Div":
        return _text(c[1])
    return _text(c) if kind == "BlockQuote" else c[1] if kind == "CodeBlock" else ""


def _items(entries: list) -> list:
    return [(_words(e[0]) if len(e) == 1 and e[0]["t"] in ("Plain", "Para") else blocks(e)) for e in entries]


def _picture(parts: list) -> str | None:
    return next((x["c"][2][0] for x in _walk(parts) if x.get("t") == "Image"), None)


def _walk(x):
    if isinstance(x, dict):
        yield x
        yield from _walk(x.get("c"))
    elif isinstance(x, list):
        for y in x:
            yield from _walk(y)


def blocks(parts: list) -> list:
    out: list = []
    for b in parts:
        kind, c = b["t"], b.get("c")
        if kind in ("Plain", "Para"):
            maths = [x for x in c if x["t"] not in ("Space", "SoftBreak")]
            if maths and all(x["t"] == "Math" for x in maths):
                out += [{"formula": x["c"][1].strip()} for x in maths]
            elif text := inline(c).strip():
                out.append({"text": text})
        elif kind == "Header":
            out.append({"heading": inline(c[2]).strip(), "level": c[0], **({"id": c[1][0]} if c[1][0] else {})})
        elif kind == "CodeBlock":
            out.append({"code": c[1], **({"language": c[0][1][0]} if c[0][1] else {})})
        elif kind == "BlockQuote":
            out.append({"quote": blocks(c)})
        elif kind == "BulletList":
            out.append({"list": _items(c)})
        elif kind == "OrderedList":
            out.append({"numbered list": _items(c[1])})
        elif kind == "DefinitionList":
            out.append({"definitions": [{"term": inline(t), "meaning": "\n".join(_text(d) for d in ds)} for t, ds in c]})
        elif kind == "LineBlock":
            out.append({"text": "\n".join(inline(line) for line in c)})
        elif kind == "Figure":
            out.append(_without_nothing({"figure": _picture(c[2]) or "", "caption": _text(c[1][1]), "id": c[0][0]}))
        elif kind == "Table":
            head = [[_text(cell[4]) for cell in row[1]] for row in c[3][1]]
            rows = [[_text(cell[4]) for cell in row[1]] for body in c[4] for row in (*body[2], *body[3])]
            rows += [[_text(cell[4]) for cell in row[1]] for row in c[5][1]]
            columns = {"columns": head[0]} if len(head) == 1 else {"head": head}
            out.append({"table": _without_nothing({"caption": _text(c[1][1]), "id": c[0][0], **columns, "rows": rows})})
        elif kind == "Div":
            inside = blocks(c[1])
            out += [{"references": [i.get("text", "") for i in inside]}] if c[0][0] == "refs" else inside
    return out


def _without_nothing(d: dict) -> dict:
    return {k: v for k, v in d.items() if v}


def _meta(value):
    kind, c = value["t"], value.get("c")
    if kind == "MetaMap":
        return {k: _meta(v) for k, v in c.items()}
    if kind == "MetaList":
        return [_meta(v) for v in c]
    return inline(c).strip() if kind == "MetaInlines" else _text(c) if kind == "MetaBlocks" else c


def _scalar(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    return v if _PLAIN.fullmatch(v) and v.lower() not in _WORDS else json.dumps(v, ensure_ascii=False)


def _write(v, depth: int) -> list[str]:
    pad = "  " * depth
    lines: list[str] = []
    if isinstance(v, dict):
        for k, x in v.items():
            if isinstance(x, (dict, list)):
                lines += [f"{pad}{_scalar(k)}:" + ("" if x else " []"), *_write(x, depth + 1)]
            elif isinstance(x, str) and "\n" in x and not re.search(r"^\s|[^\S\n]$|[\x00-\x08\x0b-\x1f\x7f\x85\u2028\u2029]", x):
                lines += [f"{pad}{_scalar(k)}: |-", *(f"{pad}  {line}" if line else "" for line in x.split("\n"))]
            else:
                lines.append(f"{pad}{_scalar(k)}: {_scalar(x)}")
    else:
        for x in v:
            if isinstance(x, (dict, list)) and x:
                first, *rest = _write(x, depth + 1)
                lines += [f"{pad}- {first.lstrip()}", *rest]
            else:
                lines.append(f"{pad}- {_scalar(x) if not isinstance(x, (dict, list)) else '[]'}")
    return lines


def as_yaml(description: str) -> str:
    """`description` is Pandoc's JSON."""
    ast = json.loads(description)
    about = {k: _meta(v) for k, v in ast["meta"].items() if k not in ("reference-section-title", "bibliography")}
    known = ("title", "subtitle", "author", "date", "abstract", "keywords")
    doc = {k: about.pop(k) for k in known if about.get(k)}
    doc.update({k: v for k, v in about.items() if v})
    return "\n".join(_write({**doc, "content": blocks(ast["blocks"])}, 0)) + "\n"
