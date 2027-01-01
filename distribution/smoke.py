"""Dogfood the package actually mounted/extracted/installed, never the checkout."""
from __future__ import annotations

import argparse
import json
import os
import platform
import queue
import shutil
import subprocess
import tarfile
import tempfile
import threading
import time
from http.client import HTTPConnection
from pathlib import Path

from build import MAC_CLI_EXECUTABLE, MAC_DESKTOP_EXECUTABLE, package_receipt, sha256

MCP_TEST = r'''
import asyncio, os, sys
from bridge.sdk import BridgeClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
async def main():
    async with BridgeClient('.', observer=True) as client:
        assert client.observer and len(await client.list_tasks()) == 0
    p = StdioServerParameters(command=sys.argv[1], args=["serve"], cwd=os.getcwd(), env=os.environ.copy())
    async with stdio_client(p) as pair, ClientSession(*pair) as client:
        await client.initialize()
        names = {tool.name for tool in (await client.list_tools()).tools}
        assert {"bridge_health", "bridge_list_tasks"} <= names, names
        result = await client.call_tool("bridge_list_tasks", {})
        assert not result.is_error
asyncio.run(main())
'''


def run(*args, cwd, env, check=True, timeout=120):
    result = subprocess.run(list(map(str, args)), cwd=cwd, env=env, text=True,
                            encoding="utf-8", errors="replace", capture_output=True,
                            timeout=timeout, check=False)
    if check and result.returncode:
        raise RuntimeError(f"{args[0]} failed ({result.returncode}): {result.stderr[-2000:]}")
    return result


def evidence_write(path, report):
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def verify_payload(actual, expected, report):
    """Exact paths, hashes, types and executable modes; bounded useful CI diagnostics."""
    missing = sorted(expected.keys() - actual.keys())
    extra = sorted(actual.keys() - expected.keys())
    changed = sorted(key for key in expected.keys() & actual.keys()
                     if expected[key] != actual[key])
    comparison = {
        "expected_files": len(expected), "installed_files": len(actual),
        "missing_count": len(missing), "extra_count": len(extra), "changed_count": len(changed),
    }
    report["payload_comparison"] = comparison
    if missing or extra or changed:
        comparison.update(
            missing_examples=missing[:20], extra_examples=extra[:20],
            changed_examples=[{"path": key, "expected": expected[key], "actual": actual[key]}
                              for key in changed[:20]],
        )
        raise RuntimeError("installed payload differs from hashed build: " +
                           json.dumps(comparison, ensure_ascii=True))


def windows_install_directory(receipt):
    """Only the disposable host account's fixed source-specific installation."""
    import winreg

    source = receipt["source"][:8]
    expected = Path(os.environ["LOCALAPPDATA"]) / "Programs/AOK" / source
    key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\AOK-" + source

    def registered_path():
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
                value, kind = winreg.QueryValueEx(handle, "InstallLocation")
                if kind != winreg.REG_SZ or not isinstance(value, str):
                    raise RuntimeError("unexpected Windows installation location registry type")
                return Path(value)
        except FileNotFoundError:
            return None

    return expected, registered_path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--artifacts", type=Path, required=True)
    p.add_argument("--evidence", type=Path, required=True)
    p.add_argument("--work", type=Path, required=True,
                   help="parent directory with space for installed payload")
    args = p.parse_args()
    output = args.artifacts.resolve()
    evidence = args.evidence.resolve()
    evidence.parent.mkdir(parents=True, exist_ok=True)
    args.work.mkdir(parents=True, exist_ok=True)
    receipts = dict((line.split("  ", 1)[1], line.split("  ", 1)[0])
                    for line in (output / "SHA256SUMS").read_text().splitlines())
    receipt = json.loads((output / "distribution-receipt.json").read_text())
    for filename, digest in receipts.items():
        assert Path(filename).name == filename and sha256(output / filename) == digest
    artifact, = (output / name for name in receipts if name != "distribution-receipt.json")
    system = platform.system()
    assert receipt["system"] == system
    report = {"source": receipt["source"], "source_tree": receipt["source_tree"],
              "system": system, "arch": receipt["arch"], "artifact": artifact.name,
              "artifact_sha256": sha256(artifact), "artifact_bytes": artifact.stat().st_size,
              "checks": {"artifact_hashes": "PASS"},
              "physical_native_gui": "NOT_RUN", "native_provider_execution": "NOT_RUN",
              "production_signing": "BLOCKED", "distinct_release_upgrade": "NOT_RUN"}
    evidence_write(evidence, report)
    with tempfile.TemporaryDirectory(prefix="aok installed QC # ", dir=args.work.resolve()) as name:
        work = Path(name)
        env = {key: value for key, value in os.environ.items()
               if not any(word in key.upper() for word in ("API_KEY", "_TOKEN", "SECRET", "PASSWORD", "CREDENTIALS"))
               and key not in {"CODEX_HOME", "CLAUDE_CONFIG_DIR", "AGENT_BRIDGE_HOME",
                               "BRIDGE_PROJECT_ROOT", "AGENT_BRIDGE_AGENT", "PYTHONPATH", "PYTHONHOME",
                               "PYTHONUSERBASE", "VIRTUAL_ENV", "DISPLAY", "WAYLAND_DISPLAY"}}
        # A native per-user installer must use the actual Windows profile;
        # SHGetFolderPath can expand Local AppData using USERPROFILE. Only
        # AOK app/agent processes use the disposable synthetic home below.
        installer_env = env.copy()
        home = work / "home"
        home.mkdir()
        env.update(HOME=str(home), USERPROFILE=str(home), AGENT_BRIDGE_HOME=str(work / "state"),
                   PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1",
                   PYTHONIOENCODING="utf-8")
        # Plant a wrong module in the ambient CWD and PYTHONPATH. The launcher
        # must load the installed package, not that module.
        project = work / "project"
        project.mkdir()
        poison = work / "poison"
        poison.mkdir()
        (poison / "bridge.py").write_text("raise RuntimeError('untrusted PYTHONPATH loaded')\n")
        env["PYTHONPATH"] = str(poison)
        cli = runtime = bundle = None
        installed_by_smoke = False
        registered_path = None
        try:
            if system == "Darwin":
                mount = work / "mount"
                mount.mkdir()
                run("hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mount, artifact,
                    cwd=work, env=env)
                try:
                    bundle = work / "AOK.app"
                    run("ditto", mount / "AOK.app", bundle, cwd=work, env=env)
                finally:
                    run("hdiutil", "detach", mount, cwd=work, env=env)
                run("codesign", "--verify", "--deep", "--strict", bundle, cwd=work, env=env)
                cli = bundle / "Contents" / "MacOS" / MAC_CLI_EXECUTABLE
                runtime = bundle / "Contents/Resources/python/bin/python3.12"
            elif system == "Windows":
                # Fixed per-user target on disposable runner; do not use /D.
                bundle, registered_path = windows_install_directory(receipt)
                if bundle.exists() or registered_path() is not None:
                    raise RuntimeError("clean install requires an unused source-specific path and registry entry")
                run(artifact, "/S", cwd=work, env=installer_env, timeout=240)
                cli = bundle / "aok.exe"
                runtime = bundle / "python/python.exe"
                marker = bundle / "aok-installed.txt"
                uninstaller = bundle / "Uninstall.exe"
                location = registered_path()
                report["windows_install_location"] = {
                    "expected_directory_present": bundle.is_dir(),
                    "registry_matches_expected": location is not None and location.resolve() == bundle.resolve(),
                    "cli_present": cli.is_file(), "runtime_present": runtime.is_file(),
                    "marker_present": marker.is_file(), "uninstaller_present": uninstaller.is_file(),
                }
                # The directory did not exist before the successful installer.
                # Establish ownership before cleanup, never uninstall a prior package.
                installed_by_smoke = (marker.is_file() and not marker.is_symlink()
                                      and marker.read_bytes() == (receipt["source"][:8] + "\r\n").encode("ascii")
                                      and uninstaller.is_file() and not uninstaller.is_symlink())
                if not installed_by_smoke or not all(report["windows_install_location"].values()):
                    raise RuntimeError("Windows installer did not establish the expected per-user package: " +
                                       json.dumps(report["windows_install_location"]))
                with uninstaller.open("rb") as stream:
                    if stream.read(2) != b"MZ":
                        raise RuntimeError("Windows uninstall executable has no PE header")
                report["checks"]["windows_per_user_location"] = "PASS"
                report["windows_uninstaller_sha256"] = sha256(uninstaller)
            else:
                bundle = work / "AOK"
                with tarfile.open(artifact, "r:gz") as archive:
                    archive.extractall(work, filter="data")
                cli = bundle / "aok"
                runtime = bundle / "python/bin/python3.12"
            installed = package_receipt(bundle)
            if system == "Windows":
                for name in ("Uninstall.exe", "aok-installed.txt"):
                    installed.pop(name, None)
            verify_payload(installed, receipt["files"], report)
            report["checks"]["installed_payload_exact"] = "PASS"
            if system == "Windows":
                duplicate = run(artifact, "/S", cwd=work, env=installer_env, check=False, timeout=120)
                assert duplicate.returncode != 0, "duplicate installer silently overwrote active package"
                after_duplicate = package_receipt(bundle)
                for name in ("Uninstall.exe", "aok-installed.txt"):
                    after_duplicate.pop(name, None)
                verify_payload(after_duplicate, receipt["files"], report)
                assert sha256(uninstaller) == report["windows_uninstaller_sha256"]
                assert marker.read_bytes() == (receipt["source"][:8] + "\r\n").encode("ascii")
                report["checks"]["duplicate_install_refused"] = "PASS"
            # No installed uv/python command is used by CLI or SDK.
            env["PATH"] = str(cli.parent) + os.pathsep + env["PATH"]
            def command(*parts, check=True):
                return run(cli, *parts, cwd=project, env=env, check=check)
            assert "usage: aok" in command("--help").stdout
            assert "desktop" in command("desktop", "--help").stdout
            if system == "Darwin":
                desktop_launcher = bundle / "Contents" / "MacOS" / MAC_DESKTOP_EXECUTABLE
                assert "usage: aok desktop" in run(desktop_launcher, "--help", cwd=project, env=env).stdout
                report["checks"]["desktop_entrypoint_help"] = "PASS"
            elif system == "Windows":
                run(bundle / "AOK Desktop.exe", "--help", cwd=project, env=env)
                report["checks"]["desktop_entrypoint_help"] = "PASS"
            assert "127.0.0.1" in command("web", "--help").stdout
            run(runtime, "-I", "-B", "-c", "from pathlib import Path; import sys, bridge, webview;"
                "assert Path(bridge.__file__).resolve().is_relative_to(Path(sys.prefix).resolve());"
                "assert Path(webview.__file__).resolve().is_relative_to(Path(sys.prefix).resolve());"
                "print(sys.version.split()[0])", cwd=project, env=env)
            renderer, expected = {
                "Linux": ("qt", "qtwebengine"), "Darwin": ("cocoa", "wkwebview"),
                "Windows": ("edgechromium", "edgechromium"),
            }[system]
            run(runtime, "-I", "-B", "-c",
                f"from webview.platforms import {renderer} as renderer; assert renderer.renderer == {expected!r}",
                cwd=project, env=env)
            report["checks"]["installed_modern_renderer_import"] = "PASS"
            report["checks"]["launcher_uses_relocated_runtime"] = "PASS"
            owner = b"# Owner's existing rules\n"
            (project / "AGENTS.md").write_bytes(owner)
            run("git", "init", "-q", cwd=project, env=env)
            run("git", "add", "-A", cwd=project, env=env)
            run("git", "-c", "user.name=QC", "-c", "user.email=qc@example.invalid", "commit", "-qm", "fixture",
                cwd=project, env=env)
            command("init")
            assert "already up to date" in command("init").stdout
            config = json.loads(command("config-check").stdout)
            assert config["ok"]
            providers = json.loads(command("provider", "list").stdout)
            assert all(item["auth_status"] == "NOT_CHECKED" for item in providers)
            doctor = json.loads(command("doctor", "--no-auth").stdout)
            observer = doctor["mode"] == "observer"
            if system == "Windows":
                assert observer
                assert "observer host" in command("execute", "T9999", check=False).stderr
            report["checks"]["real_init_and_provider_inventory"] = "PASS"
            run(runtime, "-I", "-B", "-c", MCP_TEST, cli, cwd=project, env=env)
            report["checks"]["mcp_sdk_handshake"] = "PASS"
            web = subprocess.Popen([str(cli), "web", "--port", "0", "--read-only"], cwd=project,
                                   env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True, encoding="utf-8")
            port = None
            try:
                lines = queue.Queue()
                threading.Thread(target=lambda: lines.put(web.stdout.readline().strip()), daemon=True).start()
                line = lines.get(timeout=45)
                assert line.startswith("aok web: http://127.0.0.1:"), "unexpected observer startup"
                base, code = line.split("web: ", 1)[1].split("/?code=", 1)
                port = int(base.rsplit(":", 1)[1])
                conn = HTTPConnection("127.0.0.1", port, timeout=10)
                try:
                    conn.request("GET", "/?code=" + code)
                    response = conn.getresponse()
                    assert response.status == 303
                    cookie = response.getheader("Set-Cookie").split(";", 1)[0]
                    response.read()
                    conn.request("GET", "/api/overview", headers={"Cookie": cookie})
                    response = conn.getresponse()
                    data = json.loads(response.read())
                    assert response.status == 200 and not data["actions"] and data["observer"] == observer
                finally:
                    conn.close()
                if system == "Windows":
                    # Attempting uninstall while the package is in use must
                    # fail before deleting any runtime bytes.
                    assert command("--internal-package-idle", check=False).returncode != 0
                    report["checks"]["active_package_detected"] = "PASS"
                report["checks"]["installed_web_observer"] = "PASS"
            finally:
                web.terminate()
                try:
                    web.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    web.kill()
                    web.wait()
                if port is not None:
                    deadline = time.monotonic() + 10
                    while True:
                        probe = HTTPConnection("127.0.0.1", port, timeout=1)
                        try:
                            probe.connect()
                        except OSError:
                            break
                        finally:
                            probe.close()
                        if time.monotonic() >= deadline:
                            raise RuntimeError("observer server remains alive after its launcher exited")
                        time.sleep(0.2)
                    report["checks"]["observer_listener_cleanup"] = "PASS"
            command("uninstall")
            assert (project / "AGENTS.md").read_bytes() == owner
            assert not (project / ".mcp.json").exists()
            report["checks"]["project_uninstall_preserves_owner"] = "PASS"
            # Move the whole package after install; exercise the alternate
            # directory on UNIX. Windows EXE installer owns a fixed path,
            # so do not fabricate an upgrade or relocation PASS there.
            if system != "Windows":
                moved = bundle.with_name("moved AOK" + (".app" if system == "Darwin" else ""))
                relative = cli.relative_to(bundle)
                bundle.rename(moved)
                bundle = moved
                assert "usage: aok" in run(moved / relative, "--help", cwd=project, env=env).stdout
                report["checks"]["relocated_package_launch"] = "PASS"
        finally:
            try:
                if bundle and bundle.exists():
                    if system == "Windows" and installed_by_smoke:
                        uninstaller = bundle / "Uninstall.exe"
                        run(uninstaller, "/S", cwd=work, env=installer_env, timeout=180)
                        # NSIS copies its uninstaller to TEMP before deletion.
                        deadline = time.monotonic() + 30
                        while (bundle.exists() or registered_path() is not None) and time.monotonic() < deadline:
                            time.sleep(0.2)
                        assert not bundle.exists(), "installed runtime remains after uninstall"
                        assert registered_path() is None, "installation registry entry remains after uninstall"
                        report["checks"]["windows_runtime_uninstall"] = "PASS"
                    elif system != "Windows":
                        shutil.rmtree(bundle)
                        assert not bundle.exists()
                        report["checks"]["package_removed"] = "PASS"
            finally:
                evidence_write(evidence, report)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
