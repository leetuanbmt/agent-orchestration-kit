"""SDK uses the actual local service and deterministic fake-provider subprocesses."""
import asyncio

import pytest

from bridge.sdk import BridgeClient, ReviewDecision, State, TaskSpec
from tests.conftest import run, spec


def test_sdk_execute_and_review(repo, fake_codex, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n")

    async def exercise():
        async with BridgeClient(repo) as client:
            assert not client.observer
            task = await client.create_task(TaskSpec(**spec()))
            task_id = task["task_id"]
            assert task["state"] == State.READY
            assert (await client.execute_task(task_id))["state"] == State.RUNNING
            status = await client.task_status(task_id, wait_s=20)
            assert status["state"] == State.REVIEW
            result = await client.task_result(task_id)
            assert result["attempts"][-1]["verification"]["passed"]
            assert (await client.list_tasks(State.REVIEW))[0]["task_id"] == task_id
            final = await client.review_task(task_id, ReviewDecision(decision="approve", notes="Verified behavior"))
            assert final["state"] == State.DONE
        with pytest.raises(RuntimeError, match="active async"):
            await client.list_tasks()
        async with BridgeClient(repo, observer=True) as reader:
            assert (await reader.task_status(task_id))["state"] == State.DONE
            with pytest.raises(ValueError, match="observer"):
                await reader.create_task(TaskSpec(**spec()))
    run(exercise())


def test_sdk_requires_human_for_high_risk(repo, fake_codex, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n")

    async def exercise():
        async with BridgeClient(repo) as client:
            task = await client.create_task(TaskSpec(**spec(risk_level="high")))
            task_id = task["task_id"]
            await client.execute_task(task_id)
            assert (await client.task_status(task_id, wait_s=20))["state"] == State.REVIEW
            final = await client.review_task(task_id, ReviewDecision(decision="approve", notes="Verification passed"))
            assert final["state"] == State.APPROVED
            assert final["needs_human_approval"]
            assert not hasattr(client, "approve_task") and not hasattr(client, "human_approve")
    run(exercise())


def test_sdk_single_owner_and_native_windows_observer(repo, fake_codex, monkeypatch):
    async def exercise():
        async with BridgeClient(repo):
            with pytest.raises(RuntimeError, match="owner already"):
                async with BridgeClient(repo):
                    pass
        monkeypatch.setattr("bridge.platforms.host", lambda: "windows")
        monkeypatch.setattr("bridge.service.Bridge.recover", lambda _: pytest.fail("observer recovery is forbidden"))
        async with BridgeClient(repo) as reader:
            assert reader.observer
            assert await reader.list_tasks() == []
            with pytest.raises(ValueError, match="Native Windows is an observer"):
                await reader.create_task(TaskSpec(**spec()))
    run(exercise())


def test_sdk_close_parks_active_execution(repo, fake_codex, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_SCENARIO", "hang")

    async def exercise():
        async with BridgeClient(repo) as client:
            task = await client.create_task(TaskSpec(**spec()))
            task_id = task["task_id"]
            await client.execute_task(task_id)
            await asyncio.sleep(0.2)
        async with BridgeClient(repo, observer=True) as reader:
            assert (await reader.task_status(task_id))["state"] == State.PAUSED
    run(exercise())
