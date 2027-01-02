<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/text_logo-white.svg">
    <img src="docs/text_logo.svg" alt="OpenTeX" height="72">
  </picture>
</p>

**A free and open-source TeX/LaTeX, Typst, and TeXmacs studio for Linux, BSD, macOS, and Windows.** Write in LaTeX right beside a live-compiled PDF preview using your preferred local distribution of TeX. (But don't fear if you lack one — [TinyTeX](https://github.com/rstudio/tinytex-releases) comes included!) Your projects are kept as ordinary folders on your disk, with no need for an account, server, nor telemetry.

**OpenTeX** began long ago as a 1:1(~ish) port of [TeXit](https://github.com/fernandevdaza/texit) from JavaScript to Python — a language I was (and honestly still am) far more comfortable and familiar with using for on-device app design. (see [NOTICE.md](NOTICE.md)) Beyond its now-alien codebase, OpenTex significantly diverges in almost every paradigm imaginable — from scope, appearance, and data structure, to philosophy and target audience. (*One could say: OpenTeX is to MacOS what TeXit is to Unix.*) Nevertheless, OpenTeX enthusiastically remains licensed under the same [GNU AGPL v3.0 (or later)](LICENSE) license as its progenitor.

> See the [roadmap](#roadmap) for what features will be coming to OpenTeX in time, (or that I would like any contributors to help us realize). Some of the images below will likely be representative of the apperance of the app during versions that have since become outdated. I'll update them once we hit 1.0.0

<p align="center"><img src="docs/screenshots/workspace.png" alt="Editor, PDF, and outline" width="100%"></p>

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/templates.png" alt="Template gallery"><p align="center"><sub><b>New project</b> · every template, your own too, with a preview of its first page</sub></p></td>
    <td width="50%"><img src="docs/screenshots/dashboard.png" alt="Projects"><p align="center"><sub><b>Projects</b> · pages tilt away from the pointer</sub></p></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/community-palette.png" alt="A community palette"><p align="center"><sub><b>Any palette</b> · here Noctalia's community “Everforest”</sub></p></td>
    <td><img src="docs/screenshots/appearance.png" alt="Appearance settings"><p align="center"><sub><b>Appearance</b> · Desktop, built-in, or community colours</sub></p></td>
  </tr>
</table>

## Features

- **A calm, SwiftUI-style (MacOS-like) UI language!** A layout switch on the divider (source, both, both scrolling together, PDF), a
  sidebar for files, outline, issues, co-working, and comments, a bottom bar with the compile status and the project's size, and
  its own icon set. Dark by default.
- **A file tree that knows what your files are for!** Main document, formatting, aliases and macros, bibliography, and, in documents that
  are spread over folders, the branches, their leaves, and the files that set them up (see [The files of a project](#the-files-of-a-project)).
- **A guided walkthrough!** On the first start, or from the Help menu, OpenTeX shows you around, whether you are new to TeX or only to OpenTeX.
- **Live co-working!** Edit a project together, live, with anyone who has OpenTeX, wherever they are (see [Co-working](#co-working)).
- **Comments and notes!** Notes on any passage, for yourself or for the people you share with (see [Comments](#comments-and-chat)).
- **Community-made palattes and colours!** *Desktop* follows the system's light/dark mode and accent colour, and
  under [Noctalia](https://github.com/noctalia-dev/noctalia) its live palette (see [Colours](#colours)). Two palettes
  are built in, and the 125 [community palettes](https://github.com/noctalia-dev/community-palettes) are a click away.
- **Built-in journal-prescribed templates!** Under *Academic*, 17 more follow what journals and publishers ask for, from IEEE, Nature, and
  Elsevier to Physical Review and the Annals of Mathematics, with the classes that TeX Live has of them. TinyTeX fetches
  what it lacks the first time you use one. Check the journal's own guide before you submit. Each template — both those made according to journal specification, 
  and those not — keeps its packages, layout, and macros in `formatting.tex`, so `main.tex` holds the document.
  The chevron beside *Create* begins the project in another format than the template's: LaTeX, Typst, or TeXmacs.
- **Make your own templates!** Import a folder in the gallery, or choose *File → Save as a custom template* in an open
  project. Right-click a template to choose its categories, or to remove one of yours. The chevron beside the import
  button takes the address of an [Overleaf template](https://www.overleaf.com/latex/templates) instead.
- **Everything compiles locally on your machine!** Uses the TeX you already have, or sets up a small one and gets the packages your
  document needs: `latexmk` (TeX Live, MacTeX, MiKTeX), Tectonic, or
  pdfLaTeX / XeLaTeX / LuaLaTeX run directly with BibTeX or Biber and makeindex. `% !TEX program = xelatex` magic
  comments are honoured. e-TeX and Omega (as Aleph) are there for documents that want them. Build files go to a hidden `.tmp`
  folder, so your sources stay clean, or beside them if you prefer.
- **Automatic and live compilation!** After every pause, or live while you type: then a single run of TeX does, with a whole compile
  once references or the contents need one. Where a run takes longer than 1.5 seconds, live waits for a pause as well. A
  dot in the toolbar says how it goes: green, blinking yellow while it runs, yellow for warnings, red for errors. Both
  choices are in the popover under the sliders button.
- **Formats and languages galore!** LaTeX, AMS-LaTeX, REVTeX, Plain TeX, ConTeXt, Typst, and GNU TeXmacs. Change a project's document format
  in the popover under the sliders button, and it is translated into a new file where that is needed (see
  [Other formats](#other-formats)). TeXmacs documents are written on the page itself.
- **Accessible formula typesetting!** The Σ button opens a formula editor: put fractions, roots, sums, matrices, and symbols
  together, and watch the TeX or Typst appear, or write that and watch the formula (see [Formulas and macros](#formulas-and-macros)).
- **Figures, tables, and ornaments at hand!** The Asset wizard beside it shows what a LaTeX or Typst document has of them and where, puts new ones in, and
  changes size, place, text flow, captions, cells, and large first letters while you watch (see [The Asset wizard](#the-asset-wizard)).
- **Parse a file!** A PDF, a Word file, or another document becomes a LaTeX project: with headings, tables, notes, form fields, and
  formulas as formulas, each compared with the original (see [Parse a file](#parse-a-file)).
- **Embedded code processing!** R, Python with SymPy, SageMath, Racket and Scribble, Maple, and Wolfram Mathematica, with their results in the text
  (see [Embedded code](#embedded-code)).
- **It knows what you're trying to say.** (Or at least has a good-enough idea...) Syntax highlighting, line numbers, bracket matching, auto-closing pairs, smart
  `\begin{…}`/`\end{…}`, and completion for 900 commands, 100 environments, and 190 packages plus the labels, citation
  keys, images, and files in your project. Hover a command for its description, or an imported package for what it is and
  does, in CTAN's words; find and replace with regular expressions.
- **PDF with two-way SyncTeX**, for Typst documents too. Jump from the cursor to the PDF (<kbd>Ctrl+Alt+J</kbd>) and double-click the PDF to jump
  back to the source. Recompiles keep your scroll position. Turn on
  **linked scrolling** (the third layout, <kbd>Ctrl+Alt+L</kbd>) and the PDF follows the source as you scroll, and the
  source follows the PDF. The PDF can also show where the cursor is, all the time (<kbd>Ctrl+Alt+K</kbd>), and where the
  others are while you co-work, each in their colour.
- **Interactive section organization and outlining!** Dots lead from each heading to its page in the PDF and its line in the source,
  for LaTeX, ConTeXt, and Typst. A click takes you there.
- **Problems you can understand!** The TeX log is parsed into errors, warnings, and bad boxes with file and line, shown in a
  panel and as markers in the editor. A quick linter catches unbalanced environments and braces while you type.
- **Folder-based orgnization structures!** Open any folder of `.tex` files (the main document and engine are detected), create
  projects from **56 templates** (article, report, thesis, Beamer, poster, CV, cover letter, memoranda, book, homework, lab
  report, IEEE paper, math notes, court petitions, parliamentary bills, grant applications, statement of purpose …), import and export **Overleaf-compatible `.zip`** files. In case you said *"Psh...that's not a lot of templates..."*,
  dont worry, because **MORE. WILL. COME!**
- **Atomic versioning!** Keep snapshots (<kbd>Ctrl+Alt+S</kbd>), compare them with the current sources, and restore them. While a project is open, 
a copy of its sources goes into the *autosaves* folder every 15 minutes, if
  something changed. Three are kept of each project; *Settings → General* has the folder, the interval, and the number.
  They are `.zip` files, and *Import .zip* opens one.
- **Provenance and permanence with neither pride nor prejudice!** Who wrote, added, renamed, or deleted what, with the changes shown in the source or as compiled. It is
  kept on your computer, in the project's `.opentex` folder and out of its Git history. People who co-work can sync it, and
  see what they missed between two sessions.
- **Optional AI assistance.** Ask about the data structures of an open file, explain a selection, or get help with tough-to-crack compilation errors. 
Nothing is sent until you ask, and explicitly go out of your way to activate it and set up an MCP in the first place.
  Once it is active, its symbol beside each of the issues asks for an explanation. Conversations are kept in the project, in
  `chatbot-dialogue.md`, if you like.
- **An MCP server, if you open one.** AI programs on your computer, such as Claude Code or Cursor, can then read, search, and
  compile the project that is open, and change it if you allow that: see [below](#mcp-server).
- **Plugins!** A small Python API for commands, panels, status-bar items, templates, and events. Built-in: word count and
  a symbol palette.
- **Commands consultable at a glance!** (<kbd>Ctrl+Shift+P</kbd>), quick open (<kbd>Ctrl+P</kbd>), light and dark themes, accent colors.
- **CLI control!** Use commands like `opentex new`, `compile`, `import`, `export`, `doctor`, etc. without a GUI.

On macOS, <kbd>Ctrl</kbd> in the shortcuts above is <kbd>⌘</kbd>.

## How to install

[Nix](#nix) · [Ubuntu/Debian](#ubuntu-and-debian) · [Fedora/RHEL](#fedora-and-rhel) · [Arch](#arch) ·
[FreeBSD](#freebsd) · [macOS](#macos-without-nix) · [Windows](#windows) · [Prebuilt apps](#prebuilt-apps)

**No TeX yet?** OpenTeX sets one up for you at the first start, or with `opentex install-tex`:
[TinyTeX](https://yihui.org/tinytex/), a small TeX Live, only for your user account. LaTeX packages that a document needs
in addition are fetched by themselves. If you have TeX Live, MacTeX, MiKTeX, or
[Tectonic](https://tectonic-typesetting.github.io/) already, OpenTeX uses that. (On NixOS and FreeBSD, where TinyTeX does
not run, the commands below bring a TeX Live.)

Optional, for [other formats](#other-formats) and [exporting](#exporting): [Typst](https://typst.app/open-source), [Pandoc](https://pandoc.org/) and
[GNU TeXmacs](https://www.texmacs.org/). The Nix package has all three. ConTeXt comes with a full TeX Live, or from
[contextgarden.net](https://wiki.contextgarden.net/Installation).

### Nix

This is the optimal infrastructure through which to manage your packages, btw. If you didn't know, don't take my word for it — [try it out](https://nixos.org/download/)! There's [a whole operating system built around it](https://nixos.org/) too, and [lots of great resources to learn](https://vimjoyer.com/nixmap/) both it and the package manager off of which it was designed! (No, I don't get paid to say this — no one does; its FOSS, and some damn good FOSS at that!):

```bash
nix run github:SevenAteNein/OpenTeX#opentex-full  # with TeX Live (medium scheme)
nix run github:SevenAteNein/OpenTeX               # uses the TeX on your PATH
```

If Nix says that `nix-command` or `flakes` is disabled, add `--extra-experimental-features "nix-command flakes"` after
`nix`. On a Mac, the first start also puts OpenTeX into *Applications*. That app starts the version that ran last, so
`nix run --refresh github:SevenAteNein/OpenTeX` updates it.

**NixOS, nix-darwin, and home-manager**, in your `flake.nix`:

```nix
inputs.opentex.url = "github:SevenAteNein/OpenTeX";
```

and in a module that gets `inputs` (through `specialArgs`, or `extraSpecialArgs` in home-manager):

```nix
environment.systemPackages = [ inputs.opentex.packages.${pkgs.system}.opentex-full ];  # NixOS, nix-darwin
home.packages = [ inputs.opentex.packages.${pkgs.system}.opentex-full ];               # home-manager
```

Then update and rebuild:

```bash
nix flake update opentex
sudo nixos-rebuild switch --flake .   # NixOS
sudo darwin-rebuild switch --flake .  # nix-darwin
home-manager switch --flake .         # home-manager
```

On a Mac, OpenTeX.app is then in *Applications/Nix Apps* (nix-darwin) or *Home Manager Apps*.

TeXmacs, Typst, Pandoc, and Qt come from nixpkgs. A [weekly job](.github/workflows/update.yml) moves them to their newest
versions if OpenTeX builds and passes its tests with them. Add `inputs.opentex.inputs.nixpkgs.follows = "nixpkgs"` to use
your own instead.

#### One copy at a time

Every rebuild keeps the system before it as a *generation*, so that you can go back. Each of them has its own OpenTeX in
`/nix/store`, and on a Mac, *Open With* may list all of those. To keep only the two newest generations, once:

```bash
sudo nix-env --profile /nix/var/nix/profiles/system --delete-generations +2  # NixOS, nix-darwin
nix-env --delete-generations +2                                              # nix profile, nix-env
home-manager expire-generations "-7 days"                                    # home-manager, by age
sudo nix-collect-garbage                                                     # deletes what nothing needs any more
```

This is about the whole system, not only OpenTeX: you can no longer go back to the generations that are gone. To have it done at
every rebuild on a Mac, add this to your nix-darwin configuration, in a module that gets `config`. Its second half removes the
copies in the store from *Open With*, so that only the one in *Applications* is left:

```nix
system.activationScripts.postActivation.text = ''
  echo "keeping two generations, and collecting garbage..." >&2
  ${config.nix.package}/bin/nix-env --profile /nix/var/nix/profiles/system --delete-generations +2 || true
  ${config.nix.package}/bin/nix-store --gc > /dev/null || true

  user=${config.system.primaryUser}
  for app in /nix/store/*-opentex-*/Applications/OpenTeX.app; do
    [ -d "$app" ] || continue
    launchctl asuser "$(id -u -- "$user")" sudo --user="$user" -- \
      /System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -u "$app" || true
  done
'';
```

On NixOS, `programs.nh.clean = { enable = true; extraArgs = "--keep 2"; };` does it on a schedule.

#### An older version

Any version can be had, even one that has never been on your computer: Nix builds it from its commit. The titles in the
[list of commits](https://github.com/SevenAteNein/OpenTeX/commits/main) begin with the version, and the button beside each copies
its hash. To try one, without changing what is installed:

```bash
nix run github:SevenAteNein/OpenTeX/5244141  # OpenTeX 0.20.7
```

To stay with it, pin it in the folder of your flake, and rebuild as above. `nix flake update opentex` returns to the newest:

```bash
nix flake lock --override-input opentex github:SevenAteNein/OpenTeX/5244141
```

If you had the version before, and its generation is still there, you can also return to that whole system without a build:

```bash
sudo darwin-rebuild --rollback         # nix-darwin; --list-generations and --switch-generation 12 for a certain one
sudo nixos-rebuild switch --rollback   # NixOS
nix profile rollback                   # nix profile
```

Before you go back, close OpenTeX. Your projects and settings stay as they are; an older version ignores settings that it does not know.

### Ubuntu and Debian

Ubuntu 24.04 or Debian 13, and newer:

```bash
sudo apt install pipx perl wget libegl1 libfontconfig1 libglib2.0-0 libdbus-1-3 libgssapi-krb5-2 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 libxkbcommon-x11-0
pipx install "opentex[all] @ https://github.com/SevenAteNein/OpenTeX/archive/main.zip"
pipx ensurepath
```

### Fedora and RHEL

On RHEL and its relatives (10 or newer), run `sudo dnf install epel-release` first.

```bash
sudo dnf install pipx perl wget fontconfig dbus-libs xcb-util-cursor xcb-util-keysyms xcb-util-wm mesa-libGL mesa-libEGL libxkbcommon-x11
pipx install "opentex[all] @ https://github.com/SevenAteNein/OpenTeX/archive/main.zip"
pipx ensurepath
```

### Arch

```bash
sudo pacman -S --needed python-pipx perl wget fontconfig glib2 dbus xcb-util-cursor xcb-util-wm xcb-util-keysyms libxkbcommon-x11
pipx install "opentex[all] @ https://github.com/SevenAteNein/OpenTeX/archive/main.zip"
pipx ensurepath
```

### FreeBSD

Qt and TeX come from the packages here:

```bash
sudo pkg install py312-pipx py312-pyside6 py312-pymupdf latex-biber texlive-full
pipx install --system-site-packages "opentex @ https://github.com/SevenAteNein/OpenTeX/archive/main.zip"
pipx ensurepath
```

### macOS without Nix

With [Homebrew](https://brew.sh/):

```bash
brew install pipx
pipx install "opentex[all] @ https://github.com/SevenAteNein/OpenTeX/archive/main.zip"
pipx ensurepath
```

### Windows

In PowerShell or the Terminal. Open a new window after the first command, and after the last:

```powershell
winget install -e --id Python.Python.3.13
```

```powershell
py -3.13 -m pip install --user pipx
py -3.13 -m pipx install "opentex[all] @ https://github.com/SevenAteNein/OpenTeX/archive/main.zip"
py -3.13 -m pipx ensurepath
```

`opentex-gui` starts it without a console window.

### After installing with pipx

Open a new terminal and start it with `opentex`. On Linux and BSD, that also adds OpenTeX to the app menu; on a Mac, to
*Applications*. `pipx upgrade opentex` updates it (`py -3.13 -m pipx upgrade opentex` on Windows), and `opentex doctor`
shows what it found.

### Prebuilt apps

The [Desktop builds](.github/workflows/release.yml) workflow makes apps that need nothing else, not even Python, for
Linux (x86-64), macOS (Apple Silicon, and Intel from macOS 12), and Windows (x64). TinyTeX is in them, with the packages of all templates,
so the first document compiles without a download. The apps are not signed: on macOS right-click → Open the first time; on
Windows choose *More info → Run anyway*.

**Windows 7 and 8** get builds of their own, in 64 and 32 bits, on the last Python and Qt that run there. They have not been
tried on a real Windows 7 yet; [packaging/legacy](packaging/legacy/README.md) says what differs. Windows XP is out of
reach: no Qt or Python that OpenTeX could use runs on it.

### Tablets

Previews for iPad and Android tablets are in [mobile](mobile/README.md): LaTeX with TeX Live, Typst, R code in
documents, and exports by Pandoc, all inside the app and without the internet, and co-working with the desktop app. They are not in any store yet, but can be built and tried from there.

### Updating

When OpenTeX starts, it looks for a newer version and offers it at the bottom right of the main screen. *Update now* does
what fits the way that you installed it, and so does `opentex update` in a terminal:

| Installed with | What happens |
| --- | --- |
| `nix run` | builds the newest version; on a Mac, the app in *Applications* starts that one from then on |
| `nix profile` | `nix profile upgrade` |
| NixOS, nix-darwin, Home Manager | shows the commands for your flake and runs them in a terminal if you like |
| pipx, pip | `pipx upgrade`, `pip install --upgrade` |
| Prebuilt app | downloads the newest [release](https://github.com/SevenAteNein/OpenTeX/releases), compares its checksum, and takes the old app's place |
| A clone of this repository, or a distribution's package | says so; `git pull` or the package manager updates it |

A new version is offered only once it has been built and tested on Linux, macOS, Windows, and Nix. Until then, *Settings → General* and
`opentex update` say that it has not passed yet, and an open OpenTeX looks again every 20 minutes.

After an update in a terminal, OpenTeX asks there whether to restart: it saves your open documents, closes, and the new
version opens with the same project. `opentex relaunch` asks the same at any time.

*Settings → General* turns the search off, starts one, and has a second choice that is off at first: OpenTeX stays for up
to five minutes after you close it, without a window, and installs what is new. Looking for updates is one request to
GitHub, and two more if there is a new version. They contain nothing about you or your computer except what every request does, its IP address.

## How to use

```bash
opentex                         # open the app
opentex ~/Papers/thesis         # open a project folder (or a .tex or .zip file)
opentex new "My paper" -t ieee  # create a project from a template
opentex templates               # list templates
opentex compile ~/Papers/thesis # compile and print problems (add --json for tools)
opentex import overleaf.zip     # import an Overleaf "Download → Source" archive
opentex update                  # install the newest version, then offer to restart
opentex doctor                  # show which TeX tools were found
opentex install-tex             # set up TinyTeX, for those without a TeX
opentex install-desktop-entry   # add OpenTeX to the app menu and docks (Linux, BSD; pip installs)
```

| Action | Shortcut |
|---|---|
| Compile / stop | <kbd>Ctrl+Enter</kbd> |
| Save (compiles, too, if that goes by itself) | <kbd>Ctrl+S</kbd> |
| Cursor → PDF | <kbd>Ctrl+Alt+J</kbd> · PDF → source: double-click (a zoomed PDF goes back to its width first) |
| Link PDF and source scrolling (on / off) | <kbd>Ctrl+Alt+L</kbd> |
| Command palette · quick open | <kbd>Ctrl+Shift+P</kbd> · <kbd>Ctrl+P</kbd> |
| Bold · italic · underline · strikethrough | <kbd>Ctrl+B</kbd> · <kbd>Ctrl+I</kbd> · <kbd>Ctrl+U</kbd> · <kbd>Ctrl+Shift+X</kbd> |
| Formula editor | <kbd>Ctrl+Alt+F</kbd> |
| Asset wizard | <kbd>Ctrl+Alt+G</kbd> |
| Comment out | <kbd>Ctrl+/</kbd> |
| Find · replace · go to line | <kbd>Ctrl+F</kbd> · <kbd>Ctrl+H</kbd> · <kbd>Ctrl+G</kbd> |
| Completion | <kbd>Ctrl+Space</kbd> (also opens by itself after `\`, `{`, and `,`) |
| Save version | <kbd>Ctrl+Alt+S</kbd> |
| Source larger · smaller | <kbd>Ctrl+Alt+=</kbd> · <kbd>Ctrl+Alt+-</kbd> |
| PDF larger · smaller; the console if the cursor is in it | <kbd>Ctrl+=</kbd> · <kbd>Ctrl+-</kbd> |
| Comment on the selection | <kbd>Ctrl+Alt+M</kbd> |
| Show or hide the compiler's output | <kbd>Ctrl+Alt+O</kbd> |
| AI assistant panel | <kbd>Ctrl+Alt+A</kbd> |

A project is a folder with your sources plus `.opentex/` (`project.json` with the name, main document, engine,
bibliography tool, and backend; `history/`) and `.tmp/` with the build files. Delete both and the folder is plain LaTeX
again.

### The Asset wizard

The picture button beside Σ opens it, in LaTeX and Typst documents, on tablets too. You never need it: all it does is write into your source, and it
leaves alone what it does not know.

- **What is there:** on the left are the figures, tables, or ornaments of the open file, with their lines. A click goes there
  and shows what can be changed. Each change stands in the source at once, and *Undo* takes it back.
- **Figures:** the picture, its width, crop, and rotation, a description for screen readers, caption, and label. *Position* is
  where TeX finds room, exactly here, across both columns, or on one side with the text around it. A picture from elsewhere is
  copied into the project's `figures` folder. Pictures side by side share one caption, or have one each: *Captions* switches
  between the two, and takes the words along. If you change a label, the references to it in the same file go along.
- **Tables:** write into the cells, or paste them from a spreadsheet. Rows, columns, merged cells, alignment, and lines. A
  cell can hold a table of its own, as deep as you like: put one in, open it, work in it as in any other, or turn it back into
  text. A table with something that is not a plain grid keeps its cells to the source.
- **Fleurons & dingbats:** 440 of them, from the packages adforn, fourier-orns, pifont, and pgfornament, in the line or
  between paragraphs; and a large first letter for the paragraph at the cursor (lettrine), with its height, margin, and spacing.

Packages that are missing go into the preamble. Typst has no packages for the ornaments: those you use go into the project's
`ornaments` folder as small SVG pictures, and the large letter comes from the package *droplet*. Typst also has no word for
some things, such as text around a figure or cropping, which the wizard leaves out there. On tablets, LaTeX documents have
the ornaments of pifont and pgfornament.

- **Forms & fields:** text, boxes to tick, and choices that PDF viewers fill in, and lines, boxes, one box for each letter (which
  programs that read handwriting need), and signature lines for a pen. In Typst documents, only the latter.

### Parse a file

*Parse a file* on the main page, *File → Parse a file…*, or `opentex parse paper.pdf` makes a project of a document. The original
stays as it is, and the project opens as soon as it is done.

| What | How |
| --- | --- |
| PDF | by OpenTeX itself, from the places of the signs on the page: columns, headings, paragraphs across pages, lists, tables, figures, footnotes, references, and links |
| DOCX, ODT, RTF, EPUB, HTML, Markdown, and others | by [Pandoc](https://pandoc.org/), with their paper, margins, and pictures |
| DOC, FODT, WPD, Pages, and other old or rare ones | by [LibreOffice](https://www.libreoffice.org/), if it is installed, and then by Pandoc |

- **Formulas** of a PDF are put together from their signs, and each is compiled and compared with the original. One that does not
  come out the same is a picture of the original, with a `#TODO` beside it. Without TeX on the computer, nothing is compared.
- **Forms:** fields of a PDF form stay fields, and lines and boxes for a pen are known again. Underlined words, lines above
  footnotes, and those of tables and running heads are not taken for fields.
- **Running heads and page numbers** are left out, as LaTeX makes its own, and so is the list of contents: `\tableofcontents` makes it.
- **Scans:** OpenTeX recognizes the text of pages that are only pictures, with [Tesseract](https://github.com/tesseract-ocr/tesseract),
  in 42 languages. English and German come with the app, and what another language needs is fetched once. With `opentex parse`, say
  `--ocr de,en`. Compare the result with the original: no recognition is without mistakes, and pictures in a scan are not taken over.
- **What does not work:** slides and posters, whose parts stand
  freely on the page, come out as text one after the other. Fonts and colours stay behind.

Nothing of your document leaves your computer.

### Formulas and macros

**The formula editor** (Σ, beside undo and redo) takes up the formula at the cursor, or begins a new one. Click the pieces
together, or type: `^` and `_` make scripts, `\` begins a command, <kbd>Tab</kbd> goes to the next empty place, and
<kbd>Space</kbd> leaves one. As in MathType, <kbd>Ctrl+F</kbd> makes a fraction, <kbd>Ctrl+R</kbd> a root,
<kbd>Ctrl+H</kbd> and <kbd>Ctrl+L</kbd> scripts, <kbd>Ctrl+9</kbd> parentheses, and <kbd>Ctrl+G</kbd> followed by a letter a
Greek one. The source below follows, and can be written in as well. What the editor does not know is kept as it is. It
writes LaTeX, Plain TeX, ConTeXt, or Typst, as the document needs, and adds missing packages to a LaTeX preamble. In Typst
documents, a name such as `alpha` becomes its symbol with the space after it, and TeX that you paste becomes Typst.

Its *Logic* tab goes from classical logic by way of proofs, forms of argument, and modal, linear, and other logics to fuzzy
logic. *Archive* saves the formula for later, and lists those you saved with their code, date, and time: click one to put it
in at the cursor, in the document's own language. The archive belongs to you and not to a project, and stays on this device.

**The *Macros* menu** has bold, italic, underline, and strikethrough in the words of each format, and macros of your own: a
name, what goes before and after the selection, and a shortcut if you like.

### Other formats

Every format can become every other. LaTeX, AMS-LaTeX, and REVTeX are the same language: changing between them offers to
change the document class, and moves authors and the abstract to where that class wants them. All others are translated:

| Format | Read and written by | What to know |
|---|---|---|
| LaTeX, AMS-LaTeX, REVTeX | Pandoc, or TeXmacs on the way to and from TeXmacs | commands of common packages (siunitx, enumitem, csquotes, natbib, tcolorbox, Beamer …) are said in LaTeX's own words first |
| Typst | Pandoc | |
| Plain TeX, ConTeXt | OpenTeX itself | they get citations and the bibliography written out, as they have no BibTeX of their own here |
| GNU TeXmacs | TeXmacs | where it would lose words, OpenTeX goes by way of Pandoc instead |

Text, headings, lists and how they count, tables, figures, footnotes, formulas and their numbers, references, citations,
links, code, the title block with each author's addresses, e-mail, and notes, TikZ drawings, and the language come along. The tests pass one document through all 42 ordered pairs of formats, one after
the other, and compare it with the original after every step. The design does not come along: colours, fonts, columns, and spacing.
What else is lost is named when it happens, such as commands nobody knows.

**Drawings.** ConTeXt and Plain TeX get the TikZ code itself, with its libraries, colours, and styles. Typst and TeXmacs cannot run it:
OpenTeX compiles each drawing and puts the picture into the folder `drawings`, with its code beside it (`main-1.pdf`
and `main-1.tikz`). To change such a drawing, edit the `.tikz` file and compile it with LaTeX. On the way back to TeX the code
returns to the document. A drawing that ConTeXt or Plain TeX cannot draw, or that is wider than their page, becomes a picture there, too.

**Authors.** Every journal's class has its own commands for names, affiliations, e-mails, ORCID iDs, and footnotes. OpenTeX reads them all into the
same record and writes them as the other format wants them. What only one journal asks for, such as subject classes, becomes a line of text.

The original is never changed. The translation is a file beside it (`main.typ`, `main.tm`, or `main-from-typst.tex` if
that name is taken), and becomes the main document. Read it through before you rely on it.

A TeXmacs document has no source and preview side by side: you write on the page. OpenTeX runs TeXmacs,
unmodified, in the background and shows its page, caret, and menus; they talk over a local connection that needs a
secret made for each start. Its fonts, buttons, and menus are in the toolbar, with *Citations* for the sources of your
`.bib` files, and its *Edit* menu is part of the window's own. *Refresh!* updates the references, contents, and
bibliography, and makes the PDF. What TeXmacs has only as a window or a
toolbar of its own needs TeXmacs itself: search and replace, spelling, preferences, and the dialogs for paragraphs,
pages, tables, and macros. [Comments](#comments-and-chat) work on the page itself. Linked scrolling and writing together
need a text source, so they do not work there. TeX and ConTeXt write down, as SyncTeX, where each line went. For Typst documents, OpenTeX finds it out by itself:
it asks Typst about a marked copy, beside the run that makes the PDF.

<p align="center"><img src="docs/screenshots/texmacs.png" alt="Writing in GNU TeXmacs inside OpenTeX" width="100%"></p>

### Exporting

The button beside the project options exports the document; so do *File → Export as* and
`opentex export path/to/project -o thesis.docx`.

| Format | Made from | What to expect |
|---|---|---|
| PDF, SVG | the compiled pages | exactly what you see; SVG makes one picture per page, in a folder if there are several |
| EPUB, ODT, DOCX, PPTX, OpenDocument | the sources, by [Pandoc](https://pandoc.org/) | text, headings, tables, formulas, pictures, TikZ drawings (as pictures), and citations, but not the look. Some own macros get lost, and PPTX shows no pictures within a line of text; every other picture has a slide of its own. *OpenDocument* is the same as ODT in a single XML file (`.fodt`) |
| HTML (HTML5), XHTML | the sources, by Pandoc | one page with its pictures inside and the formulas as MathML |
| XML, DocBook, TEI | the sources, by Pandoc | for other programs and archives; XML is JATS, which journals use. Pictures go into a folder beside the file |
| YAML | the sources, by Pandoc | the title, authors, and abstract, then every heading, paragraph, formula, list, and table in order |
| MathML | the sources, by Pandoc | each formula as a file of its own (`.mml`), in a folder if there are several |
| ASCIIMath | the sources, by Pandoc and OpenTeX | every formula on a line of its own between backticks, in one text file (`.asciimath`) |

The project itself, with all its sources, can be packed as ZIP, which Overleaf reads, or as TAR, alone or compressed with gzip, bzip2, or xz.

OpenTeX says how many formulas, drawings, and pictures did not come along. Read the result through before you send it to somebody.

### Permissions and scripts

The popover under the sliders button decides, for each project folder, whether the document may use shell escape
(`\write18`), which [embedded code](#embedded-code) runs, and whether your bash scripts do. All of it is off at
first and stored in your own settings, so a project you downloaded cannot turn it on, and it is off while you co-work.
Without shell escape, ConTeXt runs in its sandbox.

Scripts live in the `scripts` folder of the config directory (*Open scripts folder*): `pre-*.sh` run before a compile,
`post-*.sh` after it, with `OPENTEX_PROJECT`, `OPENTEX_MAIN`, `OPENTEX_BUILD`, `OPENTEX_PDF`, and `OPENTEX_OK` set.

### Embedded code

| Language | In the document | Needs |
|---|---|---|
| R | `<<…>>=` … `@` (knitr) | R with knitr |
| Python, SymPy | `\usepackage{pythontex}`, then `\begin{sympycode}`, `\sympy{…}`, `\py{…}`, and the rest of [PythonTeX](https://ctan.org/pkg/pythontex) | Python with SymPy and Pygments, and the package |
| SageMath | `\usepackage{sagetex}`, then `\sage{…}`, `\begin{sageblock}`, and the rest of [SageTeX](https://doc.sagemath.org/html/en/tutorial/sagetex.html); or PythonTeX's `\begin{sagecode}` | [SageMath](https://www.sagemath.org/), and its `sagetex.sty` where TeX finds it, for example in the project |
| Racket | `\begin{racketcode}` … `\end{racketcode}`, whose output goes into the text, and `\racket{(expt 2 10)}` for a value | [Racket](https://racket-lang.org/) |
| Scribble | `\begin{scribble}` … `\end{scribble}`, a passage in Scribble's own markup | Racket |
| Maple | `\begin{maplecode}` … `\end{maplecode}`, and `$\maple{int(x^2, x)}$` for a result as TeX | Maple |
| Wolfram | `\begin{wolframcode}` … `\end{wolframcode}`, whose `Print` goes into the text, and `$\wolfram{Integrate[x^2, x]}$` for a result as TeX | Mathematica, or the [Wolfram Engine](https://www.wolfram.com/engine/) with WolframScript |

What an earlier piece defines, a later one can use. Until you permit a language, its code is shown as text and nothing runs.
Errors name the line in your source; for R, positions refer to the knitted copy.

## MCP server

MCP, the Model Context Protocol, is a common language in which AI programs ask other programs for help. *Settings → AI → Open an
MCP server* opens such a server in OpenTeX, and shows its address: a click copies it. Then give it to your program, for example:

```bash
claude mcp add --transport http opentex "http://127.0.0.1:47391/mcp/…"  # Claude Code
```

A program without an MCP client gets everything it needs by opening the address: what the server can do, and how to ask it.

Others, such as Cursor, take it as `{"mcpServers": {"opentex": {"url": "http://127.0.0.1:47391/mcp/…"}}}`. Below the address, the
settings say which programs have been connected within the last ten minutes, by the names that they give themselves.

These programs can see the project that is open, its files, outline, and problems, what you have selected, and they can compile it.
A second checkbox, off as well, lets them change and create text files. That happens in the editor, where you see it and can undo
it, and the provenance has their name. From the first such change on, the project's own scripts and embedded code do not run until
you open it again, as if somebody else were working on it with you.

Only programs on your computer can reach the server, and only with the secret in its address; it turns requests from web pages away.
The address stays the same from one start to the next, unless another OpenTeX is open already. What a program reads, it may send to
the makers of its AI.

## The files of a project

The Files column draws the project as a tree. The capsule beside a name says what a file or folder is to the document. OpenTeX finds that out
by following `\input`, `\include`, `\subfile`, `\import`, and Typst's `#include` from the main document, and by looking at names and contents:

| Capsule | What it is |
| --- | --- |
| ROOT | The main document |
| FORMAT | Loads packages and sets up the look: a preamble, or the `.sty` or `.cls` with the main document's name |
| ALIASES & MACROS | Consists mostly of definitions (`\newcommand`, `\def`, and so on), or is called `aliases`, `macros`, or `commands` |
| BRANCH | A folder with a part of the document in it |
| BRANCH CONFIG | A file with next to no text of its own that reads the files of a branch |
| LEAF | Text that the main document or a branch reads |
| GRAPHIC EMBEDS | A folder of pictures or fonts |
| BIB'GRAPHY | A `.bib` file |
| PKG. SOURCE | Other packages, classes, and styles that come with the project |
| PIDGIN CONFIG | microtype's settings for one font (`mt-….cfg`) |
| MAKEFILE | Instructions for `make` |

What compiling made is below the wave: the PDF, and TeX's working files. `.aux` is LaTeX's notebook from one run to the next (labels, page numbers,
citations, and the table of contents), `.log` its report, and `.slnc` holds the places of margin notes set with KOMA-Script's `scrlayer-notecolumn`. They can
be deleted, and come back with the next compilations.

## Co-working

![Co-working, with comments and chat](docs/screenshots/co-working.png)

Open the fourth tab of the sidebar and press *Start co-working*, then send the invitation (`opentex://…`) to the others.
They paste it there or under File → Join a live co-working session, with or without the `opentex://`. Everybody gets a full copy of the project, compiles it on
their own machine, and keeps the copy afterwards. There are no accounts and no ports to open.

- **Anywhere, encrypted** (the default) uses [iroh](https://www.iroh.computer/). The connection is encrypted from end to
  end and made directly between the machines where their networks allow it. Where they do not, a relay passes the
  encrypted packets on. Relays see IP addresses and amounts of data, never your text. The public ones are run by iroh's
  makers; Settings → Co-working takes the address of your own. The people you share with can see your IP address.
- **Tailscale only** and **This network only** use no relay and no iroh. The host must be reachable at that address on
  TCP port 6969 (or the next free one). OpenTeX does not encrypt these connections: Tailscale does, a local network does
  not.
- Whoever has the invitation can read and change every file of the project until you stop, so send it privately. Each
  new session has its own. Hidden files and `latexmkrc` are never exchanged, and shell escape and R code stay off meanwhile.
- *Sync*, under the clock → Provenance, gives everybody the host's list of who did what since the project was first
  shared, with the texts before and after each change. That includes what was written and deleted between sessions.
- Three bars at the co-working symbol, and beside everybody's name, say how good the connection is: green up to 150 ms there and back, yellow up to
  400 ms, and red above. A red X means that it failed. Hold the mouse over the symbol for the ping. The host's symbol shows its best connection.
- If a connection is lost, or the host closes the project, go on writing: OpenTeX comes back by itself and puts the changes of
  both sides together. The same invitation leads into the same copy, also on another day. Where both changed the same words, both
  versions are there, one after the other.
- To go on later, the host opens the project and chooses *Continue the last session*. *Stop co-working* ends an invitation for good.
  Until then, what it consists of is kept in OpenTeX's settings folder, readable for you only, and for 30 days at most.
- Files that somebody renames or deletes are renamed or deleted for everybody. What others delete goes to your trash.
- Undo also steps back through the others' edits.

iroh is not published for Windows on ARM and 32-bit systems. OpenTeX works there, but shares and joins only within a
network or Tailscale. Its makers no longer publish it for Intel Macs either: OpenTeX brings
[its own build](.github/workflows/iroh.yml) of their source for those.

## Comments and chat

The speech bubble in the sidebar holds comments. Select a passage and press <kbd>Ctrl+Alt+M</kbd> (or use the editor's
context menu); without a selection the comment is about the caret's line (in a TeXmacs document, its paragraph), on an empty line about the file. The passage is
highlighted, and the comment stays with it while you edit. Comments can be answered, resolved, and deleted.

They are kept in the project's `.opentex/comments.json`, never in the LaTeX sources or the PDF. The people you co-work
with see them, except those marked *Only for me*: these are in `comments-private.json`, which is never sent and which git
ignores. Copying the whole folder copies both.

While co-working there is also a chat below the comments. It is gone when the session ends.

### To-dos

Write `#TODO` or `#TO-DO` in a source, and what is to be done after it on the same line:

```latex
% #TODO: ask the archive for the second volume
```

The outline in the sidebar has two tabs, *CONTENTS* and *TO-DOs*. The second one shows the open file's to-dos below the sections that they are in. A double click on
a to-do goes to it, and so does a single click on its page and line. A single click on its text opens a box with what people say about it. These are ordinary
comments, so the same entry is in *Comments and chat*, and the people you co-work with see it, too.

In TeX documents, a line that begins with `#TODO` needs no `%`: TeX gets a copy that has one, and your file stays as it is. In Typst, put it in a comment (`//`).

## Colours

Settings → Appearance chooses **Dark**, **Light**, or **Follow the system**, and where the colours come from:

- **Desktop**: the desktop's own colours. Under Noctalia, its current palette, updated live whenever it changes
  (wallpaper colours included); elsewhere the system's light/dark mode and accent colour.
- **OpenTeX** and **Graphite**: the palettes that ship with OpenTeX.
- **Community palettes**: *Download community palettes* fetches the catalogue from
  [noctalia-dev/community-palettes](https://github.com/noctalia-dev/community-palettes) once and keeps a copy; it is
  not bundled with OpenTeX.

*Accent colour* puts another colour in place of the palette's own accent. The colours are in bins of [OKLCH](https://oklch.com), which goes by
what the eye sees: every bin that is shown together is equally light. Scroll, or press the chevrons, for lighter and darker ones; where there is only a dot,
no screen has such a colour. OpenTeX makes the accent a little lighter or darker where it would be hard to see. Its icon goes with the accent while
it runs, and so does the picture that tablets show at the start. Icons in Finder, in Explorer, and on a tablet's Home Screen stay as they are.

The fonts of the titles, menus, and code are chosen there too. Titles and menus are in ABC Arizona Flare if you have it, else in
[Alegreya Sans](https://github.com/huertatipografica/Alegreya-Sans), which comes with OpenTeX.

To let Noctalia drive OpenTeX's colours, add OpenTeX's template to Noctalia's config (`opentex doctor` prints the
template's path; the Nix package also installs it as `share/opentex/noctalia-template.json`):

```toml
[theme.templates.user.opentex]
input_path  = "/path/to/opentex/data/noctalia/opentex.json"
output_path = "$XDG_CONFIG_HOME/OpenTeX/desktop-palette.json"
```

## Plugins

Put a `.py` file in the `plugins` folder of the config directory (`~/.config/OpenTeX` on Linux,
`~/Library/Application Support/OpenTeX` on macOS, `%APPDATA%\OpenTeX` on Windows), or ship a package with an
`opentex.plugins` entry point:

```python
PLUGIN = {"id": "hello", "name": "Hello", "description": "Inserts a greeting."}


def activate(api):
    api.add_command("hello.insert", "Insert greeting", lambda: api.insert_text("Hello, ${1:world}!"), "Ctrl+Alt+H")
    api.on("compiled", lambda ws, result: api.show_message(result.message))
```

The API (`opentex.plugins.PluginAPI`) offers `add_command`, `add_panel`, `add_status_item`, `add_template`, `on`
(events `project-opened`, `project-closed`, `saved`, `compiled`), and editor helpers (`insert_text`, `selected_text`,
`current_text`, `show_message`). Plugins run with the app's permissions: install only plugins you trust.

## Develop

```bash
nix develop                      # or: python -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
                                 # (in fish: . .venv/bin/activate.fish)
pytest                           # core, CLI, and a headless GUI test; TeX tests are skipped without TeX
OPENTEX_TEST_ALL_TEMPLATES=1 pytest -k every   # compile every template
python packaging/make_tinytex.py                # TinyTeX with the templates' packages, for the prebuilt apps
python scripts/build_previews.py                # re-render the template previews after changing a template
python scripts/build_packages.py                # what CTAN says about each package, for the tooltips
python -m opentex                # run from the source tree
```

```
src/opentex/
├── core/        no Qt: project model, templates, LaTeX analysis, log parser, SyncTeX, compiler, zip, history, settings
├── gui/         PySide6 app: dashboard, workspace, editor, PDF view, dialogs, AI panel
├── plugins/     plugin API and built-in plugins
├── ai/          chat clients (standard library only)
├── data/        templates, LaTeX catalog, icon
└── cli.py       the `opentex` command
packaging/legacy/   what lets the same source run on Windows 7
mobile/             the app for iPad and Android tablets
```

PDF pages are rendered with [PyMuPDF](https://pymupdf.readthedocs.io/) (AGPL), or with Qt's QtPdf where PyMuPDF is
not installed.

### Translating

OpenTeX speaks English and German (*Settings → General*). The texts of a language are one gettext file,
`src/opentex/data/languages/<code>.po`, which you can edit with [Poedit](https://poedit.net/) or by hand:

```bash
python scripts/messages.py fr Français   # begin a language
python scripts/messages.py               # after changing texts in the code
```

A language appears in the settings as soon as its file is there; what it lacks is shown in English. The script
keeps the layout, comments, and unfinished translations of a file. In the code, every
text that people see stands in `tr("…")`. The messages of TeX and the other programs stay as they are.

## Roadmap

OpenTeX seeks to do it all! From where things stand now, the developmental road ahead prioritizes adding the following features, though if you have ideas of your own, don't hesitate to develop them and/or make a PR:

### Cross-platform functionality

What the desktop app has and the [tablet apps](mobile/README.md) do not. iPadOS and Android lack the same things, as they share one app inside:

- **Devices** — the apps are for tablets only, and in no store yet. Phones are to come with [2.0](#next).
- **Formats** — GNU TeXmacs, ConTeXt, and Plain TeX. Tablets write LaTeX and Typst, and translate between the two.
- **Exporting** — SVG pictures of the pages, and the archival formats other than .zip.
- **Writing** — the list of changes behind the undo button.
- **Compiling** — live compilation while you type; Tectonic, e-TeX, and Omega; fetching packages that are missing; the choice of a
  TeX distribution; shell escape and scripts; embedded Python, SageMath, Racket, Scribble, Maple, and Wolfram code.
- **PDF** — linked scrolling. (Going from the source to the PDF and back is there.)
- **Projects** — custom templates, templates from Overleaf's gallery, and most of the journals' templates.
- **Co-working** — going on in the background, direct connections without a relay, sessions within a local network or Tailscale, and provenance.
- **The app itself** — the AI assistant, plugins, colour palettes, and an interface in German.

Neither system lets an app start other programs, so what the desktop app runs beside itself has to be built into the tablet apps, as TeX is.
Everything stays on the tablet. The order:

1. **SymPy**, for embedded Python code. Python itself is there already, as are Typst, Pandoc, and R.
2. **GNU TeXmacs** — one of its developers had an [experimental port](https://lists.gnu.org/archive/html/texmacs-dev/2022-01/msg00008.html) running
   in a browser in 2022. To do first: ask the TeXmacs developers what became of it, and whether they would like to continue it together.
   SageMath waits until a port of it is ready for daily use.
3. **Apple Shortcuts**, as an extra — actions of OpenTeX's own, such as compiling a project or fetching its PDF, for automations that people build
   themselves. Nothing in OpenTeX will depend on them.

**Maple and Mathematica are not available on tablets.** They are not open source, so only their makers could bring them. An idea for co-working
sessions: if somebody in the session has one of them on a desktop computer, that computer could run the code and send back the results. It would be
off until its owner allows it for that session, and the owner would see the code before it runs.

### Next

- **1.0.0** — the first public release, with a guided tutorial: a first project, step by step, in the app itself.
- **Tablets** — the rest of the [list above](#cross-platform-functionality), and their stores.
- **2.0.0** — OpenTeX on phones: iPhones and Android phones.
- **Cython** — compiling the parts of OpenTeX's own Python code that would gain from it. Measured first: what is slow because of Python,
  and not because of TeX, Qt, or the disk. The likely ones are the translators between LaTeX, Typst, and TeXmacs, the reader of the
  compiler's log and of SyncTeX, the analysis of the source for the outline and the counts, and the highlighting of large files. The same
  files are to keep running as plain Python, for tablets, Windows 7, and wherever no compiler is at hand.
- **TeXmacs without Nix** — a button that downloads the official GNU TeXmacs, checks it, and sets it up for OpenTeX, for
  pip installs and the prebuilt apps. (The Nix package has it already.)
- **TeXmacs, the rest of it** — search and replace; spell checking; the dialogs for paragraphs, pages, cells, tables,
  colours, metadata, and bibliography styles; the macro editor; the symbols and context buttons of its toolbars;
  its *File*, *View*, and *Help* menus where OpenTeX has nothing of the kind.

### From Texifier

Texifier features that OpenTeX does not have yet (Texifier Connect aside):

- **Typesetting**
  - Live typesetting as you type, with its own fast engine, and a smart typeset that skips steps whose inputs
    did not change (bibliography, index); auto-typeset on a timer; force a full typeset.
  - A manager for the installed LaTeX packages, a TeX distribution health check, and a picker for a custom
    distribution path.
  - Typesetting in the cloud, for machines without TeX.
  - Build scripts (`.tpbuild`), per project or global, for custom tool chains, with examples such as Word, ePub, and
    minted.
  - Japanese typesetting (pLaTeX / upLaTeX), Sweave, glossaries and nomenclature, and
    index ordering options (letter or word ordering, German ordering).
  - Shared folders for `.bib` / `.bst` files and custom `.sty` / `.cls` files, used by every project.
  - Shell escape on a per-use prompt ("ask when first needed") as well as on / off.
  - Notifications when a typeset finishes; a power-saving policy on battery.
- **Editor**
  - A snippet manager (add and edit snippets, with a hotkey) and editable autocompletion lists.
  - Spelling and grammar checking as you type.
  - Editor themes chosen separately from the interface colours.
  - Soft wrap with a hanging indent, and a hard 80-column wrap.
  - Indent / unindent block, upper / lower / capitalise, and jump back / forward through recent positions.
  - File encodings: reopen with another encoding, convert line endings.
  - Inserting images from a browser of the project's images.
- **Outline and search**
  - More marker sets (labels, citations, figures, tables) in the outline, with tag search and
    options for how deep the outline goes.
  - Project-wide search and replace with regular expressions, and a quick jump to any file, label, citation, section
    or line.
- **PDF viewer**
  - Page layouts: single page, continuous, two pages with a cover page, and a thumbnail grid.
  - Single-click sync between editor and PDF.
  - Detaching the PDF into its own window, e.g. for a second monitor, and a slideshow mode for Beamer talks.
  - Printing the PDF or the source.
- **Projects and files**
  - An organiser window with favourites and recent documents.
  - Dropbox and WebDAV file storages, synced for offline work.
  - Exporting a project as a folder, and sending the PDF, the sources, or a zip by email.
  - Backing up and restoring settings, and resetting the workspace cache.
- **Elsewhere**
  - Apps for iPad and iPhone, with an extra keyboard row for LaTeX.
  - Scripting (AppleScript on macOS); for OpenTeX this could be D-Bus on Linux.
  - A built-in help centre and a guided tour; interface translations (Catalan, German, Italian, Japanese,
    Portuguese, Russian, Chinese).

### From TeXstudio

[TeXstudio](https://www.texstudio.org/) features that OpenTeX does not have yet, beyond those the other lists name:

- **Preview**
  - A selection, formula, or table compiled by itself and shown below its lines, in a tooltip, or in the PDF pane;
    colours and images previewed on hover.
- **Editor**
  - Several cursors at once, and rectangular selections.
  - Folding of sections, environments, and groups, and of ranges marked with `%BEGIN_FOLD` / `%END_FOLD`.
  - Bookmarks in the margin, numbered or not, and jumping between them.
  - Renaming an environment in its `\begin` and `\end` at once; removing a command or environment but keeping what is in
    it; closing whatever is still open.
  - Completing a command around the selected text, which becomes its first argument.
  - Pasting plain text with LaTeX's reserved characters escaped, and title case that leaves small words and acronyms
    alone.
  - Two files side by side.
- **Tables, images, and formulas**
  - Commands for a table's source: add, remove, cut, and paste rows and columns, add or remove `\hline`, align the `&`s,
    and restyle the whole table after a template.
  - Wizards for new documents, tables, arrays, `tabbing`, and Beamer; one for images that opens when you drop or paste
    one, and that edits an `\includegraphics` already there.
  - Favourites and most-used symbols in the symbol palette, and inserting a symbol as Unicode.
- **Checking**
  - Unknown commands, unknown options, math commands outside math, and table rows with the wrong number of columns,
    marked as you type.
  - Grammar through a local [LanguageTool](https://languagetool.org/) server; repeated and imprecise words without one.
- **Large documents**
  - Every place a label is used, and renaming it everywhere.
  - One table of contents across all included files, with the appendix set apart.
- **Macros**
  - Macros of environments or scripts, with an abbreviation, run by what you type (a regular
    expression, if wanted only in math, comments, or a given environment) or by events such as opening a file; import,
    export, and a public collection to fetch them from.
- **Compiling**
  - Your own commands and chains of commands, single steps run by hand, and external PDF viewers.
  - More magic comments: the spelling language, the encoding, the root document, and the bibliography program.
  - Commands of your own packages described in `.cwl` files, for completion and checking.
- **PDF viewer**
  - A magnifier; a grid of any number of columns and rows; a laser pointer when presenting; copying the coordinates of a
    point, for TikZ and margins.
- **Files and settings**
  - The open files saved as a session, to return to later.
  - A Git panel with staging, branches, and history.
  - BibTeX entries inserted from a menu by type, with the unused fields cleaned away afterwards.

### From Enter TeX

[Enter TeX](https://gitlab.gnome.org/World/gedit/enter-tex) (once LaTeXila, then GNOME LaTeX) is a small editor, and
most of what it has is here already or in the lists above. What is left:

- Menus of the usual LaTeX commands by kind (sections, lists, environments, fonts and sizes, accents, spaces,
  delimiters, slides), each with its plain name beside the command.
- A LaTeX reference to look things up in, offline.
- Selecting, commenting out, or deleting a whole section, figure, or table from the outline, and opening the file or image
  an entry there refers to.
- PDFs by way of PostScript (`latex`, `dvips`, `ps2pdf`), for PSTricks, and DVI or PostScript as the result.
- Cleaning up build files by itself when a document is closed, with a list of what counts as one.
- A backup copy of each file as it was before saving; a document moved to a window of its own.
- A setting for how many letters it takes until completion opens.

### From LyX

Down the line, and ambitious: everything [LyX](https://www.lyx.org/Features) can do that OpenTeX cannot yet.

- **Writing LaTeX without seeing it**
  - A visual editor for LaTeX documents, in which the structure shows and the code does not, with plain LaTeX anywhere
    it is wanted. (On TeXmacs pages this works already; there it is not LaTeX.)
  - Formulas drawn and edited within the text itself, without the formula editor's window; equation arrays, theorems,
    algorithms, and your own math macros the same way.
  - Tables edited in place: merged and multi-row cells, borders, long tables, column types.
  - Settings that several figures share, in the Asset wizard.
  - Formulas passed to a computer algebra system (Maxima, Octave, Maple, Mathematica) and back.
- **Structure**
  - Modules that add to any document class: endnotes, linguistic glosses, theorem styles, LilyPond music, noweb.
  - Named character styles, and custom ones, that mean something rather than look like something.
  - Moving and nesting whole sections from the outline.
  - Child documents with a master, compiled alone or together.
  - Dialogs for labels, references, citations, index and nomenclature entries, and hyperlinks.
- **Revising**
  - Change tracking with authors, to accept or reject one by one, and to show in the PDF.
  - Comparing two documents into one with tracked changes.
  - Branches: several versions of a text in one document, switched on and off per output.
  - Notes in the text that can also be printed, or greyed out.
  - Version control from the menu: Git, Subversion, RCS.
- **Languages**
  - Several languages and scripts in one document, each with its own hyphenation, quotation marks, and spelling;
    right-to-left writing (Arabic, Hebrew) and CJK in the editor.
  - A thesaurus.
- **Formats**
  - Export to RTF and plain text, and import from DocBook, HTML, OpenDocument, and Word, with converters you can set up
    yourself. PDF bookmarks and document information from a dialog.
  - Previews for more image formats: EPS, XFig, Dia.
  - Opening and saving LyX' own `.lyx` files.
- **Interface**
  - Every command bound to any key, with ready-made sets of key bindings, and toolbars to arrange.
  - A document settings dialog instead of a preamble: class, fonts, margins, language, numbering, bibliography, PDF.
  - Any part of a document previewed in place, without compiling all of it.

### From other editors

What these have for TeX and Typst that OpenTeX does not, beyond the lists above. A feature that several share is named once.

- **[AUCTeX](https://www.gnu.org/software/auctex/)** (Emacs)
  - Formulas, figures, and headings replaced by their preview within the source itself, and shown as code again when the
    cursor enters them.
  - Commands displayed as what they mean (α for `\alpha`, a real superscript for `^2`) while the file stays TeX.
  - Prompts for each argument of a command or environment, learnt from the packages the document loads; a one-key math mode.
  - RefTeX: labels made by themselves with a prefix for their kind, and a menu of all labels or citations with their context.
- **[Authorea](https://www.authorea.com/)**
  - LaTeX, Markdown, and rich text side by side in one article, block by block.
  - Data, code, and notebooks kept behind the figures they made.
  - A preprint with a DOI, and submission to a journal from the editor.
- **[Bibby AI](https://trybibby.com/)**
  - Citations found for a passage in Semantic Scholar and CrossRef, checked, and added to the `.bib` file.
  - Tables, equations, and TikZ drawings from a description; an abstract from the text; a review before submission.
- **[CoCalc](https://cocalc.com/)**
  - SageTeX, and Jupyter notebooks beside the document.
  - Errors and positions of knitr documents traced back to the lines of the `.Rnw` file.
  - A slider through every past state of a document, with its PDF.
- **[Gummi](https://github.com/alexandervdm/gummi)**
  - The bibliography checked and listed in a tab of its own, with its entries inserted at a click.
- **[Kile](https://kile.sourceforge.io/)**
  - Files that are missing or not used by the project pointed out; a project's extra files packed for submission.
  - A *mouse-over* preview of images named in the source, and references completed with the section they are in.
- **[LaTeX Pro](https://plugins.jetbrains.com/plugin/33154)** and **[TeXiFy](https://plugins.jetbrains.com/plugin/9473-texify-idea)** (JetBrains)
  - Inspections with a fix at a keystroke: a missing package, `\cite` without a tie, `$$` in LaTeX, a label by the wrong
    convention.
  - A formatter for `.tex` and `.bib` files with a style per project; run configurations.
  - Going to a command's definition within the project or the package that has it, and its documentation from there.
- **[LaTeXWriter](https://latexwriter.com/)**
  - A keyboard of symbols on the screen, to be arranged by hand.
- **[Notepad++](https://notepad-plus-plus.org/)**
  - Language definitions of one's own, for dialects of TeX, with colours, folding, and completion.
  - Macros recorded from what is typed, and played as often as wanted.
- **[Overleaf](https://www.overleaf.com/)**
  - A visual editor with tracked changes in the same document as the code, and comments resolved within a review panel.
  - A history of labelled versions that several people made, with the differences shown.
  - References synced from Zotero, Mendeley, and Papers; projects synced with Git and GitHub.
  - Fast draft compiles without images, stopping at the first error, and the TeX Live year chosen per project.
  - Symbols found by drawing them or by their name; a word count by section.
- **[Prism](https://openai.com/prism/)**
  - A photo of a formula, a table, or a sketch on a whiteboard turned into LaTeX or TikZ.
  - Dictation, and edits asked for by voice.
- **[Scientific WorkPlace](https://www.mackichan.com/)**
  - Computation on a formula where it stands: evaluate, simplify, solve, integrate, or plot it, with the result behind it.
  - Exams with random numbers and choices, marked by the program.
- **[Sublime Text](https://www.sublimetext.com/)** (LaTeXTools)
  - Environments wrapped around a selection by a short abbreviation; every option chosen per file, project, or person.
  - `texcount`, the package's own PDF manual, and the log's full text from the command palette.
- **[Texmaker](https://www.xm1math.net/texmaker/)**
  - Assistants for Asymptote, MetaPost, PSTricks, and GeoGebra figures, and compiling them.
  - A table of contents of the PDF beside the page, and LaTeX to HTML with a page per section.
- **[TeXnicCenter](https://www.texniccenter.org/)**
  - Output profiles: named chains of programs with their arguments, viewer, and post-processors, chosen from the toolbar.
- **[TeXShop](https://pages.uoregon.edu/koch/texshop/)**
  - Engine files: small scripts, each an engine in the menu, picked by a magic comment.
  - A matrix panel and a LaTeX panel of one's own buttons; the PDF compared page by page with its last version.
- **[TeXworks](https://tug.org/texworks/)**
  - Scripts in Lua, Python, or JavaScript that run at a hook, and a search in the PDF that is also one in the source.
- **[Verbosus](https://www.verbosus.com/)**
  - Compiling without a network on Android and iOS with packages of one's own, and Dropbox or Git on the phone.
- **[Vim and Neovim](https://github.com/lervag/vimtex)** (VimTeX, TexLab, Tinymist)
  - Text objects and motions for commands, environments, delimiters, and formulas; toggling a star, `\left…\right`, a
    fraction, or inline and display.
  - Concealment, and matching of delimiters through the whole construct.
- **[Visual Studio Code](https://code.visualstudio.com/)** (LaTeX Workshop, Tinymist)
  - Recipes for compiling, and a container as the place where TeX runs.
  - Snippets such as `@a` for `\alpha` and `fr` for a fraction, and a panel in which formulas move with their numbers.
  - For Typst: renaming a label or function everywhere, going to its definition, help with a function's arguments, colours by
    meaning, hints for parameters, a formatter, pages exported as images, and a preview that jumps both ways.
- **[WinEdt](https://www.winedt.com/)**
  - Trees of all labels, citations, TODOs, and commands of a project, gathered as one types.
  - Error by error through the log with the source beside it, and a spelling dictionary per document.
- **[WinShell](https://www.winshell.org/)**
  - A form for tables and one for BibTeX entries, with every program's arguments set per project.
- **[MathType](https://www.wiris.com/en/mathtype/)**
  - Formulas written by hand, and formulas pasted as MathML, from Word, or from the web.
  - Palettes to arrange, favourites with a shortcut each, and sizes and spacing for a whole document.
  - Numbers and references to a formula inserted along with it, and all of a document's formulas changed at once.

### From TexIt

TexIt features that are not in this preview yet:

- The in-app TeX Live (WebAssembly) and the self-hostable compile server.
- AI agent mode with project tools and reviewable diffs, inline edits, and ghost-text completion; an MCP client;
  subscription CLIs (Codex, Claude Code, Gemini).
- More built-in plugins (table generator, BibTeX lookup by DOI / arXiv / ISBN, snippets manager, lorem ipsum, zen mode),
  KaTeX math preview on hover, Vim and Emacs keymaps, Spanish interface.

## License

OpenTeX is free and open-source software: you can redistribute it and/or modify it under the terms of the GNU Affero General Public
License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later
version. See [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md) if you'd like to know more.
