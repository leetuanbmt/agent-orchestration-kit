#!/usr/bin/env python3
"""Real AOK TLS + Kotlin/JVM transport integration. Not emulator/UI evidence."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import select
import subprocess
import tempfile
import threading

from companion_fixture import certs, run
from android_fixture import seed, unchanged
from bridge import companion, storage, webui

MOBILE = Path(__file__).resolve().parents[1]
AOK = os.environ["AOK"]
JAR = Path(os.environ["AOK_ANDROID_TRANSPORT_JAR"])
JSON_JAR = Path(os.environ["AOK_ANDROID_JSON_TEST_JAR"])


def main():
    with tempfile.TemporaryDirectory(prefix="aok-kotlin-real-tls-") as temp:
        root = Path(temp)
        projects, receipts, env = seed(root, AOK, ("Inspect Android checkout alpha", "Inspect Android checkout beta", "Inspect Android checkout hidden"))
        ca, chain, key = certs(root)
        trust = root / "trust.p12"
        run(["keytool", "-importcert", "-noprompt", "-alias", "aok-test-ca", "-file", str(ca),
             "-keystore", str(trust), "-storetype", "PKCS12", "-storepass", "fixture-only"])
        # OpenJDK's desktop HttpURLConnection deliberately suppresses Origin by
        # default. Android's libcore OkHttp implementation permits it. Enable
        # the header in the isolated JVM smoke only; the APK has no such flag.
        java = ["java", "-Dsun.net.http.allowRestrictedHeaders=true",
                "-cp", os.pathsep.join((str(JAR), str(JSON_JAR)))]
        trusted = [f"-Djavax.net.ssl.trustStore={trust}", "-Djavax.net.ssl.trustStorePassword=fixture-only"]

        def native(mode, endpoint, *values, trust_ca=True):
            args = java + (trusted if trust_ca else []) + ["dev.aok.companion.TransportJourneyKt"]
            completed = subprocess.run(args, input="\n".join((mode, endpoint, *values)) + "\n",
                                       capture_output=True, text=True, timeout=60)
            # No code in argv or output. Kotlin reports failure type only.
            if completed.returncode:
                raise RuntimeError(f"Kotlin transport {mode} failed: {completed.stderr[-1500:]}")
            print(completed.stdout, end="")

        server = subprocess.Popen([AOK, "companion", "--project", str(projects[0]), "--project", str(projects[1]),
            "--host", "localhost", "--port", "0", "--cert", str(chain), "--key", str(key)],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            first, second = server.stdout.readline().decode(), server.stdout.readline().decode()
            port = re.search(r"https://localhost:(\d+)/", first)
            code = re.search(r"Pairing code[^:]*:\s*([A-Za-z0-9_-]+)", second)
            assert port and code
            endpoint = "https://localhost:" + port[1]
            native("tls", endpoint, trust_ca=False)
            native("tls", "https://127.0.0.1:" + port[1])
            native("observer", endpoint, code[1], *[r["pid"] for r in receipts])
        finally:
            server.terminate()
            server.wait(timeout=10)

        # Explicit central-store home for the subsequent in-process fixture
        # servers. The separate CLI server above already inherited this env.
        # Never use the developer's actual machine registry or state.
        os.environ["AGENT_BRIDGE_HOME"] = env["AGENT_BRIDGE_HOME"]
        os.environ["HOME"] = env["HOME"]
        # Actual production server expiry logic with a fixture-only short TTL;
        # the real 3600s duration is not waited out or modified in production.
        settings = companion.access("127.0.0.1", "localhost", str(chain), str(key))
        expiry_code = os.urandom(32).hex()
        original = webui.COMPANION_SESSION
        webui.COMPANION_SESSION = 1
        expired = webui.make_server(0, [str(projects[0])], expiry_code, True, settings)
        thread = threading.Thread(target=expired.serve_forever, daemon=True)
        thread.start()
        try:
            native("expiry", f"https://localhost:{expired.server_address[1]}", expiry_code)
        finally:
            expired.shutdown()
            expired.server_close()
            thread.join()
            webui.COMPANION_SESSION = original
        # A real previously selected checkout can lose its state while the
        # connection stays valid. Remove only a disposable fixture's DB for
        # one GET cycle; restore it before the independent state checks.
        lost_code = os.urandom(32).hex()
        lost = webui.make_server(0, [str(projects[1])], lost_code, True, settings)
        lost_thread = threading.Thread(target=lost.serve_forever, daemon=True)
        lost_thread.start()
        state = storage.find_store(projects[1])
        backup = state.with_name(state.name + ".aok-disposable-test")
        proc = subprocess.Popen(java + trusted + ["dev.aok.companion.TransportJourneyKt"],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            proc.stdin.write("\n".join(("lost", f"https://localhost:{lost.server_address[1]}",
                                        lost_code, receipts[1]["pid"])) + "\n")
            proc.stdin.flush()
            assert select.select([proc.stdout], [], [], 20)[0], "scope capture timed out"
            marker = proc.stdout.readline().strip()
            if marker != "READY_TO_REMOVE_FIXTURE_STATE":
                _, diagnostic = proc.communicate(timeout=10)
                raise RuntimeError(f"scope fixture failed before record removal: {diagnostic[-1200:]}")
            assert state.resolve().is_relative_to((root / "state").resolve())
            assert state.is_file() and not backup.exists()
            state.rename(backup)
            proc.stdin.write("continue\n")
            proc.stdin.flush()
            out, error = proc.communicate(timeout=30)
            assert proc.returncode == 0, error[-1000:]
            print(out, end="")
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)
            if backup.exists():
                backup.rename(state)
            lost.shutdown()
            lost.server_close()
            lost_thread.join()
        unchanged(AOK, projects, receipts, env)
        print(json.dumps({"result": "VERIFIED_JVM_TRANSPORT", "projects": receipts,
            "selected_projects": 2, "unselected_projects": 1,
            "native_emulator": "BLOCKED_NOT_RUN", "scripted_provider_calls": 2,
            "native_provider_calls": 0, "fixture_red_green": True,
            "workflow_test": "actual scoped W0001 full membership and missing overview member authorization",
            "expiry_test": "actual server, isolated 1-second TTL",
            "scope_loss_test": "actual server 404 after temporary fixture DB absence, then restored", "source_unchanged": True}, indent=2))


if __name__ == "__main__":
    main()
