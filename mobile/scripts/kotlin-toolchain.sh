#!/usr/bin/env bash
# Sourced by Android build/test entrypoints only; no global installation.
# Pin the official compiler archive, keeping framework Views free of Gradle,
# Compose and other runtime dependencies. A configured KOTLIN_HOME is verified.
aok_resolve_kotlin() {
  local version=2.2.21 archive digest
  local expected=a623871f1cd9c938946948b70ef9170879f0758043885bbd30c32f024e511714
  if [[ -z "${KOTLIN_HOME:-}" ]]; then
    local cache="$PWD/build/toolchain/kotlin-$version"
    if [[ ! -x "$cache/kotlinc/bin/kotlinc" ]]; then
      mkdir -p "$(dirname "$cache")"
      local work
      work=$(mktemp -d "$(dirname "$cache")/.kotlin.XXXXXX")
      (
        trap 'rm -rf -- "$work"' EXIT
        archive="$work/compiler.zip"
        curl -fLsS --retry 2 --max-time 180 \
          "https://github.com/JetBrains/kotlin/releases/download/v$version/kotlin-compiler-$version.zip" -o "$archive"
        digest=$(python3 - "$archive" <<'PY'
import hashlib, sys
with open(sys.argv[1], "rb") as stream:
    print(hashlib.file_digest(stream, "sha256").hexdigest())
PY
)
        [[ "$digest" == "$expected" ]] || { echo "Kotlin compiler archive checksum mismatch." >&2; exit 1; }
        unzip -q "$archive" -d "$work"
        test -x "$work/kotlinc/bin/kotlinc"
        test -f "$work/kotlinc/lib/kotlin-stdlib.jar"
        mkdir -p "$cache"
        # The build cache is local and ignored; no installation outside it.
        mv "$work/kotlinc" "$cache/kotlinc"
      )
    fi
    KOTLIN_HOME="$cache/kotlinc"
  fi
  KOTLINC="$KOTLIN_HOME/bin/kotlinc"
  KOTLIN_STDLIB="$KOTLIN_HOME/lib/kotlin-stdlib.jar"
  [[ -x "$KOTLINC" && -f "$KOTLIN_STDLIB" ]] || { echo "Missing Kotlin $version compiler/stdlib." >&2; return 2; }
  local reported
  reported=$("$KOTLINC" -version 2>&1)
  [[ "$reported" == *"kotlinc-jvm $version "* ]] || { echo "Expected pinned Kotlin $version." >&2; return 2; }
}
aok_resolve_kotlin
