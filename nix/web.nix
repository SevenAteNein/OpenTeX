# The web version of the app for tablets (mobile/README.md): a folder of files for a web server.
{
  lib,
  stdenv,
  buildNpmPackage,
  importNpmLock,
  rustPlatform,
  fetchurl,
  runCommand,
  nodejs_24,
  lld,
  llvmPackages,
  binaryen,
  wasm-bindgen-cli_0_2_130,
}:

let
  web = ../mobile/web;
  tex = lib.importJSON (web + "/tex.json");
  programs = lib.importJSON (web + "/programs.json");
  get = url: sha256: fetchurl { inherit url sha256; };

  # Under the names that tex.mjs and programs.mjs look for: with these, they fetch nothing.
  link = name: file: "ln -s ${file} $out/${lib.escapeShellArg name}";
  program =
    url: sha256: link "programs/${lib.substring 0 12 sha256}-${baseNameOf url}" (get url sha256);
  cache = runCommand "opentex-web-programs" { } ''
    mkdir -p $out/programs $out/more
    ${link "${lib.substring 0 12 tex.sha256}.tar.gz" (get tex.url tex.sha256)}
    ${lib.concatStringsSep "\n" (
      lib.mapAttrsToList (
        name: sha256: link "more/${name}.tar.xz" (get "${tex.more.url}/${name}.tar.xz" sha256)
      ) tex.more.packages
      ++ lib.concatMap (
        p:
        if p ? fonts then
          lib.mapAttrsToList (
            f: program (p.url + (if f == "NOTICE" then f else "files/fonts/${f}"))
          ) p.fonts
        else if p ? files_as_they_are then
          lib.mapAttrsToList (f: program (p.url + f)) p.files_as_they_are
        else
          [ (program p.url p.sha256) ]
      ) (lib.attrValues programs)
    )}
  '';

  # Co-working
  net = rustPlatform.buildRustPackage {
    pname = "opentex-net";
    version = "1.0.0";
    src = ../mobile/net;
    cargoLock.lockFile = ../mobile/net/Cargo.lock;
    nativeBuildInputs = [
      lld
      binaryen
      wasm-bindgen-cli_0_2_130
    ];
    env = {
      CC_wasm32_unknown_unknown = "${llvmPackages.clang-unwrapped}/bin/clang";
      AR_wasm32_unknown_unknown = "${llvmPackages.bintools-unwrapped}/bin/llvm-ar";
      CFLAGS_wasm32_unknown_unknown = "-isystem ${llvmPackages.clang-unwrapped.lib}/lib/clang/${lib.versions.major llvmPackages.clang-unwrapped.version}/include";
      CARGO_TARGET_WASM32_UNKNOWN_UNKNOWN_LINKER = "lld";
    };
    buildPhase = ''
      runHook preBuild
      mkdir -p ../web
      bash build.sh
      runHook postBuild
    '';
    installPhase = "cp -r ../web/net $out";
    doCheck = false;
  };
in
buildNpmPackage {
  pname = "opentex-web";
  version = "0.29.1";

  src = lib.fileset.toSource {
    root = ../.;
    fileset = lib.fileset.unions [
      ../mobile/web
      ../mobile/ios/OpenTeX/Assets.xcassets/AppIcon.appiconset
      ../src/opentex
      ../tests/marks.json
    ];
  };
  sourceRoot = "source/mobile/web";
  nodejs = nodejs_24;
  npmDeps = importNpmLock { npmRoot = web; };
  npmConfigHook = importNpmLock.npmConfigHook;

  buildPhase = ''
    runHook preBuild
    rm -rf dist cache net
    cp -r ${net} net
    cp -r ${cache} cache
    chmod -R u+w net cache
    npm run build
    npm run tex
    npm run programs
    npm run web
    runHook postBuild
  '';
  installPhase = ''
    runHook preInstall
    cp -r dist $out
    runHook postInstall
  '';
  dontFixup = true; # nothing in it runs here, and its checksums stand in web.json

  passthru = { inherit net; };

  meta = {
    description = "OpenTeX for the browser of a tablet";
    homepage = "https://github.com/SevenAteNein/OpenTeX";
    license = lib.licenses.agpl3Plus;
    platforms = lib.platforms.linux ++ lib.platforms.darwin;
  };
}
