"""Project-local diagnostics never supersede or mutate the authoritative task store."""
from __future__ import annotations

import json
import os
import select
import stat
import subprocess
import sys
import time
from datetime import datetime, timezone

import pytest

from bridge import project_logs as logs
from bridge.config import ensure_ai_dir, state_dir
from bridge.models import Actor, State, TaskSpec
from bridge.state import Store
from tests.conftest import spec



@pytest.fixture
def log_store(repo):
    ensure_ai_dir(repo)
    home = state_dir(repo)
    store = Store(home / "bridge.db")
    task, _ = store.create(TaskSpec(**spec()), "snapshot-task")
    task_id = task["id"]
    store.transition(task_id, State.RUNNING, Actor.CLIENT)
    store.start_attempt(task_id, 1, "execute")
    logdir = home / "logs"
    logdir.mkdir(mode=0o700)
    source = logdir / f"{task_id}-1.jsonl"
    # Deliberately inject a synthetic credential-shaped value so the exporter,
    # not merely the log writer, must mask it. Actual DB/attempt APIs used.
    source.write_text(json.dumps({"ts": 1.25, "stream": "stderr",
                                  "line": "PASSWORD=synthetic-credential-value"}) + "\n")
    source.chmod(0o600)
    store.finish_attempt(task_id, 1, outcome="crash", exit_code=1)
    store.transition(task_id, State.FAILED, Actor.BRIDGE)
    yield store, task_id, source
    store.db.close()


def _cli(repo, *args):
    return subprocess.run([sys.executable, "-m", "bridge", *args], cwd=repo,
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)


@pytest.mark.skipif(os.name == "nt", reason="human-only export uses POSIX privacy checks")
def test_actual_cli_snapshot_is_private_redacted_and_non_mutating(repo, log_store):
    import pty

    store, task_id, source = log_store
    before_source = source.read_bytes()
    before_events = list(store.db.execute("SELECT * FROM events"))
    before_row = store.get(task_id)
    before_attempt = store.attempts(task_id)
    listing = _cli(repo, "logs", task_id)
    assert listing.returncode == 0, listing.stderr
    assert json.loads(listing.stdout)["attempts"] == [{
        "attempt": 1, "finished": True, "source": str(source), "bytes": len(before_source)}]
    assert "synthetic-credential-value" not in listing.stdout
    assert not (repo / ".aok/logs").exists()

    noninteractive = _cli(repo, "logs", task_id, "--export")
    assert noninteractive.returncode == 2
    assert "interactive terminal" in noninteractive.stderr
    assert not (repo / ".aok/logs").exists()

    master, slave = pty.openpty()
    process = subprocess.Popen([sys.executable, "-m", "bridge", "logs", task_id, "--export"],
                               cwd=repo, stdin=slave, stdout=slave, stderr=slave)
    # Keep a parent slave reference until the transcript is drained: macOS can
    # discard unread PTY output when the last slave closes at child exit.
    try:
        transcript = bytearray()
        deadline = time.monotonic() + 10
        while b"Type the task id to confirm" not in transcript and time.monotonic() < deadline:
            if select.select([master], [], [], 0.2)[0]:
                transcript.extend(os.read(master, 4096))
        assert b"Type the task id to confirm" in transcript
        os.write(master, (task_id + "\n").encode())
        deadline = time.monotonic() + 10
        while b"EXPORTED" not in transcript and time.monotonic() < deadline:
            if select.select([master], [], [], 0.2)[0]:
                transcript.extend(os.read(master, 65536))
        assert process.wait(timeout=max(0.1, deadline - time.monotonic())) == 0
        while select.select([master], [], [], 0)[0]:
            transcript.extend(os.read(master, 65536))
        assert b"EXPORTED" in transcript
        assert b"synthetic-credential-value" not in transcript
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        os.close(slave)
        os.close(master)
    target, = (repo / ".aok/logs").glob("*.jsonl")
    assert stat.S_IMODE(target.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    rows = [json.loads(line) for line in target.read_text().splitlines()]
    assert rows == [{"attempt": 1, "ts": 1.25, "stream": "stderr", "line": "PASSWORD=[REDACTED]"}]
    assert source.read_bytes() == before_source
    assert store.get(task_id) == before_row
    assert store.attempts(task_id) == before_attempt
    assert list(store.db.execute("SELECT * FROM events")) == before_events
    assert subprocess.run(["git", "-C", str(repo), "check-ignore", "-q", str(target)],
                          check=False).returncode == 0


def test_list_unknown_task_and_no_creation(repo, log_store, monkeypatch):
    _, _, source = log_store
    for candidate in ("../../task", "T9999"):
        result = _cli(repo, "logs", candidate)
        assert result.returncode == 1
        assert "synthetic-credential-value" not in result.stderr
    assert source.exists()
    assert not (repo / ".aok/logs").exists()
    monkeypatch.setenv(logs.AGENT_ENV, "1")
    with pytest.raises(ValueError, match="inside an AOK-started agent"):
        logs.project_logs(repo, "T0001", export=True)


@pytest.mark.skipif(os.name == "nt", reason="POSIX export")
def test_export_refuses_active_worktree_even_if_requested_task_finished(repo, log_store):
    store, task_id, _ = log_store
    active, _ = store.create(TaskSpec(**spec(objective="another task")), "active-task")
    store.transition(active["id"], State.RUNNING, Actor.CLIENT)
    with pytest.raises(ValueError, match="idle worktree"):
        logs.project_logs(repo, task_id, export=True)
    assert not (repo / ".aok/logs").exists()
    store.transition(active["id"], State.VERIFYING, Actor.BRIDGE)
    store.transition(active["id"], State.REVIEW, Actor.BRIDGE)
    with pytest.raises(ValueError, match="pending review/approval"):
        logs.project_logs(repo, task_id, export=True)
    store.transition(active["id"], State.APPROVED, Actor.CLIENT)
    with pytest.raises(ValueError, match="pending review/approval"):
        logs.project_logs(repo, task_id, export=True)
    store.transition(active["id"], State.DONE, Actor.BRIDGE)
    store.create_workflow("planning another task", None, "PLANNING")
    with pytest.raises(ValueError, match="idle worktree"):
        logs.project_logs(repo, task_id, export=True)
    assert not (repo / ".aok/logs").exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX export")
def test_export_refuses_symlinks_and_unignored_output(repo, log_store, tmp_path):
    _, task_id, source = log_store
    outside = tmp_path / "outside"
    outside.mkdir()
    local = repo / ".aok/logs"
    local.symlink_to(outside, target_is_directory=True)
    with pytest.raises((OSError, ValueError)):
        logs.project_logs(repo, task_id, export=True)
    assert not list(outside.iterdir())
    local.unlink()
    previous_ignore = repo / ".aok/.gitignore"
    previous_ignore.write_text("!logs/\n!logs/**\n")
    with pytest.raises(ValueError, match="not git-ignored"):
        logs.project_logs(repo, task_id, export=True)
    assert not local.exists()
    previous_ignore.write_text("*\n")
    source.unlink()
    rogue = outside / "secret"
    rogue.write_text("not an attempt log")
    source.symlink_to(rogue)
    with pytest.raises(ValueError, match="unsafe task storage"):
        logs.project_logs(repo, task_id, export=True)
    assert not local.exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX export")
def test_size_limit_malformed_and_missing_attempt_fail_closed(repo, log_store, monkeypatch):
    _, task_id, source = log_store
    monkeypatch.setattr(logs, "MAX_EXPORT_BYTES", 20)
    with pytest.raises(ValueError, match="size limit"):
        logs.project_logs(repo, task_id, export=True)
    monkeypatch.setattr(logs, "MAX_EXPORT_BYTES", 1024)
    source.write_bytes(b"malformed\n")
    with pytest.raises(ValueError, match="invalid record"):
        logs.project_logs(repo, task_id, export=True)
    source.unlink()
    with pytest.raises(ValueError, match="unavailable"):
        logs.project_logs(repo, task_id, export=True)
    assert not (repo / ".aok/logs").exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX export")
def test_export_never_overwrites_and_rejects_nonprivate_existing_directory(repo, log_store, monkeypatch):
    _, task_id, _ = log_store
    local = repo / ".aok/logs"
    local.mkdir(mode=0o755)
    local.chmod(0o755)
    with pytest.raises(ValueError, match="unsafe project log directory"):
        logs.project_logs(repo, task_id, export=True)
    local.chmod(0o700)

    class FixedTime:
        @staticmethod
        def now(_timezone):
            return datetime(2027, 1, 1, tzinfo=timezone.utc)

    monkeypatch.setattr(logs, "datetime", FixedTime)
    result = logs.project_logs(repo, task_id, export=True)
    only, = local.iterdir()
    payload = only.read_bytes()
    assert str(only) == result["path"]
    with pytest.raises(FileExistsError):
        logs.project_logs(repo, task_id, export=True)
    assert list(local.iterdir()) == [only]
    assert only.read_bytes() == payload


@pytest.mark.skipif(os.name == "nt", reason="POSIX export")
def test_project_git_cannot_forge_ignore_result(repo, log_store, monkeypatch):
    _, task_id, _ = log_store
    (repo / ".aok/.gitignore").write_text("!logs/\n!logs/**\n")
    bin_dir = repo / "bin"
    bin_dir.mkdir()
    marker = repo / "spoofed"
    git = bin_dir / "git"
    git.write_text(f"#!/bin/sh\ntouch '{marker}'\nexit 0\n")
    git.chmod(0o700)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    assert json.loads(_cli(repo, "logs", task_id).stdout)["task_id"] == task_id
    with pytest.raises(ValueError, match="not git-ignored"):
        logs.project_logs(repo, task_id, export=True)
    assert not marker.exists()
    assert not (repo / ".aok/logs").exists()
