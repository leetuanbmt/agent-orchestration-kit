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
DEVICE = os.environ.get("AOK_IOS_SIMULATOR_UDID", "")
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


def seed_native_projects(root):
    """Real CLI, isolated scripted Codex, real product checks, two exact checkouts."""
    home, binaries, scratch = root / "home", root / "bin", root / "scratch"
    for directory in (home, binaries, scratch):
        directory.mkdir(mode=0o700)
    codex = binaries / "codex"
    shutil.copyfile(MOBILE.parent / "tests/fakes/codex", codex)
    codex.chmod(0o700)
    env = {k: v for k, v in os.environ.items() if k in {"PATH", "LANG", "LC_ALL", "LC_CTYPE", "SYSTEMROOT"}}
    env.update(HOME=str(home), TMPDIR=str(scratch), FAKE_CODEX_DIR=str(root / "fake-codex"),
               FAKE_CODEX_SCENARIO="ok", PYTHONUNBUFFERED="1",
               PATH=os.pathsep.join([str(binaries), str(Path(AOK).parent), env.get("PATH", "")]))
    Path(env["FAKE_CODEX_DIR"]).mkdir(mode=0o700)

    def make(name, objective, blocked=False):
        project = root / name
        project.mkdir()
        source = project / "sample.py"
        source.write_text("def ready():\n    return False\n")
        (project / ".gitignore").write_text(".env\n")
        (project / ".env").write_text("FIXTURE_ONLY=original\n")
        run(["git", "init", "-q", str(project)], env=env)
        run(["git", "add", "."], cwd=project, env=env)
        run(["git", "-c", "user.email=aok@example.invalid", "-c", "user.name=AOK QC",
             "commit", "-qm", "seed"], cwd=project, env=env)
        run([AOK, "init", str(project)], env=env)
        # The runner decides if its local verification confinement is supported.
        # For this disposable local test only, opt out if unavailable; do not
        # claim sandbox assurance. Use the regular project config for all else.
        probe = run([str(Path(AOK).parent / "python"), "-c",
                     "from bridge.sandbox import backend; print(bool(backend()))"], env=env)
        if probe.strip() == b"False":
            settings = project / ".aok/settings.yaml"
            run([str(Path(AOK).parent / "python"), "-c",
                 "import pathlib,sys,yaml; p=pathlib.Path(sys.argv[1]); d=yaml.safe_load(p.read_text()); "
                 "d.setdefault('runtime',{})['verify_sandbox']='none'; p.write_text(yaml.safe_dump(d,sort_keys=False))",
                 str(settings)], env=env)
        spec = root / (name + ".json")
        spec.write_text(json.dumps({"objective": objective, "allowed_paths": ["sample.py"],
                                    "acceptance_criteria": ["Verified readiness is true"],
                                    "verification_commands": ["python3 -c 'from sample import ready; assert ready()'"]}))
        created = json.loads(run([AOK, "create", str(spec)], cwd=project, env=env))
        assert created["state"] == "READY" and created["task_id"] == "T0001"
        changed = ".env=FIXTURE_ONLY=changed" if blocked else "sample.py=def ready():\n    return True\n"
        result = json.loads(run([AOK, "execute", "T0001"], cwd=project, env={
            **env, "FAKE_CODEX_WRITE": changed, "FAKE_CODEX_SUMMARY": "Scripted native dogfood fixture."}))
        expected = "BLOCKED" if blocked else "REVIEW"
        assert result["state"] == expected, result
        head = run(["git", "rev-parse", "HEAD"], cwd=project, env=env)
        return project, source, head, hashlib.sha256(source.read_bytes()).hexdigest(), expected

    review = make("readiness-project", "Verify companion readiness report")
    blocked = make("security-project", "Inspect protected configuration change", blocked=True)
    return env, (review, blocked)


def verify_unchanged(records, env):
    for project, source, head, sha, expected in records:
        status = json.loads(run([AOK, "status", "T0001"], cwd=project, env=env))
        assert status["state"] == expected and status["attempts"] == 1
        assert run(["git", "rev-parse", "HEAD"], cwd=project, env=env) == head
        assert hashlib.sha256(source.read_bytes()).hexdigest() == sha
        assert (project / ".env").read_text().strip() == ("FIXTURE_ONLY=changed" if expected == "BLOCKED" else "FIXTURE_ONLY=original")

def transport_test(binary, root, env, fixtures):
    """Optional native Swift Foundation transport test against the real TLS server.
    Test CA is scoped to this child process, no global trust or bypass.
    """
    import queue
    import secrets
    import ssl
    import sys
    import threading
    from bridge import companion, webui

    # This is a dedicated fixture process; point the in-process server to
    # the exact isolated CLI registry rather than the invoking user's home.
    os.environ["HOME"] = env["HOME"]
    os.environ["AGENT_BRIDGE_HOME"] = str(Path(env["HOME"]) / ".agent-bridge")
    ca, chain, key = certs(root)
    config = companion.access("127.0.0.1", "localhost", str(chain), str(key))
    code = secrets.token_urlsafe(32)
    server = webui.make_server(0, roots=[str(record[0]) for record in fixtures],
                               launch_code=code, companion=config)
    tls_alerts = queue.Queue()
    http_requests = []
    original_request = server.RequestHandlerClass.handle_request

    def observe_http_request(handler):
        http_requests.append(handler.command)
        return original_request(handler)

    # Route methods refer to handle_request by function object; instrument
    # the actual GET/POST entrypoints without changing authorization.
    server.RequestHandlerClass.do_GET = observe_http_request
    server.RequestHandlerClass.do_HEAD = observe_http_request
    server.RequestHandlerClass.do_POST = observe_http_request
    original_handle_error = server.handle_error

    def observe_tls_error(request, address):
        error = sys.exc_info()[1]
        if isinstance(error, ssl.SSLError):
            tls_alerts.put(error.reason or "")
        else:
            original_handle_error(request, address)

    server.handle_error = observe_tls_error
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    original = webui.COMPANION_SESSION
    proc = None
    system_ca = Path("/etc/ssl/certs/ca-certificates.crt")
    original_ca_sha = None
    try:
        executable = str(Path(binary).resolve())
        endpoint = f"https://localhost:{server.server_address[1]}"
        mismatch = f"https://127.0.0.1:{server.server_address[1]}"
        command = [executable, endpoint]
        rejected = run([executable, "--reject-tls", endpoint], env=env, timeout=30)
        assert b"TLS_REJECTION_PASS" in rejected
        assert "UNKNOWN_CA" in tls_alerts.get(timeout=5)
        assert not http_requests
        print("Untrusted TLS refused; independent server UNKNOWN_CA alert")
        if sys.platform.startswith("linux"):
            # FoundationNetworking's libcurl does not honor the child CA env on
            # this Linux build. Verify against the disposable CA in a separate
            # read-only mount namespace; do not add it to the machine trust store.
            bwrap = shutil.which("bwrap")
            if not bwrap or not system_ca.is_file():
                raise RuntimeError("Linux transport test requires isolated CA mount support")
            original_ca_sha = hashlib.sha256(system_ca.read_bytes()).hexdigest()
            prefix = [bwrap, "--ro-bind", "/", "/", "--ro-bind", str(ca), str(system_ca),
                      "--proc", "/proc", "--dev", "/dev", "--share-net", "--"]
            command = [*prefix, *command]
            refused = run([*prefix, executable, "--reject-tls", mismatch], env=env, timeout=30)
            assert b"TLS_REJECTION_PASS" in refused
            # libcurl verifies hostname locally after TLS, and can close
            # without a server SSL alert. No HTTP request may be dispatched.
            assert not http_requests
            print("Trusted CA but mismatched hostname refused before HTTP")
        proc = subprocess.Popen(command,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env={**env, "SSL_CERT_FILE": str(ca), "CURL_CA_BUNDLE": str(ca)})
        lines = queue.Queue()

        def reader():
            for line in proc.stdout:
                lines.put(line.decode(errors="replace").strip())
            lines.put(None)

        threading.Thread(target=reader, daemon=True).start()
        proc.stdin.write((code + "\n").encode())
        proc.stdin.flush()
        while True:
            line = lines.get(timeout=40)
            if line == "TLS_PAIR_AND_SCOPE_PASS":
                break
            if line is None:
                proc.wait(timeout=5)
                diagnostic = proc.stderr.read(4096).decode(errors="replace").replace(code, "[redacted]")
                raise RuntimeError(f"Swift transport did not complete the fixture (exit {proc.returncode}): {diagnostic}")
        # Force server-side expiry through the same production cookie gate.
        webui.COMPANION_SESSION = 0
        proc.stdin.write(b"expire\n")
        proc.stdin.flush()
        proc.stdin.close()
        assert lines.get(timeout=30) == "TLS_EXPIRY_AND_DISCONNECT_PASS"
        assert proc.wait(timeout=10) == 0
        verify_unchanged(fixtures, env)
        print("Native Swift Foundation TLS: pairing, scope, server-side expiry and disconnect PASS")
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)
        webui.COMPANION_SESSION = original
        server.shutdown()
        server.server_close()
        thread.join(timeout=10)
        if original_ca_sha is not None:
            assert hashlib.sha256(system_ca.read_bytes()).hexdigest() == original_ca_sha


def main():
    # A caller must create a disposable simulator for this script. Never use a physical iPhone.
    available = json.loads(run(["xcrun", "simctl", "list", "devices", "booted", "-j"]))
    assert any(d["udid"] == DEVICE and d["state"] == "Booted" for group in available["devices"].values() for d in group)
    with tempfile.TemporaryDirectory(prefix="aok-ios-qc-") as directory:
        root = Path(directory)
        env, fixtures = seed_native_projects(root)
        review, blocked = fixtures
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
        server = subprocess.Popen([AOK, "companion", "--project", str(review[0]), "--project", str(blocked[0]), "--host", "localhost",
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
            verify_unchanged(fixtures, env)
            receipt = {"result": "PASS", "simulator_udid": DEVICE,
                       "fixtures": [{"name": project.name, "head": head.decode().strip(),
                                     "source_sha256": sha, "state": expected}
                                    for project, _, head, sha, expected in fixtures],
                       "checks": ["native XCTest actual HTTPS host", "cleartext rejected",
                                  "hostname mismatch rejected", "wrong code denied",
                                  "native scoped review and blocked task evidence, duplicate task IDs",
                                  "observer controls only", "disconnect and one-use code refusal",
                                  "uninstall", "CLI and Git unchanged"],
                       "screenshots": sorted(found)}
            (REPORT / "ios-native-e2e.json").write_text(json.dumps(receipt, indent=2) + "\n")
            print(json.dumps(receipt, indent=2))
        finally:
            patched.unlink(missing_ok=True)
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--fixture-only"]:
        with tempfile.TemporaryDirectory(prefix="aok-ios-fixture-") as directory:
            env, records = seed_native_projects(Path(directory))
            verify_unchanged(records, env)
            print("CLI fixture only: REVIEW + BLOCKED, duplicate task ID, source/head unchanged")
    elif len(sys.argv) == 3 and sys.argv[1] == "--transport-test":
        with tempfile.TemporaryDirectory(prefix="aok-ios-transport-") as directory:
            root = Path(directory)
            env, records = seed_native_projects(root)
            transport_test(sys.argv[2], root, env, records)
    else:
        assert DEVICE, "Provide a disposable AOK_IOS_SIMULATOR_UDID"
        main()
