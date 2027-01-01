"""Configurable roles, routing and workflows with fake Codex and Claude CLIs (configs A-E)."""

import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from bridge.executor import ClaudeAdapter, RunRequest
from bridge.models import Actor, State
from bridge.state import Store
from tests.conftest import git, run, spec
from tests.integration.test_accounts_routing import calls

CHECK = spec()["verification_commands"][0]
WRITE = "src/app.py=x = 2\n"

ACCOUNTS = """
version: 1
accounts:
  cx1: {provider: openai, home: {home}/cx1}
  cx2: {provider: openai, home: {home}/cx2}
  cl: {provider: anthropic, home: {home}/cl}
"""
# A: Claude planner -> Codex executor -> Claude reviewer.
CONFIG_A = ACCOUNTS + """
agents:
  claude: {adapter: claude-cli, account: cl}
  codex: {adapter: codex-cli, account: cx1}
roles: {planner: claude, executor: codex, reviewer: claude}
workflow: {stages: [plan, execute, test, review]}
"""
# B: Codex planner -> Claude executor -> Codex reviewer.
CONFIG_B = ACCOUNTS + """
agents:
  codex: {adapter: codex-cli, account: cx1}
  claude: {adapter: claude-cli, account: cl, allow_write: true}
roles: {planner: codex, executor: claude, reviewer: codex}
workflow: {stages: [plan, execute, test, review]}
"""
# C: Claude planner -> two Codex executors on separate accounts.
CONFIG_C = ACCOUNTS + """
agents:
  claude: {adapter: claude-cli, account: cl}
  codex1: {adapter: codex-cli, account: cx1}
  codex2: {adapter: codex-cli, account: cx2}
roles:
  planner: claude
  executor: {agents: [codex1, codex2]}
  reviewer: claude
workflow: {stages: [plan, execute, test, review]}
"""
# D: one agent plays every role.
CONFIG_D = ACCOUNTS + """
agents:
  codex: {adapter: codex-cli, account: cx1}
roles: {planner: codex, executor: codex, reviewer: codex}
workflow: {stages: [plan, execute, test, review]}
"""
# E: no LLM reviewer; deterministic gates only.
CONFIG_E = ACCOUNTS + """
agents:
  codex: {adapter: codex-cli, account: cx1}
roles: {executor: codex}
workflow: {stages: [execute, test]}
"""


def log(state):
    path = state / "log.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def events(bridge, task, kind):
    return [e for e in bridge.store.events(task, 200) if e["kind"] == kind]


def tools(call):
    return call["argv"][call["argv"].index("--allowedTools") + 1].split(",")


def plan_task(**over):
    task = {"objective": "Set x to 2 in src/app.py", "context": "", "scope": "",
            "allowed_paths": ["src/**"], "excluded_paths": [],
            "acceptance_criteria": ["src/app.py contains x = 2"],
            "verification_commands": [CHECK], "depends_on": [], "risk_level": "low"}
    return {**task, **over}



def sandbox_of(argv: list[str]) -> str:
    """The Codex sandbox a run asked for, from the bridge's permission profile."""
    profile = next(v for v in argv if v.startswith("permissions.bridge="))
    return "read-only" if 'extends=":read-only"' in profile else "workspace-write"

# @pt.id KIT-FLOW-A-claude-codex-claude
# @pt.item Config A: Claude planner, Codex executor, Claude reviewer
# @pt.condition A planned objective with two dependent tasks is driven to completion
# @pt.expected Claude plans read-only without MCP; Codex executes in order, started by the bridge; Claude approves as AGENT
# @pt.target Bridge.plan, Bridge.run_workflow, Bridge._review_stage, ClaudeAdapter
# @pt.method integration
# @pt.legacy none
def test_config_a(make_orch, fake_codex, fake_claude, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_WRITE", WRITE)
    monkeypatch.setenv("FAKE_CLAUDE_PLAN", json.dumps(
        [plan_task(), plan_task(objective="Keep x at 2", depends_on=[0])]))
    b = make_orch(CONFIG_A)
    wf = run(b.plan("Set x to 2", wait=True))
    assert wf["state"] == "READY" and [t["state"] for t in wf["tasks"]] == ["READY", "BACKLOG"]
    first, second = (t["task_id"] for t in wf["tasks"])
    assert b.store.get(second)["spec"]["depends_on"] == [first]
    planner = log(fake_claude)[0]
    assert "PLANNER" in planner["prompt"] and planner["agent_env"] == "1"
    assert tools(planner) == ["Read", "Glob", "Grep"]
    assert "--strict-mcp-config" in planner["argv"]
    planner_denied = planner["argv"][planner["argv"].index("--disallowedTools") + 1].split(",")
    assert "Read(~/.codex/auth.json)" in planner_denied  # read-only runs keep credential denies
    assert planner["config_dir"].endswith("/cl")
    wf = run(b.run_workflow(wf["workflow_id"], wait=True))
    assert wf["state"] == "DONE" and all(t["state"] == "DONE" for t in wf["tasks"])
    assert [t["agent"] for t in wf["tasks"]] == ["codex", "codex"]
    assert [c["codex_home"].rsplit("/", 1)[1] for c in calls(fake_codex)] == ["cx1", "cx1"]
    review, = events(b, first, "review")
    assert review["actor"] == Actor.AGENT and review["detail"]["reviewer"] == "claude"
    started = [e for e in events(b, first, "transition") if e["to_state"] == State.RUNNING]
    assert [e["actor"] for e in started] == [Actor.BRIDGE]  # the workflow driver started it
    assert sum("REVIEWER" in c["prompt"] for c in log(fake_claude)) == 2
    assert b._account_quota("cl")["remaining_pct"] == 80.0


# @pt.id KIT-FLOW-B-codex-claude-codex
# @pt.item Config B: Codex planner, Claude executor, Codex reviewer
# @pt.condition Claude has allow_write; the plan carries a verification command
# @pt.expected Claude edits only allowed paths (stray and protected writes refused), no Bash; Codex plans and reviews read-only; DONE
# @pt.target Bridge.plan, Bridge._run_inner, ClaudeAdapter.build, CodexAdapter
# @pt.method integration
# @pt.legacy none
def test_config_b(make_orch, fake_codex, fake_claude, monkeypatch, tmp_path, repo):
    monkeypatch.setenv("FAKE_CLAUDE_WRITE", WRITE + ";notes.txt=stray;.env=X=1")
    monkeypatch.setenv("FAKE_CODEX_PLAN", json.dumps([plan_task()]))
    b = make_orch(CONFIG_B)
    wid = run(b.plan("Set x to 2", wait=True))["workflow_id"]
    wf = run(b.run_workflow(wid, wait=True))
    assert wf["state"] == "DONE"
    task = wf["tasks"][0]["task_id"]
    result = run(b.task_result(task))
    assert result["agent"] == "claude" and result["account"] == "cl"
    assert result["attempts"][-1]["verification"]["checks"][0]["passed"]
    assert result["reviews"][-1]["reviewer"] == "codex"
    executor, = log(fake_claude)
    root = f"/{repo.resolve()}"
    assert tools(executor) == ["Read", "Glob", "Grep", f"Edit({root}/src/**)"]
    denied = executor["argv"][executor["argv"].index("--disallowedTools") + 1].split(",")
    assert f"Edit({root}/.env)" in denied and f"Edit({root}/.git/**)" in denied
    assert not any(r.startswith("Write(") for r in tools(executor) + denied)
    assert executor["argv"][executor["argv"].index("--permission-mode") + 1] == "dontAsk"
    # Writes outside the task's paths are refused by the permission rules, not just detected.
    assert json.loads((fake_claude / "denials.jsonl").read_text()) == ["notes.txt", ".env"]
    assert not (repo / "notes.txt").exists() and (repo / ".env").read_text() == "SECRET_TOKEN=abc\n"
    planner, reviewer = calls(fake_codex)
    for call in (planner, reviewer):
        assert sandbox_of(call["argv"]) == "read-only"
    assert "PLANNER" in planner["prompt"] and "REVIEWER" in reviewer["prompt"]
    acc = b._account("cl")
    argv = ClaudeAdapter(b.cfg, b.root).build(
        RunRequest("p", acc, "workspace-write", 60, allow_bash=True), tmp_path)
    assert "Bash" in argv[argv.index("--allowedTools") + 1].split(",")


# @pt.id KIT-SEC-CLAUDE-001-no-settings-files
# @pt.item Claude agents ignore the target project's settings files
# @pt.condition The repo's committed .claude/settings.json allows Write(./**) and Bash; a Claude executor scoped to src/** tries a stray write
# @pt.expected Claude starts with --setting-sources "" so the project's allow rules never reach it, and gets the kit's credential Read denies through --disallowedTools; the stray write is refused and the task still finishes
# @pt.target ClaudeAdapter.build
# @pt.method integration
# @pt.legacy --setting-sources project (loaded project allow rules and hooks)
def test_claude_ignores_project_settings(make_orch, fake_codex, fake_claude, monkeypatch, repo):
    settings = repo / ".claude" / "settings.json"
    settings.parent.mkdir()
    settings.write_text(json.dumps({"permissions": {"allow": ["Write(./**)", "Bash"]}}))
    git(repo, "add", "-A")  # with a committer identity: CI runners have no global one
    git(repo, "commit", "-qm", "settings")
    monkeypatch.setenv("FAKE_CLAUDE_WRITE", WRITE + ";notes.txt=stray")
    monkeypatch.setenv("FAKE_CODEX_PLAN", json.dumps([plan_task()]))
    b = make_orch(CONFIG_B)
    wf = run(b.run_workflow(run(b.plan("Set x to 2", wait=True))["workflow_id"], wait=True))
    assert wf["state"] == "DONE"
    executor, = log(fake_claude)
    assert executor["argv"][executor["argv"].index("--setting-sources") + 1] == ""
    denied = executor["argv"][executor["argv"].index("--disallowedTools") + 1].split(",")
    assert {"Read(~/.codex/auth.json)", "Read(~/.agent-bridge/homes/**)"} <= set(denied)
    assert "Bash" not in tools(executor)
    assert not (repo / "notes.txt").exists()


# @pt.id KIT-SEC-CLAUDE-003-rules-survive-cd
# @pt.item Claude permission rules stay anchored at the project root after a Bash cd
# @pt.condition A Claude executor scoped to src/** has moved its Bash cwd into docs/ (claude 2.1.322 resolves ./ rules against it), then writes src/app.py, docs/src/leak.py, notes.txt and .env
# @pt.expected Every rule names the absolute root (//root/...); the in-scope write lands, the three others are refused and .env keeps its content
# @pt.target ClaudeAdapter.build
# @pt.method integration
# @pt.legacy ./ rules: after the cd the in-scope write was refused (T0001) and docs/src/** became writable
def test_claude_rules_survive_cd(make_orch, fake_codex, fake_claude, monkeypatch, repo):
    monkeypatch.setenv("FAKE_CLAUDE_BASH_CWD", "docs")
    monkeypatch.setenv("FAKE_CLAUDE_WRITE", WRITE + ";docs/src/leak.py=x;notes.txt=stray;.env=X=1")
    monkeypatch.setenv("FAKE_CODEX_PLAN", json.dumps([plan_task()]))
    b = make_orch(CONFIG_B)
    wf = run(b.run_workflow(run(b.plan("Set x to 2", wait=True))["workflow_id"], wait=True))
    assert wf["state"] == "DONE"
    executor, = log(fake_claude)
    root = f"/{repo.resolve()}"
    assert tools(executor)[3:] == [f"Edit({root}/src/**)"]
    denied = executor["argv"][executor["argv"].index("--disallowedTools") + 1].split(",")
    assert {f"Edit({root}/.env)", f"Read({root}/.env)", f"Read({root}/.aok/orchestrator.yaml)"} <= set(denied)
    assert not [r for r in tools(executor) + denied if "(./" in r]
    assert json.loads((fake_claude / "denials.jsonl").read_text()) == [
        "docs/src/leak.py", "notes.txt", ".env"]
    assert not (repo / "docs" / "src").exists() and (repo / ".env").read_text() == "SECRET_TOKEN=abc\n"


# @pt.id KIT-SEC-CLAUDE-004-unscopable-root
# @pt.item A project path Claude rules cannot hold blocks Claude runs instead of loosening them
# @pt.condition The project lives under "my proj" (a space ends a rule in --allowedTools) or "proj[1]" (glob characters would make //root rules match other paths); a task is pinned to the Claude writer
# @pt.expected The task is refused before RUNNING with a reassign hint and stays READY; building a read-only Claude run raises PathError naming the project path
# @pt.target Gate._unscopable, ClaudeAdapter.build
# @pt.method integration
# @pt.legacy ./ rules worked in any path but followed the agent's Bash cwd
@pytest.mark.parametrize("name", ["my proj", "proj[1]"])
def test_claude_unscopable_root(make_orch, fake_codex, fake_claude, repo, tmp_path, name):
    from bridge.security import PathError
    from bridge.service import Bridge

    spaced = tmp_path / name
    shutil.copytree(repo, spaced)
    base = make_orch(CONFIG_B)
    b = Bridge(spaced, base.cfg, base.orch)
    tid = run(b.create_task(spec(agent="claude", verification_commands=[])))["task_id"]
    with pytest.raises(ValueError, match="reassign"):
        run(b.execute_task(tid, wait=True))
    assert b.store.get(tid)["state"] == State.READY and not log(fake_claude)
    with pytest.raises(PathError, match="project path"):
        ClaudeAdapter(b.cfg, spaced).build(
            RunRequest("p", b._account("cl"), "read-only", 60), tmp_path)


# @pt.id KIT-SEC-CLAUDE-002-rule-unsafe-paths
# @pt.item Paths Claude rules cannot hold only block Claude write runs
# @pt.condition allowed_paths ["src/(auth)/**"]: a Codex executor, then a Claude executor with allow_write
# @pt.expected Codex runs the task through verification; a task pinned to Claude is refused before RUNNING with a reassign hint and stays READY with its budget untouched; an unpinned task routes past the Claude writer to Codex
# @pt.target Bridge._start, bridge.security.rule_unsafe
# @pt.method integration
# @pt.legacy validate_pattern rejected these paths at creation for every adapter
def test_rule_unsafe_paths(make_orch, fake_codex, fake_claude, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/(auth)/page.py=x = 1\n")
    task = spec(allowed_paths=["src/(auth)/**"], verification_commands=[])
    codex = make_orch(CONFIG_D)
    tid = run(codex.create_task(task))["task_id"]
    assert run(codex.execute_task(tid, wait=True))["state"] in {State.REVIEW, State.DONE}
    claude = make_orch(CONFIG_B)
    tid = run(claude.create_task({**task, "agent": "claude", "objective": "Again"}))["task_id"]
    with pytest.raises(ValueError, match="reassign"):
        run(claude.execute_task(tid, wait=True))
    row = claude.store.get(tid)
    assert row["state"] == State.READY and row["attempts"] == 0
    assert not log(fake_claude)
    both = make_orch(CONFIG_B.replace("executor: claude", "executor: {agents: [claude, codex]}"))
    tid = run(both.create_task({**task, "objective": "Unpinned"}))["task_id"]
    run(both.execute_task(tid, wait=True))
    assert both.store.get(tid)["agent"] == "codex"  # routing skips the Claude writer
    assert not log(fake_claude)


# @pt.id KIT-PLAN-003-dedup-per-workflow
# @pt.item Planned tasks never reuse another workflow's task
# @pt.condition the same objective is planned twice while the first workflow's task is still open
# @pt.expected the second workflow gets its own task (not a duplicate of W0001's) and lists it
# @pt.target Bridge._insert, Bridge._plan
# @pt.method integration
# @pt.legacy store.create dedup by spec hash across workflows
def test_plan_dedup_per_workflow(make_orch, fake_codex, fake_claude):
    b = make_orch(CONFIG_A)
    first = run(b.plan("Set x to 2", wait=True))
    second = run(b.plan("Set x to 2", wait=True))
    assert first["state"] == second["state"] == "READY"
    one, = (t["task_id"] for t in first["tasks"])
    two, = (t["task_id"] for t in second["tasks"])
    assert one != two and b.store.get(two)["workflow_id"] == second["workflow_id"]
    assert second["detail"]["tasks"] == [two]


# @pt.id KIT-PLAN-004-orphaned-workflows
# @pt.item Workflows left behind by a dead process are recovered on the next start
# @pt.condition one PLANNING and one RUNNING workflow owned by a dead pid, one RUNNING workflow owned by a live other process, and one whose live pid has another start time (reused)
# @pt.expected recover() fails the orphaned plan and parks the orphaned run as WAITING (runnable again); the live owner's workflow is left alone
# @pt.target Bridge.recover, Store.set_workflow, Store.workflows_in
# @pt.method integration
# @pt.legacy none: such workflows stayed PLANNING/RUNNING forever
def test_orphaned_workflows(make_orch, fake_codex, fake_claude):
    import subprocess
    b = make_orch(CONFIG_A)
    dead = subprocess.Popen(["true"])
    dead.wait()
    live = subprocess.Popen(["sleep", "30"])
    try:
        ids = {}
        from bridge.security import process_started
        owners = {"plan": (dead.pid, None), "run": (dead.pid, None),
                  "live": (live.pid, process_started(live.pid)),
                  "reused": (live.pid, "Thu Jan  1 00:00:00 1970")}
        for name, (pid, started) in owners.items():
            ids[name] = b.store.create_workflow(name, "claude",
                                                "PLANNING" if name == "plan" else "RUNNING")["id"]
            b.store.db.execute("UPDATE workflows SET runner_pid=?, runner_started=? WHERE id=?",
                               (pid, started, ids[name]))
        assert set(b.recover()) == {ids["plan"], ids["run"], ids["reused"]}
        assert b.store.workflow(ids["plan"])["state"] == "FAILED"
        assert b.store.workflow(ids["run"])["state"] == "WAITING"
        assert b.store.workflow(ids["live"])["state"] == "RUNNING"
        assert run(b.run_workflow(ids["run"], wait=True))["state"] != "RUNNING"  # runnable again
    finally:
        live.kill()
        live.wait()


# @pt.id KIT-FLOW-C-two-executors
# @pt.item Config C: two Codex executor accounts
# @pt.condition The first executor's account is busy with another task
# @pt.expected The task routes to the second executor and its account home
# @pt.target Bridge._route, Bridge._pick, Store.transition
# @pt.method integration
# @pt.legacy none
def test_config_c_busy(make_orch, fake_codex, fake_claude, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_WRITE", WRITE)
    b = make_orch(CONFIG_C)
    # codex1's account is busy in another bridge (one active task per worktree, audit REL-07).
    from bridge.accounts import AccountLock
    held = AccountLock(b._account("cx1"), str(fake_codex / "locks"))
    held.acquire()
    try:
        wid = run(b.plan("Set x to 2", wait=True))["workflow_id"]
        wf = run(b.run_workflow(wid, wait=True))
    finally:
        held.release()
    task = wf["tasks"][0]
    assert wf["state"] == "DONE" and task["agent"] == "codex2" and task["account"] == "cx2"
    routed, = events(b, task["task_id"], "agent_routed")
    assert routed["detail"] == {"role": "executor", "agent": "codex2", "account": "cx2"}
    assert calls(fake_codex)[-1]["codex_home"].endswith("/cx2")


# @pt.id KIT-FLOW-C-quota
# @pt.item Config C: quota fallback between executor accounts
# @pt.condition The first account hits its quota, with fallback enabled and disabled
# @pt.expected Enabled: the driver resumes on codex2 and finishes; disabled: the workflow waits
# @pt.target Bridge._quota_fallback, Bridge._drive, Bridge._rebind
# @pt.method integration
# @pt.legacy auto_switch (0.1.x)
@pytest.mark.parametrize("enabled", [True, False])
def test_config_c_quota(make_orch, fake_codex, fake_claude, monkeypatch, enabled):
    monkeypatch.setenv("FAKE_CODEX_WRITE", WRITE)
    monkeypatch.setenv("FAKE_CODEX_SCENARIO", "quota,ok")
    config = CONFIG_C + f"routing: {{quota_fallback: {{enabled: {str(enabled).lower()}}}}}\n"
    b = make_orch(config)
    wid = run(b.plan("Set x to 2", wait=True))["workflow_id"]
    wf = run(b.run_workflow(wid, wait=True))
    task = wf["tasks"][0]
    assert b.store.account_state("cx1")["state"] == "quota"
    if not enabled:
        assert wf["state"] == "WAITING" and task["state"] == "PAUSED"
        assert len(calls(fake_codex)) == 1
        return
    assert wf["state"] == "DONE" and task["agent"] == "codex2"
    moved, = events(b, task["task_id"], "account_auto_switched")
    assert moved["actor"] == Actor.BRIDGE and moved["detail"] == {
        "from": "codex1", "to": "codex2", "from_account": "cx1", "to_account": "cx2",
        "reason": "quota", "remaining_pct": 0, "to_remaining_pct": None}


# @pt.id KIT-ROUTE-004-default
# @pt.item Role default agent
# @pt.condition Config C with executor default codex2 listed after codex1; codex2's account hits its quota with fallback enabled
# @pt.expected The task starts on codex2, then the fallback moves it to codex1, the remaining agent in list order
# @pt.target RoleConfig._default_first, Bridge._route, Bridge._quota_fallback
# @pt.method integration
# @pt.legacy default_account (0.1.x)
def test_role_default(make_orch, fake_codex, fake_claude, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_WRITE", WRITE)
    monkeypatch.setenv("FAKE_CODEX_SCENARIO", "quota,ok")
    config = CONFIG_C.replace("executor: {agents: [codex1, codex2]}",
                              "executor: {agents: [codex1, codex2], default: codex2}")
    b = make_orch(config + "routing: {quota_fallback: {enabled: true}}\n")
    assert b.orch.role("executor").agents == ["codex2", "codex1"]
    wid = run(b.plan("Set x to 2", wait=True))["workflow_id"]
    wf = run(b.run_workflow(wid, wait=True))
    task = wf["tasks"][0]
    routed, = events(b, task["task_id"], "agent_routed")
    assert routed["detail"]["agent"] == "codex2"
    assert wf["state"] == "DONE" and task["agent"] == "codex1"
    assert b.store.account_state("cx2")["state"] == "quota"


# @pt.id KIT-FLOW-D-single-agent
# @pt.item Config D: single-agent workflow
# @pt.condition One Codex agent is planner, executor and reviewer
# @pt.expected Three Codex runs (plan, execute, review); plan and review are read-only
# @pt.target Bridge.plan, Bridge.run_workflow
# @pt.method integration
# @pt.legacy none
def test_config_d(make_orch, fake_codex, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_WRITE", WRITE)
    b = make_orch(CONFIG_D)
    wid = run(b.plan("Set x to 2", wait=True))["workflow_id"]
    assert run(b.run_workflow(wid, wait=True))["state"] == "DONE"
    sandboxes = [sandbox_of(c["argv"]) for c in calls(fake_codex)]
    assert sandboxes == ["read-only", "workspace-write", "read-only"]


# @pt.id KIT-FLOW-E-gates-only
# @pt.item Config E: no LLM reviewer
# @pt.condition Passing checks, failing checks, and a high-risk task
# @pt.expected Bridge approves only verified work; failures rework; high risk waits for a human
# @pt.target Bridge._review_stage, Bridge._apply_review
# @pt.method integration
# @pt.legacy none
def test_config_e(make_orch, fake_codex, monkeypatch):
    b = make_orch(CONFIG_E)
    failing = run(b.create_task(spec(objective="Fails")))["task_id"]
    assert run(b.execute_task(failing, wait=True))["state"] == "REWORK"
    assert not events(b, failing, "review")
    monkeypatch.setenv("FAKE_CODEX_WRITE", WRITE)
    assert run(b.resume_task(failing, wait=True))["state"] == "DONE"
    review, = events(b, failing, "review")
    assert review["actor"] == Actor.BRIDGE and review["detail"]["reviewer"] == "bridge"
    risky = run(b.create_task(spec(risk_level="high")))["task_id"]
    out = run(b.execute_task(risky, wait=True))
    assert out["state"] == "APPROVED" and out["needs_human_approval"]
    with pytest.raises(ValueError, match="no plan stage"):
        run(b.plan("x"))


# @pt.id KIT-ROUTE-001-pinning
# @pt.item Explicit selection and the explicit strategy
# @pt.condition Agent, account, mismatched, unknown and read-only selections; strategy explicit
# @pt.expected Valid pins bind agent and account; invalid ones are refused with the reason
# @pt.target Bridge._bind
# @pt.method integration
# @pt.legacy none
def test_pinning(make_orch, fake_codex):
    b = make_orch(CONFIG_C)
    by_account = run(b.create_task(spec(account="cx2", objective="by account")))
    assert (by_account["agent"], by_account["account"]) == ("codex2", "cx2")
    by_agent = run(b.create_task(spec(agent="codex1", objective="by agent")))
    assert (by_agent["agent"], by_agent["account"]) == ("codex1", "cx1")
    unpinned = run(b.create_task(spec(objective="unpinned")))
    assert unpinned["agent"] is None and unpinned["account"] is None
    for over, message in (({"agent": "codex1", "account": "cx2"}, "uses account cx1"),
                          ({"agent": "ghost"}, "unknown agent"),
                          ({"agent": "claude"}, "cannot execute"),
                          ({"account": "nope"}, "unknown account"),
                          ({"account": "cl"}, "no executor agent uses account cl")):
        with pytest.raises(ValueError, match=message):
            run(b.create_task(spec(objective=str(over), **over)))
    explicit = make_orch(CONFIG_C.replace("{agents: [codex1, codex2]}",
                                          "{agents: [codex1, codex2], strategy: explicit}"))
    with pytest.raises(ValueError, match="strategy explicit"):
        run(explicit.create_task(spec(objective="needs agent")))


# @pt.id KIT-ROUTE-002-affinity
# @pt.item Routed tasks keep their agent and session
# @pt.condition An unpinned task is routed, reworked by the client, then resumed
# @pt.expected The resume continues the same session on the same account
# @pt.target Bridge._route, Bridge.resume_task
# @pt.method integration
# @pt.legacy none
def test_affinity(make_orch, fake_codex):
    b = make_orch(CONFIG_C.replace("reviewer: claude", "reviewer: me")
                  .replace("  claude: {adapter: claude-cli, account: cl}",
                           "  claude: {adapter: claude-cli, account: cl}\n"
                           "  me: {adapter: client}"))
    task = run(b.create_task(spec(verification_commands=[])))["task_id"]
    first = run(b.execute_task(task, wait=True))
    assert first["state"] == "REVIEW" and first["agent"] == "codex1"
    run(b.review_task(task, "rework", "Again"))
    second = run(b.resume_task(task, wait=True))
    assert second["agent"] == "codex1" and second["session_id"] == first["session_id"]
    assert calls(fake_codex)[-1]["argv"][:2] == ["exec", "resume"]
    assert len(events(b, task, "agent_routed")) == 1


# @pt.id KIT-ROUTE-003-no-eligible
# @pt.item Routing with every executor unavailable
# @pt.condition Both executor accounts are marked auth-failed
# @pt.expected Execution is refused with a per-agent reason; nothing runs
# @pt.target Bridge._pick
# @pt.method integration
# @pt.legacy none
def test_no_eligible(make_orch, fake_codex):
    b = make_orch(CONFIG_C)
    for name in ("cx1", "cx2"):
        b.store.set_account_state(name, "auth", "401", actor=Actor.BRIDGE)
    task = run(b.create_task(spec()))["task_id"]
    with pytest.raises(ValueError, match="codex1: account cx1 auth; codex2: account cx2 auth"):
        run(b.execute_task(task, wait=True))
    assert not calls(fake_codex)


# @pt.id KIT-REVIEW-001-bounded-rework
# @pt.item Reviewer agent keeps asking for rework
# @pt.condition max_rework 1 and a Claude reviewer that always answers rework
# @pt.expected Two executor runs, then BLOCKED; the workflow ends INCOMPLETE
# @pt.target Bridge._drive, Bridge._start
# @pt.method integration
# @pt.legacy none
def test_bounded_rework(make_orch, fake_codex, fake_claude, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_WRITE", WRITE)
    monkeypatch.setenv("FAKE_CLAUDE_DECISION", "rework:src/app.py still wrong")
    b = make_orch(CONFIG_A.replace("[plan, execute, test, review]}",
                                   "[plan, execute, test, review], max_rework: 1}"))
    wid = run(b.plan("Set x to 2", wait=True))["workflow_id"]
    wf = run(b.run_workflow(wid, wait=True))
    assert wf["state"] == "INCOMPLETE" and wf["tasks"][0]["state"] == "BLOCKED"
    assert len(calls(fake_codex)) == 2
    assert "src/app.py still wrong" in calls(fake_codex)[-1]["prompt"]


# @pt.id KIT-FLOW-unreachable-dependencies
# @pt.item Cancelled or blocked dependencies make remaining workflow tasks unreachable
# @pt.condition A two- or three-task chain has a CANCELLED or BLOCKED root
# @pt.expected INCOMPLETE names each unreachable task and its blocking dependency; dependents stay BACKLOG
# @pt.target Bridge._drive
# @pt.method integration
# @pt.legacy WAITING with no actionable waiting detail
@pytest.mark.parametrize("length", [2, 3])
@pytest.mark.parametrize("root_state", [State.CANCELLED, State.BLOCKED])
def test_unreachable_dependencies(make_orch, fake_codex, fake_claude, monkeypatch,
                                  length, root_state):
    monkeypatch.setenv("FAKE_CODEX_WRITE", WRITE)
    monkeypatch.setenv("FAKE_CLAUDE_PLAN", json.dumps([
        plan_task(objective=f"Task {i}", depends_on=[i - 1] if i else [])
        for i in range(length)
    ]))
    monkeypatch.setenv("FAKE_CLAUDE_DECISION", "rework:Try again")
    b = make_orch(CONFIG_A.replace("[plan, execute, test, review]}",
                                   "[plan, execute, test, review], max_rework: 1}"))
    planned = run(b.plan("Set x to 2", wait=True))
    task_ids = [t["task_id"] for t in planned["tasks"]]
    if root_state == State.CANCELLED:
        run(b.cancel_task(task_ids[0], "Cancel prerequisite"))
    wf = run(b.run_workflow(planned["workflow_id"], wait=True))
    assert wf["state"] == "INCOMPLETE"
    assert wf["detail"]["unreachable"] == {
        task_ids[i]: task_ids[i - 1] for i in range(1, length)
    }
    assert b.store.get(task_ids[0])["state"] == root_state
    assert all(b.store.get(tid)["state"] == State.BACKLOG for tid in task_ids[1:])


# @pt.id KIT-REVIEW-002-reviewer-failure
# @pt.item Reviewer agent crash
# @pt.condition The Claude reviewer run crashes after a verified execution
# @pt.expected The task stays in REVIEW, the workflow waits, the client override closes it
# @pt.target Bridge._review_stage, Bridge.review_task
# @pt.method integration
# @pt.legacy none
def test_reviewer_failure(make_orch, fake_codex, fake_claude, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_WRITE", WRITE)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "ok,crash")
    b = make_orch(CONFIG_A)
    wid = run(b.plan("Set x to 2", wait=True))["workflow_id"]
    wf = run(b.run_workflow(wid, wait=True))
    task = wf["tasks"][0]["task_id"]
    assert wf["state"] == "WAITING" and wf["tasks"][0]["state"] == "REVIEW"
    assert events(b, task, "agent_review_failed")[0]["detail"]["agent"] == "claude"
    assert run(b.review_task(task, "approve", "Verified the diff myself"))["state"] == "DONE"


# @pt.id KIT-REVIEW-004-status-waits
# @pt.item Status long-poll covers the reviewer agent
# @pt.condition A task starts in the background with a Claude reviewer configured
# @pt.expected task_status(wait_s) returns only after the reviewer decided; review_pending is false
# @pt.target Bridge.task_status, Bridge._summary
# @pt.method integration
# @pt.legacy none
def test_status_waits_for_reviewer(make_orch, fake_codex, fake_claude, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_WRITE", WRITE)
    b = make_orch(CONFIG_A)

    async def flow():
        task = (await b.create_task(spec()))["task_id"]
        await b.execute_task(task)
        return await b.task_status(task, wait_s=30)

    out = run(flow())
    assert out["state"] == "DONE" and out["review_pending"] is False


# @pt.id KIT-REVIEW-003-claude-quota
# @pt.item Claude executor hits its usage limit
# @pt.condition Config B executor run returns a 429 usage-limit result
# @pt.expected PAUSED with QUOTA, account marked quota, budget not consumed, limits stored
# @pt.target ClaudeAdapter.handle, Bridge._record_account
# @pt.method integration
# @pt.legacy none
def test_claude_quota(make_orch, fake_codex, fake_claude, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "quota")
    monkeypatch.setenv("FAKE_CLAUDE_UTIL", "1.0")
    b = make_orch(CONFIG_B)
    task = run(b.create_task(spec()))["task_id"]
    out = run(b.execute_task(task, wait=True))
    assert out["state"] == "PAUSED" and out["failure"].startswith("QUOTA")
    assert out["attempts"] == 0 and b.store.account_state("cl")["state"] == "quota"
    assert b._account_quota("cl")["remaining_pct"] == 0.0


# @pt.id KIT-PLAN-001-errors
# @pt.item Planner refusals and invalid plans
# @pt.condition Client planner; plans with a forward dependency or a protected path
# @pt.expected Client planner refused; invalid plans end FAILED without creating tasks
# @pt.target Bridge.plan, Bridge._plan
# @pt.method integration
# @pt.legacy none
@pytest.mark.parametrize("bad,message", [
    (plan_task(depends_on=[0]), "depends_on"),
    (plan_task(allowed_paths=[".env"]), "protected"),
])
def test_plan_errors(make_orch, fake_claude, monkeypatch, bad, message):
    monkeypatch.setenv("FAKE_CLAUDE_PLAN", json.dumps([bad]))
    b = make_orch(CONFIG_A)
    wf = run(b.plan("x", wait=True))
    assert wf["state"] == "FAILED" and message in wf["detail"]["error"]
    assert wf["tasks"] == [] and b.store.list() == []


# @pt.id KIT-PLAN-002-client-planner
# @pt.item Legacy setup has no planner agent
# @pt.condition plan is called on a bridge without orchestrator.yaml
# @pt.expected Refused: the legacy workflow has no plan stage
# @pt.target Bridge.plan
# @pt.method integration
# @pt.legacy .ai/config.json (0.1.x)
def test_client_planner(make_bridge, make_orch):
    with pytest.raises(ValueError, match="no plan stage"):
        run(make_bridge().plan("x"))
    client = make_orch(CONFIG_E.replace("roles: {executor: codex}",
                                        "roles: {executor: codex, planner: me}")
                       .replace("  codex: {adapter: codex-cli, account: cx1}",
                                "  codex: {adapter: codex-cli, account: cx1}\n"
                                "  me: {adapter: client}")
                       .replace("[execute, test]", "[plan, execute, test]"))
    with pytest.raises(ValueError, match="planner is the MCP client"):
        run(client.plan("x"))


# @pt.id KIT-SURF-001-agents-health
# @pt.item Agent listing and health per adapter
# @pt.condition Config A with both fake CLIs installed
# @pt.expected Agents show roles and availability; health lists both adapters and is ok
# @pt.target Bridge.list_agents, Bridge.health
# @pt.method integration
# @pt.legacy none
def test_agents_health(make_orch, fake_claude, monkeypatch):
    monkeypatch.setattr("bridge.service.describe_sandbox", lambda mode: "landlock ABI 5: writes confined")
    b = make_orch(CONFIG_A)
    agents = {a["agent"]: a for a in b.list_agents()["agents"]}
    assert agents["claude"]["roles"] == ["planner", "reviewer"] and not agents["claude"]["write"]
    assert agents["codex"]["write"] and agents["codex"]["available"]
    h = run(b.health())
    assert set(h["adapters"]) == {"claude-cli", "codex-cli"} and h["ok"]
    assert h["quota"] == {"cx1": "UNKNOWN", "cx2": "UNKNOWN", "cl": "UNKNOWN"}


# @pt.id KIT-SURF-003-agent-logged-out
# @pt.item An agent on a logged-out account is not shown as available
# @pt.condition Config A; cx1's login is removed, then a listing's logins are passed in
# @pt.expected codex shows "account cx1 logged out"; given logins win over the probe; routing
#   state is untouched
# @pt.target Bridge.list_agents
# @pt.method integration
# @pt.legacy none
def test_agent_logged_out(make_orch, fake_claude):
    b = make_orch(CONFIG_A)
    (Path(b.orch.accounts["cx1"].home) / "auth.json").unlink()
    codex = next(a for a in b.list_agents()["agents"] if a["agent"] == "codex")
    assert not codex["available"] and codex["unavailable_reason"] == "account cx1 logged out"
    codex = next(a for a in b.list_agents({"cx1": True})["agents"] if a["agent"] == "codex")
    assert codex["available"]
    assert b._unavailable("codex", "write") is None


# @pt.id KIT-STATE-010-schema-upgrade
# @pt.item Databases from 0.1.x gain the new columns
# @pt.condition A tasks table without agent and workflow_id columns is reopened
# @pt.expected The columns are added and existing rows keep their account
# @pt.target Store.__init__
# @pt.method integration
# @pt.legacy bridge.db schema (0.1.x)
def test_schema_upgrade(tmp_path):
    path = tmp_path / "bridge.db"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, spec TEXT NOT NULL, account TEXT, "
               "spec_hash TEXT NOT NULL, state TEXT NOT NULL, attempts INTEGER NOT NULL "
               "DEFAULT 0, session_id TEXT, runner_pid INTEGER, codex_pid INTEGER, failure TEXT,"
               " needs_human INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, "
               "updated_at REAL NOT NULL)")
    db.execute("INSERT INTO tasks(id, spec, account, spec_hash, state, created_at, updated_at) "
               "VALUES ('T0001', ?, 'a', 'h', 'REVIEW', 0, 0)", (json.dumps(spec()),))
    db.commit()
    db.close()
    row = Store(path).get("T0001")
    assert row["account"] == "a" and row["agent"] is None and row["workflow_id"] is None


# @pt.id KIT-AUDIT-FUN-03
# @pt.item execute refuses a task that is not READY before routing it
# @pt.condition an unpinned task is cancelled, then executed
# @pt.expected TransitionError naming the state; no agent or account written and no agent_routed event
# @pt.target bridge.service.Bridge.execute_task
# @pt.method integration
# @pt.legacy audit FUN-03: a terminal task was routed (agent, account and event written) before the state check
def test_execute_terminal_task_is_not_routed(make_orch, fake_codex, fake_claude):
    from bridge.models import TransitionError
    b = make_orch(CONFIG_A)
    tid = run(b.create_task(spec()))["task_id"]
    run(b.cancel_task(tid, "not needed"))
    with pytest.raises(TransitionError, match="CANCELLED; execute needs READY"):
        run(b.execute_task(tid))
    row = b.store.get(tid)
    assert (row["agent"], row["account"]) == (None, None)
    assert events(b, tid, "agent_routed") == []
