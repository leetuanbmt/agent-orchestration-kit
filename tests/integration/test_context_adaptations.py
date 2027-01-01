"""Poteto-inspired bounded context and read-only investigation, using real AOK fixtures."""
from __future__ import annotations

import json

import pytest

from bridge import executor
from bridge.config import BridgeConfig
from bridge.models import Actor, State, TaskSpec
from bridge.orchestrator import parse
from bridge.service import Bridge
from tests.business_fixture import authored_business_spec, pin
from tests.conftest import run, spec
from tests.unit.test_artifact_layout import cli_run

ORCH = """version: 1
accounts: {default: {provider: openai}}
agents: {codex: {adapter: codex-cli, account: default}}
roles: {planner: codex, executor: codex, reviewer: codex}
workflow: {stages: [plan, execute, test, review]}
"""


def _calls(fake_codex):
    return [json.loads(line) for line in (fake_codex / "log.jsonl").read_text().splitlines()]


def test_planner_scoped_approved_sources_are_smaller_and_enforced(repo, fake_codex, monkeypatch):
    task, approved, _, _ = authored_business_spec(repo, spec(kind="feature"))
    selected = list(approved)
    for i in range(100):
        path = f"unrelated-{i:03d}.md"
        (repo / path).write_text("Other independently approved fixture decision")
        ref = pin(repo, path)
        approved[path] = {"sha256": ref["content_sha256"], "authority": ref["authority"]}
    b = Bridge(repo, BridgeConfig(business_sources=approved, lock_dir=str(fake_codex / "locks")),
               parse(ORCH))
    monkeypatch.setenv("FAKE_CODEX_PLAN", json.dumps([task]))
    baseline = run(b.plan("Implement selected fixture", kind="feature", wait=True))
    assert baseline["state"] == "READY"
    plain = _calls(fake_codex)[-1]["prompt"]
    scoped = run(b.plan("Implement selected fixture", kind="feature", source_paths=selected, wait=True))
    assert scoped["state"] == "READY"
    compact = _calls(fake_codex)[-1]["prompt"]
    assert all(path in compact for path in selected)
    assert "unrelated-099.md" in plain and "unrelated-099.md" not in compact
    assert len(compact.encode()) < len(plain.encode()) * .5
    print(f"planner prompt bytes: {len(plain.encode())} -> {len(compact.encode())}")
    count = b.store.count()
    blocked = run(b.plan("Incomplete selected fixture", kind="feature",
                         source_paths=selected[:-1], wait=True))
    assert blocked["state"] == "FAILED" and "outside the explicit selection" in blocked["detail"]["error"]
    assert b.store.count() == count
    before = len(_calls(fake_codex))
    with pytest.raises(ValueError, match="not owner-approved"):
        run(b.plan("Unknown source", source_paths=["not-approved.md"], wait=True))
    with pytest.raises(ValueError, match="distinct"):
        run(b.plan("Duplicate source", source_paths=[selected[0], selected[0]], wait=True))
    assert len(_calls(fake_codex)) == before


def test_investigation_is_typed_readonly_and_refuses_writer(repo, fake_codex, make_bridge, monkeypatch):
    assert "bug_investigation" in executor.PLAN_SCHEMA["properties"]["tasks"]["items"]["properties"]["kind"]["enum"]
    b = make_bridge()
    task = spec(kind="bug_investigation", objective="Trace bug without edits", verification_commands=[])
    with pytest.raises(ValueError, match="read-only"):
        run(b.create_task({**task, "sandbox": "workspace-write"}))
    tid = run(b.create_task(task))["task_id"]
    stored = b.store.get(tid)
    assert stored["spec"]["sandbox"] == "read-only" and stored["needs_human"]
    monkeypatch.setenv("FAKE_CODEX_SCENARIO", "outside")
    monkeypatch.setenv("FAKE_CODEX_OUTSIDE", str(repo / "src/app.py"))
    run(b.execute_task(tid, wait=True))
    actual = run(b.task_result(tid))
    assert not actual["attempts"][-1]["verification"]["passed"]
    assert any("read-only assessment changed file" in v for v in
               actual["attempts"][-1]["verification"]["scope_violations"])
    prompt = _calls(fake_codex)[-1]["prompt"]
    assert "actual user trigger" in prompt and "rejected hypotheses" in prompt
    assert "do not implement the fix" in prompt
    assert "actual user trigger" not in executor.build_prompt("T0001", spec(kind="bug"), [])


def test_investigation_plan_cannot_create_fix(repo, fake_codex, monkeypatch):
    b = Bridge(repo, BridgeConfig(lock_dir=str(fake_codex / "locks")), parse(ORCH))
    monkeypatch.setenv("FAKE_CODEX_PLAN", json.dumps([spec(kind="bug")]))
    blocked = run(b.plan("Investigate not fix", kind="bug_investigation", wait=True))
    assert blocked["state"] == "FAILED" and "read-only intent" in blocked["detail"]["error"]
    assert b.store.count() == 0
    monkeypatch.setenv("FAKE_CODEX_PLAN", json.dumps([spec(kind="bug_investigation",
                                                        verification_commands=[])]))
    planned = run(b.plan("Investigate not fix", kind="bug_investigation", wait=True))
    assert planned["state"] == "READY"
    assert b.store.get(planned["tasks"][0]["task_id"])["spec"]["sandbox"] == "read-only"


@pytest.mark.parametrize("fresh_session", [False, True])
def test_resume_preserves_last_failed_check_even_after_long_logs(make_bridge, fake_codex, fresh_session):
    b = make_bridge(verify_sandbox="none")
    checks = ['python3 -c "print(\'a\'*3000); assert True"',
              'python3 -c "print(\'b\'*3000); assert True"',
              'python3 -c "assert False, \'LAST_FAILED_SENTINEL\'"']
    tid = run(b.create_task(spec(verification_commands=checks)))["task_id"]
    first = run(b.execute_task(tid, wait=True))
    assert first["state"] == State.REWORK
    recorded = b.store.attempts(tid)[-1]["verification"]
    assert not recorded["passed"] and len(recorded["checks"]) == 3
    assert len(json.dumps(recorded)) > 6000 and "LAST_FAILED_SENTINEL" not in json.dumps(recorded)[:6000]
    if fresh_session:
        b.store.update(tid, session_id=None)
    run(b.resume_task(tid, wait=True))
    prompt = _calls(fake_codex)[-1]["prompt"]
    assert "Last bridge verification" in prompt and "LAST_FAILED_SENTINEL" in prompt
    assert "Do not repeat a rejected approach without new evidence" in prompt
    assert '"passed": false' in prompt
    assert b.store.attempts(tid)[0]["verification"] == recorded
    print("rework receipt bytes:", len(json.dumps(recorded).encode()),
          "->", len(executor.recovery_evidence(recorded).encode()))


def test_workflow_brief_is_bounded_and_surfaces_holds(make_bridge, repo):
    b = make_bridge()
    wid = b.store.create_workflow("Large fixture workflow", None, "READY")["id"]
    for i in range(30):
        task = TaskSpec.model_validate(spec(objective=f"Task {i:02}",
            verification_commands=[f"python3 -c \"assert {i} == {i}\""]))
        b.store.create(task, f"brief-{i}", workflow_id=wid)
    effect = TaskSpec.model_validate(spec(objective="Declared fixture operation",
        external_effect={"operation_key": "fixture-op", "description": "Local synthetic effect"}))
    row, _ = b.store.create(effect, "brief-effect", workflow_id=wid)
    tid = row["id"]
    b.store.transition(tid, State.RUNNING, Actor.CLIENT, expect={State.READY}, runner_pid=None)
    b.store.transition(tid, State.PAUSED, Actor.BRIDGE)
    b.store.set_workflow(wid, "WAITING", {"waiting": {tid: "Outcome cannot be guessed"}})
    before = b.store.workflow_tasks(wid)
    full = run(b.workflow_status(wid))
    brief = run(b.workflow_status(wid, brief=True))
    assert sum(brief["counts"].values()) == 31
    assert brief["omitted"] == 21 and len(brief["tasks"]) == 10
    assert brief["tasks"][0]["task_id"] == tid
    assert brief["tasks"][0]["next_step"] == "HUMAN_RECONCILE_OR_VERIFY"
    assert brief["tasks"][0]["external_effect_status"] == "UNKNOWN"
    assert len(json.dumps(brief).encode()) < len(json.dumps(full).encode()) * .5
    assert b.store.workflow_tasks(wid) == before
    cli = cli_run(repo, "workflow-status", wid, "--brief")
    assert cli.returncode == 0, cli.stderr
    assert json.loads(cli.stdout) == brief
    print("workflow status bytes:", len(json.dumps(full).encode()),
          "->", len(json.dumps(brief).encode()))


def test_scoped_planner_cli_mcp_and_sdk_brief(repo, fake_codex, monkeypatch):
    import asyncio
    import os
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from bridge.sdk import BridgeClient
    from tests.conftest import write_runtime_settings
    from tests.unit.test_artifact_layout import KIT

    (repo / "doc.md").write_text("Owner-confirmed fixture path.")
    (repo / "other.md").write_text("Other fixture.")
    pins = {}
    for path in ("doc.md", "other.md"):
        ref = pin(repo, path)
        pins[path] = {"sha256": ref["content_sha256"], "authority": ref["authority"]}
    write_runtime_settings(repo, business_sources=pins, lock_dir=str(fake_codex / "locks"))
    (repo / ".aok/orchestrator.yaml").write_text(ORCH)
    monkeypatch.setenv("FAKE_CODEX_PLAN", json.dumps([spec(kind="bug_investigation",
                                                       verification_commands=[])]))
    cli = cli_run(repo, "plan", "Trace actual fixture", "--kind", "bug_investigation",
                  "--business-source", "doc.md")
    assert cli.returncode == 0, cli.stderr
    actual = json.loads(cli.stdout)
    assert actual["state"] == "READY"
    prompt = _calls(fake_codex)[-1]["prompt"]
    assert "doc.md" in prompt and "other.md" not in prompt
    wid = actual["workflow_id"]

    async def sdk():
        async with BridgeClient(repo, observer=True) as client:
            result = await client.workflow_status(wid, brief=True)
            assert result["counts"] == {"READY": 1}
            assert result["tasks"][0]["next_step"] == "CHECK_ROUTING"

    async def mcp():
        params = StdioServerParameters(command=sys.executable, args=["-m", "bridge.server"],
                                      cwd=str(repo), env={**os.environ, "PYTHONPATH": str(KIT),
                                                         "BRIDGE_PROJECT_ROOT": str(repo)})
        async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
            await client.initialize()
            status = await client.call_tool("bridge_workflow_status",
                                            {"workflow_id": wid, "brief": True})
            assert not status.is_error
            data = status.structured_content
            if set(data) == {"result"}:
                data = data["result"]
            assert data["counts"] == {"READY": 1}
            denied = await client.call_tool("bridge_plan", {"objective": "Unapproved scope",
                                                            "source_paths": ["missing.md"]})
            assert denied.is_error and "not owner-approved" in str(denied.content)
    asyncio.run(sdk())
    asyncio.run(mcp())


def test_brief_shows_planner_failure_and_blocked_task(make_bridge):
    b = make_bridge()
    failed = b.store.create_workflow("Planner refused", None, "FAILED")["id"]
    b.store.set_workflow(failed, "FAILED", {"error": "Unresolved fixture source"})
    brief = run(b.workflow_status(failed, brief=True))
    assert brief["workflow_reason"] == "Unresolved fixture source"
    assert not brief["tasks"]
    wid = b.store.create_workflow("Blocked fixture", None, "READY")["id"]
    row, _ = b.store.create(TaskSpec.model_validate(spec()), "brief-blocked", workflow_id=wid)
    tid = row["id"]
    b.store.transition(tid, State.RUNNING, Actor.CLIENT, expect={State.READY})
    b.store.transition(tid, State.BLOCKED, Actor.BRIDGE, failure="Scope check failed")
    brief = run(b.workflow_status(wid, brief=True))
    assert brief["counts"] == {"BLOCKED": 1}
    assert brief["tasks"][0]["next_step"] == "INSPECT_BLOCKER"
    assert brief["tasks"][0]["reason"] == "Scope check failed"


def test_scoped_plan_preserves_independent_policy_exception(repo, fake_codex, monkeypatch):
    """Same verified product outcome with complete scoped pins; omitted exception fails."""
    import copy
    from bridge.business import business_subject_sha256
    from tests.business_fixture import pins

    check = "python3 -c \"import runpy; d=runpy.run_path('src/app.py'); assert d['x']==2 and d['maintenance_cap']==1\""
    task, approved, challenge, response = authored_business_spec(repo, spec(
        kind="feature", objective="Apply normal cap and separate maintenance exception",
        risk_level="high", allowed_paths=["src/app.py"], acceptance_criteria=["Normal cap is 2", "Maintenance cap is 1"],
        verification_commands=[check]))
    (repo / "maintenance-policy.md").write_text(
        "The product owner approves a lower cap of 1 in maintenance mode, instead of 2.\n")
    policy = pin(repo, "maintenance-policy.md")
    task["business"]["decisions"].append({**policy, "status": "approved",
                                          "capture_scope": "maintenance policy exception"})
    task["business"]["invariants"].append("maintenance cap is 1")
    task["business"]["exceptions"].append("maintenance mode uses lower cap")
    task["business"]["effects"].append("maintenance cap updated to 1")
    challenge["scenarios"].append({"id": "B02", "category": "boundary", "criterion": 2,
        "source": "maintenance-policy.md", "scenario": "Observe maintenance cap",
        "expected": "Accept cap 1 in maintenance"})
    response["answers"].append({"id": "B02", "observed": "Accept cap 1 in maintenance",
        "evidence": "The separate approved exception lowers the maintenance limit."})
    for category, item, reason in (
        ("invariant", "maintenance cap is 1", "Maintenance maximum is one."),
        ("exception", "maintenance mode uses lower cap", "Maintenance is an exception to the normal cap."),
        ("effect", "maintenance cap updated to 1", "The separate limit must be implemented.")):
        response["analysis"].append({"category": category, "item": item,
            "source": "maintenance-policy.md", "explanation": reason})
    for analysis in response["analysis"]:
        if analysis["category"] == "effect" and analysis["item"] == "local cap updated to 2":
            analysis["explanation"] = "The normal cap is two; the maintenance policy is separate."
    challenge["subject_sha256"] = response["subject_sha256"] = business_subject_sha256(task)
    challenge_ref = pin(repo, "challenge.json", challenge)
    response["challenge_sha256"] = challenge_ref["content_sha256"]
    response_ref = pin(repo, "response.json", response)
    task["business"]["understanding"] = {"challenge": challenge_ref, "response": response_ref}
    approved.update(pins(policy, challenge_ref, response_ref))
    selected = list(approved)
    (repo / "unrelated.md").write_text("Another fixture decision, unrelated to caps.")
    approved.update(pins(pin(repo, "unrelated.md")))
    # Injected orchestrator fixture must also name its no-native-sandbox test mode.
    fixture_orch = parse(ORCH.replace("stages: [plan, execute, test, review]",
                                     "stages: [plan, execute, test, review], verify_sandbox: none"))
    b = Bridge(repo, BridgeConfig(business_sources=approved, verify_sandbox="none",
                                   lock_dir=str(fake_codex / "locks")), fixture_orch)
    monkeypatch.setenv("FAKE_CODEX_PLAN", json.dumps([task]))
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\nmaintenance_cap = 1\n")
    actual = []
    path = repo / "src/app.py"
    initial = path.read_bytes()
    for scope in (None, selected):
        p = run(b.plan(task["objective"], kind="feature", source_paths=scope, wait=True))
        assert p["state"] == "READY", p
        tid = p["tasks"][0]["task_id"]
        verified_task = run(b.execute_task(tid, wait=True))
        assert verified_task["state"] == State.APPROVED and verified_task["needs_human_approval"]
        evidence = run(b.task_result(tid))["attempts"][-1]["verification"]
        assert evidence["passed"] and len(evidence["checks"]) == 1
        actual.append((path.read_bytes(), evidence["checks"][0]["passed"]))
        path.write_bytes(initial)  # disposable fixture reset, historical result retained
    assert actual == [(b"x = 2\nmaintenance_cap = 1\n", True)] * 2
    count = b.store.count()
    incomplete = [x for x in selected if x != "maintenance-policy.md"]
    p = run(b.plan(task["objective"], kind="feature", source_paths=incomplete, wait=True))
    assert p["state"] == "FAILED" and "outside the explicit selection" in p["detail"]["error"]
    assert b.store.count() == count
    # A planner silently removing the exception cannot reuse the old approved proof.
    narrower = copy.deepcopy(task)
    narrower["business"]["decisions"] = [d for d in narrower["business"]["decisions"]
                                           if d["source"] != "maintenance-policy.md"]
    monkeypatch.setenv("FAKE_CODEX_PLAN", json.dumps([narrower]))
    p = run(b.plan(task["objective"], kind="feature", source_paths=incomplete, wait=True))
    assert p["state"] == "FAILED" and b.store.count() == count
