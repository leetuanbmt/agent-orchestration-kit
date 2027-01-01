#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../android"
source ../scripts/kotlin-toolchain.sh
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
"$KOTLINC" src/main/kotlin/dev/aok/companion/Origin.kt tests/kotlin/dev/aok/companion/OriginTest.kt \
  -jvm-target 1.8 -include-runtime -d "$tmp/origin-test.jar"
java -cp "$tmp/origin-test.jar" dev.aok.companion.OriginTestKt
