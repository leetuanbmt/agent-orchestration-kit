#!/usr/bin/env python3
"""Reproducible local benchmark (POSIX); invoke with Kit's installed Python.

  python benchmark.py --repo /path/to/agent-orchestration-kit --go /path/to/go
Only creates temporary worktrees and synthetic files beneath --work. No live
providers, Git network activity, credentials, or writes to the source checkout.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def command(argv, **kw):
    return subprocess.check_output([str(x) for x in argv], **kw)


def git(root, *args, env):
    return command(["git", "-C", root, "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
                    "-c", "user.name=Benchmark", "-c", "user.email=benchmark@example.invalid", *args],
                   env=env).decode().strip()


def prepare_fixture(repo, root, scale, env):
    # --no-hardlinks keeps the clone's evidence objects isolated from source.
    command(["git", "-c", "core.hooksPath=/dev/null", "clone", "-q", "--no-hardlinks", "--local", repo, root], env=env)
    commit = git(root, "rev-parse", "HEAD", env=env)
    paths = command(["git", "-C", root, "ls-files", "-z"], env=env).decode().split("\0")
    tracked = [p for p in paths if p and (root / p).is_file() and not (root / p).is_symlink()]
    source_regular_bytes = sum((root / p).stat().st_size for p in tracked)
    if scale:
        for i in range(scale):
            for p in tracked:
                dst = root / "scaled-fixture" / f"{i:02d}" / p
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(root / p, dst)
        git(root, "add", "-f", "scaled-fixture", env=env)
        git(root, "commit", "-qm", "Replicate tracked repository files for scale test", env=env)
    # Exercise regular, edited, removed, mode, Unicode/space, symlink, ignored paths.
    edit = root / "README.md"
    edit.write_bytes(edit.read_bytes() + b"\n<!-- benchmark edit -->\n")
    edit.chmod(edit.stat().st_mode | 0o100)
    (root / "README.vi.md").unlink()
    new = root / "benchmark-new"; new.mkdir()
    (new / "file with space-\u0111.txt").write_text("benchmark fixture\n")
    (new / "link").symlink_to("file with space-\u0111.txt")
    cache = root / ".pytest_cache"; cache.mkdir(exist_ok=True)
    (cache / "benchmark-data").write_text("cache sample")
    (root / ".env").write_text("BENCHMARK_FIXTURE=not-a-secret\n")
    return {
        "source_commit": commit,
        "fixture_commit": git(root, "rev-parse", "HEAD", env=env),
        "tracked": len(command(["git", "-C", root, "ls-files", "-z"], env=env).split(b"\0")) - 1,
        "source_regular_files": len(tracked),
        "source_regular_bytes": source_regular_bytes,
        "fixture_regular_bytes": sum(p.stat().st_size for p in root.rglob("*") if p.is_file() and not p.is_symlink() and ".git" not in p.relative_to(root).parts),
    }


def run_measured(argv, env, work, expected_failure=False):
    # wait4 gives per-child usage. On Linux RSS is KiB, on macOS bytes.
    # CPU includes terminated child usage on POSIX; RSS is NOT process-tree sum.
    with tempfile.TemporaryFile(dir=work) as out, tempfile.TemporaryFile(dir=work) as err:
        start = time.perf_counter()
        proc = subprocess.Popen([str(x) for x in argv], stdout=out, stderr=err, env=env, cwd=work)
        _, status, usage = os.wait4(proc.pid, 0)
        proc.returncode = os.waitstatus_to_exitcode(status)
        wall = time.perf_counter() - start
        out.seek(0); err.seek(0)
        stdout, stderr = out.read().decode(), err.read().decode(errors="replace")
        if expected_failure:
            if proc.returncode == 0:
                raise RuntimeError(f"Expected refusal: {argv}")
            return {"returncode": proc.returncode, "stderr_tail": stderr.splitlines()[-1] if stderr else ""}
        if proc.returncode:
            raise RuntimeError(f"Command failed: {argv}\n{stderr}")
        rows = [json.loads(line) for line in stdout.splitlines() if line.strip()]
        return {
            "process_wall_s": wall,
            "process_user_cpu_s": usage.ru_utime,
            "process_system_cpu_s": usage.ru_stime,
            "process_peak_rss_kib": usage.ru_maxrss / (1024 if sys.platform == "darwin" else 1),
            "measurements": rows,
        }


def summary(rows):
    groups = {}
    for r in rows:
        key = (r["fixture"], r["mode"], r["process"])
        groups.setdefault(key, []).append(r)
    result = []
    for key, runs in sorted(groups.items()):
        measurements = [m for r in runs for m in (r["measurements"][1:] if r["process"] == "warm" else r["measurements"])]
        seconds = [m["seconds"] for m in measurements]
        result.append({
            "fixture": key[0], "mode": key[1], "process": key[2],
            "samples": len(seconds), "files": measurements[0]["files"],
            "scan_median_ms": statistics.median(seconds) * 1000,
            "scan_min_ms": min(seconds) * 1000,
            "scan_max_ms": max(seconds) * 1000,
            "process_wall_per_scan_median_ms": statistics.median(r["process_wall_s"] / len(r["measurements"]) for r in runs) * 1000,
            "process_cpu_per_scan_median_ms": statistics.median((r["process_user_cpu_s"] + r["process_system_cpu_s"]) / len(r["measurements"]) for r in runs) * 1000,
            "process_peak_rss_median_mib": statistics.median(r["process_peak_rss_kib"] for r in runs) / 1024,
            "git_subprocesses_per_scan": sorted(set(m["git_subprocesses"] for m in measurements)),
        })
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--go", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cold-rounds", type=int, default=5)
    parser.add_argument("--warm-rounds", type=int, default=3)
    parser.add_argument("--warm-scans", type=int, default=4)
    parser.add_argument("--scale", type=int, default=12)
    args = parser.parse_args()
    repo = args.repo.resolve()
    go = args.go.resolve()
    work = args.work.resolve()
    work.mkdir(parents=True)
    fixture_root = work / "fixtures"; fixture_root.mkdir()
    home = work / "home"; home.mkdir()
    cache = work / "go-cache"; cache.mkdir()
    # Fixture environment explicitly contains no user auth/config/Git overrides.
    env = {"HOME": str(home), "PATH": os.environ["PATH"],
           "PYTHONPATH": str(repo), "PYTHONDONTWRITEBYTECODE": "1",
           "TMPDIR": str(work), "LC_ALL": "C.UTF-8", "LANG": "C.UTF-8",
           "GOCACHE": str(cache), "CGO_ENABLED": "0",
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}
    binary = work / "inventory"
    subprocess.run([str(go), "build", "-trimpath", "-ldflags=-s -w", "-o", str(binary), str(HERE / "inventory.go")],
                   check=True, env=env)
    fixtures = {"real": fixture_root / "real", "scaled": fixture_root / "scaled"}
    metadata = {name: prepare_fixture(repo, root, 0 if name == "real" else args.scale, env) for name, root in fixtures.items()}
    # Import the pinned snapshot, not a source checkout that could change mid-run.
    env["PYTHONPATH"] = str(fixtures["real"])
    rows = []
    modes = ["python_inventory", "go_inventory", "python_manifest", "python_snapshot"]

    def argv(mode, root, n):
        if mode == "go_inventory":
            return [binary, root, str(n)]
        return [sys.executable, HERE / "python_worker.py", root, mode.removeprefix("python_"), str(n)]

    neg = {}
    for name, root in fixtures.items():
        git(root, "update-index", "--assume-unchanged", "README.md", env=env)
        try:
            neg[name] = {mode: run_measured(argv(mode, root, 1), env, work, True)
                         for mode in ["python_inventory", "go_inventory"]}
            assert "unsupported index flags/stages" in neg[name]["python_inventory"]["stderr_tail"]
            assert "unsupported index flags/stages" in neg[name]["go_inventory"]["stderr_tail"]
        finally:
            git(root, "update-index", "--no-assume-unchanged", "README.md", env=env)

    # Process launches are deterministically interleaved to avoid running one
    # language only in a different time/cache window. No forced disk-cache
    # flushing: cold = new process, not cold disk.
    rng = random.Random(20261231)
    for fixture, root in fixtures.items():
        for process, rounds, n in [("cold", args.cold_rounds, 1), ("warm", args.warm_rounds, args.warm_scans)]:
            for round_no in range(1, rounds + 1):
                order = list(modes); rng.shuffle(order)
                for mode in order:
                    result = run_measured(argv(mode, root, n), env, work)
                    rows.append({"fixture": fixture, "mode": mode, "process": process, "round": round_no, **result})
                    print(f"{fixture} {process} {round_no} {mode}", flush=True)
    for fixture in fixtures:
        inv = [m for r in rows if r["fixture"] == fixture and r["mode"] in ("python_inventory", "go_inventory") for m in r["measurements"]]
        assert len(set((m["files"], m["digest"]) for m in inv)) == 1, f"Semantic mismatch: {fixture}"
        assert set(m["git_subprocesses"] for m in inv) == {1}, f"Git call count mismatch: {fixture}"
    # Same read-only fixture scanned by four independent processes. This tests
    # parallel process/Git launch pressure, not full agent concurrency.
    concurrency = []
    for fixture, root in fixtures.items():
        for round_no in range(1, 4):
            for mode in ("python_inventory", "go_inventory"):
                start = time.perf_counter()
                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                    futures = [pool.submit(run_measured, argv(mode, root, 1), env, work) for _ in range(4)]
                    children = [f.result() for f in futures]
                assert len(set(c["measurements"][0]["digest"] for c in children)) == 1
                concurrency.append({
                    "fixture": fixture, "mode": mode, "round": round_no, "workers": 4,
                    "batch_wall_s": time.perf_counter() - start,
                    "total_child_cpu_s": sum(c["process_user_cpu_s"]+c["process_system_cpu_s"] for c in children),
                    "git_subprocesses": sum(c["measurements"][0]["git_subprocesses"] for c in children),
                    "child_peak_rss_kib": [c["process_peak_rss_kib"] for c in children],
                })
    result = {
        "method": "Kit's actual _inventory + _fingerprint compared to a scoped Go implementation; full Python manifest and snapshot timed separately.",
        "runner": {"os": sys.platform, "uname": os.uname().sysname + " " + os.uname().release + " " + os.uname().machine,
                   "cpu_count": os.cpu_count(), "python": sys.version.split()[0], "go": command([go, "version"], env=env).decode().strip(),
                   "git": command(["git", "--version"], env=env).decode().strip(),
                   "go_comparator_binary_bytes": binary.stat().st_size},
        "fixture": metadata, "negative_control": neg, "rows": rows, "summary": summary(rows), "parallel_process_probe": concurrency,
        "limits": ["No live models or quota; benchmark measures worktree evidence path only.",
                   "Go comparator scope excludes submodules and malformed UTF-8; no production feature/security parity claimed.",
                   "Cold process does not mean cold filesystem cache; warm samples discard first scan per process.",
                   "Peak RSS is per measured process/OS rusage, not simultaneous process-tree memory.",
                   "Full Python manifest/snapshot perform more work than inventory comparator; do not compare those directly."],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    main()
