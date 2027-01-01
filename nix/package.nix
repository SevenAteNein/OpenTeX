{
  lib,
  stdenv,
  python3Packages,
  qt6,
  makeWrapper,
  copyDesktopItems,
  makeDesktopItem,
  callPackage,
  # TeX put on OpenTeX's PATH. `null` uses whatever TeX the user has installed.
  tex ? null,
  # Typst, and Pandoc to translate between it and LaTeX. An own installation wins.
  withTypst ? true,
  typst,
  pandoc,
  # GNU TeXmacs, run in the background for TeXmacs documents. An own installation wins.
  withTexmacs ? true,
  texmacs,
  # Writes pages as SVG where PyMuPDF is missing.
  poppler-utils,
  # PDF rendering. On Linux nixpkgs' PySide6 includes QtPdf, so PyMuPDF (whose
  # nixpkgs build pulls in tesseract with every OCR language) is not needed.
  withPyMuPDF ? !stdenv.hostPlatform.isLinux,
}:

let
  # On macOS it would show in the Dock.
  quietTexmacs =
    if stdenv.hostPlatform.isDarwin then callPackage ./texmacs-darwin.nix { inherit texmacs; } else texmacs;
in
python3Packages.buildPythonApplication {
  pname = "opentex";
  version = "0.29.0";
  pyproject = true;

  src = lib.cleanSource ../.;

  build-system = [ python3Packages.hatchling ];

  dependencies =
    with python3Packages;
    [
      pyside6
      keyring
      (python3Packages.callPackage ./iroh.nix { })
    ]
    # One of the two reads PDFs for “Parse a file”.
    ++ [ (if withPyMuPDF then pymupdf else pdfminer-six) ];

  nativeBuildInputs = [
    qt6.wrapQtAppsHook
    makeWrapper
  ]
  ++ lib.optionals stdenv.hostPlatform.isLinux [ copyDesktopItems ];

  buildInputs = [ qt6.qtbase ] ++ lib.optionals stdenv.hostPlatform.isLinux [ qt6.qtwayland ];

  nativeCheckInputs = [ python3Packages.pytestCheckHook ];
  # The window tests need more of a desktop than the build sandbox has; the core
  # tests and the PDF rendering test run headless.
  disabledTestPaths = [
    "tests/test_gui.py"
    "tests/test_notes_gui.py"
  ];
  # macOS builds are usually not sandboxed: a TeX of the host would be found, but
  # not the Perl it needs.
  preCheck = ''
    export QT_QPA_PLATFORM=offscreen HOME=$TMPDIR OPENTEX_ONLY_PATH=1
  '';

  # Let wrapQtAppsHook's flags reach the Python wrapper instead of wrapping twice.
  dontWrapQtApps = true;
  preFixup = ''
    makeWrapperArgs+=("''${qtWrapperArgs[@]}")
  '';
  makeWrapperArgs = [
    "--set"
    "OPENTEX_COMMAND"
    "${placeholder "out"}/bin/opentex"
    # Which of the flake's packages `opentex update` builds.
    "--set"
    "OPENTEX_PACKAGE"
    (if tex == null then "opentex" else "opentex-full")
  ]
  ++ lib.optionals (tex != null) [
    "--prefix"
    "PATH"
    ":"
    "${tex}/bin"
  ]
  ++ lib.optionals withTypst [
    "--suffix"
    "PATH"
    ":"
    (lib.makeBinPath [
      typst
      pandoc
    ])
  ]
  ++ lib.optionals (!withPyMuPDF) [
    "--suffix"
    "PATH"
    ":"
    (lib.makeBinPath [ poppler-utils ])
  ]
  ++ lib.optionals withTexmacs [
    "--suffix"
    "PATH"
    ":"
    "${quietTexmacs}/bin"
  ];

  desktopItems = lib.optionals stdenv.hostPlatform.isLinux [
    (makeDesktopItem {
      name = "opentex";
      desktopName = "OpenTeX";
      genericName = "LaTeX editor";
      comment = "Write and compile LaTeX on your own machine";
      exec = "opentex %f";
      icon = "opentex";
      categories = [
        "Office"
        "Publishing"
        "TextEditor"
        "Qt"
      ];
      mimeTypes = [
        "text/x-tex"
        "application/x-tex"
      ];
      startupWMClass = "OpenTeX";
    })
  ];

  postInstall = ''
    install -Dm644 src/opentex/data/icon.svg $out/share/icons/hicolor/scalable/apps/opentex.svg
    # Noctalia user template: lets OpenTeX's Desktop theme follow Noctalia's palette.
    install -Dm644 src/opentex/data/noctalia/opentex.json $out/share/opentex/noctalia-template.json
  ''
  # nix-darwin and home-manager link what is in Applications into the Mac's.
  + lib.optionalString stdenv.hostPlatform.isDarwin ''
    PYTHONPATH=src ${python3Packages.python.interpreter} -c "
    from pathlib import Path
    from opentex.core.macapp import NAME, write_bundle
    write_bundle(Path('$out/Applications') / NAME, ['$out/bin/opentex'])"
    rm $out/Applications/OpenTeX.app/Contents/MacOS/OpenTeX
    $CC -O2 -Wall -Werror -DPYTHON='"${python3Packages.python.interpreter}"' ${./launcher.c} \
      -L${lib.getLib python3Packages.python}/lib $(${lib.getExe' (lib.getDev python3Packages.python) "python3-config"} --includes --ldflags --embed) \
      -o $out/Applications/OpenTeX.app/Contents/MacOS/OpenTeX
    echo "$out/bin/opentex" > $out/Applications/OpenTeX.app/Contents/Resources/command
  '';

  # What runs OpenTeX is then the program in the app: see launcher.c.
  postFixup = lib.optionalString stdenv.hostPlatform.isDarwin ''
    for script in $out/bin/.opentex*-wrapped; do
      substituteInPlace "$script" --replace-fail "#!${python3Packages.python.interpreter}" "#!$out/Applications/OpenTeX.app/Contents/MacOS/OpenTeX"
    done
    # nix-darwin copies the app: it has to open from anywhere.
    mkdir -p "$TMPDIR/Nix Apps"
    cp -R $out/Applications/OpenTeX.app "$TMPDIR/Nix Apps/"
    HOME=$TMPDIR "$TMPDIR/Nix Apps/OpenTeX.app/Contents/MacOS/OpenTeX" --version | grep -F "$version"
  '';

  pythonImportsCheck = [
    "opentex.core.compiler"
    "opentex.gui.app"
  ]
  ++ lib.optionals (!withPyMuPDF) [ "PySide6.QtPdf" ];

  meta = {
    description = "Local-first LaTeX studio for Linux, macOS, and Windows";
    homepage = "https://github.com/SevenAteNein/OpenTeX";
    license = lib.licenses.agpl3Plus;
    mainProgram = "opentex";
    platforms = lib.platforms.linux ++ lib.platforms.darwin;
  };
}
