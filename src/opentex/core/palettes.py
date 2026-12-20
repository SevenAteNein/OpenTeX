"""Colour palettes: OpenTeX's own, the desktop's, and Noctalia's community palettes.

A palette has a dark and a light variant, each with the colour roles of
Noctalia's palette format (version 2):

    primary, on_primary, secondary, on_secondary, tertiary, on_tertiary,
    error, on_error, surface, on_surface, surface_container,
    on_surface_variant, outline_variant, hover, on_hover

Sources:

* ``opentex``   – the palettes that ship with OpenTeX (below).
* ``desktop``   – the desktop's current colours: the file Noctalia's
  ``opentex`` user template writes (packaging/noctalia/), or, without
  Noctalia, the system palette Qt reports (built in the GUI layer).
* ``community`` – github.com/noctalia-dev/community-palettes. These are
  downloaded on request and cached in the config folder; they are not part
  of OpenTeX's source, because that repository carries no licence.

Nothing here imports Qt.
"""

from __future__ import annotations

import json
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .paths import config_dir

ROLES = (
    "primary", "on_primary", "secondary", "on_secondary", "tertiary", "on_tertiary",
    "error", "on_error", "surface", "on_surface", "surface_container",
    "on_surface_variant", "outline_variant", "hover", "on_hover",
)  # fmt: skip

REGISTRY_URL = "https://raw.githubusercontent.com/noctalia-dev/community-palettes/main/registry.json"
SOURCE_URL = "https://github.com/noctalia-dev/community-palettes"

# Version-1 keys (the community registry) → version-2 roles.
_V1 = {
    "mPrimary": "primary", "mOnPrimary": "on_primary", "mSecondary": "secondary",
    "mOnSecondary": "on_secondary", "mTertiary": "tertiary", "mOnTertiary": "on_tertiary",
    "mError": "error", "mOnError": "on_error", "mSurface": "surface", "mOnSurface": "on_surface",
    "mSurfaceVariant": "surface_container", "mOnSurfaceVariant": "on_surface_variant",
    "mOutline": "outline_variant", "mHover": "hover", "mOnHover": "on_hover",
}  # fmt: skip


# ───────────────────────────── colour helpers ─────────────────────────────


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_to_hex(r: float, g: float, b: float) -> str:
    return "#{:02x}{:02x}{:02x}".format(*(max(0, min(255, round(x))) for x in (r, g, b)))


def mix(a: str, b: str, t: float) -> str:
    """Blend a → b by t (0 = a, 1 = b)."""
    (r1, g1, b1), (r2, g2, b2) = hex_to_rgb(a), hex_to_rgb(b)
    return rgb_to_hex(r1 + (r2 - r1) * t, g1 + (g2 - g1) * t, b1 + (b2 - b1) * t)


def luminance(h: str) -> float:
    def ch(c: int) -> float:
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = hex_to_rgb(h)
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def is_dark(h: str) -> bool:
    return luminance(h) < 0.18


def readable(fg: str, bg: str, minimum: float = 3.0) -> str:
    """`fg`, pushed towards white or black until it reaches `minimum` contrast on `bg`."""
    target = "#ffffff" if is_dark(bg) else "#000000"
    c = fg
    for i in range(1, 11):
        if contrast(c, bg) >= minimum:
            return c
        c = mix(fg, target, i / 10)
    return c


@dataclass
class Palette:
    name: str
    dark: dict[str, str]
    light: dict[str, str]
    source: str = "opentex"  # opentex | desktop | community
    base: str = ""  # family, e.g. "Catppuccin"
    extra: dict = field(default_factory=dict)

    def variant(self, dark: bool) -> dict[str, str]:
        v = self.dark if dark else self.light
        return v if v else (self.light if dark else self.dark)

    @property
    def key(self) -> str:
        return f"{self.source}:{self.name}"


def _normalise(variant: dict) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in variant.items():
        role = _V1.get(k, k)
        if role in ROLES and isinstance(v, str) and v.startswith("#"):
            out[role] = v.lower()
    # Fill gaps so every role exists.
    out.setdefault("surface", "#1c1c1e")
    out.setdefault("on_surface", "#ececf1" if is_dark(out["surface"]) else "#1d1d1f")
    out.setdefault("primary", "#8b7cf6")
    out.setdefault("on_primary", "#ffffff" if is_dark(out["primary"]) else "#000000")
    out.setdefault("surface_container", out.get("surface", "#202020"))
    out.setdefault("on_surface_variant", out.get("on_surface", "#cccccc"))
    out.setdefault("outline_variant", out.get("on_surface_variant", "#666666"))
    out.setdefault("hover", out.get("primary", "#7c3aed"))
    out.setdefault("on_hover", out.get("on_primary", "#ffffff"))
    for r in ("secondary", "tertiary"):
        out.setdefault(r, out.get("primary", "#7c3aed"))
        out.setdefault("on_" + r, out.get("on_primary", "#ffffff"))
    out.setdefault("error", "#e5484d")
    out.setdefault("on_error", "#ffffff")
    return out


def palette_from_json(data: dict, name: str = "", source: str = "community") -> Palette:
    """A palette file (version 2) or a registry entry (version 1)."""
    return Palette(
        name=data.get("name") or name or "Untitled",
        dark=_normalise(data["dark"]) if data.get("dark") else {},
        light=_normalise(data["light"]) if data.get("light") else {},
        source=source,
        base=data.get("base", ""),
    )


# ───────────────────────────── built in ─────────────────────────────

# OpenTeX's own palettes: calm macOS-like neutrals with one accent.
BUILTIN: tuple[Palette, ...] = (
    Palette(
        "OpenTeX",
        dark=_normalise({
            "primary": "#8b7cf6", "on_primary": "#ffffff", "secondary": "#5ac8fa", "on_secondary": "#0b1a24",
            "tertiary": "#ffb86b", "on_tertiary": "#2a1800", "error": "#ff6b6b", "on_error": "#2b0000",
            "surface": "#1c1c1e", "on_surface": "#ececf1", "surface_container": "#2a2a2e",
            "on_surface_variant": "#9b9ba5", "outline_variant": "#3a3a40", "hover": "#8b7cf6", "on_hover": "#ffffff",
        }),
        light=_normalise({
            "primary": "#6e56cf", "on_primary": "#ffffff", "secondary": "#0a84c6", "on_secondary": "#ffffff",
            "tertiary": "#c2570c", "on_tertiary": "#ffffff", "error": "#d92d20", "on_error": "#ffffff",
            "surface": "#ffffff", "on_surface": "#1d1d1f", "surface_container": "#f2f2f5",
            "on_surface_variant": "#6e6e78", "outline_variant": "#dcdce2", "hover": "#6e56cf", "on_hover": "#ffffff",
        }),
    ),
    Palette(
        "Graphite",
        dark=_normalise({
            "primary": "#a1a1aa", "on_primary": "#111113", "secondary": "#8ab4f8", "on_secondary": "#0b1220",
            "tertiary": "#f2c14e", "on_tertiary": "#221a00", "error": "#f28b82", "on_error": "#2b0000",
            "surface": "#161618", "on_surface": "#e8e8ea", "surface_container": "#232326",
            "on_surface_variant": "#8e8e96", "outline_variant": "#34343a", "hover": "#d4d4d8", "on_hover": "#111113",
        }),
        light=_normalise({
            "primary": "#3f3f46", "on_primary": "#ffffff", "secondary": "#1a73e8", "on_secondary": "#ffffff",
            "tertiary": "#b06000", "on_tertiary": "#ffffff", "error": "#c5221f", "on_error": "#ffffff",
            "surface": "#fbfbfa", "on_surface": "#1f1f22", "surface_container": "#efefee",
            "on_surface_variant": "#6b6b72", "outline_variant": "#dededb", "hover": "#3f3f46", "on_hover": "#ffffff",
        }),
    ),
)  # fmt: skip


def builtin(name: str = "OpenTeX") -> Palette:
    return next((p for p in BUILTIN if p.name == name), BUILTIN[0])


# ───────────────────────────── desktop ─────────────────────────────


def desktop_palette_path() -> Path:
    """Written by Noctalia's `opentex` user template (packaging/noctalia/opentex.json)."""
    return config_dir() / "desktop-palette.json"


def load_desktop_palette() -> tuple[Palette, str] | None:
    """(palette, mode) from the desktop palette file, or None if there is none.

    The file holds the variant the desktop shows now, so both variants are
    that one, and `mode` ("dark" or "light") says which it is.
    """
    p = desktop_palette_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    colors = _normalise(data.get("colors") or {})
    if "surface" not in colors or "on_surface" not in colors:
        return None
    mode = "light" if str(data.get("mode", "dark")).lower() == "light" else "dark"
    name = data.get("name") or "Desktop"
    return Palette(name, dark=colors, light=colors, source="desktop"), mode


# ───────────────────────────── community ─────────────────────────────


def registry_cache() -> Path:
    return config_dir() / "palettes" / "community-registry.json"


def community_palettes() -> list[Palette]:
    """The cached community catalogue ([] until it has been downloaded)."""
    try:
        data = json.loads(registry_cache().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return sorted((palette_from_json(t, source="community") for t in data.get("themes", [])), key=lambda p: p.name.lower())


def download_community_palettes(timeout: float = 20) -> list[Palette]:
    """Fetch the catalogue from GitHub and cache it. Raises OSError on failure."""
    req = urllib.request.Request(REGISTRY_URL, headers={"User-Agent": "OpenTeX"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - fixed https URL
        raw = r.read()
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data.get("themes"), list):
        raise OSError("Unexpected palette catalogue format")
    out = registry_cache()
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_bytes(raw)
    tmp.replace(out)
    return community_palettes()


def community_cache_age() -> float | None:
    """Seconds since the catalogue was downloaded, or None."""
    try:
        return time.time() - registry_cache().stat().st_mtime
    except OSError:
        return None


def find(key: str) -> Palette | None:
    """A palette by key ("opentex:Graphite", "community:Everforest")."""
    source, _, name = key.partition(":")
    if source == "opentex":
        return builtin(name)
    if source == "community":
        return next((p for p in community_palettes() if p.name == name), None)
    return None
