#!/usr/bin/env python3
"""Build + install + exercise real iOS simulator client against disposable AOK TLS host."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import tempfile

from companion_fixture import certs, run

MOBILE = Path(__file__).resolve().parents[1]
DEVICE = os.environ["AOK_IOS_SIMULATOR_UDID"]
AOK = str(Path(os.environ.get("AOK", shutil.which("aok") or "aok")).resolve())
REPORT = Path(os.environ.get("AOK_MOBILE_EVIDENCE", MOBILE / "ios/build/evidence")).resolve()
REPORT.mkdir(parents=True, exist_ok=True)


def injection(value, endpoint, code):
    """Xcode's v2 xctestrun hierarchy; also accepts a v1 target dictionary."""
    count = 0
    if isinstance(value, dict):
        if value.get("BlueprintName") == "AOKCompanionUITests" or str(value.get("TestBundlePath", "")).endswith("AOKCompanionUITests.xctest"):
            env = value.setdefault("EnvironmentVariables", {})
            env.update({"AOK_TEST_ORIGIN": endpoint, "AOK_TEST_CODE": code})
            count += 1
        else:
            count += sum(injection(entry, endpoint, code) for entry in value.values())
    elif isinstance(value, list):
        count += sum(injection(entry, endpoint, code) for entry in value)
    return count


def main():
    # A caller must create a disposable simulator for this script. Never use a physical iPhone.
    available = json.loads(run(["xcrun", "simctl", "list", "devices", "booted", "-j"]))
    assert any(d["udid"] == DEVICE and d["state"] == "Booted" for group in available["devices"].values() for d in group)
    with tempfile.TemporaryDirectory(prefix="aok-ios-qc-") as directory:
        root = Path(directory)
        fixture = root / "aok-ios-dogfood"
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
        sha = hashlib.sha256(source.read_bytes()).hexdigest()
        run([AOK, "init", str(fixture)], env=env)
        spec = root / "task.json"
        spec.write_text(json.dumps({"objective": "Inspect companion readiness report",
                                    "allowed_paths": ["sample.py"],
                                    "acceptance_criteria": ["Report contains source revision"]}))
        assert json.loads(run([AOK, "create", str(spec)], cwd=fixture, env=env))["state"] == "READY"
        ca, chain, key = certs(root)
        run(["xcrun", "simctl", "keychain", DEVICE, "add-root-cert", str(ca)])
        build = MOBILE / "ios/build"
        built = run(["xcodebuild", "-project", str(MOBILE / "ios/AOKCompanion.xcodeproj"),
                     "-scheme", "AOKCompanion", "-configuration", "Debug", "-destination",
                     "platform=iOS Simulator,id=" + DEVICE, "-derivedDataPath", str(build),
                     "build-for-testing", "CODE_SIGNING_ALLOWED=NO"], timeout=600)
        assert b"BUILD SUCCEEDED" in built or b"TEST BUILD SUCCEEDED" in built
        candidates = sorted((build / "Build/Products").glob("*.xctestrun"))
        assert len(candidates) == 1, "expected exactly one generated xctestrun"
        test_file = candidates[0]
        server = subprocess.Popen([AOK, "companion", "--project", str(fixture), "--host", "localhost",
                                  "--port", "0", "--cert", str(chain), "--key", str(key)],
                                 env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        patched = test_file.with_name("private-aok-e2e.xctestrun")
        try:
            first, second = [server.stdout.readline().decode() for _ in range(2)]
            endpoint_match = re.search(r"https://localhost:(\d+)/", first)
            code_match = re.search(r"Pairing code[^:]*:\s*([A-Za-z0-9_-]+)", second)
            assert endpoint_match and code_match, "expected AOK pairing endpoint"
            endpoint, code = "https://localhost:" + endpoint_match[1], code_match[1]
            config = plistlib.loads(test_file.read_bytes())
            assert injection(config, endpoint, code) == 1, "UI test target missing or ambiguous"
            patched.write_bytes(plistlib.dumps(config))
            patched.chmod(0o600)
            # Keep xcresult private. The entered one-use code or replay/debug events may appear there.
            result_bundle = root / "native.xcresult"
            # Capture output locally, report status only: XCTest may echo test input.
            completed = subprocess.run(["xcodebuild", "test-without-building", "-xctestrun", str(patched),
                                        "-destination", "platform=iOS Simulator,id=" + DEVICE,
                                        "-parallel-testing-enabled", "NO", "-resultBundlePath",
                                        str(result_bundle)], capture_output=True, timeout=900)
            if completed.returncode:
                raise RuntimeError("native iOS XCTest failed; inspect disposable runner diagnostics (not uploaded)")
            assert b"TEST EXECUTE SUCCEEDED" in completed.stdout or b"TEST SUCCEEDED" in completed.stdout
            exported = root / "attachments"
            run(["xcrun", "xcresulttool", "export", "attachments", "--path", str(result_bundle),
                 "--output-path", str(exported)], timeout=60)
            manifest = json.loads((exported / "manifest.json").read_text())
            # Only three explicitly named screenshots created after safe milestones may be exported.
            found = set()
            expected = {"ios-native-setup", "ios-observer-workspace", "ios-task-detail"}
            def extract(node):
                if isinstance(node, dict):
                    name = node.get("suggestedHumanReadableName", "")
                    file = node.get("exportedFileName", "")
                    for label in expected:
                        if name.startswith(label) and file:
                            raw = (exported / Path(file).name).read_bytes()
                            if raw.startswith(b"\x89PNG\r\n\x1a\n"):
                                (REPORT / (label + ".png")).write_bytes(raw)
                                found.add(label)
                    for value in node.values(): extract(value)
                elif isinstance(node, list):
                    for value in node: extract(value)
            extract(manifest)
            assert found == expected, "required native screenshot evidence incomplete"
            run(["xcrun", "simctl", "uninstall", DEVICE, "dev.aok.companion"])
            status = json.loads(run([AOK, "status", "T0001"], cwd=fixture, env=env))
            assert status["state"] == "READY" and status["attempts"] == 0
            assert run(["git", "rev-parse", "HEAD"], cwd=fixture, env=env) == head
            assert hashlib.sha256(source.read_bytes()).hexdigest() == sha
            receipt = {"result": "PASS", "simulator_udid": DEVICE,
                       "fixture_head": head.decode().strip(),
                       "fixture_source_sha256": sha,
                       "checks": ["native XCTest actual HTTPS host", "cleartext rejected",
                                  "hostname mismatch rejected", "wrong code denied",
                                  "real paired task and observer controls", "relaunch unpaired",
                                  "uninstall", "CLI and Git unchanged"],
                       "screenshots": sorted(found)}
            (REPORT / "ios-native-e2e.json").write_text(json.dumps(receipt, indent=2) + "\n")
            print(json.dumps(receipt, indent=2))
        finally:
            patched.unlink(missing_ok=True)
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    main()
