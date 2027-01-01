#!/usr/bin/env python3
"""Drive a real temporary emulator and real AOK server; no JS bridge or network mock."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

from companion_fixture import certs, run
from android_fixture import seed, unchanged

PACKAGE = "dev.aok.companion"
OBJECTIVE = "Inspect native Android checkout alpha"
OTHER_OBJECTIVE = "Inspect native Android checkout beta"
HIDDEN_OBJECTIVE = "Inspect native Android checkout hidden"
MOBILE = Path(__file__).resolve().parents[1]
SERIAL = os.environ["ANDROID_SERIAL"]
AOK = str(Path(os.environ.get("AOK", shutil.which("aok") or "aok")).resolve())
ADB = ["adb", "-s", SERIAL]
REPORT = Path(os.environ.get("AOK_MOBILE_EVIDENCE", MOBILE / "android/build/evidence")).resolve()
REPORT.mkdir(parents=True, exist_ok=True)




def adb(*args, timeout=90, secret=False):
    return run([*ADB, *args], timeout=timeout, secret=secret)


def nodes():
    adb("shell", "uiautomator", "dump", "/sdcard/aok-ui.xml", timeout=20)
    return list(ET.fromstring(adb("exec-out", "cat", "/sdcard/aok-ui.xml", timeout=10)).iter("node"))


def find(predicate, description, scroll=False):
    polls = 0
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        try:
            matches = [n for n in nodes() if predicate(n.attrib)]
            for item in matches:
                bounds = item.attrib.get("bounds", "")
                if bounds and bounds != "[0,0][0,0]":
                    return item.attrib
        except (RuntimeError, ET.ParseError, subprocess.TimeoutExpired):
            pass
        polls += 1
        if scroll and polls % 3 == 0:
            # Real native list scrolling; the accessibility row may be below
            # the first viewport (e.g. workflow before standalone tasks).
            sizes = re.findall(r"(\d+)x(\d+)", adb("shell", "wm", "size").decode())
            if sizes:
                width, height = map(int, sizes[-1])
                adb("shell", "input", "swipe", str(width // 2), str(height * 7 // 10),
                    str(width // 2), str(height * 3 // 10), "350")
        time.sleep(2)
    raise AssertionError(f"UI not observed: {description}")


def text_node(value):
    return find(lambda a: value in a.get("text", "") or value in a.get("content-desc", ""), value)


def button_node(value):
    return find(lambda a: a.get("class") == "android.widget.Button" and a.get("text") == value,
                f"native button {value}")


def row_node(value):
    return find(lambda a: a.get("clickable") == "true" and value in a.get("content-desc", ""),
                f"native row {value}", scroll=True)


def tap(attr):
    x1, y1, x2, y2 = map(int, re.findall(r"\d+", attr["bounds"]))
    adb("shell", "input", "tap", str((x1+x2)//2), str((y1+y2)//2))


def input_text(value, *, secret=False):
    # Pairing tokens and endpoint URLs contain no shell metacharacters.
    assert re.fullmatch(r"[A-Za-z0-9:/._-]+", value)
    adb("shell", "input", "text", value, secret=secret)


def hide_keyboard():
    state = adb("shell", "dumpsys", "input_method").decode(errors="replace")
    if re.search(r"(?:mInputShown|mIsInputViewShown|isInputViewShown)=true", state):
        adb("shell", "input", "keyevent", "4")


def launch():
    adb("shell", "am", "start", "-n", PACKAGE + "/.MainActivity")
    text_node("AOK Companion")


def reset_process():
    adb("shell", "am", "force-stop", PACKAGE)
    launch()


def connect(url):
    field = find(lambda a: a.get("content-desc") == "Host HTTPS origin", "host input")
    # Setup field is empty on process restart; explicit Disconnect may retain origin.
    assert not field.get("text") or field.get("text") == "https://host.example:8766", "old endpoint should not be restored"
    tap(field)
    input_text(url)
    hide_keyboard()
    tap(button_node("Connect"))


def screenshot(name):
    content = adb("exec-out", "screencap", "-p", timeout=30)
    assert content.startswith(b"\x89PNG\r\n\x1a\n")
    (REPORT / (name + ".png")).write_bytes(content)




def main():
    # Never clear data on a physical user device.
    assert SERIAL.startswith("emulator-") and b"1" in {
        adb("shell", "getprop", "ro.kernel.qemu").strip(),
        adb("shell", "getprop", "ro.boot.qemu").strip(),
    }, "temporary emulator required"
    checks = []
    with tempfile.TemporaryDirectory(prefix="aok-mobile-test-") as directory:
        root = Path(directory)
        fixtures, initial, env = seed(root, AOK, (OBJECTIVE, OTHER_OBJECTIVE, HIDDEN_OBJECTIVE))
        checks.append("real CLI init/create/execute; RED/GREEN verifier; alpha REVIEW, beta READY; duplicate T0001; 2 scripted, 0 native provider calls")
        ca, chain, key = certs(root)
        build_dir = MOBILE / "android/build"
        normal = build_dir / "aok-companion-debug.apk"
        if not normal.exists():
            run([str(MOBILE / "scripts/build-android.sh"), "debug", str(build_dir)], timeout=180)
        # The test CA is embedded ONLY in a separate disposable debug APK.
        run([str(MOBILE / "scripts/build-android.sh"), "debug", str(build_dir)],
            env=dict(os.environ, AOK_ANDROID_TEST_CA=str(ca)), timeout=180)
        test_apk = build_dir / "aok-companion-test-ca-debug.apk"
        server = subprocess.Popen([AOK, "companion", "--project", str(fixtures[0]), "--project", str(fixtures[1]), "--host", "localhost",
                                   "--port", "0", "--cert", str(chain), "--key", str(key)],
                                  env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        port = None
        try:
            first = server.stdout.readline().decode()
            second = server.stdout.readline().decode()
            port_match = re.search(r"https://localhost:(\d+)/", first)
            code_match = re.search(r"Pairing code[^:]*:\s*([A-Za-z0-9_-]+)", second)
            if not port_match or not code_match:
                raise RuntimeError("AOK companion did not start with the expected pairing contract")
            port, code = port_match[1], code_match[1]
            endpoint = "https://localhost:" + port
            adb("reverse", "tcp:" + port, "tcp:" + port)

            adb("install", "-r", str(normal), timeout=120)
            reset_process()
            screenshot("android-native-setup")
            connect("http://localhost:" + port)
            text_node("HTTPS origin only")
            checks.append("native UI rejects cleartext origin")
            reset_process()
            connect(endpoint)
            text_node("Certificate verification failed")
            screenshot("android-untrusted-certificate")
            checks.append("standard debug APK rejects untrusted fixture CA")

            # Install the otherwise-identical binary with just the fixture CA.
            adb("install", "-r", str(test_apk), timeout=120)
            reset_process()
            connect("https://127.0.0.1:" + port)
            text_node("Certificate verification failed")
            checks.append("fixture-trusted CA still rejects hostname mismatch")
            reset_process()
            connect(endpoint)
            text_node("Connect to your workspace")
            password = find(lambda a: a.get("password") == "true" and a.get("content-desc") == "Pairing code",
                            "native pairing code field")
            tap(password)
            input_text("invalid-token", secret=True)
            hide_keyboard()
            tap(button_node("Pair"))
            text_node("Pairing code rejected")
            checks.append("wrong pairing code rejected by actual AOK server")
            password = find(lambda a: a.get("password") == "true" and a.get("content-desc") == "Pairing code",
                            "native pairing code field after rejection")
            tap(password)
            input_text(code, secret=True)
            hide_keyboard()
            tap(button_node("Pair"))
            text_node("Companion · selected projects · view only")
            text_node("1 need attention")
            text_node(OBJECTIVE)
            screenshot("android-native-attention")
            tap(row_node(OBJECTIVE))
            text_node("Task details")
            text_node("T0001")
            text_node(OBJECTIVE)
            text_node("native-alpha")
            text_node("Review pending")
            screenshot("android-native-task-detail-alpha")
            # Actual native observer UX must not present execution or approval controls.
            displayed = {n.attrib.get("text") for n in nodes()}
            assert not ({"Run", "Approve", "Submit review", "Cancel task"} & displayed)
            adb("shell", "input", "keyevent", "4")
            tap(button_node("Projects"))
            text_node("Selected workspaces")
            text_node("native-alpha")
            text_node("native-beta")
            assert not any("native-hidden" in (n.attrib.get("text", "") + n.attrib.get("content-desc", "")) for n in nodes())
            screenshot("android-native-projects")
            tap(row_node("native-beta"))
            tap(row_node(OTHER_OBJECTIVE))
            text_node("Task details")
            text_node("T0001")
            text_node(OTHER_OBJECTIVE)
            text_node("native-beta")
            assert not any(OBJECTIVE in (n.attrib.get("text", "") + n.attrib.get("content-desc", "")) for n in nodes())
            screenshot("android-native-task-detail-beta")
            checks.append("native attention, scoped projects, exact duplicate task IDs, no mutation controls")
            adb("shell", "input", "keyevent", "4")
            tap(row_node("Plan Android beta evidence"))
            text_node("2 members returned by the scoped workflow route")
            screenshot("android-native-workflow")
            tap(row_node("Inspect workflow step 2"))
            text_node("Task details")
            text_node("T0003")
            text_node("Inspect workflow step 2")
            adb("shell", "input", "keyevent", "4")
            tap(button_node("Connection"))
            text_node("Execution host")
            text_node("Workspace freshness")
            screenshot("android-native-connection")
            checks.append("native connection freshness and read-only scope")
            reset_process()
            connect(endpoint)
            text_node("Connect to your workspace")
            checks.append("process restart clears app session and requires new code")
            adb("uninstall", PACKAGE)
            checks.append("uninstalled disposable APK")
            unchanged(AOK, fixtures, initial, env)
            checks.append("independent CLI and Git prove all 3 projects unchanged")
        finally:
            if port:
                adb("reverse", "--remove", "tcp:" + port)
            server.terminate()
            server.wait(timeout=10)
        receipt = {"result": "PASS", "target": adb("shell", "getprop", "ro.build.version.sdk").decode().strip(),
                   "fixture_projects": initial,
                   "native_debug_apk_sha256": hashlib.sha256(normal.read_bytes()).hexdigest(),
                   "fixture_ca_debug_apk_sha256": hashlib.sha256(test_apk.read_bytes()).hexdigest(),
                   "checks": checks}
        (REPORT / "android-native-e2e.json").write_text(json.dumps(receipt, indent=2) + "\n")
        print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
