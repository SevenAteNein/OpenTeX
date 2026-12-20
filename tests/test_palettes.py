import json

from opentex.core import palettes as P


def test_builtin_and_find():
    assert P.find("opentex:Graphite").name == "Graphite"
    v = P.builtin().variant(True)
    assert set(P.ROLES) <= set(v)
    assert P.find("community:Nope") is None  # nothing downloaded in the test profile


def test_v1_registry_entry_is_normalised():
    entry = {
        "name": "Test",
        "dark": {"mPrimary": "#112233", "mSurface": "#000000", "mOnSurface": "#FFFFFF", "mOutline": "#333333"},
        "light": {},
    }
    p = P.palette_from_json(entry)
    d = p.dark
    assert d["primary"] == "#112233" and d["outline_variant"] == "#333333"
    assert set(P.ROLES) <= set(d)
    assert p.variant(False) == d  # a missing light variant falls back to dark


def test_cached_registry_lists_community_palettes(tmp_path):
    reg = P.registry_cache()
    reg.parent.mkdir(parents=True, exist_ok=True)
    reg.write_text(json.dumps({"version": 1, "themes": [
        {"name": "Zeta", "dark": {"mSurface": "#101010", "mOnSurface": "#eeeeee", "mPrimary": "#ff0000"}, "light": {}},
        {"name": "Alpha", "dark": {"mSurface": "#101010", "mOnSurface": "#eeeeee", "mPrimary": "#00ff00"}, "light": {}},
    ]}))  # fmt: skip
    names = [p.name for p in P.community_palettes()]
    assert names == ["Alpha", "Zeta"]
    assert P.find("community:Zeta").dark["primary"] == "#ff0000"


def test_desktop_palette_file_from_noctalia_template():
    f = P.desktop_palette_path()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(
        json.dumps({"name": "Noctalia", "mode": "light", "colors": {"surface": "#fafafa", "on_surface": "#111111", "primary": "#0055ff"}})
    )
    pal, mode = P.load_desktop_palette()
    assert mode == "light" and pal.variant(False)["primary"] == "#0055ff"


def test_template_file_has_every_role():
    from importlib import resources

    text = (resources.files("opentex") / "data" / "noctalia" / "opentex.json").read_text()
    for role in P.ROLES:
        assert f"colors.{role}.default.hex" in text


def test_colour_helpers():
    assert P.mix("#000000", "#ffffff", 0.5) == "#808080"
    assert P.contrast("#000000", "#ffffff") > 20
    assert P.contrast(P.readable("#777777", "#808080", 4.5), "#808080") >= 4.5


def test_every_palette_is_readable():
    """Text and accents keep enough contrast whatever the palette."""
    import pytest

    pytest.importorskip("PySide6")
    from opentex.gui.theme import colors_from_roles

    for pal in P.BUILTIN:
        for dark in (True, False):
            c = colors_from_roles(pal.variant(dark), dark)
            assert P.contrast(c.text, c.bg) >= 7
            assert P.contrast(c.muted, c.bg) >= 3
            assert c.logo == ("#ffffff" if dark else c.text)
