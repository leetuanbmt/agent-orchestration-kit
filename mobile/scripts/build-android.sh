#!/usr/bin/env bash
# Build the small platform-native Android client using the official Android SDK
# directly with pinned Kotlin. No Compose/Gradle or additional UI runtime.
set -euo pipefail
cd "$(dirname "$0")/../android"
SDK=${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}
[[ -n "$SDK" ]] || { echo "Set ANDROID_HOME to an installed Android SDK." >&2; exit 2; }
TOOLS="$SDK/build-tools/36.0.0"
ANDROID_JAR="$SDK/platforms/android-36/android.jar"
for binary in aapt2 d8 apksigner zipalign; do
  [[ -x "$TOOLS/$binary" ]] || { echo "Missing Android build-tools;36.0.0 ($binary)." >&2; exit 2; }
done
[[ -f "$ANDROID_JAR" ]] || { echo "Missing Android platforms;android-36." >&2; exit 2; }
# shellcheck source=kotlin-toolchain.sh
source ../scripts/kotlin-toolchain.sh
mode=${1:-debug}
case "$mode" in
  debug|release) ;;
  *) echo "Usage: $0 [debug|release] [output-directory]" >&2; exit 2 ;;
esac
out=${2:-"$PWD/build"}
mkdir -p "$out"
out=$(cd "$out" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mkdir -p "$tmp/res" "$tmp/gen" "$tmp/classes" "$tmp/dex"
cp -R src/main/res/. "$tmp/res/"
flags=()
if [[ "$mode" == debug ]]; then
  cp -R src/debug/res/. "$tmp/res/"
  flags=(--debug-mode)
  # A test-only APK may trust one generated fixture CA, still requiring
  # hostname validation. It uses a different filename to avoid distribution.
  if [[ -n "${AOK_ANDROID_TEST_CA:-}" ]]; then
    test -f "$AOK_ANDROID_TEST_CA"
    mkdir -p "$tmp/res/raw"
    cp "$AOK_ANDROID_TEST_CA" "$tmp/res/raw/test_fixture_ca.pem"
    python3 - "$tmp/res/xml/network_security_config.xml" <<'PYXML'
import sys, xml.etree.ElementTree as ET
p = sys.argv[1]
t = ET.parse(p)
ET.SubElement(t.find("./debug-overrides/trust-anchors"), "certificates", {"src": "@raw/test_fixture_ca"})
t.write(p, encoding="utf-8", xml_declaration=True)
PYXML
  fi
elif [[ -n "${AOK_ANDROID_TEST_CA:-}" ]]; then
  echo "A test CA is forbidden in a release build." >&2; exit 2
fi
"$TOOLS/aapt2" compile --dir "$tmp/res" -o "$tmp/res.zip"
"$TOOLS/aapt2" link -I "$ANDROID_JAR" --manifest src/main/AndroidManifest.xml \
  --java "$tmp/gen" --version-code 1 --version-name 0.1.0 \
  ${flags[@]+"${flags[@]}"} -o "$tmp/base.apk" "$tmp/res.zip"
find "$tmp/gen" -type f -name '*.java' -print0 |
  xargs -0 javac -encoding UTF-8 --release 8 -classpath "$ANDROID_JAR" -d "$tmp/classes"
"$KOTLINC" src/main/kotlin -jvm-target 1.8 -no-reflect \
  -classpath "$ANDROID_JAR:$tmp/classes" -d "$tmp/classes"
jar --create --file "$tmp/classes.jar" -C "$tmp/classes" .
"$TOOLS/d8" --release --lib "$ANDROID_JAR" --min-api 26 --output "$tmp/dex" "$tmp/classes.jar" "$KOTLIN_STDLIB"
python3 - "$tmp/base.apk" "$tmp/dex" <<'PY'
import pathlib, sys, zipfile
with zipfile.ZipFile(sys.argv[1], "a", zipfile.ZIP_DEFLATED) as apk:
    for path in sorted(pathlib.Path(sys.argv[2]).glob("classes*.dex")):
        apk.write(path, path.name)
PY
"$TOOLS/zipalign" -f -p 4 "$tmp/base.apk" "$tmp/aligned.apk"
if [[ "$mode" == debug ]]; then
  # The debug keystore is standard local test material, never a release identity.
  key=${AOK_ANDROID_DEBUG_KEYSTORE:-"$out/debug.keystore"}
  if [[ ! -f "$key" ]]; then
    keytool -genkeypair -noprompt -keystore "$key" -storepass android -keypass android \
      -alias androiddebugkey -keyalg RSA -keysize 2048 -validity 10000 \
      -dname "CN=Android Debug,O=AOK, C=US" >/dev/null
  fi
  apk="$out/aok-companion-debug.apk"
  [[ -z "${AOK_ANDROID_TEST_CA:-}" ]] || apk="$out/aok-companion-test-ca-debug.apk"
  "$TOOLS/apksigner" sign --ks "$key" --ks-pass pass:android --key-pass pass:android \
    --ks-key-alias androiddebugkey --out "$tmp/signed.apk" "$tmp/aligned.apk"
  "$TOOLS/apksigner" verify --verbose "$tmp/signed.apk"
  mv "$tmp/signed.apk" "$apk"
else
  # Signing is intentionally separate and uses a release identity managed by the publisher.
  apk="$out/aok-companion-release-unsigned.apk"
  mv "$tmp/aligned.apk" "$apk"
fi
"$TOOLS/zipalign" -c -p 4 "$apk"
"$TOOLS/aapt2" dump badging "$apk" | grep -E '^(package:|minSdkVersion:|targetSdkVersion:|application-label:|launchable-activity:)'
wc -c "$apk"
python3 - "$apk" <<'PY'
import hashlib, pathlib, sys
p = pathlib.Path(sys.argv[1])
print(hashlib.sha256(p.read_bytes()).hexdigest(), p.name)
PY
