"""SyncTeX parser with forward (source → PDF) and inverse (PDF → source) search.

Pure Python, so it works with every compile backend and needs no `synctex`
binary. Coordinates are PDF points (1/72 in) with the origin at the TOP-LEFT
of the page and y growing downwards.

File format (SyncTeX v1, as written by pdfTeX/XeTeX/LuaTeX/Tectonic)::

    SyncTeX Version:1
    Input:<tag>:<path>
    Magnification:<int>      (1000 = 1.0)
    Unit:<int>               (scaled points per unit)
    X Offset:<int>  Y Offset:<int>
    Content:
    {<page> … }<page>
    [<tag>,<line>:<h>,<v>:<W>,<H>,<D>   vbox … ]
    (<tag>,<line>:<h>,<v>:<W>,<H>,<D>   hbox … )
    v/h/r<tag>,<line>:<h>,<v>:<W>,<H>,<D>   void vbox / void hbox / rule
    k<tag>,<line>:<h>,<v>:<W>    kern
    g/$/x<tag>,<line>:<h>,<v>    glue / math / current point

Ported from TexIt's `packages/core/src/synctex.ts`.
"""

from __future__ import annotations

import gzip
import re
from dataclasses import dataclass, field
from pathlib import Path

from .paths import normalize_path

SP_PER_BP = 65781.76


@dataclass
class SyncTexBox:
    page: int
    x: float
    y: float  # top of the box
    width: float
    height: float  # height + depth
    file: str
    line: int
    kind: str = "hbox"
    baseline: float = 0.0
    parent: int = -1
    tag: int = -1


@dataclass
class SyncTexRecord:
    kind: str  # kern | glue | math | current
    x: float
    y: float  # baseline
    width: float
    tag: int
    line: int
    parent: int


@dataclass
class SyncTexData:
    inputs: dict[int, str] = field(default_factory=dict)
    pages: dict[int, list[SyncTexBox]] = field(default_factory=dict)
    records: dict[int, list[SyncTexRecord]] = field(default_factory=dict)
    magnification: int = 1000
    unit: int = 1
    x_offset: float = 0.0
    y_offset: float = 0.0


_DIM = re.compile(r"^\s*([+-]?(?:\d+\.?\d*|\.\d+))\s*([a-z]{2})?", re.I)


def _parse_dimension(v: str) -> float:
    m = _DIM.match(v)
    if not m:
        return 0.0
    n = float(m.group(1))
    unit = (m.group(2) or "sp").lower()
    return {
        "pt": n * 65536,
        "bp": n * SP_PER_BP,
        "in": n * 72.27 * 65536,
        "cm": n * 72.27 * 65536 / 2.54,
        "mm": n * 72.27 * 65536 / 25.4,
        "pc": n * 12 * 65536,
        "dd": n * 1238 / 1157 * 65536,
        "cc": n * 12 * 1238 / 1157 * 65536,
    }.get(unit, n)


def _parse_record(line: str) -> list[int] | None:
    """`X<tag>,<line>(,<col>)?:<a>,<b>(:<c>,<d>,<e>)?` → [tag, line, a, b, c, d, e]."""
    out: list[int] = []
    i, n, fld = 1, len(line), 0
    while i < n:
        neg = False
        if line[i] == "-":
            neg = True
            i += 1
        start = i
        while i < n and "0" <= line[i] <= "9":
            i += 1
        if i == start:
            return out if len(out) >= 4 else None
        v = int(line[start:i])
        out.append(-v if neg else v)
        fld += 1
        sep = line[i] if i < n else ""
        if fld == 2 and sep == ",":  # optional column after the line: dropped
            i = line.find(":", i)
            if i == -1:
                return None
            i += 1
            continue
        if sep in (",", ":"):
            i += 1
        else:
            break
    return out if len(out) >= 4 else None


def _enclosing(open_: list[int]) -> int:
    for v in reversed(open_):
        if v >= 0:
            return v
    return -1


_BOX_KIND = {"[": "vbox", "(": "hbox", "v": "void-vbox", "h": "void-hbox", "r": "rule"}
_REC_KIND = {"k": "kern", "g": "glue", "$": "math", "x": "current"}


def parse_synctex(data: bytes | str) -> SyncTexData:
    """Parse gzipped (.synctex.gz) or plain synctex content."""
    if isinstance(data, bytes):
        if data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        text = data.decode("utf-8", errors="replace")
    else:
        text = data

    res = SyncTexData()
    state = "preamble"
    post_mag = 0.0
    post_x: float | None = None
    post_y: float | None = None
    x_off_sp = y_off_sp = 0.0
    raw_pages: list[tuple[int, list, list]] = []
    page = 0
    boxes: list = []
    recs: list = []
    open_: list[int] = []
    form_depth = 0

    for line in text.splitlines():
        if not line:
            continue
        if line.startswith("Input:"):
            c = line.find(":", 6)
            if c > 6:
                try:
                    res.inputs[int(line[6:c])] = line[c + 1 :]
                except ValueError:
                    pass
            continue
        if state != "content":
            key, _, val = line.partition(":")
            if key == "Content":
                state = "content"
            elif key == "Post scriptum":
                state = "postscriptum"
            elif state == "preamble":
                if key == "Magnification":
                    res.magnification = int(val or 0) or 1000
                elif key == "Unit":
                    res.unit = int(val or 0) or 1
                elif key == "X Offset":
                    x_off_sp = _parse_dimension(val)
                elif key == "Y Offset":
                    y_off_sp = _parse_dimension(val)
            elif state == "postscriptum":
                if key == "Magnification":
                    try:
                        post_mag = float(val)
                    except ValueError:
                        post_mag = 0.0
                elif key == "X Offset":
                    post_x = _parse_dimension(val)
                elif key == "Y Offset":
                    post_y = _parse_dimension(val)
            continue

        t = line[0]
        if t == "{":
            try:
                page = int(line[1:])
            except ValueError:
                page = len(raw_pages) + 1
            boxes, recs, open_, form_depth = [], [], [], 0
        elif t == "}":
            if page:
                raw_pages.append((page, boxes, recs))
            page = 0
            open_ = []
        elif t == "<":
            form_depth += 1
        elif t == ">":
            form_depth = max(0, form_depth - 1)
        elif t in _BOX_KIND:
            is_open = t in "[("
            f = _parse_record(line) if page and not form_depth else None
            if not f or len(f) < 7:
                if is_open:
                    open_.append(-1)
                continue
            boxes.append((_BOX_KIND[t], f, _enclosing(open_)))
            if is_open:
                open_.append(len(boxes) - 1)
        elif t in "])":
            if open_:
                open_.pop()
        elif t in _REC_KIND:
            if not page or form_depth:
                continue
            f = _parse_record(line)
            if not f or len(f) < 4:
                continue
            recs.append((_REC_KIND[t], f, _enclosing(open_)))
        elif line.startswith("Postamble"):
            state = "postamble"
    if page and boxes:
        raw_pages.append((page, boxes, recs))

    factor = res.unit / SP_PER_BP
    if post_mag > 0:
        factor *= post_mag
    factor *= res.magnification / 1000
    res.x_offset = (post_x if post_x is not None else x_off_sp) / SP_PER_BP
    res.y_offset = (post_y if post_y is not None else y_off_sp) / SP_PER_BP
    xo, yo = res.x_offset, res.y_offset

    for pg, raw_boxes, raw_recs in raw_pages:
        conv: list[SyncTexBox] = []
        for kind, f, parent in raw_boxes:
            tag, ln, h, v, W, H, D = f[:7]
            x = h * factor + xo
            w = W * factor
            if w < 0:
                x += w
                w = -w
            baseline = v * factor + yo
            hh, dd = H * factor, D * factor
            conv.append(SyncTexBox(pg, x, baseline - hh, w, max(0.0, hh + dd), res.inputs.get(tag, ""), ln, kind, baseline, parent, tag))
        crec = [
            SyncTexRecord(
                kind, f[2] * factor + xo, f[3] * factor + yo, (f[4] * factor) if kind == "kern" and len(f) > 4 else 0.0, f[0], f[1], parent
            )
            for kind, f, parent in raw_recs
        ]
        if pg in res.pages:  # same page shipped twice: append, re-basing parents
            base = len(res.pages[pg])
            for b in conv:
                if b.parent >= 0:
                    b.parent += base
            for r in crec:
                if r.parent >= 0:
                    r.parent += base
            res.pages[pg].extend(conv)
            res.records[pg].extend(crec)
        else:
            res.pages[pg] = conv
            res.records[pg] = crec
    for bxs in res.pages.values():
        for b in bxs:
            if not b.file:
                b.file = res.inputs.get(b.tag, "")
    return res


def load_synctex(path: str | Path) -> SyncTexData:
    return parse_synctex(Path(path).read_bytes())


# ───────────────────────────── search ─────────────────────────────


def _file_matches(recorded: str, file: str) -> bool:
    r = normalize_path(recorded)
    f = normalize_path(file)
    if not r or not f:
        return False
    if r == f or r.endswith("/" + f):
        return True
    f_noext = re.sub(r"\.tex$", "", f, flags=re.I)
    return f_noext != f and (r == f_noext or r.endswith("/" + f_noext))


def _tags_for(data: SyncTexData, file: str) -> set[int]:
    tags = {t for t, p in data.inputs.items() if _file_matches(p, file)}
    if not tags:
        base = normalize_path(file).rsplit("/", 1)[-1]
        base_noext = re.sub(r"\.tex$", "", base, flags=re.I)
        for t, p in data.inputs.items():
            b = normalize_path(p).rsplit("/", 1)[-1]
            if b in (base, base_noext):
                tags.add(t)
    return tags


_LINE_KINDS = ("hbox", "void-hbox", "rule")


def forward(data: SyncTexData, file: str, line: int) -> list[SyncTexBox]:
    """Source → PDF: boxes for `file` (project-relative) at `line`, nearest line as fallback."""
    tags = _tags_for(data, file)
    if not tags:
        return []
    present: set[int] = set()
    for pg, boxes in data.pages.items():
        present.update(b.line for b in boxes if b.tag in tags and b.kind in _LINE_KINDS)
        present.update(r.line for r in data.records.get(pg, []) if r.tag in tags)

    def collect(target: int, allow_vbox: bool) -> list[SyncTexBox]:
        out: list[SyncTexBox] = []
        for pg, boxes in data.pages.items():
            picked: set[int] = set()
            for i, b in enumerate(boxes):
                if b.tag not in tags or b.line != target:
                    continue
                if b.kind in _LINE_KINDS or (allow_vbox and b.kind in ("vbox", "void-vbox")):
                    picked.add(i)
            for r in data.records.get(pg, []):
                if r.tag in tags and r.line == target and r.parent >= 0 and boxes[r.parent].kind == "hbox":
                    picked.add(r.parent)
            for i in list(picked):  # keep the outermost hbox (the visual line)
                p = boxes[i].parent
                while p >= 0:
                    if p in picked and boxes[p].kind == "hbox":
                        picked.discard(i)
                        break
                    p = boxes[p].parent
            out.extend(boxes[i] for i in picked if boxes[i].width > 0 or boxes[i].height > 0)
        return out

    result = collect(line, False) if line in present else []
    if not result and present:
        best = min(present, key=lambda l: (abs(l - line), -l))
        result = collect(best, False)
    if not result:
        result = collect(line, True)
    result.sort(key=lambda b: (b.page, b.y, b.x))
    return result


def inverse(data: SyncTexData, page: int, x: float, y: float) -> tuple[str, int] | None:
    """PDF → source. Returns the recorded file path (map with resolve_project_path) and line."""
    boxes = data.pages.get(page)
    if not boxes:
        return None
    recs = data.records.get(page, [])
    tol = 0.5

    def file_of(tag: int, fallback: str) -> str:
        return data.inputs.get(tag, fallback) if tag >= 0 else fallback

    hit, hit_area = -1, float("inf")
    for i, b in enumerate(boxes):
        if b.kind not in ("hbox", "void-hbox"):
            continue
        if x < b.x - tol or x > b.x + b.width + tol or y < b.y - tol or y > b.y + b.height + tol:
            continue
        area = b.width * b.height
        if area < hit_area:
            hit, hit_area = i, area

    if hit >= 0:
        box = boxes[hit]
        best = right = None
        best_left, best_right = float("-inf"), float("inf")
        cands = [(r.x, r.tag, r.line) for r in recs if r.parent == hit]
        cands += [(b.x, b.tag, b.line) for i, b in enumerate(boxes) if b.parent == hit and i != hit]
        for nx, tag, ln in cands:
            if nx <= x + tol:
                if nx > best_left:
                    best_left, best = nx, (tag, ln)
            elif nx < best_right:
                best_right, right = nx, (tag, ln)
        chosen = best or right
        if chosen and chosen[0] >= 0:
            return file_of(chosen[0], box.file), chosen[1]
        return box.file, box.line

    def dist(b: SyncTexBox) -> float:
        dx = b.x - x if x < b.x else (x - b.x - b.width if x > b.x + b.width else 0)
        dy = b.y - y if y < b.y else (y - b.y - b.height if y > b.y + b.height else 0)
        return dx * dx + dy * dy

    best_d = float("inf")
    res = None
    for b in boxes:
        if b.kind in ("vbox", "void-vbox"):
            continue
        d = dist(b)
        if d < best_d:
            best_d, res = d, (b.file, b.line)
    for r in recs:
        d = (r.x - x) ** 2 + (r.y - y) ** 2
        if d < best_d:
            best_d, res = d, (file_of(r.tag, ""), r.line)
    if res is None:
        for b in boxes:
            d = dist(b)
            if d < best_d:
                best_d, res = d, (b.file, b.line)
    return res
