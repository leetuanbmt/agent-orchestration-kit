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

PACKAGE = "dev.aok.companion"
OBJECTIVE = "Inspect companion readiness report"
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


def find(predicate, description):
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
        time.sleep(2)
    raise AssertionError(f"UI not observed: {description}")


def text_node(value):
    return find(lambda a: value in (a.get("text", ""), a.get("content-desc", ""))
                or value in a.get("text", ""), value)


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
    # Setup field is empty on process restart; explicit Disconnect retains it.
    assert not field.get("text") or field.get("text") == "https://host.example:8766", "old endpoint should not be restored"
    tap(field)
    input_text(url)
    hide_keyboard()
    tap(text_node("Connect"))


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
        fixture = root / "aok-mobile-dogfood"
        fixture.mkdir()
        home = root / "home"
        home.mkdir()
        env = {k: v for k, v in os.environ.items() if k not in {"AGENT_BRIDGE_HOME", "CODEX_HOME", "CLAUDE_CONFIG_DIR"}}
        env["HOME"] = str(home)
        env["AGENT_BRIDGE_HOME"] = str(home / ".agent-bridge")
        source = fixture / "sample.py"
        source.write_text("def ready():\n    return True\n")
        run(["git", "init", "-q", str(fixture)], env=env)
        run(["git", "add", "."], cwd=fixture, env=env)
        run(["git", "-c", "user.email=aok@example.invalid", "-c", "user.name=AOK QC",
             "commit", "-qm", "seed"], cwd=fixture, env=env)
        head = run(["git", "rev-parse", "HEAD"], cwd=fixture, env=env)
        source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        run([AOK, "init", str(fixture)], env=env)
        spec = root / "task.json"
        spec.write_text(json.dumps({"objective": OBJECTIVE, "allowed_paths": ["sample.py"],
                                    "acceptance_criteria":["Report contains source revision"]}))
        created = json.loads(run([AOK, "create", str(spec)], cwd=fixture, env=env))
        assert created["task_id"] == "T0001" and created["state"] == "READY" and created["attempts"] == 0
        checks.append("real CLI init/create; READY task; 0 provider calls")
        ca, chain, key = certs(root)
        build_dir = MOBILE / "android/build"
        normal = build_dir / "aok-companion-debug.apk"
        if not normal.exists():
            run([str(MOBILE / "scripts/build-android.sh"), "debug", str(build_dir)], timeout=180)
        # The test CA is embedded ONLY in a separate disposable debug APK.
        run([str(MOBILE / "scripts/build-android.sh"), "debug", str(build_dir)],
            env=dict(os.environ, AOK_ANDROID_TEST_CA=str(ca)), timeout=180)
        test_apk = build_dir / "aok-companion-test-ca-debug.apk"
        server = subprocess.Popen([AOK, "companion", "--project", str(fixture), "--host", "localhost",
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
            password = find(lambda a: a.get("password") == "true" and "EditText" in a.get("class", ""),
                            "pairing code field")
            tap(password)
            input_text("invalid-token", secret=True)
            hide_keyboard()
            tap(text_node("Connect"))
            text_node("Pairing code rejected")
            checks.append("wrong pairing code rejected by actual AOK server")
            password = find(lambda a: a.get("password") == "true" and "EditText" in a.get("class", ""),
                            "pairing code field after rejection")
            tap(password)
            input_text(code, secret=True)
            hide_keyboard()
            tap(text_node("Connect"))
            text_node(OBJECTIVE)
            text_node("Companion · selected projects · view only")
            screenshot("android-observer-workspace")
            tap(text_node("Open next task"))
            text_node("T0001")
            text_node(OBJECTIVE)
            screenshot("android-task-detail")
            # Actual observer UX must not present execution or approval.
            displayed = {n.attrib.get("text") for n in nodes()}
            assert not ({"Run", "Approve", "Submit review", "Cancel task"} & displayed)
            checks.append("paired native workspace, task detail and observer-only controls")
            reset_process()
            connect(endpoint)
            text_node("Connect to your workspace")
            checks.append("process restart clears app session and requires new code")
            adb("uninstall", PACKAGE)
            checks.append("uninstalled disposable APK")
            state = json.loads(run([AOK, "status", "T0001"], cwd=fixture, env=env))
            assert state["state"] == "READY" and state["attempts"] == 0
            assert run(["git", "rev-parse", "HEAD"], cwd=fixture, env=env) == head
            assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
            checks.append("independent CLI and Git prove observer made no task/source changes")
        finally:
            if port:
                adb("reverse", "--remove", "tcp:" + port)
            server.terminate()
            server.wait(timeout=10)
        receipt = {"result": "PASS", "target": adb("shell", "getprop", "ro.build.version.sdk").decode().strip(),
                   "fixture_head": head.decode().strip(), "fixture_source_sha256": source_hash,
                   "native_debug_apk_sha256": hashlib.sha256(normal.read_bytes()).hexdigest(),
                   "fixture_ca_debug_apk_sha256": hashlib.sha256(test_apk.read_bytes()).hexdigest(),
                   "checks": checks}
        (REPORT / "android-native-e2e.json").write_text(json.dumps(receipt, indent=2) + "\n")
        print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
