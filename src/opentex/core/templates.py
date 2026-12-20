"""Project templates shown in the "New project" gallery.

Each built-in template is a folder under `opentex/data/templates/<id>/` with a
`template.json` (name, description, category, engine, main file, tags, colors)
and a `files/` tree that is copied into the new project. Plugins can register
more templates at runtime with `register_template`.

The built-in templates come from TexIt (AGPL-3.0).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

ENGINES = ("pdflatex", "xelatex", "lualatex")


@dataclass
class Template:
    id: str
    name: str
    description: str
    category: str
    engine: str
    main: str
    files: dict[str, str | bytes]  # project-relative path → content
    tags: list[str] = field(default_factory=list)
    colors: list[str] = field(default_factory=list)
    preview: object = None  # data/templates/<id>/preview.png (importlib Traversable), if any

    def preview_bytes(self) -> bytes | None:
        """PNG of the compiled first page (scripts/build_previews.py makes them)."""
        try:
            return self.preview.read_bytes() if self.preview is not None else None
        except OSError:
            return None


_extra: dict[str, Template] = {}
_cache: tuple[list[Template], list[dict]] | None = None


def _root():
    return resources.files("opentex") / "data" / "templates"


def _load_builtin() -> tuple[list[Template], list[dict]]:
    global _cache
    if _cache is None:
        root = _root()
        index = json.loads((root / "index.json").read_text(encoding="utf-8"))
        out: list[Template] = []
        for tid in index["order"]:
            d = root / tid
            meta = json.loads((d / "template.json").read_text(encoding="utf-8"))
            files = {p: (d / "files" / p).read_text(encoding="utf-8") for p in meta["files"]}
            out.append(
                Template(
                    id=meta["id"],
                    name=meta["name"],
                    description=meta["description"],
                    category=meta["category"],
                    engine=meta["engine"],
                    main=meta["main"],
                    files=files,
                    tags=meta.get("tags", []),
                    colors=meta.get("colors", []),
                    preview=(d / "preview.png") if (d / "preview.png").is_file() else None,
                )
            )
        _cache = (out, index["categories"])
    return _cache


def list_templates() -> list[Template]:
    return _load_builtin()[0] + list(_extra.values())


def categories() -> list[dict]:
    """[{id, label}, …] in display order."""
    return _load_builtin()[1]


def get_template(template_id: str) -> Template | None:
    return next((t for t in list_templates() if t.id == template_id), None)


def register_template(t: Template) -> None:
    _extra[t.id] = t


def unregister_template(template_id: str) -> None:
    _extra.pop(template_id, None)


def write_template(t: Template, dest: Path) -> None:
    for rel, content in t.files.items():
        p = dest / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            p.write_bytes(content)
        else:
            p.write_text(content, encoding="utf-8", newline="\n")
