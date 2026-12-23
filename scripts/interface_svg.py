"""Draw the workspace, with the example article open, as an editable SVG mockup.

    python scripts/interface_svg.py docs/interface.svg [screenshot.png]

Positions, colours and text come from the running window; everything is written
as named Inkscape layers with live text, vector icons and a vector PDF page.
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_tmp = tempfile.TemporaryDirectory()
os.environ["HOME"] = os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_DATA_HOME"] = _tmp.name

import pymupdf  # noqa: E402
from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QFontInfo, QFontMetricsF  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from opentex.core.palettes import mix  # noqa: E402
from opentex.core.project import create_project  # noqa: E402
from opentex.core.settings import Settings  # noqa: E402
from opentex.gui.app import MainWindow  # noqa: E402

UI = "Inter, 'SF Pro Text', 'Noto Sans', 'Helvetica Neue', sans-serif"
MONO = "'DejaVu Sans Mono', Menlo, monospace"
ICONS = ROOT / "src" / "opentex" / "data" / "icons"


def n(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def rect(x, y, w, h, fill, rx=0, stroke=None, id_=None) -> str:
    extra = f' rx="{n(rx)}"' if rx else ""
    extra += f' stroke="{stroke}"' if stroke else ""
    extra += f' id="{id_}"' if id_ else ""
    return f'<rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" fill="{fill}"{extra}/>'


def text(x, base, s, size, fill, family=UI, anchor="start", weight=None, italic=False) -> str:
    a = f' text-anchor="{anchor}"' if anchor != "start" else ""
    a += f' font-weight="{weight}"' if weight else ""
    a += ' font-style="italic"' if italic else ""
    return f'<text x="{n(x)}" y="{n(base)}" font-family="{family}" font-size="{n(size)}" fill="{fill}"{a} xml:space="preserve">{escape(s)}</text>'


def icon(name, cx, cy, size, colour) -> str:
    inner = re.search(r"<svg[^>]*>(.*)</svg>", (ICONS / f"{name}.svg").read_text(), re.S).group(1).replace("currentColor", colour)
    k = size / 24
    return (
        f'<g id="icon-{name}-{int(cx)}" transform="translate({n(cx - size / 2)},{n(cy - size / 2)}) scale({n(k)})" fill="none" '
        f'stroke="{colour}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">{inner}</g>'
    )


def layer(name, *parts, clip=None) -> str:
    slug = re.sub(r"\W+", "-", name.lower())
    c = f' clip-path="url(#{clip})"' if clip else ""
    body = "\n".join(p for p in parts if p)
    if c:
        body = f"<g{c}>\n{body}\n</g>"
    return f'<g inkscape:groupmode="layer" inkscape:label="{name}" id="layer-{slug}">\n{body}\n</g>'


def main(out: Path, shot: Path | None) -> None:
    app = QApplication([])
    project = create_project(Path(_tmp.name) / "Projects", "Article", "article")
    win = MainWindow(Settings(projects_dir=str(project.root.parent)), app)
    win.resize(1440, 900)
    win.show()
    win.open_project(str(project.root))
    ws, c = win.workspace, win.colors
    ws.compile()
    while ws.compiling:
        QTest.qWait(100)
    QTest.qWait(600)
    win._update_status_items()
    ws.status_text.setText(re.sub(r"[\d.]+s", "2.4s", ws.last_result.message))
    QTest.qWait(100)
    if shot:
        win.grab().save(str(shot))

    def box(w):
        p = w.mapTo(win, QPoint(0, 0))
        return p.x(), p.y(), w.width(), w.height()

    def px(w) -> float:
        return QFontInfo(w.font()).pixelSize()

    def label(w, colour, weight=None, align=None) -> str:
        """A one-line label's text on its real baseline."""
        x, y, ww, h = box(w)
        fm = QFontMetricsF(w.font())
        base = y + (h - fm.height()) / 2 + fm.ascent()
        centred = align if align is not None else bool(w.alignment() & Qt.AlignHCenter)
        return text(x + ww / 2 if centred else x, base, w.text(), px(w), colour, anchor="middle" if centred else "start", weight=weight)

    W, H = win.width(), win.height()
    layers = [layer("Window background", rect(0, 0, W, H, c.bg, id_="window"))]

    # menu bar
    mb = win.menuBar()
    x, y, w, h = box(mb)
    fm = QFontMetricsF(mb.font())
    parts = [rect(x, y, w, h, c.toolbar)]
    for a in mb.actions():
        g = mb.actionGeometry(a)
        parts.append(
            text(
                x + g.center().x(),
                y + g.center().y() - fm.height() / 2 + fm.ascent(),
                a.text().replace("&", ""),
                px(mb),
                c.text,
                anchor="middle",
            )
        )
    layers.append(layer("Menu bar", *parts))

    # toolbar
    tb = win.toolbar
    x, y, w, h = box(tb)
    parts = [rect(x, y, w, h, c.toolbar), rect(x, y + h - 1, w, 1, c.border)]
    names = {
        win.a_toggle_files: "sidebar-left", win.a_home: "chevron-left", win.a_sync: "sync", win.a_link: "link", win.a_history: "clock",
        win.a_proj: "sliders", win.a_ai: "sparkles", win.a_palette: "command", win.a_settings: "gear",
    }  # fmt: skip
    for a, name in names.items():
        bx, by, bw, bh = box(tb.widgetForAction(a))
        parts.append(icon(name, bx + bw / 2, by + bh / 2, 18, c.text))
    sx, sy, sw, sh = box(tb.widgetForAction(win.tb_sep))
    parts.append(rect(sx + sw / 2, sy + 4, 1, sh - 8, c.border))
    parts += [label(win.title_label, c.text, 600), label(win.subtitle_label, c.muted)]

    def segmented(ctl) -> list[str]:
        sx, sy, sw, sh = box(ctl)
        r = [rect(sx + 0.5, sy + 0.5, sw - 1, sh - 1, c.surface2, 8, c.border)]
        for (name, _tip), b in zip(ctl.items, ctl.buttons, strict=True):
            bx, by, bw, bh = box(b)
            if b.isChecked():
                r.append(rect(bx + 1, by + 1, bw - 2, bh - 2, c.pressed, 6))
            r.append(icon(name, bx + bw / 2, by + bh / 2, 17, c.text if b.isChecked() else c.muted))
        return r

    parts += segmented(win.layout_ctl)
    bx, by, bw, bh = box(win.typeset_btn)
    fm = QFontMetricsF(win.typeset_btn.font())
    parts += [
        rect(bx, by, bw, bh, c.accent, 8, id_="typeset-button"),
        icon("play", bx + 20, by + bh / 2, 14, c.on_accent),
        text(bx + 31, by + bh / 2 - fm.height() / 2 + fm.ascent(), "Typeset", px(win.typeset_btn), c.on_accent, weight=600),
        icon("chevron-down", bx + bw - 7, by + bh / 2, 10, c.on_accent),
    ]
    layers.append(layer("Toolbar", *parts))

    # sidebar
    x, y, w, h = box(ws.left)
    parts = [rect(x, y, w, h, c.sidebar), rect(x + w, y, 1, h, c.border)]
    _, ty, _, _ = box(ws.side_stack)
    parts += [rect(x, ty - 1, w, 1, c.border), *segmented(ws.side_tabs)]
    tree, model = ws.tree, ws.proxy
    fm = QFontMetricsF(tree.font())
    vx, vy, _, _ = box(tree.viewport())
    for i in range(model.rowCount(tree.rootIndex())):
        r = tree.visualRect(model.index(i, 0, tree.rootIndex()))
        parts.append(
            text(
                vx + r.x() + 6,
                vy + r.center().y() - fm.height() / 2 + fm.ascent(),
                model.index(i, 0, tree.rootIndex()).data(),
                px(tree),
                c.text,
            )
        )
    layers.append(layer("Sidebar", *parts))

    # editor
    ed = ws.current_editor()
    bar = ws.tabs.tabBar()
    x, y, w, h = box(ws.center)
    parts = [rect(x, y, w, h, c.bg)]
    tx, tyy, _, _ = box(bar)
    fm = QFontMetricsF(bar.font())
    for i in range(bar.count()):
        r = bar.tabRect(i)
        parts.append(rect(tx + r.x() + 2, tyy + r.y() + 4, r.width() - 4, r.height() - 8, c.surface2, 7))
        parts.append(text(tx + r.x() + 16, tyy + r.center().y() - fm.height() / 2 + fm.ascent(), bar.tabText(i), px(bar), c.text))
        cx, cy, cw, ch = box(bar.tabButton(i, bar.ButtonPosition.RightSide))
        parts.append(icon("close", cx + cw / 2, cy + ch / 2, 12, c.muted))
    layers.append(layer("Editor tabs", *parts))

    ex, ey, ew, eh = box(ed.viewport())
    gx, gy, gw, gh = box(ed.gutter)
    fm = QFontMetricsF(ed.font())
    size = px(ed)
    nums, code, first = [], [], True
    block = ed.firstVisibleBlock()
    while block.isValid():
        geo = ed.blockBoundingGeometry(block).translated(ed.contentOffset())
        if geo.top() > eh:
            break
        lay = block.layout()
        if block == ed.textCursor().block():
            code.append(rect(ex, ey + geo.top(), ew, lay.lineAt(0).height(), c.current_line, id_="current-line"))
        nums.append(
            text(
                gx + gw - 6,
                ey + geo.top() + fm.ascent(),
                str(block.blockNumber() + 1),
                QFontInfo(ed.gutter.font()).pixelSize(),
                c.text if first else c.muted,
                anchor="end",
            )
        )
        first = False
        src = block.text()
        style = [(c.text, False, False)] * len(src)
        for f in lay.formats():
            fc = f.format
            style[f.start : f.start + f.length] = [(fc.foreground().color().name(), fc.fontWeight() > 500, fc.fontItalic())] * f.length
        for li in range(lay.lineCount()):
            line = lay.lineAt(li)
            a, b = line.textStart(), line.textStart() + line.textLength()
            spans, i = [], a
            while i < b:
                j = i
                while j < b and style[j] == style[i]:
                    j += 1
                col, bold, ital = style[i]
                extra = (' font-weight="700"' if bold else "") + (' font-style="italic"' if ital else "")
                spans.append(f'<tspan fill="{col}"{extra}>{escape(src[i:j])}</tspan>')
                i = j
            if src[a:b].strip():
                pos = QPointF(ex + geo.left() + line.x(), ey + geo.top() + line.y() + line.ascent())
                code.append(
                    f'<text x="{n(pos.x())}" y="{n(pos.y())}" font-family="{MONO}" font-size="{n(size)}" xml:space="preserve">{"".join(spans)}</text>'
                )
        block = block.next()

    def scrollbar(area) -> str:
        sb = area.verticalScrollBar()
        if not sb.isVisible():
            return ""
        x, y, w, h = box(sb)
        span = sb.maximum() - sb.minimum() + sb.pageStep()
        return rect(x + 2, y + 2 + (h - 4) * sb.value() / span, 6, max(28, (h - 4) * sb.pageStep() / span), mix(c.bg, c.text, 0.25), 3)

    layers.append(layer("Line numbers", *nums, clip="clip-editor"))
    layers.append(layer("Source code", *code, scrollbar(ed), clip="clip-editor"))

    # PDF
    pdf = ws.pdf
    x, y, w, h = box(pdf)
    vx, vy, vw, vh = box(pdf.scroll.viewport())
    parts = [rect(x, y, w, h, mix(c.bg, "#000000", 0.18)), rect(x - 1, y, 1, h, c.border)]
    doc = pymupdf.open(ws.last_result.pdf)
    for i, pg in enumerate(pdf.pages):
        gx2, gy2, gw2, gh2 = box(pg)
        if gy2 > vy + vh:
            break
        svg = doc[i].get_svg_image(text_as_path=True)
        inner = re.search(r"<svg[^>]*>(.*)</svg>", svg, re.S).group(1)
        inner = re.sub(r'(id="|href="#|url\(#)', rf"\g<1>pdf{i + 1}-", inner)
        parts += [
            rect(gx2, gy2, gw2, gh2, "#ffffff"),
            f'<g id="pdf-page-{i + 1}" transform="translate({gx2},{gy2}) scale({gw2 / doc[i].rect.width:.5f})">{inner}</g>',
        ]
    layers.append(layer("PDF page", *parts, scrollbar(pdf.scroll), clip="clip-pdf"))
    bx, by, bw, bh = box(pdf._bar)
    parts = [rect(bx, by, bw, bh, c.bg), rect(bx, by + bh - 1, bw, 1, c.border), label(pdf.info, c.muted)]
    for name, b in pdf.buttons.items():
        ix, iy, iw, ih = box(b)
        parts.append(icon(name, ix + iw / 2, iy + ih / 2, 17, c.muted))
    layers.append(layer("PDF toolbar", *parts))

    # typeset bar
    x, y, w, h = box(ws.typeset_bar)
    parts = [rect(x, y, w, h, c.toolbar), rect(x, y, w, 1, c.border)]
    dx, dy, dw, dh = box(ws.status_dot)
    parts += [
        icon("circle-fill", dx + 7, dy + dh / 2, 14, c.success),
        label(ws.status_text, c.muted, align=False),
        label(ws.words_label, c.muted, align=False),
    ]
    for b in (ws.b_errors, ws.b_warnings):
        ix, iy, iw, ih = box(b)
        fm = QFontMetricsF(b.font())
        parts.append(icon("warning", ix + iw / 2 - 9, iy + ih / 2, 17, c.faint))
        parts.append(text(ix + iw / 2 + 4, iy + ih / 2 - fm.height() / 2 + fm.ascent(), b.text(), px(b), c.muted))
    ix, iy, iw, ih = box(ws.b_log)
    parts.append(icon("log", ix + iw / 2, iy + ih / 2, 17, c.muted))
    layers.append(layer("Typeset bar", *parts))

    clips = (
        f'<clipPath id="clip-editor"><rect x="{gx}" y="{ey}" width="{ex + ew + 12 - gx}" height="{eh}"/></clipPath>'
        f'<clipPath id="clip-pdf"><rect x="{box(pdf)[0] - 1}" y="{box(pdf)[1]}" width="{pdf.width() + 1}" height="{pdf.height()}"/></clipPath>'
    )
    out.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
        f'width="{W}" height="{H}" viewBox="0 0 {W} {H}">\n<title>OpenTeX: the example article</title>\n<defs>{clips}</defs>\n'
        + "\n".join(layers)
        + "\n</svg>\n",
        encoding="utf-8",
    )
    print(out, out.stat().st_size // 1024, "KB,", len(layers), "layers")
    win.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else None)
