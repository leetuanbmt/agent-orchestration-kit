#!/usr/bin/env python3
"""Actual Kit dashboard polling benchmark; isolated, synthetic task histories.

No providers, credentials, production data, or network calls. Each project has
32 valid seeded task records and one live harmless dummy runner, matching the
one-active-task-per-worktree gate. The dashboard executes its actual projection.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import resource
import statistics
import subprocess
import sys
import time
from pathlib import Path


def worker(roots_path, count, n):
    from bridge.progress import snapshot
    roots = json.loads(Path(roots_path).read_text())[:count]
    calls = collections.Counter()

    def audit(event, args):
        if event == "subprocess.Popen":
            calls[Path(args[0]).name] += 1

    sys.addaudithook(audit)
    rows = []
    for i in range(n):
        before = calls.copy()
        start = time.perf_counter()
        cpu = resource.getrusage(resource.RUSAGE_SELF)
        child = resource.getrusage(resource.RUSAGE_CHILDREN)
        result = snapshot(roots)
        end = time.perf_counter()
        cpu_end = resource.getrusage(resource.RUSAGE_SELF)
        child_end = resource.getrusage(resource.RUSAGE_CHILDREN)
        assert len(result["projects"]) == count
        assert len(result["tasks"]) == count * 32
        assert len(result["running"]) == count
        assert all(not p.get("error") for p in result["projects"])
        assert all(t.get("exception") != "runner_dead" for t in result["tasks"])
        rows.append({
            "phase": "first" if i == 0 else "warm",
            "milliseconds": (end - start)*1000,
            "cpu_ms": ((cpu_end.ru_utime-cpu.ru_utime)+(cpu_end.ru_stime-cpu.ru_stime)+
                       (child_end.ru_utime-child.ru_utime)+(child_end.ru_stime-child.ru_stime))*1000,
            "subprocesses": dict(calls-before),
            "projects": count, "tasks": len(result["tasks"]), "active": len(result["running"]),
        })
    return {"polls": rows,
            "process_peak_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1048576 if sys.platform == "darwin" else 1024)}


def seed(root, projects, runners):
    from bridge.models import Actor, State, TaskSpec
    from bridge.security import process_started
    from bridge.state import Store
    from bridge.storage import locate

    roots = []
    for p in range(projects):
        path = root / f"project-{p:02d}"
        path.mkdir()
        (path / "README.md").write_text("Example project\n")
        subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "init", "-q", str(path)], check=True)
        subprocess.run(["git", "-C", str(path), "add", "README.md"], check=True)
        subprocess.run(["git", "-C", str(path), "-c", "user.name=Benchmark", "-c", "user.email=bench@example.invalid",
                        "-c", "core.hooksPath=/dev/null", "commit", "-qm", "Fixture"], check=True)
        db = Store(locate(path, create=True).dir / "bridge.db")
        runner = subprocess.Popen(["sleep", "120"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        runners.append(runner)
        for i in range(32):
            spec = TaskSpec(objective=f"Fixture task {i} for workspace {p}", allowed_paths=["README.md"],
                            acceptance_criteria=["Fixture is readable"], verification_commands=["python3 -c 'print(1)'"])
            row, duplicate = db.create(spec, hashlib.sha256(spec.model_dump_json().encode()).hexdigest(), agent="default", account="default")
            assert not duplicate
            tid = row["id"]
            if i == 31:
                db.transition(tid, State.RUNNING, Actor.BRIDGE, runner_pid=runner.pid,
                              runner_started=process_started(runner.pid))
            elif i % 4 != 0:
                db.transition(tid, State.RUNNING, Actor.BRIDGE)
                if i % 4 == 1:
                    db.transition(tid, State.PAUSED, Actor.BRIDGE, failure="QUOTA: fixture")
                else:
                    db.transition(tid, State.VERIFYING, Actor.BRIDGE)
                    db.transition(tid, State.REVIEW, Actor.BRIDGE)
                    if i % 4 == 3:
                        db.transition(tid, State.APPROVED, Actor.CLIENT)
                        db.transition(tid, State.DONE, Actor.BRIDGE)
        db.db.close()
        roots.append(str(path))
    return roots


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--worker", type=Path)
    parser.add_argument("--count", type=int)
    parser.add_argument("--polls", type=int, default=6)
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(worker(args.worker, args.count, args.polls)))
        return
    work = args.work.resolve()
    work.mkdir()
    home = work / "home"; home.mkdir()
    repo = args.repo.resolve()
    env = {"HOME": str(home), "PATH": os.environ["PATH"], "PYTHONPATH": str(repo),
           "PYTHONDONTWRITEBYTECODE": "1", "TMPDIR": str(work), "LC_ALL": "C.UTF-8",
           "LANG": "C.UTF-8", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}
    os.environ.clear()
    os.environ.update(env)
    sys.path.insert(0, str(repo))
    runners = []
    try:
        roots = seed(work, 24, runners)
        target = work / "roots.json"; target.write_text(json.dumps(roots))
        results = []
        for count in (1, 8, 24):
            for repetition in range(3):
                data = json.loads(subprocess.check_output([sys.executable, __file__, "--worker", str(target), "--count",
                                                           str(count), "--polls", str(args.polls)], env=env))
                results.append({"projects": count,"round":repetition+1,**data})
        s = []
        for count in (1, 8, 24):
            runs = [r for r in results if r["projects"] == count]
            for phase in ("first","warm"):
                polls = [p for r in runs for p in r["polls"] if p["phase"] == phase]
                s.append({"projects":count, "phase":phase, "samples":len(polls),
                          "median_ms":statistics.median(p["milliseconds"] for p in polls),
                          "median_cpu_ms":statistics.median(p["cpu_ms"] for p in polls),
                          "subprocesses":sorted(set(json.dumps(p["subprocesses"],sort_keys=True) for p in polls)),
                          "peak_rss_mib_median":statistics.median(r["process_peak_rss_mib"] for r in runs)})
        result={"workload":"actual bridge.progress.snapshot; 32 seeded task records and 1 live harmless runner per project. No providers;",
                "runner":"Python "+sys.version.split()[0]+" on "+sys.platform,
                "summary":s,"rows":results}
        args.out.write_text(json.dumps(result, indent=2)+"\n")
        print(json.dumps(s,indent=2))
    finally:
        for p in runners: p.terminate()
        for p in runners: p.wait(timeout=5)


if __name__ == "__main__":
    main()
