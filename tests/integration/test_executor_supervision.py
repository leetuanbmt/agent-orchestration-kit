"""Real subprocess fixtures for provider failure, cancellation and stream integrity."""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

from bridge import executor, osutil
from bridge.accounts import Account
from bridge.config import BridgeConfig
from bridge.executor import CodexAdapter, RunRequest
from tests.conftest import run

pytestmark = pytest.mark.skipif(os.name == "nt", reason="native Windows provider execution is observer-only")

COMPLETE = """
import json, pathlib, sys
last = pathlib.Path(sys.argv[sys.argv.index('-o') + 1])
last.write_text(json.dumps({'status': 'completed', 'summary': 'fixture',
                            'files_changed': [], 'tests_run': [], 'notes': ''}))
print(json.dumps({'type': 'turn.completed', 'usage': {}}), flush=True)
"""
HANG = "import time; time.sleep(60)\n"


@pytest.fixture(autouse=True)
def approved_test_path(tmp_path, monkeypatch):
    directory = tmp_path / "runtime-bin"
    directory.mkdir()
    monkeypatch.setenv("PATH", str(directory) + os.pathsep + os.environ["PATH"])


def provider(tmp_path: Path, repo: Path, body: str) -> CodexAdapter:
    # This fixture is a deliberately installed external default, never a project override.
    exe = tmp_path / "runtime-bin" / "codex"
    exe.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
    exe.chmod(0o700)
    return CodexAdapter(BridgeConfig(codex_bin=str(exe)), repo)


def request(timeout_s: int = 15) -> RunRequest:
    return RunRequest("deterministic fixture", Account("default", None), "read-only", timeout_s)


def test_failed_initial_checkpoint_terminates_provider(tmp_path, repo):
    adapter = provider(tmp_path, repo, HANG)
    pids = []

    def checkpoint(pid):
        pids.append(pid)
        raise RuntimeError("synthetic checkpoint error")

    with pytest.raises(RuntimeError, match="checkpoint error"):
        run(adapter.run(request(), on_start=checkpoint))
    assert len(pids) == 1 and not osutil.alive(pids[0])


def test_failed_session_checkpoint_terminates_provider(tmp_path, repo):
    adapter = provider(tmp_path, repo, "print('{\"type\":\"thread.started\",\"thread_id\":\"fixture\"}', flush=True)\n" + HANG)
    pids = []
    def checkpoint(_session):
        raise RuntimeError("synthetic session persistence error")

    result = run(adapter.run(request(), on_start=pids.append, on_session=checkpoint))
    assert result.outcome == "crash" and "stream processing failed" in result.error
    assert len(pids) == 1 and not osutil.alive(pids[0])


@pytest.mark.parametrize("suffix", ["malformed-event", "invalid-json", "oversized-line"])
def test_completed_signal_cannot_hide_stream_failure(tmp_path, repo, monkeypatch, suffix):
    monkeypatch.setattr(executor, "MAX_EVENT_BYTES", 64 * 1024)
    body = COMPLETE + {
        "malformed-event": "print(json.dumps({'type':'item.completed','item':'invalid-shape'}), flush=True)\n",
        "invalid-json": "print('{invalid-json', flush=True)\n",
        "oversized-line": "print('x' * (128 * 1024), flush=True)\n",
    }[suffix]
    adapter = provider(tmp_path, repo, body)
    pids = []
    result = run(adapter.run(request(), on_start=pids.append))
    assert result.outcome == "crash" and "stream processing failed" in result.error
    assert not osutil.alive(pids[0])


def test_successful_stream_remains_accepted(tmp_path, repo):
    adapter = provider(tmp_path, repo, COMPLETE)
    result = run(adapter.run(request()))
    assert result.outcome == "ok" and result.final["status"] == "completed"


def test_oversized_final_message_cannot_pass(tmp_path, repo, monkeypatch):
    monkeypatch.setattr(executor, "MAX_EVENT_BYTES", 64 * 1024)
    adapter = provider(tmp_path, repo, COMPLETE + "last.write_text('x' * (128 * 1024))\n")
    result = run(adapter.run(request()))
    assert result.outcome == "crash" and "result processing failed" in result.error


def test_external_async_cancel_terminates_provider(tmp_path, repo):
    adapter = provider(tmp_path, repo, HANG)
    async def exercise():
        started = asyncio.Event()
        pids = []
        def checkpoint(pid):
            pids.append(pid)
            started.set()
        task = asyncio.create_task(adapter.run(request(), on_start=checkpoint))
        await asyncio.wait_for(started.wait(), 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 15)
        assert not osutil.alive(pids[0])
    run(exercise())


def test_missing_interpreter_is_typed_launch_failure(tmp_path, repo):
    adapter = provider(tmp_path, repo, HANG)
    exe = Path(adapter.binary)
    exe.write_text("#!/definitely-not-a-real-interpreter\n", encoding="utf-8")
    assert adapter.available()
    result = run(adapter.run(request()))
    assert result.outcome == "missing_binary" and "provider launch failed" in result.error
