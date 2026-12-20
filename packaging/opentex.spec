# PyInstaller spec: `pyinstaller --noconfirm packaging/opentex.spec`
import sys
from pathlib import Path

root = Path(SPECPATH).parent  # noqa: F821 - defined by PyInstaller
src = root / "src"

a = Analysis(  # noqa: F821
    [str(root / "packaging" / "launch.py")],
    pathex=[str(src)],
    datas=[(str(src / "opentex" / "data"), "opentex/data")],
    hiddenimports=["opentex.plugins.builtin.wordcount", "opentex.plugins.builtin.symbols", "pymupdf"],
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.Qt3DCore", "PySide6.QtQuick", "PySide6.QtQml"],
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="OpenTeX",
    console=False,
    argv_emulation=sys.platform == "darwin",
)
coll = COLLECT(exe, a.binaries, a.datas, name="OpenTeX")  # noqa: F821
if sys.platform == "darwin":
    app = BUNDLE(  # noqa: F821
        coll,
        name="OpenTeX.app",
        bundle_identifier="io.github.sevenatenein.OpenTeX",
        info_plist={
            "CFBundleShortVersionString": "0.2.0",
            "NSHighResolutionCapable": True,
            "CFBundleDocumentTypes": [
                {"CFBundleTypeName": "TeX document", "CFBundleTypeRole": "Editor", "LSItemContentTypes": ["org.tug.tex"], "CFBundleTypeExtensions": ["tex"]}
            ],
        },
    )
