#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
MACOS_DIR="$ROOT_DIR/macos"
OUT_APP="${1:-$ROOT_DIR/dist/Veilo.app}"
[[ "$OUT_APP" == *.app ]] || { echo "OUT_APP must end with .app: $OUT_APP" >&2; exit 1; }
CONTENTS="$OUT_APP/Contents"
VERSION="$(sed -n 's/^version = "\(.*\)"/\1/p' "$ROOT_DIR/pyproject.toml")"
# Where the app looks for .venv/bin/hybrid of a source checkout. Release builds set VEILO_PROJECT_DIR= (empty):
# the app then finds `hybrid` on PATH, e.g. /opt/homebrew/bin from the Homebrew formula.
PROJECT_DIR="${VEILO_PROJECT_DIR-$ROOT_DIR}"

echo "Building Veilo.app -> $OUT_APP"
rm -rf "$OUT_APP"
mkdir -p "$CONTENTS/MacOS" "$CONTENTS/Resources"

# 1. Compile native Swift wrapper (Cocoa + WebKit)
SWIFT_CACHE="$(mktemp -d /tmp/hybrid-swift-cache.XXXXXX)"
ICONSET_PARENT=""
trap 'rm -rf "$SWIFT_CACHE" ${ICONSET_PARENT:+"$ICONSET_PARENT"}' EXIT
swiftc -O \
  -module-cache-path "$SWIFT_CACHE" \
  -framework Cocoa \
  -framework WebKit \
  "$MACOS_DIR/HybridApp.swift" \
  -o "$CONTENTS/MacOS/Veilo"

# 2. Generate AppIcon.icns from macos/icon.svg (when rsvg-convert + iconutil are available)
ICON_TAG=""
if command -v rsvg-convert >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1; then
  ICONSET_PARENT="$(mktemp -d /tmp/hybrid-iconset.XXXXXX)"
  ICONSET="$ICONSET_PARENT/AppIcon.iconset"
  mkdir -p "$ICONSET"
  for sz in 16 32 128 256 512; do
    rsvg-convert -w "$sz" -h "$sz" "$MACOS_DIR/icon.svg" -o "$ICONSET/icon_${sz}x${sz}.png"
    sz2=$((sz * 2))
    rsvg-convert -w "$sz2" -h "$sz2" "$MACOS_DIR/icon.svg" -o "$ICONSET/icon_${sz}x${sz}@2x.png"
  done
  iconutil -c icns "$ICONSET" -o "$CONTENTS/Resources/AppIcon.icns"
  rm -rf "$ICONSET_PARENT"
  ICON_TAG="  <key>CFBundleIconFile</key><string>AppIcon</string>"
fi

# 3. Write Info.plist with project path and local loopback networking permission
ROOT_DIR_XML="${PROJECT_DIR//&/&amp;}"
ROOT_DIR_XML="${ROOT_DIR_XML//</&lt;}"
ROOT_DIR_XML="${ROOT_DIR_XML//>/&gt;}"
cat > "$CONTENTS/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key><string>de</string>
  <key>CFBundleDisplayName</key><string>Veilo</string>
  <key>CFBundleExecutable</key><string>Veilo</string>
  <key>CFBundleIdentifier</key><string>local.hybrid.app</string>
  <key>CFBundleInfoDictionaryVersion</key><string>6.0</string>
  <key>CFBundleName</key><string>Veilo</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundleVersion</key><string>1</string>
$ICON_TAG
  <key>CFBundleDocumentTypes</key>
  <array>
    <dict>
      <key>CFBundleTypeName</key><string>Folder</string>
      <key>CFBundleTypeRole</key><string>Viewer</string>
      <key>LSHandlerRank</key><string>Alternate</string>
      <key>LSItemContentTypes</key>
      <array><string>public.folder</string></array>
    </dict>
  </array>
  <key>HybridProjectDir</key><string>$ROOT_DIR_XML</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSAppTransportSecurity</key>
  <dict>
    <key>NSAllowsLocalNetworking</key><true/>
  </dict>
</dict>
</plist>
EOF

# 4. Ad-hoc codesign so macOS treats the bundle cleanly for local use & TCC permissions
if command -v codesign >/dev/null 2>&1; then
  codesign --force --deep --sign - "$OUT_APP" >/dev/null 2>&1 || true
fi

echo "Done: $OUT_APP"
