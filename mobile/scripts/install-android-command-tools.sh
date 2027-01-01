#!/usr/bin/env bash
# Linux x64 bootstrap. Explicitly versioned official SDK command-line tools,
# independent of the runner's preinstalled SDK/PATH. Optional archive is for
# offline preflight against the exact same checksum, never a different binary.
set -euo pipefail
if [[ $# -lt 1 || $# -gt 2 ]]; then
  echo "usage: $0 ANDROID_SDK_ROOT [verified-command-tools.zip]" >&2
  exit 2
fi
mkdir -p "$1/cmdline-tools"
sdk=$(cd "$1" && pwd)
target="$sdk/cmdline-tools/20.0"
if [[ -e "$target" ]]; then
  echo "Refusing to overwrite existing command-line tools: $target" >&2
  exit 2
fi
tmp=$(mktemp -d "$sdk/cmdline-tools/.aok-tools.XXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
archive=${2:-"$tmp/commandlinetools.zip"}
if [[ $# == 1 ]]; then
  curl --fail --location --retry 2 --max-time 180 \
    'https://dl.google.com/android/repository/commandlinetools-linux-14742923_latest.zip' \
    -o "$archive"
fi
# Google's SDK repository identifies this package by its SHA-1
# 48833c34b761c10cb20bcd16582129395d121b27; the exact verified archive's
# SHA-256 is pinned here for subsequent CI bootstraps.
expected=04453066b540409d975c676d781da1477479dde3761310f1a7eb92a1dfb15af7
actual=$(sha256sum < "$archive" | cut -d' ' -f1)
if [[ "$actual" != "$expected" ]]; then
  echo "Official Android command-line tools archive checksum mismatch." >&2
  exit 1
fi
unzip -q "$archive" -d "$tmp/unpacked"
test -x "$tmp/unpacked/cmdline-tools/bin/sdkmanager"
test -x "$tmp/unpacked/cmdline-tools/bin/avdmanager"
mv "$tmp/unpacked/cmdline-tools" "$target"
"$target/bin/sdkmanager" --sdk_root="$sdk" --version
