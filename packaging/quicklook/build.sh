#!/bin/bash
# Puts the Quick Look extension into an app: packaging/quicklook/build.sh dist/OpenTeX.app
# Without a developer account, app and extension are signed "ad hoc": enough for macOS to run them on this computer.
set -euo pipefail
app=$1 here=$(cd "$(dirname "$0")" && pwd)
part="$app/Contents/PlugIns/OpenTeXPreview.appex/Contents"
version=$(plutil -extract CFBundleShortVersionString raw "$app/Contents/Info.plist")
commit=$(plutil -extract CFBundleVersion raw "$app/Contents/Info.plist")
mkdir -p "$part/MacOS"
sed -e "s/VERSION/$version/" -e "s/COMMIT/$commit/" "$here/Info.plist" > "$part/Info.plist"
plutil -lint "$part/Info.plist"
swiftc -O -parse-as-library -application-extension -module-name OpenTeXPreview -target "$(uname -m)-apple-macos12.0" \
  -framework QuickLookUI -Xlinker -e -Xlinker _NSExtensionMain "$here/Preview.swift" "$here/Provider.swift" -o "$part/MacOS/OpenTeXPreview"
codesign --force --sign - --entitlements "$here/preview.entitlements" "$app/Contents/PlugIns/OpenTeXPreview.appex"
codesign --force --sign - "$app"  # its seal covers what is in it now
codesign --verify --strict --verbose=2 "$app/Contents/PlugIns/OpenTeXPreview.appex"
codesign --verify --verbose=2 "$app"
