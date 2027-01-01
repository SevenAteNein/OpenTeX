"""The Asset wizard without a window: one question about a source, or one change to it, as plain data. The tablet app asks
here (mobile/web/src/assets-panel.js), so that figures and tables are read and written by the same code everywhere.

A new figure or table is a source of its own until it is put into the document: it is changed in the same way."""

from __future__ import annotations

import re

from . import assets, fields

SIDES = ("left", "center", "right")


def start(kind: str, dialect: str, files: list[str] | None = None) -> str:
    """The source of a new one, to go on with"""
    d = assets.of(dialect)
    if kind == "table":
        return d.table(assets.new_grid(3, 3), d.PLACES[0], "htbp" if dialect == "latex" else "")
    if not files:
        return ""
    wide = "80%" if dialect == "typst" else "0.8\\linewidth"
    return d.figure(files, d.PLACES[0], "htbp" if dialect == "latex" else "", wide if len(files) == 1 else "")


def room(text: str, dialect: str, caret: int, in_line: bool) -> int:
    return assets.room(assets.of(dialect).find_assets(text), text, caret, in_line)


def field(env: str, values: dict, dialect: str) -> str:
    """The source of a new field"""
    return fields.make(env, values, dialect)


def desk(q: dict) -> dict:
    """q: text, dialect, kind, n (which of all, or None), path (to a table within it), which (of its pictures), and for a
    change `do`: [what, …]. → text, n, items, packages, imports, and what there is to show of the chosen one"""
    d, text = assets.of(q["dialect"]), q["text"]
    all_ = d.find_assets(text)
    n = q.get("n")
    if n is None and q.get("caret") is not None:
        n = next((i for i, a in enumerate(all_) if a.start <= q["caret"] <= a.end), None)
    path = [tuple(p) for p in q.get("path") or []]
    said = ""
    if q.get("do"):
        what, *args = q["do"]
        if what == "letter":
            edits = d.lettrine_at(text, args[0])
            if edits:
                text = assets.apply(text, edits)
                all_ = d.find_assets(text)
                n = next(i for i, a in enumerate(all_) if a.start == edits[0][0])
            else:
                said = "The paragraph at the cursor does not begin with a word."
        elif n is not None and n < len(all_):
            edits = _change(d, text, all_[n], path, q.get("which") or 0, what, args)
            text = assets.apply(text, edits or [])
            all_ = d.find_assets(text)
            if what == "remove":
                n = None
    if n is not None and n >= len(all_):
        n = None
    a = all_[n] if n is not None else None
    kind = a.kind if a else q.get("kind")
    out = {
        "text": text,
        "n": n,
        "kind": kind,
        "said": said,
        "items": [_item(d, text, i, x) for i, x in enumerate(all_) if x.kind == kind],
        "packages": d.packages(text[a.start : a.end]) if a else [],
        "places": list(d.PLACES),
        "spread": d.SPREAD,
    }
    out["imports"] = [d.loads(p) for p in out["packages"]] if q["dialect"] == "typst" else []
    if a:
        out.update(at=[a.start, a.end], shown=_shown(d, text, a, path, q.get("which") or 0))
    return out


def _item(d, text: str, n: int, a: assets.Asset) -> dict:
    return {"n": n, "title": a.title(text), "line": a.line, "code": text[a.start : a.end] if a.kind == "ornament" else "", "within": [list(map(list, p)) for p in d.nested(text, a)] if a.kind == "table" else []}


def _of(span, text: str) -> str:
    return span.of(text) if span else ""


def _shown(d, text: str, a: assets.Asset, path: list, which: int) -> dict:
    if a.kind == "field":
        return {"env": a.env, "values": fields.values(text, a)}
    if a.kind == "ornament":
        o = a.options
        keys = ("lines", "height", "lhang", "loversize", "lraise", "findent", "nindent", "width")
        return {"env": a.env, "file": _of(a.values[0], text) if a.env == "svg" else "", "options": {k: o.get(k) for k in keys} if o else {}}
    out = {
        "env": a.env,
        "place": d.position(text, a),
        "where": d.where(text, a),
        "side": d.alignment(text, a) or "left",
        "caption": _of(a.caption, text),
        "label": _of(a.label, text),
    }
    if a.kind == "figure":
        img = a.images[min(which, len(a.images) - 1)] if a.images else None
        part = img.part if img else None
        wide = a.wrap[1].of(text) if a.wrap else part.wrap[1].of(text) if part and part.wrap else img.options.get("width") if img else ""
        trim = img.options.get("trim").split() if img else []
        out.update(
            images=[i.file.of(text).strip() for i in a.images],
            width=wide,
            each=d.each(a),
            own=_of(part.caption, text) if part else "",
            alt=img.options.get("alt") if img else "",
            angle=img.options.get("angle") if img else "",
            trim=trim if len(trim) == 4 else ["", "", "", ""],
        )
        return out
    inner = d.within(text, a, path)
    g = d.read_grid(text, inner) if inner else None
    out["path"] = [list(p) for p in path] if inner and inner is not a else []
    if g:
        out["columns"] = [c.kind[:1] for c in g.columns]
        out["style"] = g.style()
        out["rows"] = [[{"text": "" if c.table else c.text, "span": c.span, "table": bool(c.table)} for c in row] for row in g.rows]
    return out


def _change(d, text: str, a: assets.Asset, path: list, which: int, what: str, args: list) -> list:
    if what == "remove":
        return d.remove(text, a)
    if what == "caption":
        return d.set_caption(text, a, args[0])
    if what == "label":
        return d.set_label(text, a, args[0])
    if what == "side":
        return d.set_alignment(text, a, args[0])
    if what == "place":
        return d.set_position(text, a, args[0], re.sub(r"[^htbpH!]", "", args[1]))
    if a.kind == "field":
        return fields.change(text, a, args[0], args[1]) if what == "field" else []
    if what == "code":  # another ornament
        if a.env == "svg":
            return [(a.values[0].start, a.values[0].end, args[0])]
        number = re.search(r"\\pgfornament(?:\[[^\]]*\])?\{(\d+)\}", args[0])
        if a.env == "pgfornament" and number:
            return [(a.values[0].start, a.values[0].end, number[1])]
        return [(a.start, a.end, args[0])]
    if a.kind == "ornament":
        return a.options.change({args[0]: args[1] or None}) if what == "option" and a.options else []
    if a.kind == "figure":
        if what == "beside":
            return d.add_beside(text, a, args[0])
        if what == "each":
            return d.set_each(text, a, bool(args[0]))
        if not a.images:
            return []
        img = a.images[min(which, len(a.images) - 1)]
        if what == "file":
            return d.set_file(a, a.images.index(img), args[0])
        if what == "own":
            return d.set_caption(text, img.part, args[0]) if img.part else []
        if what == "width":
            holder = a if a.wrap else img.part if img.part and img.part.wrap else None
            return d.set_wrap_width(text, holder, args[0]) if holder else img.options.change({"width": args[0] or None})
        if what == "trim":
            some = any(s not in ("", "0") for s in args[0])
            return img.options.change({"trim": " ".join(s or "0" for s in args[0]) if some else None, "clip": "true" if some else None})
        return img.options.change({args[0]: args[1] or None}) if what == "option" else []
    t = d.within(text, a, path) or a
    g = d.read_grid(text, t)
    if not g:
        return []
    r, c = args[0], args[1]
    n, _ = assets._which(g.rows[r], c) if r < len(g.rows) else (0, 0)
    if what == "cell":
        if n < len(g.rows[r]) and g.rows[r][n].at:
            return d.set_cell(g, r, n, args[2]) or []
        while len(g.rows[r]) <= n:
            g.rows[r].append(assets.Cell(""))
        g.rows[r][n].text = args[2]
    elif what == "put":
        return d.put_table(text, t, r, n) if n < len(g.rows[r]) else []
    elif what == "flat":
        return d.dissolve(text, t, r, n)
    elif what == "paste":
        rows = assets.from_spreadsheet(args[2]) or []
        while rows and len(g.rows) < r + len(rows):
            d.add_row(g, len(g.rows))
        while rows and len(g.columns) < c + len(rows[0]):
            d.add_column(g, len(g.columns))
        for y, row in enumerate(rows, r):
            for x, words in enumerate(row, c):
                k, _ = assets._which(g.rows[y], x)
                while len(g.rows[y]) <= k:
                    g.rows[y].append(assets.Cell(""))
                g.rows[y][k].text = words
    elif what == "grid":
        _grid(d, g, args[2], r, c)
    return d.write_grid(text, t, g)


def _grid(d, g: assets.Grid, what: str, r: int, c: int) -> None:
    if what in ("row-", "row+"):
        d.add_row(g, r + (what == "row+"))
    elif what == "row":
        assets.drop_row(g, r)
    elif what in ("col-", "col+"):
        d.add_column(g, c + (what == "col+"))
    elif what == "col":
        assets.drop_column(g, c)
    elif what in ("l", "c", "r"):
        g.columns[c].kind = what
    elif what in assets.RULES:
        d.set_style(g, what)
    elif what == "merge":  # with the cell to the right
        n, begins = assets._which(g.rows[r], c)
        wide = g.rows[r][n].span if n < len(g.rows[r]) else 1
        if begins + wide < len(g.columns):
            assets.merge(g, r, begins, begins + wide)
    elif what == "split":
        assets.split(g, r, c)
