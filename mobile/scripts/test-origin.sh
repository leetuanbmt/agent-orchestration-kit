#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../android"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
javac --release 8 -d "$tmp" src/main/java/dev/aok/companion/Origin.java tests/dev/aok/companion/OriginTest.java
java -cp "$tmp" dev.aok.companion.OriginTest
