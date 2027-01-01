"""Human views of health / agents / list: a table in a terminal, the same JSON otherwise."""

import io
import json

import pytest
from rich.console import Console

from bridge import cli
from bridge.render import accounts_view, ago
from bridge.config import BridgeConfig
from bridge.service import Bridge
from tests.conftest import git, run, spec


# @pt.id T0024-help
# @pt.item Web command help
# @pt.condition web --help
# @pt.expected Exit 0 with port and open options
# @pt.target bridge.cli.main
# @pt.method integration
# @pt.legacy none
def test_web_help(capsys):
    with pytest.raises(SystemExit) as exited:
        cli.main(["web", "--help"])
    assert exited.value.code == 0
    out = capsys.readouterr().out
    assert "--port" in out and "--open" in out


# @pt.id T0024-agent-guard
# @pt.item Web refuses nested agent invocation
# @pt.condition AGENT_BRIDGE_AGENT=1
# @pt.expected Exit 2 with refused message before serving
# @pt.target bridge.cli.main
# @pt.method integration
# @pt.legacy none
def test_web_refused_inside_agent(monkeypatch, capsys):
    monkeypatch.setenv("AGENT_BRIDGE_AGENT", "1")
    with pytest.raises(SystemExit) as exited:
        cli.main(["web"])
    assert exited.value.code == 2
    assert "refused" in capsys.readouterr().err


@pytest.fixture
def project(make_bridge, repo, monkeypatch, capsys):
    monkeypatch.setenv("BRIDGE_PROJECT_ROOT", str(repo))
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n")
    # This fixture tests the presentation of a verified state, not sandbox confinement.
    # In a restricted local test host without a backend, explicitly opt out only here.
    from bridge import sandbox
    b = make_bridge(verify_sandbox=None if sandbox.backend() else "none")
    task = run(b.create_task(spec()))["task_id"]
    run(b.execute_task(task, wait=True))  # verified: waits in REVIEW for the client
    capsys.readouterr()
    return task


def _out(capsys, *argv, tty=True, monkeypatch=None):
    monkeypatch.setattr(cli.sys.stdout, "isatty", lambda: tty)
    cli.main(list(argv))
    return capsys.readouterr().out


# @pt.id KIT-CLI-VIEW-001-tables
# @pt.item health, agents and list read as tables in a terminal
# @pt.condition one task waiting in REVIEW; stdout is a terminal, then a pipe, then --json
# @pt.expected the terminal gets tables (no JSON) with the next command for the waiting task and the project the tasks belong to; a pipe and --json get exactly the data the MCP tools return
# @pt.target bridge.cli.main, bridge.render.health_view, bridge.render.agents_view, bridge.render.tasks_view
# @pt.method integration
# @pt.legacy none
def test_views(project, repo, capsys, monkeypatch):
    monkeypatch.setattr("bridge.service.describe_sandbox", lambda mode: "landlock ABI 5: writes confined")
    listing = _out(capsys, "list", monkeypatch=monkeypatch)
    assert "{" not in listing and project in listing and "REVIEW" in listing
    assert f"project {repo.name}" in listing
    assert "● needs you:" in listing and f"aok result {project}" in listing
    agents = _out(capsys, "agents", monkeypatch=monkeypatch)
    assert "executor" in agents and "available" in agents and "{" not in agents
    health = _out(capsys, "health", monkeypatch=monkeypatch)
    assert " OK " in health and "Adapters" in health and "REVIEW 1" in health

    piped = json.loads(_out(capsys, "list", tty=False, monkeypatch=monkeypatch))
    assert piped[0]["task_id"] == project
    forced = json.loads(_out(capsys, "agents", "--json", monkeypatch=monkeypatch))
    assert {a["agent"] for a in forced["agents"]} >= {"default"}


# @pt.id KIT-CLI-VIEW-002-health-exit
# @pt.item health fails loudly when the bridge cannot run
# @pt.condition the codex CLI is not on PATH
# @pt.expected exit code 1 in a terminal and through a pipe; the terminal view says NOT OK and how to fix it
# @pt.target bridge.cli.main, bridge.render.health_view
# @pt.method integration
# @pt.legacy none
def test_health_exit(project, capsys, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    with pytest.raises(SystemExit) as failed:
        _out(capsys, "health", monkeypatch=monkeypatch)
    assert failed.value.code == 1
    out = capsys.readouterr().out
    assert "NOT OK" in out and "To fix:" in out and "not installed" in out
    with pytest.raises(SystemExit) as piped:
        _out(capsys, "health", tty=False, monkeypatch=monkeypatch)
    assert piped.value.code == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False


LISTING = {
    "accounts": [{"name": "work", "provider": "openai", "source": "registry", "logged_in": True,
                  "state": "available", "home": "/h/work",
                  "quota": {"primary": {"used_percent": 22}, "secondary": {"used_percent": 13}}}],
    "codex_switch": {"homes": [{"name": "tv", "codex_home": "/c/tv", "logged_in": True,
                                "configured": False}], "profiles": [{"name": "old"}]},
    "claude_switch": {"profiles": [{"name": "me"}]},
    "unconfigured": [{"provider": "google", "binary": "/bin/agy",
                      "hint": "aok account-add <name> --provider google"}],
}


def _text(renderable, width):
    # height too: with TERM=dumb Rich ignores a width given alone
    console = Console(width=width, height=25, record=True, file=io.StringIO())
    console.print(renderable)
    return console.export_text()


# @pt.id KIT-CLI-VIEW-004-accounts-compact
# @pt.item account-list shows usable accounts, compactly on a narrow terminal
# @pt.condition one registry account plus a home not added, two switch profiles and a bare CLI
# @pt.expected by default only the account is listed, with a count of the hidden rows and the add hints; a narrow terminal drops Source and Home and shortens the quota; --all lists every row
# @pt.target bridge.render.accounts_view, bridge.cli.main
# @pt.method unit
# @pt.legacy none
def test_accounts_compact():
    narrow = _text(accounts_view(LISTING, width=80), 80)
    assert "work" in narrow and "5h 78% · wk 87%" in narrow
    assert "Home" not in narrow and "Source" not in narrow and "/h/work" not in narrow
    assert "old" not in narrow and "4 more not usable here" in narrow
    assert "--provider google" in narrow and "--home /c/tv" in narrow
    assert "\n\n\n" not in narrow  # no blank line between the hints and the note
    wide = _text(accounts_view(LISTING, width=160, show_all=True), 160)
    assert all(s in wide for s in ("Home", "/h/work", "old", "me", "not added", "no account"))
    assert "5h 78% left" in wide and "more not usable" not in wide


def _table_lines(text):
    # Match the actual task table header, rule and rows, not decoration or
    # command hints. Keep the width assertion meaningful after flattening.
    lines = text.splitlines()
    starts = [i for i, ln in enumerate(lines) if all(word in ln for word in ("Task", "State", "Objective"))]
    out = []
    for start in starts:
        out.append(lines[start])
        for ln in lines[start + 1:]:
            if not ln.strip():
                break
            out.append(ln)
    assert any("T0001" in ln for ln in out)
    assert not any(ch in ln for ln in out for ch in "┏┃┡│└")
    return out


def _task(tid, state, agent="codex"):
    return {"task_id": tid, "state": state, "agent": agent, "attempts": 1, "max_attempts": 3,
            "updated_at": 0, "objective": "Make the very long objective line fit " * 4,
            "failure": None, "review_pending": False, "needs_human_approval": False}


# @pt.id KIT-CLI-VIEW-006-tables-compact
# @pt.item list, tasks, health and agents drop secondary columns on a narrow terminal
# @pt.condition sample tasks, projects, health and agents data rendered at width 60 and at 160
# @pt.expected narrow output keeps the attention mark, Task, State and Objective, drops Agent, Tries, Updated, Adapter Path and the wide agent columns, and no line exceeds 60 columns; wide output keeps every column
# @pt.target bridge.render.tasks_view, bridge.render.projects_view, bridge.render.health_view, bridge.render.agents_view
# @pt.method unit
# @pt.legacy none
def test_tables_compact():
    from bridge.render import agents_view, health_view, projects_view, tasks_view
    tasks = [_task("T0001", "REVIEW"), _task("T0002", "RUNNING"), _task("T0003", "DONE")]
    narrow = _text(tasks_view(tasks, now=100, project="/some/project", width=60), 60)
    assert _table_lines(narrow) and all(len(line) <= 60 for line in _table_lines(narrow))
    assert all(s in narrow for s in ("Task", "State", "Objective", "T0001", "REVIEW", "●"))
    assert not any(s in narrow for s in ("Agent", "Tries", "Updated", "codex"))
    wide = _text(tasks_view(tasks, now=100, width=160), 160)
    assert all(s in wide for s in ("Agent", "Tries", "Updated", "codex", "1/3"))

    data = {"projects": [{"project": "p", "root": "/r", "counts": {"REVIEW": 1},
                          "tasks": tasks[:1]}]}
    narrow = _text(projects_view(data, now=100, width=60), 60)
    assert _table_lines(narrow) and all(len(line) <= 60 for line in _table_lines(narrow))
    assert "Task" in narrow and "Objective" in narrow and "●" in narrow
    assert "Agent" not in narrow and "Updated" not in narrow
    wide = _text(projects_view(data, now=100, width=160), 160)
    assert "Agent" in wide and "Updated" in wide

    health = {"ok": True, "project_root": "/r", "sandbox": "on",
              "orchestrator": {"source": "default", "stages": ["a"]},
              "adapters": {"codex": {"path": "/usr/local/bin/codex", "version": "1.2"}},
              "quota": {}, "task_counts": {}, "active_tasks": []}
    assert "Path" not in _text(health_view(health, width=60), 60)
    assert "/usr/local/bin/codex" in _text(health_view(health, width=160), 160)

    agents = {"source": "default", "stages": ["a"], "roles": {},
              "quota_fallback": {"enabled": False},
              "agents": [{"agent": "codex", "adapter": "codex", "account": "work",
                          "model": "m", "roles": ["executor"], "read": True, "write": True,
                          "allow_bash": False, "available": True, "unavailable_reason": None}]}
    narrow = _text(agents_view(agents, width=60), 60)
    assert "Adapter" not in narrow and "Model" not in narrow and "Status" in narrow
    assert "Adapter" in _text(agents_view(agents, width=160), 160)


# @pt.id KIT-CLI-VIEW-003-ago
# @pt.item Relative times in the task list
# @pt.condition timestamps seconds, minutes, hours and days old, or missing
# @pt.expected compact "Ns/Nm/Nh/Nd ago" and "-" for none
# @pt.target bridge.render.ago
# @pt.method unit
# @pt.legacy none
def test_ago():
    assert [ago(1000 - d, 1000) for d in (5, 120, 7200, 172800)] == \
        ["5s ago", "2m ago", "2h ago", "2d ago"]
    assert ago(None) == "-"


# @pt.id KIT-CLI-VIEW-005-tasks-across-projects
# @pt.item aok tasks lists the tasks of every project the bridge has run in
# @pt.condition two git repos, one with a linked worktree; each opens a Bridge and creates tasks; `tasks` runs from one of them, then with --state and --limit
# @pt.expected every project and worktree with tasks appears with its own counts and newest tasks first; the worktree keeps its tasks apart from its main checkout; --state filters the rows but keeps the counts; a terminal gets a table, a pipe gets JSON
# @pt.target bridge.cli.main, bridge.service.project_tasks, bridge.state.overview, bridge.accounts.remember_project, bridge.render.projects_view
# @pt.method integration
# @pt.legacy none
def test_tasks_across_projects(repo, fake_codex, tmp_path, capsys, monkeypatch):
    other = tmp_path / "other"
    (other / "src").mkdir(parents=True)
    (other / "src" / "app.py").write_text("x = 1\n")
    git(other, "init", "-q")
    git(other, "add", "-A")
    git(other, "commit", "-qm", "init")
    tree = tmp_path / "proj-feature"
    git(repo, "worktree", "add", "-q", str(tree))

    cfg = BridgeConfig(retry_backoff_s=0, lock_dir=str(fake_codex / "locks"))
    made = {}
    for root, n in ((repo, 2), (other.resolve(), 1), (tree.resolve(), 1)):
        b = Bridge(root, cfg)
        made[root.name] = [run(b.create_task(spec(objective=f"{root.name} task {i}")))["task_id"]
                           for i in range(n)]
    run(Bridge(repo, cfg).cancel_task(made["proj"][0], "dropped"))
    # Inside a project: the suite's tmp dirs sit in this repo, whose real tasks must not leak in.
    monkeypatch.chdir(other)

    data = json.loads(_out(capsys, "tasks", tty=False, monkeypatch=monkeypatch))
    by_name = {p["project"]: p for p in data["projects"]}
    assert set(by_name) == {"proj", "other", "proj-feature"}
    assert by_name["proj"]["counts"] == {"READY": 1, "CANCELLED": 1}
    # The cancel touched T0001 last, so it comes first.
    assert [t["task_id"] for t in by_name["proj"]["tasks"]] == made["proj"]
    assert by_name["proj-feature"]["tasks"][0]["objective"] == "proj-feature task 0"

    ready = json.loads(_out(capsys, "tasks", "--state", "READY", "--limit", "5", tty=False,
                            monkeypatch=monkeypatch))
    proj = next(p for p in ready["projects"] if p["project"] == "proj")
    assert [t["state"] for t in proj["tasks"]] == ["READY"] and proj["counts"]["CANCELLED"] == 1

    table = _out(capsys, "tasks", monkeypatch=monkeypatch)
    assert "{" not in table and "proj-feature" in table and "other task 0" in table
