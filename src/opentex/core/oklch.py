"""Colours by lightness, chroma, and hue as the eye sees them (OKLCH, Björn Ottosson 2020), in bins to choose from, and
the gradient that goes with an accent. The tablet app's oklch.js has to say the same about tests/oklch.json."""

from __future__ import annotations

import math

from .palettes import hex_to_rgb

LEVELS = tuple(round(0.3 + 0.05 * i, 2) for i in range(13))  # 30 % to 90 %
HUES = tuple(range(0, 360, 15))
CHROMAS = tuple(round(0.04 * i, 2) for i in range(7, 0, -1))  # the strongest above; below them all, gray

ACCENT = "#8b7cf6"  # OpenTeX's own, and its gradient: light corner, dark corner, and the splash's folds
GRADIENT = ("#5cd1f6", "#7146e5", "#240d75")


def _linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _curved(c: float) -> float:
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def _rgb(lum: float, chroma: float, hue: float) -> tuple[float, float, float]:
    """Linear light, below 0 or above 1 where screens cannot show it."""
    a, b = chroma * math.cos(math.radians(hue)), chroma * math.sin(math.radians(hue))
    x = (lum + 0.3963377774 * a + 0.2158037573 * b) ** 3
    y = (lum - 0.1055613458 * a - 0.0638541728 * b) ** 3
    z = (lum - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (
        4.0767416621 * x - 3.3077115913 * y + 0.2309699292 * z,
        -1.2684380046 * x + 2.6097574011 * y - 0.3413193965 * z,
        -0.0041960863 * x - 0.7034186147 * y + 1.7076147010 * z,
    )


def shown(lum: float, chroma: float, hue: float) -> bool:
    """Whether screens can show it."""
    return all(-0.0005 <= c <= 1.0005 for c in _rgb(lum, chroma, hue))


def to_hex(lum: float, chroma: float, hue: float) -> str:
    """The colour, or the strongest that there is of its lightness and hue."""
    if not shown(lum, chroma, hue):
        low, high = 0.0, chroma
        for _ in range(20):
            mid = (low + high) / 2
            low, high = (mid, high) if shown(lum, mid, hue) else (low, mid)
        chroma = low
    return "#" + "".join(f"{math.floor(255 * _curved(min(1.0, max(0.0, c))) + 0.5):02x}" for c in _rgb(lum, chroma, hue))


def from_hex(colour: str) -> tuple[float, float, float]:
    r, g, b = (_linear(c / 255) for c in hex_to_rgb(colour))
    x = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    y = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    z = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    a = 1.9779984951 * x - 2.4285922050 * y + 0.4505937099 * z
    b = 0.0259040371 * x + 0.7827717662 * y - 0.8086757660 * z
    return 0.2104542553 * x + 0.7936177850 * y - 0.0040720468 * z, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360


def nearest(colour: str) -> tuple[int, int, int]:
    """The bin of a colour: its place in LEVELS, in CHROMAS (one more for gray), and in HUES."""
    lum, chroma, hue = from_hex(colour)
    level = min(range(len(LEVELS)), key=lambda i: abs(LEVELS[i] - lum))
    rows = [i for i, c in enumerate(CHROMAS) if shown(LEVELS[level], c, HUES[round(hue / 15) % len(HUES)])]
    row = min([*rows, len(CHROMAS)], key=lambda i: abs((*CHROMAS, 0)[i] - chroma))
    return level, row, round(hue / 15) % len(HUES) if row < len(CHROMAS) else 0


def gradient(accent: str = "") -> tuple[str, str, str]:
    """OpenTeX's gradient for another accent: its colours are as far from each other as in the original."""
    if not accent or accent.lower() == ACCENT:
        return GRADIENT
    (l0, c0, h0), (lum, chroma, hue) = from_hex(ACCENT), from_hex(accent)
    out = []
    # A little lighter or darker with the accent, but never so light that the white letters are lost.
    for of, (least, most) in zip(GRADIENT, ((0.6, 0.86), (0.36, 0.6), (0.16, 0.34))):  # noqa: B905 - Python 3.8
        gl, gc, gh = from_hex(of)
        out.append(to_hex(min(most, max(least, gl + 0.5 * (lum - l0))), gc * chroma / c0, (gh + hue - h0) % 360))
    return tuple(out)
