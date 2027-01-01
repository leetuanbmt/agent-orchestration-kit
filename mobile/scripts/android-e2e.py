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
SUBMISSION_OBSERVATIONS = []
# Map only known, constant native messages to codes. Never retain arbitrary UI text.
APP_ERROR_CODES = {
    "Enter the code printed on the host.": "PAIRING_EMPTY",
    "Pairing code rejected, used or expired. Check it, or restart Companion on the host.": "PAIRING_REJECTED",
    "Pairing response lost. The code may have been consumed. Restart Companion on the host; no code was resent.": "PAIRING_UNCERTAIN",
    "Pairing interrupted. Restart Companion on the host before pairing again.": "PAIRING_INTERRUPTED",
    "Certificate verification failed. Check the HTTPS host and its trusted certificate.": "TLS_REJECTED",
    "Connection expired or was revoked. Restart Companion on the host and pair again.": "CONNECTION_EXPIRED",
    "Host unavailable. Check the network and Companion server.": "HOST_UNAVAILABLE",
    "Host response does not match AOK's read-only Companion contract. Reconnect to a trusted host.": "PROTOCOL_ERROR",
}




def adb(*args, timeout=90, secret=False):
    return run([*ADB, *args], timeout=timeout, secret=secret)


class HierarchyError(RuntimeError):
    """Only safe stage/type metadata, never raw device output."""


def nodes():
    # A failed dump can leave the old file intact. Never inspect a stale hierarchy.
    stage = "clear"
    try:
        adb("shell", "rm", "-f", "/sdcard/aok-ui.xml", timeout=10)
        stage = "dump"
        adb("shell", "uiautomator", "dump", "/sdcard/aok-ui.xml", timeout=20)
        stage = "read"
        data = adb("exec-out", "cat", "/sdcard/aok-ui.xml", timeout=10)
        stage = "parse"
        return list(ET.fromstring(data).iter("node"))
    except (RuntimeError, ET.ParseError, subprocess.TimeoutExpired) as exc:
        raise HierarchyError(f"{stage}: {type(exc).__name__}") from None


def record_ui_failure(description, polls, scanned, last_error):
    # Fixture-only diagnostics: no text, content-description, tokens, raw hierarchy,
    # raw logcat or post-credential screenshots. The saved setup frame is pre-input.
    def safe_attr(value):
        return value if re.fullmatch(r"[A-Za-z0-9_.$:/\[\],-]{0,160}", value) else ""
    errors = sorted({APP_ERROR_CODES[n.attrib.get("text", "")] for n in scanned
                     if n.attrib.get("package") == PACKAGE and n.attrib.get("text", "") in APP_ERROR_CODES})
    summary = {"selector": description, "polls": polls, "last_hierarchy_error": last_error,
               "known_app_errors": errors,
               "pairing_submissions": list(SUBMISSION_OBSERVATIONS),
               "visible_nodes": [{k: safe_attr(n.attrib.get(k, "")) for k in
                                  ("package", "class", "resource-id", "bounds", "enabled", "password")}
                                 for n in scanned[:150]]}
    try:
        state = adb("shell", "dumpsys", "activity", "activities", timeout=10).decode(errors="replace")
        summary["resumed_activity"] = re.findall(
            r"(?:mResumedActivity|topResumedActivity)[^\n]*?([A-Za-z0-9_.$]+/[A-Za-z0-9_.$]+)", state)[:5]
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        summary["resumed_activity_error"] = type(exc).__name__
    (REPORT / "android-ui-failure.json").write_text(json.dumps(summary, indent=2) + "\n")


def find(predicate, description, scroll=False):
    polls = 0
    scanned = []
    last_error = None
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        try:
            scanned = nodes()
            matches = [n for n in scanned if n.attrib.get("package") == PACKAGE and predicate(n.attrib)]
            for item in matches:
                bounds = item.attrib.get("bounds", "")
                if bounds and bounds != "[0,0][0,0]":
                    return item.attrib
        except HierarchyError as exc:
            last_error = str(exc)
        polls += 1
        if scroll and polls % 3 == 0:
            # Stay inside an actual app ScrollView, not the screen/soft keyboard.
            # This also handles forms resized by the IME without pressing Back.
            scrolls = []
            for item in scanned:
                a = item.attrib
                if a.get("package") != PACKAGE or a.get("class") != "android.widget.ScrollView":
                    continue
                bounds = re.findall(r"\d+", a.get("bounds", ""))
                if len(bounds) == 4:
                    x1, y1, x2, y2 = map(int, bounds)
                    if x2 > x1 and y2 > y1:
                        scrolls.append((x1, y1, x2, y2))
            if scrolls:
                x1, y1, x2, y2 = max(scrolls, key=lambda b: (b[2]-b[0]) * (b[3]-b[1]))
                x = str((x1 + x2) // 2)
                adb("shell", "input", "swipe", x, str(y1 + (y2-y1)*7//10),
                    x, str(y1 + (y2-y1)*3//10), "350")
        time.sleep(2)
    record_ui_failure(description, polls, scanned, last_error)
    raise AssertionError(f"UI not observed: {description}")


def text_node(value):
    return find(lambda a: value in a.get("text", "") or value in a.get("content-desc", ""), value)


def button_node(value, *, scroll=False):
    return find(lambda a: a.get("class") == "android.widget.Button" and a.get("text") == value,
                f"native button {value}", scroll=scroll)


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


def observe_password(value, field_text):
    """Return only length/equality metadata, never the entry itself."""
    if not field_text or field_text == "One-time code":
        return {"kind": "not_exposed", "observed_length": None, "matches": None}
    if any(ch in field_text for ch in "•●*"):
        return {"kind": "masked", "observed_length": len(field_text), "matches": None}
    return {"kind": "visible", "observed_length": len(field_text), "matches": field_text == value}


def submit_field(field, value, button, *, secret=False, issued_at=None):
    # The native action itself hides the keyboard. Global Back can escape the
    # pairing screen if IME visibility changes between observation and input.
    tap(field)
    input_text(value, secret=secret)
    observation = None
    if secret:
        observation = {"expected_length": len(value), "tap_completed": False,
                       "seconds_since_issued": round(time.monotonic() - issued_at, 2)
                       if issued_at is not None else None}
        SUBMISSION_OBSERVATIONS.append(observation)
        # Inspect the real field before submitting. UIAutomator can mask or omit
        # password text; an unexposed or masked value never proves equality.
        fresh = find(lambda a: a.get("password") == "true" and
                     a.get("resource-id") == PACKAGE + ":id/pairing_code",
                     "native password field immediately before submission")
        observation.update(observe_password(value, fresh.get("text", "")))
        if (observation["matches"] is False or
                (observation["observed_length"] is not None and
                 observation["observed_length"] != len(value))):
            record_ui_failure("pairing input mismatch", 1, [], None)
            raise AssertionError("Pairing field does not match the expected input metadata")
    control = button_node(button, scroll=True)
    if observation is not None:
        observation["seconds_since_issued_at_submit"] = (
            round(time.monotonic() - issued_at, 2) if issued_at is not None else None)
    tap(control)
    if observation is not None:
        observation["tap_completed"] = True
        (REPORT / "android-pairing-submissions.json").write_text(
            json.dumps(SUBMISSION_OBSERVATIONS, indent=2) + "\n")


def launch():
    result = adb("shell", "am", "start", "-W", "-n", PACKAGE + "/.MainActivity").decode(errors="replace")
    if "Status: ok" not in result or "Error:" in result:
        record_ui_failure("foreground native launch", 0, [], "ActivityStartFailed")
        raise AssertionError("native MainActivity did not start successfully")
    text_node("AOK Companion")


def reset_process():
    adb("shell", "am", "force-stop", PACKAGE)
    launch()


def connect(url):
    field = find(lambda a: a.get("resource-id") == PACKAGE + ":id/host_origin"
                 and a.get("class") == "android.widget.EditText", "host input")
    # Setup field is empty on process restart; explicit Disconnect may retain origin.
    assert not field.get("text") or field.get("text") == "https://host.example:8766", "old endpoint should not be restored"
    submit_field(field, url, "Connect")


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
            code_issued_at = time.monotonic()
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
            password = find(lambda a: a.get("password") == "true" and a.get("resource-id") == PACKAGE + ":id/pairing_code",
                            "native pairing code field")
            submit_field(password, "invalid-token", "Pair", secret=True, issued_at=code_issued_at)
            text_node("Pairing code rejected")
            checks.append("wrong pairing code rejected by actual AOK server")
            password = find(lambda a: a.get("password") == "true" and a.get("resource-id") == PACKAGE + ":id/pairing_code",
                            "native pairing code field after rejection")
            submit_field(password, code, "Pair", secret=True, issued_at=code_issued_at)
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
            failed = sys.exc_info()[0] is not None
            try:
                if port:
                    adb("reverse", "--remove", "tcp:" + port)
            except (RuntimeError, subprocess.TimeoutExpired):
                if not failed:
                    raise
                print("ADB reverse cleanup failed after journey failure", file=sys.stderr)
            finally:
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
