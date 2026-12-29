# Notice

OpenTeX is a Python port of **TexIt** by Fernando Daza
(<https://github.com/fernandevdaza/texit>), version 0.1.0, which is licensed
under the GNU Affero General Public License, version 3 or later.

The following parts of OpenTeX are derived from TexIt:

| OpenTeX | TexIt source |
|---|---|
| `src/opentex/data/templates/` (the 15 project templates) | `packages/core/src/templates.ts` |
| `src/opentex/data/latex_data.json` (commands, environments, packages, symbols) | `packages/core/src/latex-data.ts` |
| `src/opentex/core/logparser.py` | `packages/core/src/logparser.ts` |
| `src/opentex/core/synctex.py` | `packages/core/src/synctex.ts` |
| `mask_latex` and `parse_magic_comments` in `src/opentex/core/latex.py` | `packages/core/src/latex.ts` |

Everything else (the Qt desktop app, project model, compiler backends,
history, plugin system, AI client, CLI, and Nix packaging) was written for
OpenTeX. TexIt's name and branding were replaced throughout.

Design: OpenTeX's 0.2 interface takes its layout ideas (unified toolbar, sidebar tabs, layout switch, typeset bar)
from Texifier, a commercial macOS app. No Texifier code, artwork, or icons are used; OpenTeX's icons are its own.

Colours: the community palettes come from github.com/noctalia-dev/community-palettes, which carries no licence, so
they are not part of OpenTeX: the app downloads them from that repository only when the user asks.

Typst (Apache-2.0), Pandoc (GPL-2.0-or-later), and GNU TeXmacs (GPL-3.0-or-later) are separate programs that OpenTeX starts
if they are installed. `src/opentex/data/texmacs-bridge.scm` was written for OpenTeX and is loaded by TeXmacs.

TinyTeX (github.com/rstudio/tinytex-releases) is a small TeX Live put together by Yihui Xie. The prebuilt apps carry it,
with the CTAN packages that OpenTeX's templates need added; elsewhere OpenTeX downloads it when asked to. It is a separate
work of many authors, all of it free software: each package keeps its own licence, see `LICENSE.TL` and `LICENSE.CTAN` in it.

Alegreya Sans (github.com/huertatipografica/Alegreya-Sans), copyright 2013 The Alegreya Sans Project Authors, is the font of
titles and menus where no other is chosen or installed, and always on tablets. Its two files in `src/opentex/data/fonts/` are unchanged, and under
the SIL Open Font License 1.1, see `OFL.txt` there.

The descriptions of packages in `src/opentex/data/packages.json.gz` come from CTAN (ctan.org) and the TeX Live package
database, whose catalogue is written by many volunteers; `scripts/build_packages.py` puts them together.

The app for tablets (`mobile/`) carries TeX Live 2026 compiled to WebAssembly by TeXlyre
(github.com/TeXlyre/texlyre-busytex, AGPL-3.0-or-later), of which each part keeps its own licence, a few packages from TeX
Live itself, CodeMirror (MIT), PDF.js (Apache-2.0), fflate (MIT), noble-hashes (MIT),
and iroh (Apache-2.0 or MIT). None of them are in this repository: they are fetched
when it is built.

The version for Windows 7 is built with PySide2 (LGPL-3.0) and Qt 5.15.

The pictures of the ornaments in the Asset wizard (`src/opentex/data/ornaments.json`) are outlines of the ornaments of the LaTeX
packages adforn, fourier-orns, and pgfornament (LaTeX Project Public License), and of the Dingbats font that pifont uses with TeX
Live (URW, AGPL-3.0 with an exception for documents). The fonts themselves are not included.

Co-working uses iroh (github.com/n0-computer/iroh-ffi, Apache-2.0 or MIT), installed as a separate package.

OpenTeX as a whole is distributed under the same license, the GNU Affero
General Public License v3.0 or later; see `LICENSE`.

Copyright (C) 2026 Fernando Daza (TexIt)
Copyright (C) 2026 SevenAteNein (OpenTeX)
