"""One user's workflow across real CLI, stdio MCP and isolated SDK process.

Provider is a deterministic local subprocess, not a live AI account.
"""
from __future__ import annotations

import asyncio
import json
import subprocess

from tests.qa.conftest import BIN, Sandbox, alive
from tests.qa.test_e2e_mcp import SPEC, call, session

SDK_RUN = """
import asyncio, json, sys
from bridge.sdk import BridgeClient
async def run():
    async with BridgeClient('.') as client:
        print(json.dumps(await client.execute_task(sys.argv[1])), flush=True)
        print(json.dumps(await client.task_status(sys.argv[1], wait_s=45)), flush=True)
asyncio.run(run())
"""

SDK_OBSERVE = """
import asyncio, json, sys
from bridge.sdk import BridgeClient
async def run():
    async with BridgeClient('.', observer=True) as client:
        print(json.dumps(await client.task_result(sys.argv[1])))
        try:
            await client.cancel_task(sys.argv[1], 'unauthorized observer')
        except ValueError as e:
            assert 'observer' in str(e)
        else:
            raise AssertionError('observer cancelled task')
asyncio.run(run())
"""


def sdk_process(box: Sandbox, task: str, **env: str) -> subprocess.Popen:
    proc = subprocess.Popen(
        [str(BIN / "python"), "-I", "-c", SDK_RUN, task],
        cwd=box.root, env={**box.env, **env}, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, start_new_session=True,
    )
    box.procs.append(proc)
    return proc


# @pt.id QA-E2E-101-mixed-surface-gate
# @pt.item Cross-process MCP, SDK and CLI task hand-off
# @pt.condition MCP creates a high-risk task, SDK executes, CLI tries a duplicate and noninteractive approval
# @pt.expected One attempt, exact change and checks, APPROVED remains human-gated; observer is read-only
# @pt.target bridge.sdk, bridge.server, bridge.cli
# @pt.method e2e
# @pt.legacy none
def test_mcp_create_sdk_execute_cli_gate(sandbox: Sandbox) -> None:
    # Use exact real assertion in the controlled fixture. Confinement has its own
    # separate negative tests; this workflow tests state ownership, not sandboxing.
    sandbox.config(verify_sandbox="none")
    async def exercise():
        async with session(sandbox) as client:
            err, created = await call(client, "bridge_create_task", **SPEC, risk_level="high")
            assert not err, created
            task = created["task_id"]
            proc = sdk_process(sandbox, task, FAKE_CODEX_SCENARIO="slow",
                               FAKE_CODEX_SLOW="6", FAKE_CODEX_WRITE="src/app.py=x = 2\n")
            assert sandbox.wait_state(task, {"RUNNING"}, 15)["state"] == "RUNNING"
            # Another surface must neither start a second writer nor park a live run.
            duplicate = sandbox.cli("execute", task)
            assert duplicate.code != 0
            err, state = await call(client, "bridge_task_status", task_id=task)
            assert not err and state["state"] == "RUNNING", state
            out, stderr = await asyncio.to_thread(proc.communicate, timeout=60)
            assert proc.returncode == 0, stderr
            assert json.loads(out.splitlines()[-1])["state"] == "REVIEW"
            assert len(sandbox.calls()) == 1
            err, result = await call(client, "bridge_task_result", task_id=task)
            assert not err and len(result["attempts"]) == 1
            attempt = result["attempts"][0]
            assert attempt["verification"]["passed"] and "+x = 2" in attempt["changes"]["patch"]
            assert (sandbox.root / "src/app.py").read_text() == "x = 2\n"
            err, review = await call(client, "bridge_review_task", task_id=task,
                                     decision="approve", notes="Read actual fixture and check")
            assert not err and review["state"] == "APPROVED" and review["needs_human_approval"]
            observed = subprocess.run(
                [str(BIN / "python"), "-I", "-c", SDK_OBSERVE, task],
                cwd=sandbox.root, env=sandbox.env, capture_output=True, text=True, timeout=20,
            )
            assert observed.returncode == 0, observed.stderr
            assert json.loads(observed.stdout)["state"] == "APPROVED"
            denied = sandbox.cli("approve", task)
            assert denied.code != 0
            assert sandbox.ok("status", task)["state"] == "APPROVED"
    asyncio.run(exercise())


# @pt.id QA-E2E-102-mixed-surface-cancel
# @pt.item Stop SDK-owned process tree from another live MCP session
# @pt.condition SDK executes a hanging provider; MCP connects, observes and cancels; a second task executes
# @pt.expected Live owner is not recovered; both processes gone, CANCELLED; next writer succeeds
# @pt.target bridge.sdk, bridge.server, bridge.cli
# @pt.method e2e
# @pt.legacy none
def test_mcp_cancels_sdk_owned_process_tree(sandbox: Sandbox) -> None:
    sandbox.config(verify_sandbox="none")
    async def exercise():
        task = sandbox.create("Cancel SDK execution")
        proc = sdk_process(sandbox, task, FAKE_CODEX_SCENARIO="hang")
        state = sandbox.base / "fake" / "codex"
        for _ in range(150):
            if (state / "child.pid").exists():
                break
            await asyncio.sleep(0.1)
        assert (state / "child.pid").exists()
        pids = [int((state / name).read_text()) for name in ("self.pid", "child.pid")]
        # Starting a new MCP process after SDK execution began must not recover a live runner.
        async with session(sandbox, {"FAKE_CODEX_WRITE": "src/app.py=x = 2\n"}) as client:
            err, status = await call(client, "bridge_task_status", task_id=task)
            assert not err and status["state"] == "RUNNING", status
            err, cancelled = await call(client, "bridge_cancel_task", task_id=task, reason="User stopped")
            assert not err and cancelled["state"] == "CANCELLED", cancelled
            out, stderr = await asyncio.to_thread(proc.communicate, timeout=30)
            assert proc.returncode == 0, stderr
            assert json.loads(out.splitlines()[-1])["state"] == "CANCELLED"
            assert not any(alive(pid) for pid in pids)
            assert (state / "calls").read_text() == "1"  # killed processes do not run atexit logs
            assert sandbox.ok("status", task)["state"] == "CANCELLED"
            # Cancellation releases the writer/account; no restart of MCP is needed.
            err, created = await call(client, "bridge_create_task", **SPEC)
            assert not err and created["state"] == "READY", created
            fresh = created["task_id"]
            err, started = await call(client, "bridge_execute_task", task_id=fresh)
            assert not err, started
            err, done = await call(client, "bridge_task_status", task_id=fresh, wait_s=20)
            assert not err and done["state"] == "REVIEW", done
            assert (state / "calls").read_text() == "2"
    asyncio.run(exercise())
