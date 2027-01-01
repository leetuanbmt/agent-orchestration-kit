"""Real AOK CLI and a durable, local-only external-effect service fault fixture."""
from __future__ import annotations

import http.client
import json
import os
import signal
import select
import sqlite3
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from bridge.models import State, TaskSpec, TransitionError
from bridge.service import Bridge
from tests.conftest import run, spec

pytestmark = pytest.mark.skipif(os.name != "posix", reason="local CLI PTY and fake provider fixture")

KEY = "fixture-operation-123"
KIT = Path(__file__).resolve().parents[2]


@pytest.fixture
def effect_lab(repo, tmp_path, fake_codex, monkeypatch):
    ledger = tmp_path / "remote.db"
    with sqlite3.connect(ledger) as db:
        db.executescript("CREATE TABLE requests(key TEXT); CREATE TABLE effects(key TEXT PRIMARY KEY);")
    fault = {"mode": "commit-lost-response"}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            key = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["key"]
            with sqlite3.connect(ledger) as db:
                db.execute("INSERT INTO requests VALUES (?)", (key,))
                if fault["mode"] != "not-applied":
                    db.execute("INSERT OR IGNORE INTO effects VALUES (?)", (key,))
            # Deliberately lose the response after the durable commit (or durable non-apply).
            self.close_connection = True

        def do_GET(self):
            assert self.path == "/status"
            with sqlite3.connect(ledger) as db:
                result = {"requests": db.execute("SELECT COUNT(*) FROM requests").fetchone()[0],
                          "applied": db.execute("SELECT COUNT(*) FROM effects").fetchone()[0]}
            body = json.dumps(result).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    # Install an isolated adapter fixture outside the repo; it delegates login/version to
    # the normal fake Codex, and issues real local HTTP before returning a transport error.
    bin_dir = tmp_path / "effect-cli"
    bin_dir.mkdir()
    executable = bin_dir / "codex"
    executable.write_text(f"""#!{sys.executable}
import http.client,json,os,sys,time
from pathlib import Path
schema={{}}
if "--output-schema" in sys.argv:
    schema=json.loads(Path(sys.argv[sys.argv.index("--output-schema")+1]).read_text())
if sys.argv[1:2] == ["exec"] and "tasks" not in schema.get("properties",{{}}):
    conn=http.client.HTTPConnection("127.0.0.1",{server.server_port},timeout=5)
    conn.request("POST","/effect",body=json.dumps({{"key":{KEY!r}}}),headers={{"Content-Type":"application/json"}})
    try: conn.getresponse()
    except (OSError,http.client.HTTPException): pass
    finally: conn.close()
    time.sleep(float(os.environ.get("FAKE_EFFECT_POST_PAUSE","0")))
    print("network connection closed after dispatch",file=sys.stderr)
    sys.exit(1)
os.execv(sys.executable,[sys.executable,{str(KIT / "tests/fakes/codex")!r},*sys.argv[1:]])
""")
    executable.chmod(0o700)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("PYTHONPATH", str(KIT))

    def status():
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        try:
            conn.request("GET", "/status")
            return json.loads(conn.getresponse().read())
        finally:
            conn.close()

    def cli(*args, ok=True):
        result = subprocess.run([sys.executable, "-m", "bridge", *args], cwd=repo,
                                env=os.environ.copy(), stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=30)
        assert (result.returncode == 0) == ok, (result.stdout, result.stderr)
        return json.loads(result.stdout) if ok else result.stderr

    def reconcile(tid, outcome, evidence, *, confirm=True, ok=True):
        import pty
        master, slave = pty.openpty()
        proc = subprocess.Popen([sys.executable, "-m", "bridge", "reconcile-effect", tid,
                                 "--outcome", outcome, "--evidence", evidence], cwd=repo,
                                stdin=slave, stdout=slave, stderr=slave)
        os.close(slave)
        try:
            transcript = b""
            deadline = time.monotonic() + 10
            while b"Type the task id to confirm" not in transcript and time.monotonic() < deadline:
                if select.select([master], [], [], 0.2)[0]:
                    transcript += os.read(master, 4096)
            assert b"Type the task id to confirm" in transcript
            os.write(master, ((tid if confirm else "WRONG") + "\n").encode())
            assert (proc.wait(timeout=10) == 0) == ok
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            os.close(master)

    try:
        yield status, cli, reconcile, fault
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def contract(**values):
    return spec(external_effect={"operation_key": KEY, "description": "Synthetic idempotent integration operation"},
                max_attempts=3, **values)


def create(tmp_path, cli, **values):
    filename = tmp_path / "task.json"
    filename.write_text(json.dumps(contract(**values)))
    task = cli("create", str(filename))
    assert task["external_effect"]["status"] == "NOT_STARTED"
    assert task["needs_human_approval"]
    return task["task_id"], filename


def test_committed_lost_response_never_replayed(effect_lab, tmp_path):
    status, cli, reconcile, _ = effect_lab
    tid, filename = create(tmp_path, cli)
    result = cli("execute", tid)
    assert result["external_effect"]["status"] == "UNKNOWN"
    assert result["state"] == State.PAUSED
    assert status() == {"requests": 1, "applied": 1}  # in-run auto retry disabled
    assert "reconcile-effect" in cli("resume", tid, ok=False)
    assert "reconcile-effect" in cli("resume", tid, "--fresh-session", ok=False)
    assert "human" in cli("reconcile-effect", tid, "--outcome", "not_applied",
                          "--evidence", "Synthetic source query", ok=False)
    reconcile(tid, "unknown", "Authoritative outcome not established")
    assert "reconcile-effect" in cli("resume", tid, ok=False)
    assert status() == {"requests": 1, "applied": 1}
    reconcile(tid, "committed", "Durable fixture status GET: applied=1")
    result = cli("result", tid)
    assert result["external_effect"]["status"] == "COMMITTED" and result["state"] == State.PAUSED
    assert [r["status"] for r in result["effect_reconciliations"]] == ["UNKNOWN", "COMMITTED"]
    assert all(r["actor"] == "human" for r in result["effect_reconciliations"])
    assert "reconcile-effect" in cli("resume", tid, ok=False)
    reconcile(tid, "not_applied", "Conflicting late evidence cannot downgrade committed", ok=False)
    assert status() == {"requests": 1, "applied": 1}
    cli("cancel", tid, "--reason", "Original held; separate verification required")
    assert "already belongs" in cli("create", str(filename), ok=False)


def test_authoritatively_not_applied_allows_one_explicit_resume(effect_lab, tmp_path):
    status, cli, reconcile, fault = effect_lab
    fault["mode"] = "not-applied"
    tid, _ = create(tmp_path, cli)
    assert cli("execute", tid)["external_effect"]["status"] == "UNKNOWN"
    assert status() == {"requests": 1, "applied": 0}
    reconcile(tid, "not_applied", "Durable fixture query: applied=0; no request in flight", confirm=False, ok=False)
    assert "reconcile-effect" in cli("resume", tid, ok=False)
    reconcile(tid, "not_applied", "Durable fixture query: applied=0; no request in flight")
    assert cli("status", tid)["external_effect"]["status"] == "NOT_APPLIED"
    fault["mode"] = "commit-lost-response"
    result = cli("resume", tid)
    assert result["external_effect"]["status"] == "UNKNOWN"
    assert status() == {"requests": 2, "applied": 1}
    assert "reconcile-effect" in cli("resume", tid, ok=False)
    assert status() == {"requests": 2, "applied": 1}


def test_running_gate_survives_crash_before_attempt_and_workflow_retry(make_bridge):
    b = make_bridge()
    task = run(b.create_task(contract()))
    tid = task["task_id"]
    # Fault injection between durable RUNNING and start_attempt. No process was launched.
    from bridge.models import Actor
    b.store.transition(tid, State.RUNNING, Actor.CLIENT, expect={State.READY},
                       attempts=1, runner_pid=None)
    assert b.store.get(tid)["external_effect_status"] == "UNKNOWN"
    assert tid in b.recover()
    assert b.store.get(tid)["state"] == State.PAUSED
    assert not b._actionable(b.store.get(tid))
    with pytest.raises(TransitionError, match="reconcile-effect"):
        run(b.resume_task(tid))
    with pytest.raises(TransitionError, match="reconcile-effect"):
        b.store.transition(tid, State.RUNNING, Actor.CLIENT, expect={State.PAUSED})
    b.human_reconcile_effect(tid, "not_applied", "Independent fixture confirms no request launched")
    assert not b._actionable(b.store.get(tid))


def test_internal_and_normal_successful_effect_task(make_bridge, monkeypatch):
    b = make_bridge()
    # Ordinary TaskSpec serialization is unchanged; legacy evidence/spec hashes remain valid.
    assert "external_effect" not in TaskSpec(**spec()).model_dump()
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n")
    tid = run(b.create_task(contract()))["task_id"]
    result = run(b.execute_task(tid, wait=True))
    assert result["state"] == State.PAUSED and result["external_effect"]["status"] == "UNKNOWN"
    verification = run(b.task_result(tid))["attempts"][-1]["verification"]
    assert verification["status"] == "EXTERNAL_EFFECT_HOLD" and not verification["passed"]
    assert verification["checks"] == []  # no potentially effectful check is dispatched
    from bridge.executor import build_prompt
    prompt = build_prompt(tid, contract(), [])
    assert "Do not run verification commands" in prompt and "## Bridge verification commands" not in prompt
    assert "bridge re-runs" not in prompt
    with pytest.raises(TransitionError, match="review needs REVIEW"):
        run(b.review_task(tid, "approve", "Local checks do not prove the external result"))
    b.human_reconcile_effect(tid, "committed", "Authoritative receipt confirms committed operation")
    assert run(b.task_status(tid))["state"] == State.PAUSED


@pytest.mark.parametrize("termination", [getattr(signal, "SIGKILL", signal.SIGTERM), signal.SIGTERM])
def test_killed_cli_after_durable_effect_recovery_keeps_hold(effect_lab, tmp_path, repo, monkeypatch, termination):
    status, cli, reconcile, _ = effect_lab
    tid, _ = create(tmp_path, cli)
    monkeypatch.setenv("FAKE_EFFECT_POST_PAUSE", "60")
    proc = subprocess.Popen([sys.executable, "-m", "bridge", "execute", tid], cwd=repo,
                            env=os.environ.copy(), stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 15
        while status()["requests"] == 0 and time.monotonic() < deadline:
            time.sleep(0.05)
        assert status() == {"requests": 1, "applied": 1}
        # The original live execution cannot be reconciled concurrently.
        reconcile(tid, "not_applied", "Invalid concurrent reconciliation", ok=False)
        os.kill(proc.pid, termination)
        proc.wait(timeout=10)
        recovered = cli("status", tid, "--wait", "1")
        assert recovered["state"] == State.PAUSED
        assert recovered["external_effect"]["status"] == "UNKNOWN"
        assert "reconcile-effect" in cli("resume", tid, ok=False)
        reconcile(tid, "committed", "Durable fixture confirms the effect after runner crash")
        assert status() == {"requests": 1, "applied": 1}
        assert cli("status", tid)["state"] == State.PAUSED
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)


def test_timeout_after_durable_effect_never_auto_repeats(effect_lab, tmp_path, repo, monkeypatch):
    status, cli, _, _ = effect_lab
    tid, _ = create(tmp_path, cli)
    # Fixture-only short timeout, following the existing timeout supervision test.
    # Real CLI watchdog + process termination, not mocked provider classification.
    Bridge(repo).store.db.execute("UPDATE tasks SET spec=json_set(spec,'$.timeout_s',2) WHERE id=?", (tid,))
    monkeypatch.setenv("FAKE_EFFECT_POST_PAUSE", "60")
    assert cli("execute", tid)["state"] == State.PAUSED
    result = cli("result", tid)
    assert result["attempts"][-1]["outcome"] == "timeout"
    assert result["external_effect"]["status"] == "UNKNOWN"
    assert "reconcile-effect" in cli("resume", tid, ok=False)
    assert status() == {"requests": 1, "applied": 1}


def setup_planner(repo, tmp_path, monkeypatch, tasks):
    home = tmp_path / "planner-home"
    home.mkdir()
    (home / "auth.json").write_text("{}")
    ai = repo / ".aok"
    ai.mkdir(exist_ok=True)
    (ai / "orchestrator.yaml").write_text(
        f"version: 1\naccounts:\n  cx: {{provider: openai, home: {json.dumps(str(home))}}}\n"
        "agents:\n  codex: {adapter: codex-cli, account: cx}\n"
        "roles: {planner: codex, executor: codex, reviewer: codex}\n"
        "workflow: {stages: [plan, execute, test, review]}\n")
    monkeypatch.setenv("FAKE_CODEX_PLAN", json.dumps(tasks))
    declaration = tmp_path / "effect.json"
    declaration.write_text(json.dumps(contract()["external_effect"]))
    return declaration


def plan_task(effect):
    result = contract()
    result.pop("max_attempts")
    result.update(context="", scope="", excluded_paths=[], depends_on=[], risk_level="low",
                  kind="routine", business=None, external_effect=effect)
    return result


def test_actual_planner_workflow_never_auto_replays_declared_effect(effect_lab, repo, tmp_path, monkeypatch):
    from bridge.executor import PLAN_SCHEMA
    status, cli, reconcile, fault = effect_lab
    declaration = contract()["external_effect"]
    planned_task = plan_task(declaration)
    schema = PLAN_SCHEMA["properties"]["tasks"]["items"]
    assert "external_effect" in schema["required"]
    assert schema["properties"]["external_effect"]["anyOf"][0] == {"type": "null"}
    assert set(schema["required"]) == set(planned_task)
    filename = setup_planner(repo, tmp_path, monkeypatch, [planned_task])
    fault["mode"] = "not-applied"
    wf = cli("plan", "Run independently declared synthetic operation", "--external-effect", str(filename))
    assert wf["state"] == "READY", wf
    tid = wf["tasks"][0]["task_id"]
    assert wf["tasks"][0]["external_effect"]["status"] == "NOT_STARTED"
    assert wf["tasks"][0]["needs_human_approval"]
    assert status() == {"requests": 0, "applied": 0}  # planner does not dispatch effect
    wid = wf["workflow_id"]
    assert cli("run-workflow", wid)["state"] == "WAITING"
    assert cli("status", tid)["external_effect"]["status"] == "UNKNOWN"
    assert status() == {"requests": 1, "applied": 0}
    assert cli("run-workflow", wid)["state"] == "WAITING"
    assert status() == {"requests": 1, "applied": 0}
    reconcile(tid, "not_applied", "Durable fixture query: applied=0; no operation in flight")
    assert cli("run-workflow", wid)["state"] == "WAITING"
    assert status() == {"requests": 1, "applied": 0}  # even authorized reconciliation cannot auto-replay
    fault["mode"] = "commit-lost-response"
    assert cli("resume", tid)["external_effect"]["status"] == "UNKNOWN"
    assert status() == {"requests": 2, "applied": 1}
    assert cli("run-workflow", wid)["state"] == "WAITING"
    assert status() == {"requests": 2, "applied": 1}


@pytest.mark.parametrize("mismatch", ["invented", "altered", "omitted", "repeated"])
def test_planner_rejects_unapproved_or_mismatched_effect_without_creating_tasks(
        effect_lab, repo, tmp_path, monkeypatch, mismatch):
    status, cli, _, _ = effect_lab
    expected = contract()["external_effect"]
    effects = {"invented": [expected], "altered": [{**expected, "operation_key": "wrong"}],
               "omitted": [None], "repeated": [expected, expected]}[mismatch]
    # Put a valid ordinary task first to catch partial-plan writes.
    filename = setup_planner(repo, tmp_path, monkeypatch, [plan_task(None), *[plan_task(e) for e in effects]])
    args = [] if mismatch == "invented" else ["--external-effect", str(filename)]
    wf = cli("plan", "Synthetic plan mismatch", *args)
    assert wf["state"] == "FAILED", wf
    assert "must exactly match" in wf["detail"]["error"]
    assert wf["tasks"] == [] and cli("list") == []
    assert status() == {"requests": 0, "applied": 0}
