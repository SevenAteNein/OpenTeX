"""Render data/icon.svg to the icon files PyInstaller needs (run before building).

python packaging/make_icons.py   ->  packaging/build/icon.ico, icon.icns, icon.png
"""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "packaging" / "build"


def render(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(str(ROOT / "src" / "opentex" / "data" / "icon.svg")).render(p)
    p.end()
    return img


def main() -> None:
    app = QGuiApplication([])  # noqa: F841 - Qt's image plugins need an application
    OUT.mkdir(parents=True, exist_ok=True)
    render(1024).save(str(OUT / "icon.icns"), "ICNS")
    render(256).save(str(OUT / "icon.ico"), "ICO")
    render(512).save(str(OUT / "icon.png"), "PNG")
    for f in ("icon.icns", "icon.ico", "icon.png"):
        print(OUT / f, (OUT / f).stat().st_size)


if __name__ == "__main__":
    main()
