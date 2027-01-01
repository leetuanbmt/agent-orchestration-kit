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


@pytest.mark.parametrize("kind,substitute", [("bug_investigation", "review"),
                                               ("incident", "review"),
                                               ("release_readiness", "review"),
                                               ("review", "bug_investigation")])
def test_declared_readonly_kind_cannot_disappear(repo, fake_codex, monkeypatch, kind, substitute):
    b = Bridge(repo, BridgeConfig(lock_dir=str(fake_codex / "locks")), parse(ORCH))
    monkeypatch.setenv("FAKE_CODEX_PLAN", json.dumps([spec(kind=substitute, verification_commands=[])]))
    rejected = run(b.plan("Owner requests explicit assessment", kind=kind, wait=True))
    assert rejected["state"] == "FAILED" and "declared read-only kind" in rejected["detail"]["error"]
    assert b.store.count() == 0
    monkeypatch.setenv("FAKE_CODEX_PLAN", json.dumps([
        spec(kind=substitute, verification_commands=[]), spec(kind=kind, verification_commands=[])]))
    accepted = run(b.plan("Owner requests explicit assessment", kind=kind, wait=True))
    assert accepted["state"] == "READY" and len(accepted["tasks"]) == 2
    assert {b.store.get(t["task_id"])["spec"]["kind"] for t in accepted["tasks"]} == {kind, substitute}


@pytest.mark.parametrize("kind", ["bug_investigation", "review", "incident", "release_readiness"])
def test_readonly_contract_rejects_declared_external_effect(repo, fake_codex, monkeypatch, kind):
    effect = {"operation_key": "fixture-post", "description": "Commit a synthetic order"}
    b = Bridge(repo, BridgeConfig(lock_dir=str(fake_codex / "locks")), parse(ORCH))
    with pytest.raises(ValueError, match="read-only.*external effect"):
        run(b.create_task(spec(kind=kind, verification_commands=[], external_effect=effect)))
    assert b.store.count() == 0
    with pytest.raises(ValueError, match="read-only.*external effect"):
        run(b.plan("Read-only assessment", kind=kind, external_effect=effect, wait=True))
    assert b.store.count() == 0
    assert not (fake_codex / "log.jsonl").exists()
    # A caller declaring a mutating effect cannot place it in a read-only child.
    monkeypatch.setenv("FAKE_CODEX_PLAN", json.dumps([spec(kind=kind, verification_commands=[], external_effect=effect)]))
    blocked = run(b.plan("Declared operation", external_effect=effect, wait=True))
    assert blocked["state"] == "FAILED" and "read-only" in blocked["detail"]["error"]
    assert b.store.count() == 0


@pytest.mark.parametrize("fresh_session", [False, True])
def test_failed_verification_does_not_forget_previous_rejected_hypothesis(make_bridge, fake_codex,
                                                                      monkeypatch, fresh_session):
    b = make_bridge(verify_sandbox="none")  # controlled local transport; native confinement tested separately
    note = "REJECTED_HYPOTHESIS: retry without reconciliation; require receipt lookup"
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n")
    tid = run(b.create_task(spec()))["task_id"]
    assert run(b.execute_task(tid, wait=True))["state"] == State.REVIEW
    assert run(b.review_task(tid, "rework", note))["state"] == State.REWORK
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 1\n")
    assert run(b.resume_task(tid, wait=True))["state"] == State.REWORK
    second = b.store.attempts(tid)[-1]
    assert second["outcome"] == "ok" and second["verification"]["passed"] is False
    assert second["review"] is None and note in _calls(fake_codex)[-1]["prompt"]
    if fresh_session:
        b.store.update(tid, session_id=None)
    assert run(b.resume_task(tid, wait=True))["state"] == State.BLOCKED
    assert note in _calls(fake_codex)[-1]["prompt"]
    assert b.store.attempts(tid)[0]["review"]["notes"] == note
    assert b.store.attempts(tid)[-1]["verification"]["passed"] is False


@pytest.mark.parametrize("surface", ["cli", "mcp", "sdk"])
def test_explicit_fresh_session_recovers_a_lost_provider_session(repo, tmp_path, fake_codex, monkeypatch, surface):
    from tests.conftest import write_runtime_settings
    write_runtime_settings(repo, verify_sandbox="none", lock_dir=str(fake_codex / "locks"))
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n")
    task = tmp_path / "spec.json"
    task.write_text(json.dumps(spec(max_attempts=3)))

    def cli(*args):
        result = cli_run(repo, *args)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    tid = cli("create", str(task))["task_id"]
    first = cli("execute", tid)
    assert first["state"] == "REVIEW" and first["session_id"]
    old_session = first["session_id"]
    note = "Reject original hypothesis; require the verified x = 2 contract"
    assert cli("review", tid, "--decision", "rework", "--notes", note)["state"] == "REWORK"
    # Delete only the scripted provider's session, not AOK's SQLite history.
    for session_file in (fake_codex / "sessions").glob("*.txt"):
        session_file.write_text("")
    failed = cli("resume", tid)
    assert failed["state"] == "PAUSED" and failed["session_id"] == old_session
    assert failed["attempts"] == 2 and failed["failure"].startswith("SESSION_LOST:")
    refused = cli_run(repo, "resume", tid)
    assert refused.returncode != 0 and "--fresh-session" in refused.stderr
    assert cli("status", tid)["attempts"] == 2 and len(_calls(fake_codex)) == 2
    assert _calls(fake_codex)[-1]["argv"][:2] == ["exec", "resume"]
    if surface == "cli":
        recovered = cli("resume", tid, "--fresh-session")
    elif surface == "sdk":
        from bridge.sdk import BridgeClient
        async def recover():
            async with BridgeClient(repo) as client:
                await client.resume_task(tid, fresh_session=True)
                return await client.task_status(tid, wait_s=20)
        recovered = run(recover())
    else:
        import os, sys
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from tests.unit.test_artifact_layout import KIT
        async def recover():
            params = StdioServerParameters(command=sys.executable, args=["-m", "bridge.server"],
                cwd=str(repo), env={**os.environ, "PYTHONPATH": str(KIT), "BRIDGE_PROJECT_ROOT": str(repo)})
            async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
                await client.initialize()
                started = await client.call_tool("bridge_resume_task", {"task_id": tid, "fresh_session": True})
                assert not started.is_error, started.content
                status = await client.call_tool("bridge_task_status", {"task_id": tid, "wait_s": 20})
                assert not status.is_error, status.content
                data = status.structured_content
                return data["result"] if set(data) == {"result"} else data
        recovered = run(recover())
    assert recovered["state"] == "REVIEW" and recovered["session_id"] != old_session
    entry = _calls(fake_codex)[-1]
    assert entry["argv"][:2] != ["exec", "resume"] and note in entry["prompt"]
    assert "Set x to 2 in src/app.py" in entry["prompt"] and "Last bridge verification" in entry["prompt"]
    result = cli("result", tid)
    assert len(result["attempts"]) == 3 and result["attempts"][-1]["verification"]["passed"] is True
    assert any(r["notes"] == note for r in result["reviews"])
    assert cli("review", tid, "--decision", "approve", "--notes", "Independent check passed")["state"] == "DONE"


def test_collaborative_write_policy_requires_linked_task_checkout(repo, tmp_path, fake_codex, monkeypatch):
    """Actual Git worktrees isolate the owner's overlapping edit from the agent task."""
    import os, subprocess, sys, time
    from tests.conftest import git, write_runtime_settings
    from tests.unit.test_artifact_layout import KIT
    owner_file = repo / "src/app.py"
    taskfile = tmp_path / "task.json"
    taskfile.write_text(json.dumps(spec()))
    settings = {"verify_sandbox": "none", "lock_dir": str(fake_codex / "locks")}
    write_runtime_settings(repo, **settings)
    created = cli_run(repo, "create", str(taskfile))
    assert created.returncode == 0, created.stderr
    old_task = json.loads(created.stdout)["task_id"]
    write_runtime_settings(repo, **settings, require_linked_worktree=True)
    for args in [("create", str(taskfile)), ("execute", old_task)]:
        refused = cli_run(repo, *args)
        assert refused.returncode != 0 and "linked worktree" in refused.stderr
    assert not (fake_codex / "log.jsonl").exists()  # deny before launch
    assessment = tmp_path / "assessment.json"
    assessment.write_text(json.dumps(spec(kind="bug_investigation", verification_commands=[])))
    assert cli_run(repo, "create", str(assessment)).returncode == 0
    assessment.write_text(json.dumps(spec(kind="bug_investigation")))
    refused = cli_run(repo, "create", str(assessment))
    assert refused.returncode != 0 and "linked worktree" in refused.stderr

    linked = tmp_path / "agent-task"
    git(repo, "worktree", "add", "-b", "agent-task", str(linked), "HEAD")
    write_runtime_settings(linked, **settings, require_linked_worktree=True)
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n")
    monkeypatch.setenv("FAKE_CODEX_SCENARIO", "slow")
    monkeypatch.setenv("FAKE_CODEX_SLOW", "2")
    created = cli_run(linked, "create", str(taskfile))
    assert created.returncode == 0, created.stderr
    tid = json.loads(created.stdout)["task_id"]
    proc = subprocess.Popen([sys.executable, "-m", "bridge.cli", "execute", tid], cwd=linked,
        env={**os.environ, "BRIDGE_PROJECT_ROOT": str(linked), "PYTHONPATH": str(KIT)},
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 15
        while not (fake_codex / "calls").exists() and proc.poll() is None and time.monotonic() < deadline:
            time.sleep(.02)
        assert (fake_codex / "calls").exists(), "fixture provider did not start"
        owner_file.write_text("x = 3  # owner edit during agent run\n")
        git(repo, "add", "src/app.py")
        git(repo, "commit", "-qm", "owner overlapping edit")
        out, err = proc.communicate(timeout=30)
        assert proc.returncode == 0, err
        assert json.loads(out)["state"] == "REVIEW"
    finally:
        if proc.poll() is None:
            proc.terminate(); proc.wait(timeout=10)
    assert owner_file.read_text() == "x = 3  # owner edit during agent run\n"
    assert (linked / "src/app.py").read_text() == "x = 2\n"
    result = json.loads(cli_run(linked, "result", tid).stdout)
    assert result["attempts"][-1]["verification"]["passed"] is True
    assert json.loads(cli_run(linked, "review", tid, "--decision", "approve", "--notes", "Fixture verified").stdout)["state"] == "DONE"
    assert owner_file.read_text() == "x = 3  # owner edit during agent run\n"
