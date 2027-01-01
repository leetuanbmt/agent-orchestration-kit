#!/usr/bin/env bash
# Compile the same production Kotlin client/model files and exercise actual AOK
# TLS with isolated fixtures on the desktop JVM. This is not emulator evidence.
set -euo pipefail
cd "$(dirname "$0")/../android"
source ../scripts/kotlin-toolchain.sh
root=$(cd ../.. && pwd)
export AOK=${AOK:-"$root/.venv/bin/aok"}
[[ -x "$AOK" ]] || { echo "Run uv sync --locked to install the candidate AOK CLI." >&2; exit 2; }
json_jar=${AOK_ANDROID_JSON_TEST_JAR:-"$PWD/build/toolchain/json-20250517.jar"}
expected=3ea61b2a06e31edf1c91134fe9106b0ebb16628be169f3db75bc7a2b06b45796
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
verify() {
  python3 - "$1" "$expected" <<'PY'
import hashlib, sys
with open(sys.argv[1], "rb") as stream:
    assert hashlib.file_digest(stream, "sha256").hexdigest() == sys.argv[2], "JVM JSON fixture checksum mismatch"
PY
}
if [[ ! -f "$json_jar" ]]; then
  curl -fLsS --retry 2 --max-time 60 \
    https://repo.maven.apache.org/maven2/org/json/json/20250517/json-20250517.jar \
    -o "$tmp/json.jar"
  verify "$tmp/json.jar"
  mkdir -p "$(dirname "$json_jar")"
  mv "$tmp/json.jar" "$json_jar"
fi
verify "$json_jar"
export AOK_ANDROID_JSON_TEST_JAR="$json_jar"
export AOK_ANDROID_TRANSPORT_JAR="$tmp/transport.jar"
"$KOTLINC" src/main/kotlin/dev/aok/companion/{Origin,CompanionClient,ObserverModels}.kt \
  tests/kotlin/dev/aok/companion/TransportJourney.kt -classpath "$json_jar" -include-runtime \
  -jvm-target 1.8 -d "$AOK_ANDROID_TRANSPORT_JAR"
cd "$root"
"$(dirname "$AOK")/python" mobile/scripts/android-native-transport-e2e.py
