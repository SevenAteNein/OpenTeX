"""The tablets' icons from the app's: they round (or cut) it themselves, so it has to fill its square.

`QT_QPA_PLATFORM=offscreen python mobile/make_icons.py`"""

from pathlib import Path

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

here = Path(__file__).resolve().parent
app = QGuiApplication([])
svg = (here.parent / "src/opentex/data/icon.svg").read_text(encoding="utf-8")
assert 'rx="56"' in svg
picture = QSvgRenderer(svg.replace('rx="56"', 'rx="0"').encode())
picture.setViewBox(QRectF(8, 8, 240, 240))


def draw(to: Path, size: int, inner: float = 1.0) -> None:
    to.parent.mkdir(parents=True, exist_ok=True)
    image = QImage(size, size, QImage.Format_RGB32)
    image.fill(QColor("#6f6fe8"))
    p = QPainter(image)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    gap = size * (1 - inner) / 2
    picture.render(p, QRectF(gap, gap, size * inner, size * inner))
    p.end()
    image.save(str(to))


draw(here / "ios/OpenTeX/Assets.xcassets/AppIcon.appiconset/icon.png", 1024)
draw(here / "android/app/src/main/res/mipmap-xxxhdpi/icon.png", 192)
