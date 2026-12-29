{
  description = "OpenTeX: a local-first LaTeX studio";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs =
    { self, nixpkgs }:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
        "aarch64-darwin"
      ];
      forAll = f: nixpkgs.lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system});
    in
    {
      packages = forAll (pkgs: rec {
        # Uses the TeX installation already on your PATH.
        opentex = pkgs.callPackage ./nix/package.nix { };
        # Ships with TeX Live (medium scheme: latexmk, biber, xetex, luatex, common packages, the journals' classes).
        opentex-full = pkgs.callPackage ./nix/package.nix {
          tex = pkgs.texliveMedium.withPackages (
            ps: with ps; [
              latexmk
              biber
              biblatex
              # for the templates, those of the journals among them
              collection-latexextra
              collection-mathscience
              collection-pictures
              collection-publishers
              collection-bibtexextra
              tagpdf
              biblatex-apa
              inconsolata
              libertine
              newtx
            ]
          );
        };
        # For tablets, as a web page: nixosModules.web serves it.
        opentex-web = pkgs.callPackage ./nix/web.nix { };
        default = opentex;
      });

      apps = forAll (pkgs: {
        default = {
          type = "app";
          program = "${self.packages.${pkgs.stdenv.hostPlatform.system}.opentex}/bin/opentex";
        };
      });

      nixosModules.web = import ./nix/module.nix self;

      overlays.default = final: _prev: {
        opentex = final.callPackage ./nix/package.nix { };
      };

      devShells = forAll (pkgs: {
        default = pkgs.mkShell {
          packages = [
            (pkgs.python3.withPackages (
              ps: with ps; [
                pyside6
                pymupdf
                keyring
                (callPackage ./nix/iroh.nix { })
                pytest
                hatchling
              ]
            ))
            pkgs.ruff
            # What translated documents load.
            (pkgs.texliveMedium.withPackages (
              ps: with ps; [
                csquotes
                pgfplots
                tikz-cd
                enumitem
                revtex
              ]
            ))
          ];
          shellHook = ''
            export PYTHONPATH="$PWD/src''${PYTHONPATH:+:$PYTHONPATH}"
          '';
        };
      });

      formatter = forAll (pkgs: pkgs.nixfmt);
    };
}
