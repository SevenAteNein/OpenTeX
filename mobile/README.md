# OpenTeX for tablets

Previews for iPad (iPadOS 17 and later) and Android tablets (Android 10 and later). They are not in any store yet.

Neither system lets an app start other programs, such as a TeX distribution, and Qt for Python does not run on iPads. So
the tablets get an app of their own, `web/`, inside two thin shells, `ios/` and `android/`. TeX is in it: TeX Live 2026
compiled to WebAssembly by [TeXlyre](https://github.com/TeXlyre/texlyre-busytex). Everything happens on the tablet. The
app goes online for two things only: when it starts it asks GitHub for a newer version, which *Settings* can turn off,
and co-working, once you share a project or join one.

| It can | It can't yet |
|---|---|
| Start projects from the 15 templates, import a .zip (from Overleaf, too), or copy a folder in | Typst, TeXmacs, custom templates |
| Open a .tex file from another app with *Open with* | The AI assistant |
| Edit with syntax colours, undo and redo, saving as you type | Linked scrolling, completion, spell checking of its own |
| Compile with pdfLaTeX, XeLaTeX, and LuaLaTeX, with BibTeX, Biber, and an index | Provenance |
| Show the PDF, list errors and warnings, go to their lines, and follow the cursor | Languages other than English in its interface |
| Keep versions, which the desktop app shows, too | Compile while you type |
| Co-work with the desktop app and other tablets, comment, and chat | Co-work in the background |
| Share the PDF, or the project as a .zip that the desktop app opens as it is | Fetch packages it lacks |

It has the packages of TeX Live's *latexextra* and *fontsrecommended* collections, IEEEtran, and Babel for 14 more
languages.

## Co-working

It is the desktop app's, with the same invitations: either side can share, and either can join, from the co-working tab or
from *Join…* on the main page. The people meet through [iroh](https://iroh.computer), here compiled to WebAssembly. Pages in
an app can't open direct connections, so everything a tablet sends passes through a relay, which sees only encrypted data.
That is slower than a direct connection: expect some 50 KB a second when a project is first copied.

- Keep the app in front. The screen stays on while you co-work, but a tablet pauses an app that is in the background, and
  after about a minute the others see it leave. When the host's app does that, the session ends.
- Invitations for one local network (`opentex://192.168…`) work only between desktop apps.

## Building

The pages, once and after each change to `web/src` (Node 22 or later):

```bash
cd mobile/web && npm ci && npm run build
```

Co-working, once. It needs [Rust](https://rustup.rs) with `rustup target add wasm32-unknown-unknown`, `cargo install --locked
wasm-bindgen-cli --version 0.2.130`, and LLVM's own clang and llvm-ar; `net/build.sh` says more. Without it, the rest works.
Build the pages again afterwards:

```bash
bash ../net/build.sh && npm run build
```

TeX, once. This fetches 520 MB, checks them against `tex.json`, and keeps them in `web/cache`:

```bash
npm run tex
```

To try the pages without a tablet, serve them: `python3 -m http.server -d dist`. There, files last until the tab closes.

**iPad:** open `mobile/ios/OpenTeX.xcodeproj` in Xcode 16 or later, choose an iPad simulator, and run.

**Android:** open `mobile/android` in Android Studio, or run `gradle assembleDebug` there with Gradle 8.14 and Java 17.
The *Tablets* workflow on GitHub builds it, too.

## On your own iPad

A free Apple account is enough for this; the app then runs for seven days at a time.

1. In Xcode, *Settings → Accounts*, sign in.
2. Create `mobile/ios/Local.xcconfig` with one line, `DEVELOPMENT_TEAM = ABCDE12345`. The ID is on
   [developer.apple.com/account](https://developer.apple.com/account) under *Membership details*; for a free account, choose
   the team once in Xcode's *Signing & Capabilities* and look there. Git ignores this file: keep the ID out of the project.
3. Connect the iPad, switch on *Settings → Privacy & Security → Developer Mode* on it, choose it in Xcode, and run.

## TestFlight

This needs the [Apple Developer Program](https://developer.apple.com/programs/), 99 USD a year.

1. In [App Store Connect](https://appstoreconnect.apple.com), *Apps → + → New App*: platform iOS, a name (it must be unique in
   the store), and the bundle ID `io.github.sevenatenein.OpenTeX`. If it is not on offer, register it first under
   *Certificates, Identifiers & Profiles → Identifiers*.
2. Build the pages **and** TeX as above, and put your team into `Local.xcconfig`.
3. In Xcode choose *Any iOS Device* as the destination, then *Product → Archive*. In the window that opens, *Distribute
   App → TestFlight & App Store*.
4. After some minutes the build appears in App Store Connect under *TestFlight*. Add up to 100 people of your team as internal
   testers at once, or up to 10,000 others by link; Apple looks at the first build for those.
5. Each further upload needs a higher `CURRENT_PROJECT_VERSION`. A build can be tested for 90 days.

## Before a store

- **The licence.** Apple's terms restrict what people may do with an app from its store, and the GPL and AGPL forbid such
  restrictions; VLC was once taken down over this. A copyright holder can permit it for their own part, but OpenTeX is
  not the only one: parts come from TexIt (AGPL), the WebAssembly build from TeXlyre (AGPL), and TeX engines and packages
  from many authors, some under the GPL. Ask the first two for a written exception, and take advice on the rest, before
  publishing. TestFlight passes through Apple as well. Google Play and F-Droid have no such conflict.
- **Google Play** takes 200 MB in an app's base; TeX has to move into an
  [install-time asset pack](https://developer.android.com/guide/playcore/asset-delivery). An APK has no such limit.
- **Memory.** With TeX loaded, the app takes about 1.2 GB, measured in the iPad simulator. Try it on the smallest tablet you want to support: the simulator
  sets no limit.
