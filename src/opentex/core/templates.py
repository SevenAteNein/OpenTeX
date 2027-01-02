"""Project templates shown in the "New project" gallery.

Each built-in template is a folder under `opentex/data/templates/<id>/` with a
`template.json` (name, description, category, engine, main file, tags, colors)
and a `files/` tree that is copied into the new project. Plugins can register
more templates at runtime with `register_template`. The user's own ones look the same,
in `templates/custom/` beside the settings.

The built-in templates come from TexIt (AGPL-3.0).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from .paths import config_dir

ENGINES = ("pdflatex", "xelatex", "lualatex", "etex", "omega")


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
    format: str = "latex"  # one of project.FORMATS
    bib_tool: str = "auto"
    folder: Path | None = None  # of one of the user's own, whose files are in there and not in `files`
    more: list[str] = field(default_factory=list)  # further categories
    preview: object = None  # data/templates/<id>/preview.png (importlib Traversable), if any

    @property
    def custom(self) -> bool:
        return self.folder is not None

    @property
    def categories(self) -> list[str]:
        if self.custom:
            return self.more
        now = _moved().get(self.id, [self.category])
        if self.category in _fixed():
            return [self.category, *(c for c in now if c not in _fixed())]
        return [c for c in now if c not in _fixed()]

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
                    format=meta.get("format", "latex"),
                    tags=meta.get("tags", []),
                    colors=meta.get("colors", []),
                    preview=(d / "preview.png") if (d / "preview.png").is_file() else None,
                )
            )
        _cache = (out, index["categories"])
    return _cache


def list_templates() -> list[Template]:
    return _load_builtin()[0] + list(_extra.values()) + custom_templates()


def categories() -> list[dict]:
    """[{id, label}, …] in display order. One with a `parent` is part of that; into a `fixed` one, nobody can put anything."""
    return _load_builtin()[1]


def open_categories() -> list[dict]:
    """Those that the user can put templates into."""
    return [c for c in categories() if not c.get("fixed")]


def _fixed() -> set[str]:
    return {c["id"] for c in categories() if c.get("fixed")}


def within(category: str) -> set[str]:
    """A category and those indented under it."""
    return {category} | {c["id"] for c in categories() if c.get("parent") == category}


def get_template(template_id: str) -> Template | None:
    return next((t for t in list_templates() if t.id == template_id), None)


def register_template(t: Template) -> None:
    _extra[t.id] = t


def unregister_template(template_id: str) -> None:
    _extra.pop(template_id, None)


# ── the user's own ──


class TemplateError(Exception):
    """`what` says what is wrong: "empty", "large", or "no-document"."""

    def __init__(self, what: str):
        super().__init__(what)
        self.what = what


MOST_FILES, MOST_BYTES = 2000, 300 << 20  # more than that is not a template, but somebody's whole home folder
_JUNK = {".DS_Store", "Thumbs.db", "desktop.ini"}


def _own() -> Path:
    return config_dir() / "templates"


def custom_dir() -> Path:
    return _own() / "custom"


def custom_templates() -> list[Template]:
    out = []
    for f in custom_dir().glob("*/template.json"):
        d = f.parent
        try:
            m = json.loads(f.read_text(encoding="utf-8"))
            if d.name.startswith(".") or not (d / "files" / m["main"]).is_file():
                continue
            known = {c["id"] for c in open_categories()}
            t = Template(
                id=f"custom:{d.name}",
                name=str(m["name"]),
                description=str(m.get("description", "")),
                category="",
                engine=m["engine"] if m.get("engine") in ENGINES else ENGINES[0],
                main=str(m["main"]),
                files={},
                format=str(m.get("format", "latex")),
                bib_tool=str(m.get("bib_tool", "auto")),
                folder=d,
                more=[c for c in m.get("categories", []) if c in known],
                preview=(d / "preview.png") if (d / "preview.png").is_file() else None,
            )
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        out.append(t)
    return sorted(out, key=lambda t: t.name.casefold())


def survey(folder: Path):
    """The project in `folder`, and those of its files that belong into a template."""
    from .project import IGNORED_DIRS, Project

    names, size = [], 0
    for at, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS and not d.startswith(".") and not os.path.islink(os.path.join(at, d))]
        for name in files:
            p = Path(at, name)
            if name in _JUNK or not p.is_file():
                continue
            names.append(p.relative_to(folder).as_posix())
            size += p.stat().st_size
            if len(names) > MOST_FILES or size > MOST_BYTES:
                raise TemplateError("large")
    if not names:
        raise TemplateError("empty")
    project = Project(folder)
    made = project._built(names) | set(project._recorded())
    names = sorted(n for n in names if n not in made)
    if project.meta.main not in names:
        raise TemplateError("no-document")
    return project, names


def _engine_in(text: str, engine: str) -> str:
    """A `% !TEX program = …` in the document wins over what a project says, so it has to say the same."""
    return re.sub(r"(?im)^([^\S\n]*%\s*!\s*TEX\s+(?:TS-)?program\s*=\s*)\S+", lambda m: m[1] + engine, text, count=1)


def add_custom(folder: Path, name: str, engine: str, description: str = "", into: list[str] | None = None) -> Template:
    """Copy the project in `folder`, as a template."""
    from .project import TEX, slugify, unique_dir

    project, names = survey(Path(folder).resolve())
    into = [c for c in into or [] if c not in _fixed()]
    root, meta = custom_dir(), project.meta
    root.mkdir(parents=True, exist_ok=True)
    fresh = Path(tempfile.mkdtemp(prefix=".new-", dir=root))
    try:
        for rel in names:
            to = fresh / "files" / rel
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(project.root / rel, to)
        main = fresh / "files" / meta.main
        if meta.format in TEX:
            old = main.read_bytes()
            new = _engine_in(old.decode("utf-8", "surrogateescape"), engine).encode("utf-8", "surrogateescape")
            if new != old:
                main.write_bytes(new)
        about = {"name": name, "description": description, "categories": into, "engine": engine, "main": meta.main,
                 "format": meta.format, "bib_tool": meta.bib_tool}  # fmt: skip
        (fresh / "template.json").write_text(json.dumps(about, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        fresh.chmod(0o755)
        place = unique_dir(root, slugify(name).strip(". ") or "Template")
        fresh.rename(place)
    finally:
        shutil.rmtree(fresh, ignore_errors=True)
    found = get_template(f"custom:{place.name}")
    if found is None:
        raise TemplateError("no-document")
    return found


def _moved() -> dict[str, list[str]]:
    """The built-in templates that the user has put into other categories."""
    try:
        return {str(k): [str(c) for c in v] for k, v in json.loads((_own() / "categories.json").read_text(encoding="utf-8")).items()}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def set_categories(t: Template, into: list[str]) -> None:
    into = [c for c in into if c not in _fixed()]
    if t.custom:
        f = t.folder / "template.json"
        about = {**json.loads(f.read_text(encoding="utf-8")), "categories": into}
        t.more = list(into)
    else:
        f, about = _own() / "categories.json", _moved()
        about[t.id] = into
        if into == [t.category] or (not into and t.category in _fixed()):
            del about[t.id]
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(about, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_template(t: Template, dest: Path) -> None:
    if t.folder:
        shutil.copytree(t.folder / "files", dest, dirs_exist_ok=True)
        return
    for rel, content in t.files.items():
        p = dest / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            p.write_bytes(content)
        else:
            p.write_text(content, encoding="utf-8", newline="\n")
