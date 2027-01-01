"""Two-version, state-preserving AOK wheel rehearsal on a disposable project (POSIX).

No real provider credentials, production state, release or upload. A scripted
adapter only supplies the provider protocol; product CLI, SQLite, verification,
human-gate checks and a real loopback durable-effect/lost-response are exercised.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import pty
import select
import shutil
import sqlite3
import subprocess
import tarfile
import threading
import time


def sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def stable_hash(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=repr).encode()).hexdigest()


def process(argv, *, cwd, env=None, timeout=180, expected=0):
    result = subprocess.run(list(map(str, argv)), cwd=cwd, env=env, input="",
                            text=True, capture_output=True, timeout=timeout)
    if (result.returncode == 0) != (expected == 0):
        raise RuntimeError(f"Unexpected command result {result.returncode}: {argv[0]} "
                           f"{result.stdout[-1000:]} {result.stderr[-1500:]}")
    return result


def sqlite_rows(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "SQLite integrity failure"
        schema = db.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name").fetchall()
        names = [r[1] for r in schema if r[0] == "table"]
        rows = {}
        for name in names:
            quoted = '"' + name.replace('"', '""') + '"'
            rows[name] = db.execute(f"SELECT * FROM {quoted} ORDER BY rowid").fetchall()
        return {"schema": schema, "rows": rows}


def db_fingerprints(state):
    result = {}
    for db in sorted(state.rglob("*.db")):
        data = sqlite_rows(db)
        result[db.relative_to(state).as_posix()] = {
            "schema_sha256": stable_hash(data["schema"]),
            "tables": {name: {"count": len(rows), "sha256": stable_hash(rows)}
                       for name, rows in data["rows"].items()},
            "logical_sha256": stable_hash(data),
        }
    assert result, "no AOK databases found"
    return result


def state_files(state):
    return {p.relative_to(state).as_posix(): sha(p) for p in sorted(state.rglob("*"))
            if p.is_file() and p.suffix != ".db" and not p.name.endswith((".db-wal", ".db-shm"))}


def snapshot(state):
    return {"databases": db_fingerprints(state), "evidence_files": state_files(state)}


def assert_idle(state):
    for path in state.rglob("*.db"):
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "tasks" in tables:
                columns = {r[1] for r in db.execute("PRAGMA table_info(tasks)")}
                fields = [f for f in ("runner_pid", "codex_pid") if f in columns]
                if fields:
                    # A paused transport failure may retain the exact dead
                    # provider PID as historical evidence. Prove no such
                    # process is live without killing/reclassifying a row.
                    for row in db.execute("SELECT " + ", ".join(fields) + " FROM tasks"):
                        for pid in row:
                            if pid is None:
                                continue
                            try:
                                os.kill(pid, 0)
                            except ProcessLookupError:
                                continue
                            raise RuntimeError("recorded runner/provider PID is still present; backup refused")
                assert db.execute("SELECT count(*) FROM tasks WHERE state IN "
                                  "('RUNNING','VERIFYING')").fetchone()[0] == 0
            if "workflows" in tables:
                assert db.execute("SELECT count(*) FROM workflows WHERE runner_pid IS NOT NULL OR "
                                  "agent_pid IS NOT NULL").fetchone()[0] == 0
            if "account_usage" in tables:
                assert db.execute("SELECT count(*) FROM account_usage WHERE state='reserved'").fetchone()[0] == 0


def coherent_backup(source, destination):
    """No raw SQLite/WAL copying: settled synthetic writers, online backup, all evidence bytes."""
    assert_idle(source)
    before = snapshot(source)
    destination.mkdir(mode=0o700)
    for item in sorted(source.rglob("*")):
        relative = item.relative_to(source)
        target = destination / relative
        assert not item.is_symlink(), "fixture backup must not follow links"
        if item.is_dir():
            target.mkdir(mode=0o700, parents=True, exist_ok=True)
        elif item.suffix == ".db":
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with closing(sqlite3.connect(item.resolve().as_uri() + "?mode=ro", uri=True)) as src:
                with closing(sqlite3.connect(target)) as dst:
                    src.backup(dst)
            target.chmod(0o600)
        elif not item.name.endswith((".db-wal", ".db-shm")):
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            shutil.copy2(item, target)
    assert snapshot(source) == before == snapshot(destination), "backup logical/evidence mismatch"
    return {"fingerprint": before, "database_sha256": {
        p.relative_to(destination).as_posix(): sha(p) for p in destination.rglob("*.db")}}


def bridge_db(state):
    values = list(state.glob("projects/*/worktrees/*/bridge.db"))
    assert len(values) == 1, values
    return values[0]


def project_fingerprint(project):
    return {
        "head": process(["git", "rev-parse", "HEAD"], cwd=project).stdout.strip(),
        "status": process(["git", "status", "--porcelain", "--untracked-files=all"], cwd=project).stdout,
        "files": {p.relative_to(project).as_posix(): sha(p) for p in sorted(project.rglob("*"))
                  if p.is_file() and ".git" not in p.relative_to(project).parts},
    }


def source_archive(repo, ref, dest):
    dest.mkdir()
    resolved = process(["git", "rev-parse", ref], cwd=repo).stdout.strip()
    data = subprocess.check_output(["git", "-C", str(repo), "archive", "--format=tar", resolved])
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        archive.extractall(dest, filter="data")
    tree = process(["git", "rev-parse", resolved + "^{tree}"], cwd=repo).stdout.strip()
    return resolved, tree


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    p.add_argument("--previous-ref", required=True)
    p.add_argument("--candidate-ref", required=True)
    p.add_argument("--work", type=Path, required=True, help="new disposable directory outside source")
    p.add_argument("--evidence", type=Path, required=True)
    p.add_argument("--offline", action="store_true")
    args = p.parse_args()
    if os.name != "posix":
        raise SystemExit("POSIX PTY rehearsal; native Windows execution remains observer-only")
    repo, work = args.repo.resolve(), args.work.resolve()
    if work.is_relative_to(repo):
        raise SystemExit("rehearsal outputs must be outside the repository")
    work.mkdir(mode=0o700, parents=True, exist_ok=False)
    evidence_path = args.evidence.resolve()
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    report = {"mode": "real installed wheels, synthetic adapter, real loopback durable effect",
              "offline": args.offline, "native_provider": "NOT_RUN", "checks": {},
              "versions": {}, "commands": [], "specs": {}}
    uv = shutil.which("uv")
    assert uv, "uv required"
    base_path = os.environ["PATH"]
    build_home = work / "build-home"
    build_home.mkdir(mode=0o700)
    cache = os.environ.get("UV_CACHE_DIR")
    build_env = {"HOME": str(build_home), "PATH": base_path, "PYTHONUTF8": "1"}
    if cache:
        build_env["UV_CACHE_DIR"] = cache
    project = work / "fixture"
    project.mkdir()
    home = work / "home"
    home.mkdir(mode=0o700)
    state = work / "state"
    bin_dir = work / "provider-bin"
    bin_dir.mkdir(mode=0o700)
    fake_state = work / "provider-fixture-state"
    fake_state.mkdir(mode=0o700)
    specs = work / "specs"
    specs.mkdir()
    ledger = work / "durable-effect.db"
    with closing(sqlite3.connect(ledger)) as db:
        db.executescript("CREATE TABLE requests(key TEXT); CREATE TABLE effects(key TEXT PRIMARY KEY);")
    operation_key = "wheel-upgrade-operation-1"

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            assert self.path == "/effect"
            key = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["key"]
            with closing(sqlite3.connect(ledger)) as db:
                with db:
                    db.execute("INSERT INTO requests VALUES (?)", (key,))
                    db.execute("INSERT OR IGNORE INTO effects VALUES (?)", (key,))
            self.close_connection = True  # commit succeeded, response deliberately lost

        def do_GET(self):
            assert self.path == "/status"
            with closing(sqlite3.connect(ledger)) as db:
                body = json.dumps({"requests": db.execute("SELECT COUNT(*) FROM requests").fetchone()[0],
                                   "applied": db.execute("SELECT COUNT(*) FROM effects").fetchone()[0]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()

    def effect_status():
        conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        try:
            conn.request("GET", "/status")
            result = conn.getresponse()
            assert result.status == 200
            return json.loads(result.read())
        finally:
            conn.close()

    commands = {}
    versions = {}
    try:
        for tag, ref in (("old", args.previous_ref), ("new", args.candidate_ref)):
            source = work / (tag + "-source")
            resolved, tree = source_archive(repo, ref, source)
            out = work / (tag + "-wheel")
            out.mkdir()
            offline = ["--offline"] if args.offline else []
            process([uv, "build", "--wheel", *offline, "--out-dir", out, source], cwd=work, env=build_env)
            wheel, = out.glob("*.whl")
            venv = work / (tag + "-venv")
            process([uv, "sync", "--locked", *offline, "--no-dev", "--no-install-project",
                     "--project", source], cwd=work, env={**build_env, "UV_PROJECT_ENVIRONMENT": str(venv)})
            py = venv / "bin/python"
            process([uv, "pip", "install", "--python", py, *offline, "--no-deps", wheel],
                    cwd=work, env=build_env)
            app = venv / "bin/aok"
            assert app.is_file()
            version = json.loads(process([py, "-I", "-c", "import json,sys,bridge,importlib.metadata;"
                "from pathlib import Path;assert Path(bridge.__file__).is_relative_to(Path(sys.prefix));"
                "print(json.dumps({'version':importlib.metadata.version('agent-orchestration-kit'),"
                "'python':sys.version.split()[0]}))"], cwd=work, env=build_env).stdout)
            assert version["version"]
            commands[tag], versions[tag] = app, py
            report["versions"][tag] = version | {"commit": resolved, "tree": tree, "wheel_sha256": sha(wheel),
                                                   "distinct_environment": tag + "-venv"}
        assert report["versions"]["old"]["commit"] != report["versions"]["new"]["commit"]
        assert report["versions"]["old"]["wheel_sha256"] != report["versions"]["new"]["wheel_sha256"]
        report["checks"]["separate_exact_wheels"] = "PASS"
        # Borrow the tracked fixture's existing provider protocol, not product logic.
        fake = work / "fake-codex.py"
        shutil.copyfile(work / "old-source/tests/fakes/codex", fake)
        wrapper = bin_dir / "codex"
        wrapper.write_text(f"""#!{versions['old']}
import http.client,json,os,sys
if sys.argv[1:2] == ['exec'] and os.environ.get('FAKE_UPGRADE_EFFECT') == '1':
    sys.stdin.read()
    conn=http.client.HTTPConnection('127.0.0.1',{server.server_port},timeout=5)
    conn.request('POST','/effect',body=json.dumps({{'key':{operation_key!r}}}),headers={{'Content-Type':'application/json'}})
    try: conn.getresponse()
    except (OSError,http.client.HTTPException): pass
    finally: conn.close()
    print('network connection closed after dispatch',file=sys.stderr)
    sys.exit(1)
os.execv(sys.executable,[sys.executable,{str(fake)!r},*sys.argv[1:]])
""")
        wrapper.chmod(0o700)

        def env(tag, **over):
            return {"HOME": str(home), "USERPROFILE": str(home),
                    "AGENT_BRIDGE_HOME": str(state), "PYTHONUTF8": "1",
                    "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1",
                    "PATH": str(bin_dir) + os.pathsep + str(commands[tag].parent) + os.pathsep + "/usr/bin:/bin",
                    "FAKE_CODEX_DIR": str(fake_state), "FAKE_CODEX_SCENARIO": "ok", **over}

        def cli(tag, *parts, ok=True, extra=None, plain=False):
            result = process([commands[tag], *parts], cwd=project, env=env(tag, **(extra or {})), expected=0 if ok else 1)
            record = {"wheel": tag, "args": [str(v).replace(str(work), "$LAB") for v in parts],
                      "exit_code": result.returncode, "stdout_sha256": hashlib.sha256(result.stdout.encode()).hexdigest()}
            if not ok:
                record["reason"] = result.stderr.strip().replace(str(work), "$LAB")[-1500:]
                report["commands"].append(record)
                return result.stderr
            data = result.stdout if plain else json.loads(result.stdout)
            if isinstance(data, dict):
                record.update({k: data[k] for k in ("task_id", "state", "external_effect", "duplicate") if k in data})
            report["commands"].append(record)
            return data

        def tty(tag, command, tid, *parts, ok=True):
            master, slave = pty.openpty()
            proc = subprocess.Popen([str(commands[tag]), command, tid, *parts], cwd=project,
                                    env=env(tag), stdin=slave, stdout=slave, stderr=slave)
            os.close(slave)
            transcript = bytearray()
            try:
                deadline = time.monotonic() + 10
                while b"Type the task id to confirm" not in transcript and time.monotonic() < deadline:
                    if select.select([master], [], [], 0.2)[0]:
                        transcript.extend(os.read(master, 4096))
                assert b"Type the task id to confirm" in transcript
                os.write(master, (tid + "\n").encode())
                assert (proc.wait(timeout=10) == 0) == ok
                while select.select([master], [], [], 0.05)[0]:
                    try:
                        chunk = os.read(master, 4096)
                        if not chunk:
                            break
                        transcript.extend(chunk)
                    except OSError:
                        break
                text = transcript.decode(errors="replace").replace(str(work), "$LAB")
                report["commands"].append({"wheel": tag, "args": [command, tid, *parts],
                                            "exit_code": proc.returncode, "synthetic_pty": True,
                                            "transcript_sha256": hashlib.sha256(text.encode()).hexdigest(),
                                            "transcript_tail": text[-1000:]})
                return text
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                os.close(master)

        def git(*parts):
            return process(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                            *parts], cwd=project, env=env("old")).stdout

        def write_spec(name, data):
            path = specs / (name + ".json")
            path.write_text(json.dumps(data, indent=2) + "\n")
            report["specs"][name] = data
            return path

        (project / "src").mkdir()
        for filename in ("done.py", "hold.py", "effect.py", "later.py"):
            (project / "src" / filename).write_text("x = 1\n")
        (project / "AGENTS.md").write_text("# Owner fixture rules\n")
        git("init", "-q")
        git("config", "gc.auto", "0")
        git("config", "maintenance.auto", "false")
        git("add", "-A")
        git("commit", "-qm", "initial fixture")
        cli("old", "init", plain=True)
        settings = project / ".aok/settings.yaml"
        process([versions["old"], "-I", "-c", "import yaml;from pathlib import Path;p=Path('.aok/settings.yaml');"
                "d=yaml.safe_load(p.read_text());d['runtime']={**d.get('runtime',{}),'verify_sandbox':'none',"
                "'retry_backoff_s':0};p.write_text(yaml.safe_dump(d,sort_keys=False))"], cwd=project, env=env("old"))
        report["fixture_only_verification_policy"] = "verify_sandbox=none; trusted disposable deterministic checks; not production"
        git("add", "-A")
        git("commit", "-qm", "install and pin fixture settings")
        assert cli("old", "config-check")["ok"]

        def ordinary(filename, risk):
            return {"objective": f"Set synthetic {filename} to x = 2",
                    "allowed_paths": ["src/" + filename],
                    "acceptance_criteria": [filename + " contains x = 2"],
                    "verification_commands": [f"python3 -c \"from pathlib import Path;assert "
                                              f"Path('src/{filename}').read_text()=='x = 2\\n'\""],
                    "risk_level": risk, "max_attempts": 1}

        done_spec = write_spec("done", ordinary("done.py", "low"))
        done = cli("old", "create", done_spec)["task_id"]
        assert cli("old", "execute", done, extra={"FAKE_CODEX_WRITE": "src/done.py=x = 2\n"})["state"] == "REVIEW"
        assert cli("old", "review", done, "--decision", "approve", "--notes", "Independent fixture verification passed")["state"] == "DONE"
        hold_spec = write_spec("hold", ordinary("hold.py", "high"))
        hold = cli("old", "create", hold_spec)["task_id"]
        assert cli("old", "execute", hold, extra={"FAKE_CODEX_WRITE": "src/hold.py=x = 2\n"})["state"] == "REVIEW"
        assert cli("old", "review", hold, "--decision", "approve", "--notes", "Verified fixture; human decision held")["state"] == "APPROVED"
        effect_data = {"objective": "Synthetic local durable operation with lost response",
                       "allowed_paths": ["src/effect.py"],
                       "acceptance_criteria": ["Independent durable service receipt", "No duplicate effect"],
                       "verification_commands": ["python3 -c \"raise RuntimeError('must not dispatch under effect hold')\""],
                       "external_effect": {"operation_key": operation_key, "description": "Synthetic idempotent operation"},
                       "max_attempts": 3}
        effect_spec = write_spec("external-effect", effect_data)
        effect = cli("old", "create", effect_spec)["task_id"]
        outcome = cli("old", "execute", effect, extra={"FAKE_UPGRADE_EFFECT": "1"})
        assert outcome["state"] == "PAUSED" and outcome["external_effect"]["status"] == "UNKNOWN"
        assert effect_status() == {"requests": 1, "applied": 1}
        ids = [done, hold, effect]

        def states(tag):
            return {tid: cli(tag, "status", tid)["state"] for tid in ids}

        def evidence_results(tag):
            # task_result evidence includes immutable attempt bytes, reviews, spec, and log references.
            return {tid: {k: data[k] for k in ("spec", "attempts", "reviews", "handoffs", "effect_reconciliations") if k in data}
                    for tid in ids for data in [cli(tag, "result", tid)]}

        old_states = states("old")
        assert list(old_states.values()) == ["DONE", "APPROVED", "PAUSED"]
        old_results = evidence_results("old")
        assert old_results[done]["attempts"][-1]["verification"]["passed"]
        assert old_results[hold]["attempts"][-1]["verification"]["passed"]
        # UNKNOWN never dispatches the deliberately failing verification command.
        assert not (old_results[effect]["attempts"][-1].get("verification") or {}).get("checks")
        report["seed"] = {"states": old_states, "effect": effect_status(),
                          "result_evidence_sha256": stable_hash(old_results)}
        report["checks"]["old_done_review_hold_external_unknown"] = "PASS"
        assert_idle(state)
        before = snapshot(state)
        report["pre_upgrade_backup"] = coherent_backup(state, work / "pre-upgrade-state")
        pre_project = project_fingerprint(project)
        shutil.copytree(project, work / "pre-upgrade-project")
        assert project_fingerprint(work / "pre-upgrade-project") == pre_project
        report["pre_upgrade_settings_sha256"] = sha(settings)
        report["checks"]["coherent_pre_upgrade_backup"] = "PASS"

        assert states("new") == old_states and evidence_results("new") == old_results
        assert snapshot(state) == before
        report["checks"]["new_reads_exact_old_history"] = "PASS"
        before_rows = sqlite_rows(bridge_db(state))["rows"]
        next_spec = write_spec("new-controlled-event", {"objective": "Read synthetic future work item",
            "allowed_paths": ["src/later.py"], "acceptance_criteria": ["Future scope kept separate"],
            "verification_commands": [], "max_attempts": 1})
        new_task = cli("new", "create", next_spec)["task_id"]
        assert new_task not in ids
        after_rows = sqlite_rows(bridge_db(state))["rows"]
        assert after_rows["tasks"][:-1] == before_rows["tasks"]
        assert after_rows["attempts"] == before_rows["attempts"]
        assert after_rows["events"][:-1] == before_rows["events"]
        assert len(after_rows["events"]) == len(before_rows["events"]) + 1
        assert cli("new", "status", new_task)["state"] == "READY"
        assert states("new") == old_states and evidence_results("new") == old_results
        assert effect_status() == {"requests": 1, "applied": 1}
        assert project_fingerprint(project) == pre_project
        report["controlled_upgrade_event"] = {"task_id": new_task, "events_before": len(before_rows["events"]),
                                              "events_after": len(after_rows["events"])}
        report["checks"]["new_adds_one_event_without_history_loss"] = "PASS"

        # Clone the complete post-upgrade state via SQLite backup plus evidence.
        # Reuse the same disposable project/home path: evidence links and worktree
        # identity are absolute. Retain the untouched post-upgrade original separately.
        assert_idle(state)
        post_project = project_fingerprint(project)
        shutil.copytree(project, work / "post-upgrade-project")
        clone = work / "post-upgrade-clone"
        report["post_upgrade_backup"] = coherent_backup(state, clone)
        post = snapshot(state)
        original = work / "preserved-post-upgrade-original"
        state.rename(original)
        clone.rename(state)
        assert snapshot(state) == snapshot(original) == post
        report["checks"]["isolated_fallback_clone_original_retained"] = "PASS"

        assert states("old") == old_states and evidence_results("old") == old_results
        assert cli("old", "status", new_task)["state"] == "READY"
        assert snapshot(state) == post
        for parts in (("resume", effect), ("resume", effect, "--fresh-session")):
            assert "reconcile-effect" in cli("old", *parts, ok=False, extra={"FAKE_UPGRADE_EFFECT": "1"})
        same = cli("old", "create", effect_spec)
        assert same["task_id"] == effect and same["duplicate"]
        changed = write_spec("same-key-altered", {**effect_data, "objective": "Changed request for same synthetic operation key"})
        assert "already belongs" in cli("old", "create", changed, ok=False)
        assert effect_status() == {"requests": 1, "applied": 1}
        assert "human" in cli("old", "approve", hold, ok=False)
        held_file = project / "src/hold.py"
        bytes_before = held_file.read_bytes()
        try:
            held_file.write_text("x = 999\n")
            assert "changed since verification" in tty("old", "approve", hold, ok=False)
        finally:
            held_file.write_bytes(bytes_before)
        assert states("old") == old_states and evidence_results("old") == old_results
        assert snapshot(state)["databases"] == post["databases"]
        assert state_files(state) == post["evidence_files"]
        assert project_fingerprint(project) == post_project
        report["checks"]["predecessor_fallback_preserves_history_and_rejects_replay_tamper"] = "PASS"

        assert states("new") == old_states and evidence_results("new") == old_results
        assert cli("new", "status", new_task)["state"] == "READY"
        assert "reconcile-effect" in cli("new", "resume", effect, ok=False, extra={"FAKE_UPGRADE_EFFECT": "1"})
        receipt = effect_status()
        assert receipt == {"requests": 1, "applied": 1}
        tty("new", "reconcile-effect", effect, "--outcome", "committed", "--evidence",
            "Authoritative local fixture GET: requests=1, applied=1")
        recovered = cli("new", "result", effect)
        assert recovered["state"] == "PAUSED" and recovered["external_effect"]["status"] == "COMMITTED"
        assert recovered["effect_reconciliations"][-1]["status"] == "COMMITTED"
        assert "reconcile-effect" in cli("new", "resume", effect, ok=False, extra={"FAKE_UPGRADE_EFFECT": "1"})
        assert effect_status() == receipt
        assert cli("new", "status", done)["state"] == "DONE"
        assert cli("new", "status", hold)["state"] == "APPROVED"
        assert snapshot(original) == post
        assert project_fingerprint(work / "post-upgrade-project") == post_project
        assert sha(settings) == report["pre_upgrade_settings_sha256"]
        report["forward_recovery"] = {"effect": recovered["external_effect"], "ledger": effect_status(),
                                      "original_state_fingerprint_unchanged": True,
                                      "project_settings_sha256": sha(settings)}
        report["checks"]["forward_recovery_keeps_hold_and_original"] = "PASS"
        report["status"] = "PASS"
    except BaseException as exc:
        report["status"] = "FAIL"
        report["failure"] = f"{type(exc).__name__}: {str(exc).replace(str(work), '$LAB')}"
        raise
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=5)
        report["final_effect_status"] = (
            sqlite_rows(ledger)["rows"] if ledger.exists() else {})
        evidence_path.write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps({"status": report.get("status"), "checks": report["checks"],
                          "failure": report.get("failure")}, indent=2))


if __name__ == "__main__":
    main()
