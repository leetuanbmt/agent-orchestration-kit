"""Control-plane fixtures only: no native confinement or provider qualification."""
from __future__ import annotations

import asyncio
import shlex
import subprocess

import pytest
from bridge import runner, sandbox
from bridge.prompt_session import PromptSession
from tests.integration.test_bridge import calls

EDIT = 'In src/app.py replace "x = 1" with "x = 2"'


async def park(b, monkeypatch):
    async def interrupted(*args, **kwargs):
        b._stopping = True
        return []

    # Test the orchestration state machine with an injected stop after the actual
    # fake provider subprocess. This is not evidence of native confinement.
    monkeypatch.setattr(sandbox, "describe", lambda *args: "synthetic control-plane fixture")
    monkeypatch.setattr(runner, "run_verification", interrupted)
    s = PromptSession(b)
    q = await s.submit(EDIT)
    result = await s.answer(q.question.id, "apply")
    assert result.status == "RUNNING"
    await b._runs[s.task_id]
    assert (await b.task_status(s.task_id))["state"] == "PAUSED"
    attempt = b.store.attempts(s.task_id)[-1]
    assert attempt["outcome"] == "ok" and attempt["verification"]["interrupted"]
    assert not attempt["verification"]["passed"]
    return s.task_id


def test_resume_exact_completed_step_no_provider_replay(make_bridge, fake_codex, repo, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n")
    async def exercise():
        b = make_bridge()
        tid = await park(b, monkeypatch)
        original_calls = calls(fake_codex)
        b2 = make_bridge()
        # Execute the known SHA verifier against this disposable local fixture,
        # while injecting the confinement boundary for orchestration testing.
        async def check(commands, root, *args, **kwargs):
            completed = subprocess.run(shlex.split(commands[0]), cwd=root, capture_output=True)
            return [{"command":commands[0], "passed": completed.returncode == 0}]
        monkeypatch.setattr(runner, "run_verification", check)
        result = await b2.resume_prompt_verification(tid, "hybrid", wait=True)
        assert result["state"] == "REVIEW", result
        a = b2.store.attempts(tid)
        assert len(a) == 1 and a[0]["verification"]["passed"]
        assert calls(fake_codex) == original_calls
        assert (repo / "src/app.py").read_text() == "x = 2\n"
    asyncio.run(exercise())


@pytest.mark.parametrize("mutation", ["target", "other", "mode", "confinement"])
def test_resume_refuses_changed_authority_or_inputs(make_bridge, fake_codex, repo, monkeypatch, mutation):
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n")
    async def exercise():
        b = make_bridge()
        tid = await park(b, monkeypatch)
        original_calls = calls(fake_codex)
        b2 = make_bridge()
        if mutation == "target":
            (repo / "src/app.py").write_text("x = 9\n")
        elif mutation == "other":
            (repo / "untracked.txt").write_text("drift\n")
        elif mutation == "confinement":
            monkeypatch.setattr(sandbox, "describe", lambda *_: "unavailable: checks refused")
        with pytest.raises(ValueError):
            await b2.resume_prompt_verification(tid, "safe" if mutation == "mode" else "hybrid", wait=True)
        assert calls(fake_codex) == original_calls
        assert (await b2.task_status(tid))["state"] == "PAUSED"
    asyncio.run(exercise())


def test_resume_failed_verification_not_pass(make_bridge, fake_codex, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n")
    async def exercise():
        b = make_bridge()
        tid = await park(b, monkeypatch)
        original_calls = calls(fake_codex)
        b2 = make_bridge()
        async def check(commands, *args, **kwargs):
            return [{"command": commands[0], "passed": False}]
        monkeypatch.setattr(runner, "run_verification", check)
        result = await b2.resume_prompt_verification(tid, "hybrid", wait=True)
        assert result["state"] != "REVIEW"
        a = b2.store.attempts(tid)
        assert len(a) == 1 and a[0]["verification"]["passed"] is False
        assert calls(fake_codex) == original_calls
    asyncio.run(exercise())
