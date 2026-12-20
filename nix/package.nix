{
  lib,
  stdenv,
  python3Packages,
  qt6,
  makeWrapper,
  copyDesktopItems,
  makeDesktopItem,
  # TeX put on OpenTeX's PATH. `null` uses whatever TeX the user has installed.
  tex ? null,
}:

python3Packages.buildPythonApplication {
  pname = "opentex";
  version = "0.1.0";
  pyproject = true;

  src = lib.cleanSource ../.;

  build-system = [ python3Packages.hatchling ];

  dependencies = with python3Packages; [
    pyside6
    pymupdf
    keyring
  ];

  nativeBuildInputs = [
    qt6.wrapQtAppsHook
    makeWrapper
  ]
  ++ lib.optionals stdenv.hostPlatform.isLinux [ copyDesktopItems ];

  buildInputs = [ qt6.qtbase ] ++ lib.optionals stdenv.hostPlatform.isLinux [ qt6.qtwayland ];

  nativeCheckInputs = [ python3Packages.pytestCheckHook ];
  # GUI tests need a display; the core tests run headless.
  disabledTestPaths = [ "tests/test_gui.py" ];

  # Let wrapQtAppsHook's flags reach the Python wrapper instead of wrapping twice.
  dontWrapQtApps = true;
  preFixup = ''
    makeWrapperArgs+=("''${qtWrapperArgs[@]}")
  '';
  makeWrapperArgs = lib.optionals (tex != null) [
    "--prefix"
    "PATH"
    ":"
    "${tex}/bin"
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
  '';

  pythonImportsCheck = [ "opentex.core.compiler" ];

  meta = {
    description = "Local-first LaTeX studio for Linux, macOS and Windows";
    homepage = "https://github.com/SevenAteNein/OpenTeX";
    license = lib.licenses.agpl3Plus;
    mainProgram = "opentex";
    platforms = lib.platforms.linux ++ lib.platforms.darwin;
  };
}
