"""PILOT0 prompt authority tests: real task executor fixture and citation controls."""
from __future__ import annotations

import asyncio
import shlex
import subprocess

from bridge import sandbox

from bridge.executor import RunResult
from bridge.prompt_session import PromptSession

EDIT = 'In src/app.py replace "x = 1" with "x = 2"'
ORCH = """version: 1
accounts:
  lab: {provider: openai, home: '{home}/lab'}
agents:
  coder: {adapter: codex-cli, account: lab}
  client: {adapter: client}
roles: {planner: coder, executor: coder, reviewer: client}
workflow: {stages: [plan, execute, test, review]}
"""


def test_explicit_literal_executes_only_after_exact_answer(make_bridge, repo, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n")
    b = make_bridge()
    async def exercise():
        session = PromptSession(b)
        r = await session.submit(EDIT, headless=True)
        assert r.status == "NEEDS_INPUT" and r.question
        assert not await b.list_tasks()
        assert (repo / "src/app.py").read_text() == "x = 1\n"
        wrong = await session.answer("foreign", "apply")
        assert wrong.status == "BLOCKED"
        defer = await session.answer(r.question.id, "defer")
        assert defer.status == "NEEDS_INPUT"
        result = await session.answer(r.question.id, "apply")
        if not sandbox.backend():
            assert result.status == "BLOCKED" and "confinement unavailable" in result.message
            assert not await b.list_tasks()
            assert (repo / "src/app.py").read_text() == "x = 1\n"
            await session.shutdown()
            return
        assert result.status in {"RUNNING", "VERIFYING"}
        tid = session.task_id
        await b._runs[tid]
        result = await b.task_result(tid)
        assert result["state"] == "REVIEW", __import__("json").dumps(result, indent=2)
        assert result["attempts"][-1]["verification"]["passed"] is True
        assert (repo / "src/app.py").read_text() == "x = 2\n"
        assert any(e["kind"] == "prompt_task_bound" for e in b.store.events(tid))
        assert (await session.answer(r.question.id, "apply")).status == "BLOCKED"
        assert (await session.stop("another-task")).status == "BLOCKED"
        await session.shutdown()
    asyncio.run(exercise())


def test_extra_same_file_edit_fails_exact_digest(make_bridge, repo, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n# unauthorized addition\n")
    b = make_bridge()
    async def exercise():
        session = PromptSession(b, "safe")
        r = await session.submit(EDIT)
        result = await session.answer(r.question.id, "apply")
        if not sandbox.backend():
            assert result.status == "BLOCKED"
            assert not await b.list_tasks()
            assert (repo / "src/app.py").read_text() == "x = 1\n"
            await session.shutdown()
            return
        await b._runs[session.task_id]
        result = await b.task_result(session.task_id)
        assert result["state"] != "REVIEW"
        assert result["attempts"][-1]["verification"]["passed"] is False
        await session.shutdown()
    asyncio.run(exercise())


def test_unknown_scope_material_and_stale_are_held(make_bridge, repo):
    b = make_bridge()
    async def exercise():
        s = PromptSession(b)
        q = await s.submit("Build a new trading system")
        assert q.status == "NEEDS_INPUT"
        assert (await s.answer(q.question.id, "apply")).status == "NEEDS_INPUT"
        await s.answer(s.pending.id, "cancel")
        assert (await s.submit('In .env replace "abc" with "xyz"')).status == "BLOCKED"
        assert (await s.submit('In src/app.py replace "x = 1" with "production"')).status == "BLOCKED"
        q = await s.submit(EDIT)
        (repo / "src/app.py").write_text("x = 7\n")
        assert (await s.answer(q.question.id, "apply")).status == "BLOCKED"
        assert not await b.list_tasks()
        await s.shutdown()
    asyncio.run(exercise())


def test_read_only_source_presence_and_no_task(make_orch, monkeypatch):
    b = make_orch(ORCH)
    responses = iter([
        RunResult("ok", final={"answer": "x is assigned 1.", "sources": [{"path":"src/app.py","quote":"x = 1"}]}),
        RunResult("ok", final={"answer": "x is assigned 9.", "sources": [{"path":"src/app.py","quote":"x = 9"}]}),
    ])
    async def consult(*args, **kwargs):
        return next(responses)
    monkeypatch.setattr(b, "_consult", consult)
    async def exercise():
        s = PromptSession(b)
        answer = await s.submit("What is x?")
        assert answer.status == "ANSWER" and answer.sources[0].startswith("src/app.py @ sha256:")
        assert (await s.submit("What is x?")).status == "BLOCKED"
        assert not await b.list_tasks()
        await s.shutdown()
    asyncio.run(exercise())


def test_generated_verifier_checks_exact_bytes_without_provider(make_bridge, repo):
    b = make_bridge()
    async def exercise():
        session = PromptSession(b)
        assert (await session.submit(EDIT)).status == "NEEDS_INPUT"
        command = shlex.split(session._proposal.command)
        target = repo / "src/app.py"
        assert subprocess.run(command, cwd=repo, capture_output=True).returncode != 0
        target.write_text("x = 2\n")
        assert subprocess.run(command, cwd=repo, capture_output=True).returncode == 0
        target.write_text("x = 2\n# extra\n")
        assert subprocess.run(command, cwd=repo, capture_output=True).returncode != 0
        await session.shutdown()
    asyncio.run(exercise())


def test_pending_question_restored_and_consumed_once(make_bridge, repo):
    b = make_bridge()
    async def exercise():
        first = PromptSession(b, "safe")
        result = await first.submit(EDIT, headless=True)
        q = result.question
        assert q is not None and q.run_id and q.kind == "authorization"
        second = PromptSession(b, "hybrid")
        assert second.pending and second.pending.id == q.id and second.mode == "safe"
        cancelled = await second.answer(q.id, "cancel")
        assert cancelled.status == "CANCELLED"
        assert (await first.answer(q.id, "apply")).status == "BLOCKED"
        third = PromptSession(b)
        assert third.pending is None
        assert not await b.list_tasks()
        assert (repo / "src/app.py").read_text() == "x = 1\n"
    asyncio.run(exercise())


def test_pending_question_invalidated_by_changed_source(make_bridge, repo):
    b = make_bridge()
    async def exercise():
        first = PromptSession(b)
        result = await first.submit(EDIT)
        assert result.question
        (repo / "src/app.py").write_text("x = 9\n")
        reopened = PromptSession(b)
        assert reopened.pending is None
        assert (await first.answer(result.question.id, "apply")).status == "BLOCKED"
        assert not await b.list_tasks()
        assert (repo / "src/app.py").read_text() == "x = 9\n"
    asyncio.run(exercise())
