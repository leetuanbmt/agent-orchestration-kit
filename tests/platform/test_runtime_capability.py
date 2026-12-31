"""Platform boundary and resource guard regression; no authenticated AI models required."""
from __future__ import annotations

import asyncio
import http.client
import json
import os
import sqlite3
import threading
from pathlib import Path

import pytest

from bridge import platforms, progress, sandbox, webui
from bridge.config import BridgeConfig
from bridge.models import TaskSpec
from bridge.review import MAX_VERIFICATION_OUTPUT, _bounded_output, run_verification, scope_violations
from bridge.security import PathError, guard_matches, matches, validate_pattern
from bridge.service import Bridge
from bridge.state import Store, overview


def test_observer_blocks_state_mutation_and_web_actions(repo, monkeypatch):
    monkeypatch.setattr(platforms, "host", lambda: "windows")
    b = Bridge(repo, create=False)
    async def verify():
        spec = {"objective": "Task", "allowed_paths": ["src/**"],
                "acceptance_criteria": ["Test"], "verification_commands": ["python3 -c 'assert True'"]}
        for call in (
            lambda: b.create_task(spec), lambda: b.execute_task("T9999"),
            lambda: b.resume_task("T9999"), lambda: b.review_task("T9999", "approve", "notes"),
            lambda: b.cancel_task("T9999", "test"), lambda: b.plan("test"),
            lambda: b.run_workflow("W9999"),
        ):
            with pytest.raises(ValueError, match="observer host"):
                await call()
        assert await b.list_tasks() == []
        assert not any(a["available"] for a in b.list_agents()["agents"])
        assert not (await b.health())["ok"]
        with pytest.raises(ValueError, match="observer host"):
            b.recover()
        with pytest.raises(ValueError, match="observer host"):
            b.human_approve("T9999")
    asyncio.run(verify())
    server = webui.make_server(0, roots=[], launch_code="preview", read_only=False)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
        conn.request("GET", "/?code=preview")
        res = conn.getresponse()
        assert res.status == 303
        cookie = res.getheader("Set-Cookie").split(";", 1)[0]; res.read()
        conn.request("GET", "/api/overview", headers={"Cookie": cookie})
        res = conn.getresponse()
        overview_data = json.loads(res.read())
        assert res.status == 200 and not overview_data["actions"] and overview_data["observer"]
        conn.request("POST", "/api/projects/aabbccddeeff/tasks/T0001/actions", body="{}",
                     headers={"Cookie": cookie, "Content-Type": "application/json"})
        res = conn.getresponse()
        assert res.status == 405
        res.read(); conn.close()
    finally:
        server.shutdown(); server.server_close(); thread.join(5)


def test_restrictive_paths_match_case_and_unicode_aliases(repo):
    cfg = BridgeConfig()
    assert guard_matches(".ENV", cfg.protected_paths)
    assert guard_matches(".Ai/config.json", cfg.protected_paths)
    assert guard_matches("cafe\u0301.txt", ["caf\u00e9.txt"])
    # Allowed path matching must never be widened by a restrictive match.
    assert not matches("SRC/file.py", ["src/**"])
    for path in (".ENV", ".Ai/config.json", "C:/outside"):
        with pytest.raises(PathError):
            validate_pattern(path, repo, cfg.protected_paths)
    violations = scope_violations([".ENV"], {"allowed_paths": ["src/**"]}, cfg, False)
    assert any(v.startswith("protected file changed") for v in violations)


def test_sqlite_uris_escape_literal_path_characters(tmp_path, monkeypatch):
    path = tmp_path / "project # %20" / "bridge.db"
    store = Store(path)
    task, _ = store.create(TaskSpec(objective="Observe", allowed_paths=["src/**"],
                                   acceptance_criteria=["Example"]), "test-hash")
    assert overview(path, None, 10)["counts"]["READY"] == 1
    monkeypatch.setattr(progress, "_store", lambda root: path)
    assert progress._read("demo")["tasks"][0]["id"] == task["id"]
    assert progress._latest_attempt("demo", task["id"]) == {}
    assert not (tmp_path / "project ").exists()


def test_bounded_output_discards_oversize_and_preserves_normal():
    async def read(raw: bytes):
        stream = asyncio.StreamReader()
        stream.feed_data(raw); stream.feed_eof()
        return await _bounded_output(stream)
    assert asyncio.run(read(b"1 passed")) == (b"1 passed", False)
    assert asyncio.run(read(b"x" * (MAX_VERIFICATION_OUTPUT + 1))) == (b"", True)


@pytest.mark.skipif(os.name == "nt", reason="native Windows execution is intentionally blocked")
def test_oversized_verification_is_not_false_pass(repo):
    cfg = BridgeConfig()
    command = "python3 -c \"print('sk-proj-syntheticOnly1234567890' + 'x'*2097152)\""
    check, = asyncio.run(run_verification([command], repo, cfg, confine="none"))
    assert not check["passed"] and check["exit_code"] == 0
    assert "exceeded" in check["error"] and not check["output_tail"]
    negative = "python3 -c \"print('0 tests ran')\""
    check, = asyncio.run(run_verification([negative], repo, cfg, confine="none"))
    assert not check["passed"] and "no test/assertion evidence" in check["error"]


@pytest.mark.skipif(os.name == "nt", reason="native Windows recovery is intentionally blocked")
def test_recovery_finds_old_active_task_beyond_history_limit(repo):
    b = Bridge(repo)
    task, _ = b.store.create(TaskSpec(objective="Old run", allowed_paths=["src/**"],
                                     acceptance_criteria=["Fixture"]), "old")
    tid = task["id"]
    b.store.db.execute("UPDATE tasks SET state='RUNNING', runner_pid=NULL, created_at=0 WHERE id=?", (tid,))
    # Simulate more than the previous limit of finished tasks without invoking agents.
    with b.store.tx() as conn:
        conn.executemany(
            "INSERT INTO tasks(id,spec,spec_hash,state,created_at,updated_at) "
            "SELECT ?,spec,?,'DONE',1,1 FROM tasks WHERE id=?",
            [(f"history-{n}", f"hash-{n}", tid) for n in range(10_001)])
    assert [row["id"] for row in b.store.recovery_candidates()] == [tid]
    assert tid in b.recover()
    assert b.store.get(tid)["state"] == "PAUSED"


def test_dashboard_deduplicates_git_and_native_worktree_paths(repo, monkeypatch):
    """Git uses '/' on Windows; the native paths and central store use '\\'."""
    from bridge import registry
    b = Bridge(repo)
    task, _ = b.store.create(TaskSpec(objective="One task", allowed_paths=["src/**"],
                                      acceptance_criteria=["Observe once"]), "alias-test")
    native = str(repo.resolve())
    forward = repo.resolve().as_posix()
    alias = forward + "/../" + repo.name
    monkeypatch.setattr(progress.accounts, "known_projects", lambda: [native, forward, alias])
    assert registry.with_worktrees([native, forward, alias]) == [native]
    assert progress.discover_roots(repo) == [native]
    assert progress.project_id(native) == progress.project_id(forward) == progress.project_id(alias)
    for roots in (None, [native, forward, alias]):
        snap = progress.snapshot(roots)
        assert len(snap["projects"]) == len(snap["tasks"]) == 1
        assert snap["tasks"][0]["task_id"] == task["id"]
        assert snap["projects"][0]["branch"]
