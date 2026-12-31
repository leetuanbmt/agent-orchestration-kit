#!/usr/bin/env python3
"""Repeatable local transport benchmark; deliberately uses fake CLI, never a live model.

Run with the installed checkout's Python and --checkout pointing to that checkout.
Use --baseline on versions before risk-based routing. Save JSON stdout externally.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import shlex
import shutil
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

from bridge.config import BridgeConfig
from bridge.orchestrator import parse
from bridge.service import Bridge


def run(args: argparse.Namespace) -> dict:
    fake = args.checkout.resolve() / "tests/fakes/codex"
    real_git = shutil.which("git")
    if not real_git or not fake.is_file():
        raise SystemExit("Git and the checkout's fake CLI are required")
    original_env = dict(os.environ)
    rows = []
    arms = {"test-only": "execute, test", "execute-review": "execute, test, review",
            "full-plan-review": "plan, execute, test, review"}
    if not args.baseline:
        arms["risk-based"] = "execute, test, review"
    try:
        with tempfile.TemporaryDirectory(prefix="harness-benchmark-") as temp:
            base = Path(temp)
            meter = base / "bin"
            meter.mkdir()
            wrapper = meter / "git"
            wrapper.write_text('#!/bin/sh\nprintf "git\\n" >> "$AUDIT_GIT_METER"\nexec '
                               + shlex.quote(real_git) + ' "$@"\n')
            wrapper.chmod(0o755)
            for repeat in range(1, args.repeats + 1):
                for arm, stages in arms.items():
                    work = base / f"{repeat}-{arm}"
                    project = work / "proj"
                    (project / "src").mkdir(parents=True)
                    (project / "src/app.py").write_text("x = 1\n")
                    (project / "dependency.txt").write_text("enabled\n")
                    (project / ".gitignore").write_text("cache.dat\n")
                    for name in ("home", "fake", "codex"):
                        (work / name).mkdir()
                    (work / "codex/auth.json").write_text("{}")
                    counter = work / "git.log"
                    counter.touch()
                    os.environ.clear()
                    os.environ.update(HOME=str(work / "home"),
                                      PATH=f"{meter}:{fake.parent}:{original_env['PATH']}",
                                      AUDIT_GIT_METER=str(counter), AGENT_BRIDGE_HOME=str(work / "state"),
                                      FAKE_CODEX_DIR=str(work / "fake"), FAKE_CODEX_SCENARIO="ok")
                    for command in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "baseline"]):
                        subprocess.run([real_git, "-C", str(project), "-c", "user.name=Fixture",
                                        "-c", "user.email=fixture@example.invalid", *command],
                                       check=True, capture_output=True)
                    policy = ", review_policy: risk_based" if arm == "risk-based" else ""
                    orch = parse(f"""version: 1
accounts: {{default: {{provider: openai, home: "{work / 'codex'}"}}}}
agents: {{codex: {{adapter: codex-cli, account: default}}}}
roles: {{executor: codex, reviewer: codex, planner: codex}}
workflow: {{stages: [{stages}]{policy}}}
""")
                    check = "python3 -c " + shlex.quote(
                        "from pathlib import Path; assert Path('src/app.py').read_text().strip()=='x = 2'")
                    options = {} if args.baseline else {
                        "trusted_verification": [check] if arm == "risk-based" else []}
                    bridge = Bridge(project, BridgeConfig(codex_bin=str(fake), lock_dir=str(work / "locks"),
                                                          retry_backoff_s=0, **options), orch)
                    spec = dict(objective="Set x=2", allowed_paths=["src/**"],
                                acceptance_criteria=["App x is 2"], verification_commands=[check])
                    os.environ.update(FAKE_CODEX_WRITE="src/app.py=x = 2\n",
                                      FAKE_CODEX_PLAN=json.dumps([spec]))
                    counter.write_text("")
                    start = time.monotonic()
                    if arm == "full-plan-review":
                        plan = asyncio.run(bridge.plan("Set x=2", wait=True))
                        result = asyncio.run(bridge.run_workflow(plan["workflow_id"], wait=True))
                        task = result["tasks"][0]["task_id"]
                    else:
                        task = asyncio.run(bridge.create_task(spec))["task_id"]
                        result = asyncio.run(bridge.execute_task(task, wait=True))
                    elapsed = time.monotonic() - start
                    calls = [json.loads(line) for line in (work / "fake/log.jsonl").read_text().splitlines()]
                    attempt = bridge.store.attempts(task)[-1]
                    rows.append(dict(run=repeat, arm=arm, state=str(result["state"]),
                                     correct=(project / "src/app.py").read_text().strip() == "x = 2",
                                     checks=len(attempt["verification"]["checks"]), fake_cli_calls=len(calls),
                                     prompt_utf8_bytes=sum(len(c["prompt"].encode()) for c in calls),
                                     git_subprocesses=len(counter.read_text().splitlines()),
                                     seconds=round(elapsed, 4)))
    finally:
        os.environ.clear()
        os.environ.update(original_env)
    keys = ("fake_cli_calls", "prompt_utf8_bytes", "git_subprocesses", "seconds", "checks")
    return {"rows": rows, "median": {arm: {key: statistics.median(
        row[key] for row in rows if row["arm"] == arm) for key in keys} for arm in arms}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    evidence = run(args)
    print(json.dumps(evidence, indent=2))
    raise SystemExit(0 if all(row["state"] == "DONE" and row["correct"] and row["checks"]
                              for row in evidence["rows"]) else 1)
