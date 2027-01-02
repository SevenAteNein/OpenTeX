# PyInstaller spec: `pyinstaller --noconfirm packaging/opentex.spec`
import platform
import sys
from importlib.util import find_spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs

root = Path(SPECPATH).parent  # noqa: F821 - defined by PyInstaller
src = root / "src"
# Made by packaging/make_icons.py (the release workflow runs it first).
icons = root / "packaging" / "build"
# Made by packaging/make_tinytex.py: a TeX for those who have none.
tinytex = root / "packaging" / "build" / "tinytex.tar.xz"
# Made by packaging/pandoc.py, for those who have no Pandoc.
pandoc = root / "packaging" / "build" / "pandoc.xz"
# With Python 3.8 and Qt 5.15, for Windows 7: see packaging/legacy/README.md
legacy = root / "packaging" / "legacy" if sys.version_info < (3, 10) else None
icon = str(icons / ("icon.icns" if sys.platform == "darwin" else "icon.ico"))

a = Analysis(  # noqa: F821
    [str(root / "packaging" / "launch.py")],
    pathex=[str(src)] + ([str(legacy)] if legacy else []),
    binaries=collect_dynamic_libs("iroh") if find_spec("iroh") else [],
    datas=[(str(src / "opentex" / "data"), "opentex/data")] + ([(str(f), ".") for f in (tinytex, pandoc) if f.is_file()]),
    hiddenimports=["opentex.plugins.builtin.wordcount", "opentex.plugins.builtin.symbols", "pymupdf"] + (["iroh", "iroh.iroh_ffi"] if find_spec("iroh") else [])
    + ([f"{q}.{m}" for q in ("PySide2", "PySide6") for m in ("QtCore", "QtGui", "QtWidgets", "QtSvg", "QtNetwork")] + ["PySide6._patch"] if legacy else []),
    hookspath=[str(legacy / "hooks")] if legacy else [],
    runtime_hooks=[str(legacy / "sitecustomize.py")] if legacy else [],
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.Qt3DCore", "PySide6.QtQuick", "PySide6.QtQml"],
)
if legacy:  # the hook at the start refuses two Qts, too
    a.scripts = [s for s in a.scripts if s[0] != "pyi_rth_pyside6"]
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="OpenTeX",
    console=False,
    icon=icon,
)
coll = COLLECT(exe, a.binaries, a.datas, name="OpenTeX")  # noqa: F821
if sys.platform == "darwin":
    sys.path.insert(0, str(src))
    from opentex import __commit__, __version__
    from opentex.core.macapp import DOCUMENTS, USAGE

    app = BUNDLE(  # noqa: F821
        coll,
        name="OpenTeX.app",
        bundle_identifier="io.github.sevenatenein.OpenTeX",
        icon=icon,
        info_plist={
            "CFBundleShortVersionString": __version__,
            "CFBundleVersion": str(__commit__),
            "NSHighResolutionCapable": True,
            # Older ones get a message instead of a crash. packaging/oldest_macos.py checks that it is true.
            **({"LSMinimumSystemVersion": "12.0"} if platform.machine() == "x86_64" else {}),
            **DOCUMENTS,
            **USAGE,
        },
    )
