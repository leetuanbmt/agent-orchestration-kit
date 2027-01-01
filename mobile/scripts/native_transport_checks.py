"""Project-local fixed native transport test driver; no shell command parsing.

These checks run the real production client sources on JVM/Foundation, not an
Android/iOS installed UI. Toolchain bootstrap remains an explicit prerequisite.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
MOBILE = ROOT / "mobile"
KOTLIN_VERSION = "2.2.21"
JSON_SHA256 = "3ea61b2a06e31edf1c91134fe9106b0ebb16628be169f3db75bc7a2b06b45796"


def run(*argv, env=None, capture=False):
    return subprocess.run([str(arg) for arg in argv], cwd=ROOT, env=env,
                          check=True, text=True, capture_output=capture).stdout


def cli_env():
    aok = Path(os.environ.get("AOK", str(ROOT / ".venv/bin/aok"))).resolve()
    if not aok.is_file():
        raise SystemExit("Run uv sync --locked to install the project AOK CLI.")
    return {**os.environ, "AOK": str(aok)}, aok.parent / "python"


def android(tmp):
    android_root = MOBILE / "android"
    cache = android_root / "build/toolchain"
    compiler = (Path(os.environ.get("KOTLIN_HOME", str(cache / f"kotlin-{KOTLIN_VERSION}/kotlinc"))) / "bin/kotlinc").resolve()
    json_jar = Path(os.environ.get("AOK_ANDROID_JSON_TEST_JAR", str(cache / "json-20250517.jar"))).resolve()
    if not compiler.is_file() or not json_jar.is_file():
        raise SystemExit("Bootstrap the pinned Kotlin compiler and JSON fixture JAR with mobile/scripts/test-android-transport.sh.")
    version = subprocess.run([str(compiler), "-version"], cwd=ROOT, check=True, capture_output=True, text=True)
    if f"kotlinc-jvm {KOTLIN_VERSION} " not in version.stdout + version.stderr:
        raise SystemExit(f"Expected Kotlin {KOTLIN_VERSION}.")
    with json_jar.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != JSON_SHA256:
            raise SystemExit("JSON fixture JAR checksum mismatch.")
    sources = android_root / "src/main/kotlin/dev/aok/companion"
    tests = android_root / "tests/kotlin/dev/aok/companion"
    jar = tmp / "transport.jar"
    run(compiler, *(sources / x for x in ("Origin.kt", "CompanionClient.kt", "ObserverModels.kt")),
        tests / "TransportJourney.kt", "-classpath", json_jar, "-include-runtime", "-jvm-target", "1.8", "-d", jar)
    env, python = cli_env()
    env.update(AOK_ANDROID_JSON_TEST_JAR=str(json_jar), AOK_ANDROID_TRANSPORT_JAR=str(jar))
    run(python, MOBILE / "scripts/android-native-transport-e2e.py", env=env)


def ios(tmp, live):
    swift = os.environ.get("SWIFTC") or shutil.which("swiftc")
    if not swift or not Path(swift).is_file():
        raise SystemExit("A Swift toolchain is required; specify SWIFTC if not on PATH.")
    sources = MOBILE / "ios/AOKCompanion"
    tests = MOBILE / "ios/tests"
    common = [swift, "-swift-version", "5", "-module-cache-path", tmp / "cache"]
    origin, transport = tmp / "origin", tmp / "transport"
    run(*common, sources / "Origin.swift", tests / "main.swift", "-o", origin)
    run(origin)
    run(*common, sources / "Origin.swift", sources / "CompanionClient.swift", tests / "TransportTests.swift", "-o", transport)
    run(transport)
    if live:
        if sys.platform != "linux" or not shutil.which("bwrap"):
            raise SystemExit("Live Foundation TLS fixture requires Linux and isolated CA mount support.")
        env, python = cli_env()
        env["AOK_MOBILE_EVIDENCE"] = str(tmp / "evidence")
        run(python, MOBILE / "scripts/ios-e2e.py", "--transport-test", transport, env=env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=["android", "ios-policy", "ios-linux-live"])
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="aok-native-transport-") as name:
        tmp = Path(name)
        (tmp / "cache").mkdir()
        if args.profile == "android":
            android(tmp)
        else:
            ios(tmp, args.profile == "ios-linux-live")


if __name__ == "__main__":
    main()
