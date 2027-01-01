"""Install old/new wheels outside the checkout; verify managed upgrade, MCP and localhost Web."""
from __future__ import annotations

import argparse
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from http.client import HTTPConnection


def run(argv, cwd, env, *, timeout=180, input_text=None):
    result = subprocess.run([str(a) for a in argv], cwd=cwd, env=env, text=True,
                            encoding="utf-8", errors="replace", input=input_text,
                            capture_output=True, timeout=timeout, check=False)
    if result.returncode:
        # These probes use synthetic data and a provider-credential-free environment.
        # Preserve the child's actual failure, rather than a bare CalledProcessError.
        print(f"Smoke command failed ({result.returncode}): {result.args}", file=sys.stderr)
        print(f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}", file=sys.stderr)
        result.check_returncode()
    return result.stdout


MCP_PROBE = r'''
import asyncio, os, sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from bridge.platforms import execution_block_reason
async def main():
    p = StdioServerParameters(command=sys.executable, args=["-m","bridge","serve"],
                              cwd=os.getcwd(),env=os.environ.copy())
    async with stdio_client(p) as pair, ClientSession(*pair) as client:
        await client.initialize()
        names = {x.name for x in (await client.list_tools()).tools}
        assert {"bridge_health","bridge_list_tasks","bridge_create_task","bridge_execute_task"} <= names
        result = await client.call_tool("bridge_list_tasks",{})
        assert not result.is_error
        if execution_block_reason():
            blocked = await client.call_tool("bridge_execute_task",{"task_id":"T9999"})
            assert blocked.is_error and "observer host" in str(blocked)
asyncio.run(main())
'''


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous-ref", required=True)
    parser.add_argument("--offline", action="store_true", help="use cached locked dependencies and wheel installs")
    parser.add_argument("--browser", action="store_true", help="run real Playwright against the installed dashboard")
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    kit = Path(__file__).resolve().parent.parent
    evidence_path = args.evidence.resolve()
    evidence = {"host": platform.system(), "previous_ref": args.previous_ref,
                "candidate": subprocess.check_output(["git","-C",str(kit),"rev-parse","HEAD"],text=True).strip(),
                "working_tree_dirty": bool(subprocess.check_output(["git","-C",str(kit),"status","--porcelain"])),
                "checks": {}, "native_provider_execution": "NOT_RUN"}
    # Do not let a provider's environment affect package or observer smoke checks.
    env = {k:v for k,v in os.environ.items() if not any(w in k.upper() for w in
           ("API_KEY","_TOKEN","SECRET","PASSWORD","CREDENTIALS")) and k not in
           {"CODEX_HOME","CLAUDE_CONFIG_DIR","AGENT_BRIDGE_HOME","BRIDGE_PROJECT_ROOT","AGENT_BRIDGE_AGENT"}}
    uv = shutil.which("uv")
    if not uv:
        raise SystemExit("uv is required")
    with tempfile.TemporaryDirectory(prefix="aok-smoke-") as tmp:
        work = Path(tmp).resolve()
        home = work / "home"; home.mkdir()
        env.update(HOME=str(home), USERPROFILE=str(home), AGENT_BRIDGE_HOME=str(work/"state"),
                   PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        previous = work / "previous"; previous.mkdir()
        archive = subprocess.check_output(["git","-C",str(kit),"archive","--format=zip",args.previous_ref])
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            z.extractall(previous)  # from the explicitly pinned local Git tree
        wheels = []
        for tag, source in [("old",previous),("new",kit)]:
            out = work / tag; out.mkdir()
            run([uv,"build","--wheel","--out-dir",out,*(["--offline"] if args.offline else []),source],
                work, env)
            wheel, = out.glob("*.whl")
            with zipfile.ZipFile(wheel) as z:
                names = set(z.namelist())
                assert {"bridge/static/index.html","bridge/kit/.claude/skills/agent-orchestration/SKILL.md"} <= names
            wheels.append(wheel)
        evidence["checks"]["wheel_build_both"] = "PASS"
        venv = work / "venv"
        # Offline mode uses the pinned repository lock as the dependency source, not a claim of
        # fresh offline registry resolution.
        if args.offline:
            run([uv,"sync","--locked","--offline","--no-install-project","--project",kit],work,
                {**env,"UV_PROJECT_ENVIRONMENT":str(venv),"UV_CACHE_DIR":os.environ.get("UV_CACHE_DIR",str(Path.home()/".cache/uv"))})
        else:
            run([uv,"venv","--python",sys.executable,venv],work,env)
        py = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        def install_wheel(wheel):
            run([uv,"pip","install","--python",py,"--reinstall",
                 *(["--offline","--no-deps"] if args.offline else []),wheel],work,env)
        install_wheel(wheels[0])
        user_rules = b"# Owner rules\nkeep this file unchanged\n"

        def fixture(name):
            project = work/name
            (project/"src").mkdir(parents=True)
            (project/"src/app.py").write_text("value = 1\n", encoding="utf-8")
            (project/"AGENTS.md").write_bytes(user_rules)
            run(["git","init","-q"],project,env)
            run(["git","config","core.autocrlf","false"],project,env)
            run(["git","add","-A"],project,env)
            run(["git","-c","user.name=Smoke","-c","user.email=smoke@example.invalid",
                 "commit","-qm","fixture"],project,env)
            return project

        project = fixture("Project # percent%20")
        entry = [py, "-m", "bridge"]
        def cli(*parts):
            return run([*entry,*parts],project,env)
        cli("--help")
        legacy_error = None
        try:
            cli("init")
            evidence["checks"]["previous_wheel_install_init"] = "PASS"
        except subprocess.CalledProcessError as exc:
            # A pinned prior release cannot be repaired here. Test the current wheel
            # on an untouched project, without claiming that an upgrade occurred.
            legacy_error = exc
            evidence["checks"]["previous_wheel_install_init"] = "FAIL"
            evidence["checks"]["wheel_upgrade_idempotent_init"] = "BLOCKED: prior init failed"
            project = fixture("Fresh project # percent%20")
        install_wheel(wheels[1])
        executable = py.parent / ("aok.exe" if os.name == "nt" else "aok")
        legacy_executable = py.parent / ("agent-bridge.exe" if os.name == "nt" else "agent-bridge")
        assert executable.is_file() and not legacy_executable.exists()
        run([py,"-c","from importlib.metadata import distribution; "
                    "assert {ep.name for ep in distribution('agent-orchestration-kit').entry_points "
                    "if ep.group == 'console_scripts'} == {'aok'}"], project, env)
        entry = [executable]
        assert "usage: aok" in cli("--help")
        cli("init")
        servers = json.loads((project/".mcp.json").read_text())["mcpServers"]
        assert set(servers) == {"aok"} and servers["aok"]["command"] == "aok"
        settings = json.loads((project/".claude/settings.json").read_text())
        assert settings["enabledMcpjsonServers"] == ["aok"]
        evidence["checks"]["aok_only_entrypoint_mcp_migration"] = "PASS"
        assert "already up to date" in cli("init")
        assert (project/"AGENTS.md").read_bytes().startswith(user_rules)
        config = json.loads(cli("config-check"))
        assert config["ok"] and config["settings_status"] == "VALID"
        assert not config["migration_required"]
        settings_path = project / ".aok/settings.yaml"
        assert settings_path.is_file() and not (project / ".ai/config.json").exists()
        evidence["checks"]["candidate_wheel_idempotent_init"] = "PASS"
        if legacy_error is None:
            evidence["checks"]["wheel_upgrade_idempotent_init"] = "PASS"
        doctor = json.loads(cli("doctor", "--no-auth"))
        runtimes = json.loads(cli("provider", "list"))
        assert {r["provider"] for r in runtimes} == {"openai", "anthropic", "google", "opencode"}
        assert {r["command"] for r in runtimes} == {"codex", "claude", "agy", "opencode"}
        assert all(r["auth_status"] == "NOT_CHECKED" for r in runtimes)
        if doctor["mode"] == "observer":
            assert not any(r["managed_install_supported"] for r in runtimes)
        evidence["checks"]["runtime_inventory_no_login"] = "PASS"
        exported = work / "adapter-pack"
        export_args = [*entry, "integrations", "export", "generic", str(exported),
                       "--project", str(project)]
        refused = subprocess.run(export_args, cwd=project, env=env, text=True,
                                 encoding="utf-8", errors="replace", capture_output=True, timeout=15)
        assert refused.returncode != 0 and "generic is not enabled in .aok/settings.yaml" in (
            refused.stdout + refused.stderr), (refused.returncode, refused.stdout, refused.stderr)
        assert not exported.exists()
        evidence["checks"]["unselected_integration_export_refusal"] = "PASS"
        # Explicit owner selection: preserve the existing runtime and other host settings.
        run([py, "-c", "from pathlib import Path; import yaml; "
             "p=Path('.aok/settings.yaml'); data=yaml.safe_load(p.read_text(encoding='utf-8')); "
             "data['integrations']['hosts']['generic']={'enabled': True, 'format': 'workspace'}; "
             "p.write_text(yaml.safe_dump(data, sort_keys=False), encoding='utf-8')"], project, env)
        owner_settings = settings_path.read_bytes()
        cli("integrations","export","generic",str(exported),"--project",str(project))
        assert (exported/".agents/skills/agent-orchestration/SKILL.md").is_file()
        evidence["checks"]["installed_integration_export"] = "PASS"
        evidence["capabilities"] = doctor["capabilities"]
        observer = doctor["mode"] == "observer"
        # Validate actual public SDK import out of checkout and seed an observer fixture
        # without invoking a native provider. Supported execution hosts use normal CLI create.
        create = {"objective":"Smoke task","allowed_paths":["src/**"],
                  "acceptance_criteria":["Fixture observed"],"verification_commands":["python3 -c 'assert True'"]}
        spec = work/"task.json"; spec.write_text(json.dumps(create))
        if observer:
            run([py,"-c","from bridge.service import Bridge; from bridge.models import TaskSpec; import json,sys;"
                        "b=Bridge(); b.store.create(TaskSpec.model_validate(json.load(open(sys.argv[1]))),'fixture')",spec], project,env)
            refused = subprocess.run([str(executable),"execute","T0001"],cwd=project,env=env,
                                     capture_output=True,text=True,timeout=15)
            assert refused.returncode != 0 and "observer host" in refused.stderr
            evidence["checks"]["native_execution_refusal"] = "PASS"
        else:
            cli("create",str(spec))
        listed = json.loads(cli("list"))
        assert len(listed) == 1 and listed[0]["state"] == "READY"
        run([py,"-c", "import asyncio; from bridge.sdk import BridgeClient\n"
                 "async def check():\n    async with BridgeClient('.', observer=True) as c:\n"
                 "        assert c.observer and len(await c.list_tasks()) == 1\nasyncio.run(check())"],project,env)
        run([py,"-c",MCP_PROBE],project,env)
        evidence["checks"]["cli_mcp_sdk_surface"] = "PASS"
        # Actual loopback browser API with one-time cookie, no provider credentials.
        web = subprocess.Popen([str(executable),"web","--port","0","--read-only"],
                               cwd=project,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            line = web.stdout.readline().strip()
            assert line.startswith("aok web: http://127.0.0.1:"),line
            base, code = line.split("web: ",1)[1].split("/?code=",1)
            port = int(base.rsplit(":",1)[1])
            conn = HTTPConnection("127.0.0.1",port,timeout=10)
            conn.request("GET","/?code="+code); r=conn.getresponse()
            assert r.status==303
            cookie=r.getheader("Set-Cookie").split(";",1)[0]; r.read()
            conn.request("GET","/api/overview",headers={"Cookie":cookie}); r=conn.getresponse()
            data=json.loads(r.read())
            assert r.status==200 and not data["actions"] and len(data["tasks"])==1, (
                r.status, data.get("actions"), len(data.get("tasks", [])), len(data.get("projects", [])))
            assert data["observer"] == observer
            conn.request("POST",f"/api/projects/{data['tasks'][0]['pid']}/tasks/T0001/actions",body="{}",
                         headers={"Cookie":cookie,"Content-Type":"application/json"}); r=conn.getresponse()
            assert r.status==405; r.read();conn.close()
            evidence["checks"]["loopback_http_observer"] = "PASS"
            if args.browser:
                run(["node",kit/"scripts/platform_browser.cjs"],project,env,
                    input_text=json.dumps({"base":base,"cookie":cookie,"observer":observer}),timeout=60)
                evidence["checks"]["real_browser_observer"] = "PASS"
        finally:
            web.terminate()
            try: web.wait(timeout=10)
            except subprocess.TimeoutExpired: web.kill();web.wait()
        cli("uninstall")
        assert (project/"AGENTS.md").read_bytes()==user_rules
        assert not (project/".mcp.json").exists()
        assert settings_path.read_bytes() == owner_settings
        evidence["checks"]["uninstall_preserves_owner_files"] = "PASS"
        if os.name == "nt":
            # Presence alone is not an execution/installation test of WSL2.
            evidence["wsl2_execution"] = "BLOCKED: requires an independently tested WSL2 distro and provider login"
    evidence_path.parent.mkdir(parents=True,exist_ok=True)
    evidence_path.write_text(json.dumps(evidence,indent=2)+"\n")
    print(json.dumps(evidence,indent=2))
    if legacy_error is not None:
        raise SystemExit("Prior wheel init failed; candidate fresh install was exercised, upgrade remains BLOCKED")


if __name__ == "__main__":
    main()
