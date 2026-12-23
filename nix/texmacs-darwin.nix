# nixpkgs' TeXmacs as a background program: the same files in a bundle that macOS
# does not show in the Dock. Only links, so TeXmacs itself still comes from the cache.
{
  stdenvNoCC,
  qt6,
  texmacs,
}:

stdenvNoCC.mkDerivation {
  pname = "texmacs-background";
  inherit (texmacs) version buildInputs;

  dontUnpack = true;
  dontWrapQtApps = true;
  nativeBuildInputs = [ qt6.wrapQtAppsHook ];

  # What TeXmacs' own wrapper sets. Its path to "out" becomes this bundle's.
  inherit (texmacs) qtWrapperArgs;
  __structuredAttrs = true;

  installPhase = ''
    runHook preInstall
    from=${texmacs}/Applications/TeXmacs.app/Contents
    to=$out/Applications/TeXmacs.app/Contents
    mkdir -p $to/MacOS $out/bin
    ln -s $from/Resources $to/Resources
    ln -s $from/MacOS/.TeXmacs-wrapped $to/MacOS/TeXmacs
    substitute $from/Info.plist $to/Info.plist \
      --replace-fail "<key>CFBundleExecutable</key>" "<key>LSUIElement</key><true/><key>CFBundleExecutable</key>"
    runHook postInstall
  '';

  postFixup = ''
    makeWrapper $out/Applications/TeXmacs.app/Contents/MacOS/TeXmacs $out/bin/texmacs "''${qtWrapperArgs[@]}"
  '';

  meta = texmacs.meta // {
    mainProgram = "texmacs";
  };
}
