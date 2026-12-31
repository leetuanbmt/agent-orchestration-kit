#!/usr/bin/env python3
"""Linux offline benchmark using actual AOK and repository-provided fake providers.

Run with a Python environment containing the candidate's locked dependencies:
  python runtime_benchmark.py --repo /path/to/checkout --output results.json
Does not install/login/contact any provider. Uses temporary HOME and exact fake CLI files.
"""
import argparse
import asyncio
import collections
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import resource
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

def capture():
    r = resource.getrusage(resource.RUSAGE_SELF)
    c = resource.getrusage(resource.RUSAGE_CHILDREN)
    return (r.ru_utime + r.ru_stime, c.ru_utime + c.ru_stime, r.ru_maxrss, c.ru_maxrss)

def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True)

def worker(args):
    from bridge.service import Bridge
    from bridge.config import BridgeConfig
    from bridge.orchestrator import parse
    from bridge.platforms import capabilities

    base = Path(args.scratch)
    root = base / "project"
    (root / "src").mkdir(parents=True)
    (root / "src" / "app.py").write_text("x = 1\n")
    for i in range(100):
        (root / "src" / f"module_{i}.py").write_text(f"# module {i}\n" + "pass\n" * 100)
    git(root, "init", "-q")
    git(root, "config", "gc.auto", "0")
    git(root, "add", ".")
    git(root, "-c", "user.email=fixture@local", "-c", "user.name=Fixture", "commit", "-qm", "initial")
    providers = [("codex", "openai", "codex-cli"), ("claude", "anthropic", "claude-cli"),
                 ("agy", "google", "agy-cli"), ("opencode", "opencode", "opencode-cli"),
                 ("codex2", "openai", "codex-cli"), ("claude2", "anthropic", "claude-cli")]
    accounts, agents = {}, {"client": {"adapter": "client"}}
    for name, provider, adapter in providers[:args.accounts]:
        account = {"provider": provider}
        if provider != "opencode":
            home = base / "provider-homes" / name
            marker = {"openai": "auth.json", "anthropic": ".credentials.json",
                      "google": ".gemini/antigravity-cli/antigravity-oauth-token"}[provider]
            p = home / marker
            p.parent.mkdir(parents=True)
            p.write_text("fake-fixture")
            account["home"] = str(home)
        accounts[name] = account
        agents[name] = {"adapter": adapter, "account": name}
    cfg = BridgeConfig(verify_sandbox="none", lock_dir=str(base / "locks"), retry_backoff_s=0)
    orch = parse(json.dumps({"accounts": accounts, "agents": agents,
                             "roles": {"planner": "client", "executor": "codex", "reviewer": "client"}, "workflow": {"verify_sandbox":"none"}}))
    calls = collections.Counter()
    def audit(event, values):
        if event == "subprocess.Popen":
            exe, argv, *_ = values
            name = Path(os.fsdecode(exe)).name
            if isinstance(argv, (list, tuple)):
                # Record executable + safe verb, not prompts, paths, account refs or secrets.
                if name == "git":
                    verb = next((arg for arg in argv[1:] if arg in {
                        "rev-parse","status","ls-files","diff","worktree","show","ls-tree",
                        "cat-file","hash-object","write-tree","config","read-tree"}), "other")
                elif name in {"codex","claude","agy","opencode"}:
                    verb = str(argv[1]) if len(argv) > 1 and argv[1] in {
                        "--version","login","auth","exec","run"} else "other"
                else:
                    verb = ""
            else:
                verb = ""
            calls[f"{name} {verb}".rstrip()] += 1
    sys.addaudithook(audit)
    b = Bridge(root, cfg, orch)
    rows = []
    def measure(label, fn):
        calls.clear()
        a = capture()
        start = time.perf_counter()
        result = fn()
        elapsed = time.perf_counter() - start
        z = capture()
        rows.append({"operation":label, "wall_ms":elapsed*1000,
                     "self_cpu_ms":(z[0]-a[0])*1000, "children_cpu_ms":(z[1]-a[1])*1000,
                     "self_peak_rss_kib":z[2], "largest_child_peak_rss_kib":z[3],
                     "direct_child_spawns":sum(calls.values()), "spawns":dict(calls)})
        return result
    for _ in range(args.polls):
        p = measure("doctor", capabilities)
        assert p["mode"] == "execution-host", p
        h = measure("health", lambda: asyncio.run(b.health()))
        assert h["ok"], h
        a = measure("account_list", b.list_accounts)
        assert len(a["accounts"]) == args.accounts and all(x["logged_in"] for x in a["accounts"]), a
        g = measure("agents", b.list_agents)
        assert all(x["available"] for x in g["agents"]), g
        # Actual separate calls matching regular CLI/MCP; combined lookup below for overlap evidence.
        measure("paired_list_accounts_agents", lambda: b.list_agents(
            {row["name"]:row["logged_in"] for row in b.list_accounts()["accounts"]}))
    if args.task:
        os.environ["FAKE_CODEX_WRITE"] = "src/app.py=x = 2\n"
        async def lifecycle():
            t = await b.create_task({
                "objective": "Set x to 2 in src/app.py",
                "allowed_paths": ["src/**"],
                "acceptance_criteria": ["src/app.py contains x = 2"],
                "verification_commands": [
                    "python3 -c \"import pathlib,sys; sys.exit(0 if 'x = 2' in pathlib.Path('src/app.py').read_text() else 1)\""
                ],
            })
            tid = t["task_id"]
            await b.execute_task(tid, wait=True)
            result = await b.task_result(tid)
            assert result["attempts"][-1]["verification"]["passed"], result
            done = await b.review_task(tid, "approve", "Fixture deterministic verification passed")
            assert done["state"] == "DONE", done
            assert (root / "src/app.py").read_text() == "x = 2\n"
            return {"state":done["state"], "provider":"fake codex", "verified":True}
        outcome = measure("task_lifecycle", lambda: asyncio.run(lifecycle()))
    else:
        outcome = None
    print(json.dumps({"account_count":args.accounts, "rows":rows,"task_outcome":outcome}))

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--output", type=Path)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--polls", type=int, default=6)
    p.add_argument("--accounts", type=int, default=1)
    p.add_argument("--worker", action="store_true")
    p.add_argument("--scratch")
    p.add_argument("--task", action="store_true")
    args = p.parse_args()
    args.repo = args.repo.resolve()
    if args.worker:
        sys.path.insert(0, str(args.repo))
        return worker(args)
    if sys.platform != "linux":
        raise SystemExit("Linux resource units and execution host required")
    results = []
    for count in (1,4,6):
        for repeat in range(args.repeats):
            with tempfile.TemporaryDirectory(prefix="aok-runtime-bench-", dir=args.output.resolve().parent) as tmp:
                base = Path(tmp)
                (base/"home").mkdir()
                bins = base/"fakes"
                bins.mkdir()
                for fake in ["codex","claude","agy","opencode"]:
                    shutil.copyfile(args.repo/"tests/fakes"/fake,bins/fake)
                    (bins/fake).chmod(0o755)
                    if count == 1 and fake != "codex":
                        (bins/fake).unlink()
                # Avoid any live provider CLI via PATH. Git and python are explicit known paths.
                tools = base/"tools"; tools.mkdir()
                for tool, path in {"python3":sys.executable, "git":shutil.which("git"),
                                    "env":shutil.which("env"), "true":shutil.which("true")}.items():
                    if path:
                        (tools/tool).symlink_to(Path(path).absolute())
                env = {"HOME":str(base/"home"), "PATH":f"{bins}:{tools}",
                       "GIT_CONFIG_NOSYSTEM":"1", "GIT_CONFIG_GLOBAL":"/dev/null",
                       "LANG":"C.UTF-8", "PYTHONNOUSERSITE":"1",
                       "AGENT_BRIDGE_HOME":str(base/"state"),
                       **{f"FAKE_{fake.upper()}_DIR":str(base/f"fake-{fake}") for fake in
                          ("codex","claude","agy","opencode")}}
                cmd = [sys.executable, str(Path(__file__).resolve()), "--worker",
                       "--repo",str(args.repo),"--scratch",tmp,"--accounts",str(count),
                       "--polls",str(args.polls),"--task"]
                r = subprocess.run(cmd, env=env, capture_output=True, text=True)
                if r.returncode:
                    raise RuntimeError(r.stderr)
                results.append(json.loads(r.stdout))
    groups = collections.defaultdict(list)
    for run in results:
        for row in run["rows"]:
            groups[(run["account_count"],row["operation"])].append(row)
    summaries = []
    for (count, op), rows in groups.items():
        summaries.append({"accounts":count,"operation":op,"samples":len(rows),
                          **{f"median_{key}":statistics.median(r[key] for r in rows) for key in
                             ("wall_ms","self_cpu_ms","children_cpu_ms","self_peak_rss_kib",
                              "largest_child_peak_rss_kib","direct_child_spawns")},
                          "spawns_per_sample":rows[-1]["spawns"]})
    output = {"git_commit":git(args.repo,"rev-parse","HEAD").stdout.decode().strip(),
              "kernel":platform.release(),"python":sys.version,
              "machine":platform.machine(),"cpu_count":os.cpu_count(),
              "deps":{d:importlib.metadata.version(d) for d in ("mcp","pyyaml","textual","pydantic")},
              "fixture":"101 tracked Python files, single deterministic checked task, real runtime, fake providers",
              "repeat_runs":args.repeats,"polls":args.polls,"summary":summaries,"runs":results}
    args.output.write_text(json.dumps(output,indent=2)+"\n")
    print(json.dumps(summaries,indent=2))

if __name__ == "__main__":
    main()
