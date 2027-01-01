#!/usr/bin/env bash
# Simulator artifact only. Device archive/signing requires a publisher's Xcode team.
set -euo pipefail
cd "$(dirname "$0")/../ios"
command -v xcodebuild >/dev/null || { echo "Native iOS build requires macOS and Xcode." >&2; exit 2; }
out=${1:-"$PWD/build"}
mkdir -p "$out"
out=$(cd "$out" && pwd)
xcodebuild -project AOKCompanion.xcodeproj -scheme AOKCompanion \
  -configuration Debug -sdk iphonesimulator -destination 'generic/platform=iOS Simulator' \
  -derivedDataPath "$out" CODE_SIGNING_ALLOWED=NO build
app="$out/Build/Products/Debug-iphonesimulator/AOKCompanion.app"
test -x "$app/AOKCompanion"
/usr/libexec/PlistBuddy -c 'Print CFBundleIdentifier' "$app/Info.plist"
du -sh "$app"
echo "$app"
