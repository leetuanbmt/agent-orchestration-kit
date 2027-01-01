"""E2E: the web dashboard as a person opens it, through a real browser (Playwright) and HTTP."""

from __future__ import annotations

import http.client
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from bridge.progress import project_id
from tests.qa.conftest import BIN, Sandbox

DRIVER = Path(__file__).parent / "web" / "dashboard.cjs"


def _browsers_path() -> str:
    """Where Playwright keeps its browsers for the real user. Read at import, before the tests
    swap HOME for a throwaway one (Playwright would then look in that empty home)."""
    if os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        return os.environ["PLAYWRIGHT_BROWSERS_PATH"]
    home = Path.home()
    if sys.platform == "darwin":
        return str(home / "Library" / "Caches" / "ms-playwright")
    if sys.platform == "win32":
        return str(Path(os.environ.get("LOCALAPPDATA", home)) / "ms-playwright")
    return str(Path(os.environ.get("XDG_CACHE_HOME", home / ".cache")) / "ms-playwright")


BROWSERS = _browsers_path()
XSS = '<img src=x onerror="window.__xss=1">'


def _playwright() -> bool:
    if not shutil.which("node"):
        return False
    probe = subprocess.run(["node", "-e", "require('playwright')"], capture_output=True)
    return probe.returncode == 0


needs_browser = pytest.mark.skipif(not _playwright(), reason="node with playwright not installed")


def _axe_core() -> bool:
    if not shutil.which("node"):
        return False
    probe = subprocess.run(["node", "-e", "require.resolve('axe-core')"], capture_output=True)
    return probe.returncode == 0


@dataclass
class Dashboard:
    box: Sandbox
    proc: subprocess.Popen
    url: str
    base: str
    port: int
    launch_code: str
    pid: str
    tasks: dict[str, str]

    cookie: str | None = None

    def request(self, method: str, path: str, cookie: str | None = "", host: str | None = None
                ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Host": host or f"127.0.0.1:{self.port}"}
        if cookie == "":
            if self.cookie is None:
                status, exchange_headers, _ = self.request("GET", "/?code=" + self.launch_code, cookie=None)
                assert status == 303
                self.cookie = exchange_headers["set-cookie"].split(";")[0]
            cookie = self.cookie
        if cookie is not None:
            headers["Cookie"] = cookie
        conn.request(method, path, headers=headers)
        res = conn.getresponse()
        try:
            return res.status, {k.lower(): v for k, v in res.getheaders()}, res.read()
        finally:
            conn.close()

    def browser(self, scenario: str, **extra: Any) -> dict[str, Any]:
        shots = self.box.base / "shots"
        shots.mkdir(exist_ok=True)
        config = {"url": self.url, "base": self.base, "cookie": self.cookie, "scenario": scenario, "root": str(self.box.root),
                  "cli": str(BIN / "aok"), "env": self.box.env, "shots": str(shots),
                  "tasks": self.tasks, "pid": self.pid, "total": len(self.tasks),
                  "serverPid": self.proc.pid, "newSpec": str(self.box.spec("Created while watching")),
                  **extra}
        path = self.box.base / f"web-{scenario}.json"
        path.write_text(json.dumps(config))
        out = subprocess.run(["node", str(DRIVER), str(path)], capture_output=True, text=True,
                             timeout=120,
                             env={**self.box.env, "PLAYWRIGHT_BROWSERS_PATH": BROWSERS})
        lines = [line for line in out.stdout.splitlines() if line.startswith("{")]
        assert lines, out.stderr[-2000:]
        return json.loads(lines[-1])


def start_web(box: Sandbox, port: str = "0", *, read_only: bool = False) -> tuple[subprocess.Popen, str]:
    proc = box.spawn("web", "--port", port, *(["--read-only"] if read_only else []))
    line = proc.stdout.readline()
    assert "aok web: http://127.0.0.1:" in line, (line, proc.stderr.read() if proc.poll() else "")
    return proc, line.split("web: ", 1)[1].strip()


@pytest.fixture
def dashboard(sandbox: Sandbox) -> Iterator[Dashboard]:
    sandbox.env["FAKE_CODEX_WRITE"] = "src/app.py=x = 2\n"
    review = sandbox.create()
    sandbox.ok("execute", review)
    done = sandbox.create("Finished work")
    sandbox.ok("execute", done)
    sandbox.ok("review", done, "--decision", "approve", "--notes", "ok")
    cancelled = sandbox.create("Not needed")
    sandbox.ok("cancel", cancelled, "--reason", "dropped")
    xss = sandbox.create(XSS)
    vietnamese = sandbox.create("Sửa lỗi hiển thị tiếng Việt")
    proc, url = start_web(sandbox)
    base, _, launch_code = url.partition("/?code=")
    yield Dashboard(sandbox, proc, url, base, int(base.rsplit(":", 1)[1]), launch_code,
                    project_id(str(sandbox.root)),
                    {"review": review, "done": done, "cancelled": cancelled, "xss": xss,
                     "vi": vietnamese})


# @pt.id QA-E2E-070-web-http-guards
# @pt.item The dashboard's HTTP guards
# @pt.condition requests without a session cookie, with a forged cookie, with a foreign Host header, with POST/DELETE, and with traversal or malformed ids
# @pt.expected 401, 401, 421, 405, 404; the issued session cookie gets 200 JSON; security headers on every response; the launch code is long and random
# @pt.target bridge.webui.make_server
# @pt.method e2e
# @pt.legacy none
def test_web_http_guards(dashboard: Dashboard) -> None:
    status, headers, body = dashboard.request("GET", "/api/overview")
    assert status == 200 and json.loads(body)["projects"]
    assert dashboard.request("GET", "/api/overview", cookie=None)[0] == 401
    assert dashboard.request("GET", "/api/overview", cookie="bridge_session=guess")[0] == 401
    assert dashboard.request("GET", "/api/overview", host="evil.example:80")[0] == 421
    assert dashboard.request("GET", "/", host=f"attacker.test:{dashboard.port}")[0] == 421
    for method in ("POST", "DELETE", "PUT"):
        assert dashboard.request(method, "/api/overview")[0] == 405
    review = dashboard.tasks["review"]
    assert dashboard.request("GET", f"/api/projects/{dashboard.pid}/tasks/{review}")[0] == 200
    for path in (f"/api/projects/{dashboard.pid}/tasks/../../../etc/passwd",
                 f"/api/projects/{dashboard.pid}/tasks/T1;DROP",
                 "/api/projects/zzzz/tasks/T0001", "/static/../bridge.db", "/.env"):
        assert dashboard.request("GET", path)[0] == 404, path
    for header, value in (("content-security-policy", "default-src 'self'"),
                          ("x-content-type-options", "nosniff"), ("cache-control", "no-store"),
                          ("referrer-policy", "no-referrer")):
        assert value in headers.get(header, ""), (header, headers)
    assert len(dashboard.launch_code) >= 40


# @pt.id QA-E2E-071-web-port-busy
# @pt.item Starting a second dashboard on a port in use
# @pt.condition `aok web --port <port of the running one>`
# @pt.expected exit 1 with a hint to use --port 0, no traceback
# @pt.target bridge.webui.serve
# @pt.method e2e
# @pt.legacy none
def test_web_port_busy(dashboard: Dashboard) -> None:
    res = dashboard.box.cli("web", "--port", str(dashboard.port), timeout=20)
    assert res.code == 1 and "--port 0" in res.err and "Traceback" not in res.err, res.err


# @pt.id QA-E2E-072-web-log
# @pt.item Reading an attempt's log from the dashboard API
# @pt.condition the REVIEW task's first attempt log, paged
# @pt.expected 200 with log lines; a bad query is 404
# @pt.target bridge.webui log route
# @pt.method e2e
# @pt.legacy none
def test_web_log(dashboard: Dashboard) -> None:
    review = dashboard.tasks["review"]
    status, _, body = dashboard.request("GET", f"/api/projects/{dashboard.pid}/tasks/{review}/log?n=1")
    assert status == 200, body
    assert dashboard.request("GET", f"/api/projects/{dashboard.pid}/tasks/{review}/log?n=x")[0] == 404


SCENARIOS = ["load", "drawer", "no_token", "xss", "live", "language", "search", "offline", "mobile",
             "loading", "theme", "drawer_layout", "mobile_cards", "attention", "board", "live_region", "shell",
             "overview", "sidebar", "table_fit", "target_size", "operator"]


# @pt.id QA-E2E-073-web-browser
# @pt.item The dashboard in a real browser
# @pt.condition one scenario each: load, drawer, no_token, xss, live, language, search, mobile, offline, loading, theme, drawer_layout, mobile_cards, attention, board, live_region, shell, overview, sidebar, table_fit, target_size, operator (see tests/qa/web/dashboard.cjs)
# @pt.expected every check of the scenario passes and the page raises no JavaScript error
# @pt.target bridge/static/app.js, bridge.webui
# @pt.method e2e (Playwright)
# @pt.legacy none
@needs_browser
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_web_browser(dashboard: Dashboard, scenario: str) -> None:
    result = dashboard.browser(scenario)
    failed = [c for c in result["checks"] if not c["ok"]]
    assert result["ok"] and not result.get("error"), json.dumps(
        {"error": result.get("error"), "failed": failed}, indent=1)[:3000]


# @pt.id QA-E2E-099-web-axe
# @pt.item Dashboard accessibility with axe-core
# @pt.condition overview, tasks (s=all), board, workflows, accounts, settings and REVIEW drawer in both themes at desktop and phone widths
# @pt.expected all 28 audits have no WCAG 2.0/2.1/2.2 A/AA or best-practice violations
# @pt.target bridge/static/app.js, bridge.webui
# @pt.method e2e (Playwright, axe-core)
# @pt.legacy none
@needs_browser
@pytest.mark.skipif(not _axe_core(), reason="axe-core is not resolvable: npm install -g axe-core@4.10.3 or provide a NODE_PATH containing axe-core")
def test_web_axe(dashboard: Dashboard) -> None:
    result = dashboard.browser("axe")
    failed = [c for c in result["checks"] if not c["ok"]]
    assert result["ok"] and not result.get("error"), json.dumps(
        {"error": result.get("error"), "failed": failed}, indent=1)


# @pt.id QA-E2E-074-web-performance
# @pt.item Overview at volume
# @pt.condition 300 tasks in the project
# @pt.expected /api/overview answers in under 1 s; the browser table with every task is ready in under 3 s
# @pt.target bridge.progress.snapshot, bridge/static/app.js
# @pt.method e2e (Playwright)
# @pt.legacy none
@needs_browser
def test_web_performance(sandbox: Sandbox, monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from bridge.service import Bridge
    monkeypatch.setenv("HOME", str(sandbox.home))
    seeder = Bridge(sandbox.root)  # bulk data setup only; the measurement goes through HTTP
    ids = [asyncio.run(seeder.create_task({"objective": f"Bulk task {i}", "allowed_paths": ["src/**"],
                                           "acceptance_criteria": ["a"]}))["task_id"]
           for i in range(300)]
    proc, url = start_web(sandbox)
    base, _, launch_code = url.partition("/?code=")
    board = Dashboard(sandbox, proc, url, base, int(base.rsplit(":", 1)[1]), launch_code,
                      project_id(str(sandbox.root)), {i: i for i in ids})
    started = time.monotonic()
    status, _, body = board.request("GET", "/api/overview")
    elapsed = time.monotonic() - started
    assert status == 200 and elapsed < 1.0, elapsed
    result = board.browser("performance")
    assert result["ok"], result


# @pt.id QA-E2E-075-web-capacity
# @pt.item Account capacity and quota failover on the dashboard
# @pt.condition two claude-cli accounts cl1/cl2 with quota fallback on; a task pauses on QUOTA on cl1 and resume moves it to claude2 (account_auto_switched); a second task on cl2 reports 40 % five-hour usage; browser scenario capacity
# @pt.expected Accounts shows a card per account with a state badge (cl1 out of quota or lifted), cl2 quota meters with role=meter and aria values, the fallback policy on, one switch row naming claude1 and claude2 that opens the task drawer; the Overview summary lists both accounts and the fallback line; no horizontal scroll at 375 px; Vietnamese heading and fallback line
# @pt.target bridge/static/app.js, bridge.progress.snapshot accounts/switches
# @pt.method e2e (Playwright)
# @pt.legacy none
@needs_browser
def test_web_capacity(sandbox: Sandbox) -> None:
    from tests.qa.test_e2e_accounts import WRITE, claude_accounts
    sandbox.orchestrator(claude_accounts())
    failover = sandbox.create()
    out = sandbox.ok("execute", failover, env={"FAKE_CLAUDE_SCENARIO": "quota,ok"})
    assert out["state"] == "PAUSED" and out["failure"].startswith("QUOTA"), out
    out = sandbox.ok("resume", failover, env={"FAKE_CLAUDE_SCENARIO": "quota,ok"})
    assert out["agent"] == "claude2", out
    switched, = sandbox.events(failover, "account_auto_switched")
    assert switched["detail"]["to"] == "claude2", switched
    second = sandbox.create("Second task", agent="claude2")
    out = sandbox.ok("execute", second, env={"FAKE_CLAUDE_UTIL": "0.4", "FAKE_CLAUDE_WRITE": WRITE})
    assert out["agent"] == "claude2", out
    proc, url = start_web(sandbox)
    base, _, launch_code = url.partition("/?code=")
    board = Dashboard(sandbox, proc, url, base, int(base.rsplit(":", 1)[1]), launch_code,
                      project_id(str(sandbox.root)), {"failover": failover, "second": second})
    status, _, body = board.request("GET", "/api/overview")
    data = json.loads(body)
    assert status == 200 and {a["name"] for a in data["accounts"]} >= {"cl1", "cl2"}, data["accounts"]
    assert len(data["switches"]) == 1, data["switches"]
    result = board.browser("capacity")
    failed = [c for c in result["checks"] if not c["ok"]]
    assert result["ok"] and not result.get("error"), json.dumps(
        {"error": result.get("error"), "failed": failed}, indent=1)[:3000]


# @pt.id QA-E2E-096-web-many-projects
# @pt.item Project identity and bounded Home lists
# @pt.condition three projects with T0001 in REVIEW, nine attention tasks, and grouped changed files including cache paths
# @pt.expected project tags disambiguate tasks; queue expands from six; Accounts has one shared fallback panel after cards; cache files start collapsed; no overflow or JS errors
# @pt.target bridge/static/app.js, bridge/static/index.html, bridge/static/app.css
# @pt.method e2e (Playwright)
# @pt.legacy none
@needs_browser
def test_web_many_projects(sandbox: Sandbox) -> None:
    from tests.qa.conftest import make_project
    from bridge import sandbox as confinement

    fallback = {"verify_sandbox": "none"} if not confinement.backend() else {}
    if fallback:
        sandbox.config(**fallback)  # disposable fixture only
    roots = [sandbox.root]
    for name in ("project-two", "project-three"):
        root = make_project(sandbox.base / name)
        assert sandbox.cli("init", cwd=root).code == 0
        from tests.conftest import write_runtime_settings
        write_runtime_settings(root, retry_backoff_s=0, lock_dir=str(sandbox.base / "locks"), **fallback)
        roots.append(root)
    paths = ["src/app.py", *[f"src/file{i}.py" for i in range(8)], ".cache/result.txt"]
    for root in roots:
        for i in range(3):
            tid = sandbox.ok("create", str(sandbox.spec(
                f"Review work {i}", allowed_paths=["src/**", ".cache/**"])), cwd=root)["task_id"]
            out = sandbox.ok("execute", tid, cwd=root,
                             env={"FAKE_CODEX_WRITE": ";".join(f"{path}=x = 2\n" for path in paths)})
            assert out["state"] == "REVIEW", out
            if i == 0:
                assert tid == "T0001"
    proc, url = start_web(sandbox)
    base, _, launch_code = url.partition("/?code=")
    board = Dashboard(sandbox, proc, url, base, int(base.rsplit(":", 1)[1]), launch_code,
                      project_id(str(sandbox.root)), {"review": "T0001"})
    for root in roots:
        status, _, body = board.request("GET", f"/api/projects/{project_id(str(root))}/tasks/T0001")
        task = json.loads(body)
        assert status == 200 and task["state"] == "REVIEW", task
        assert set(task["files"]) == set(paths), task["files"]
    result = board.browser("projects")
    assert result["ok"] and not result.get("error"), json.dumps(result, indent=1)[:5000]


# @pt.id QA-E2E-097-web-workflow
# @pt.item Planner workflow context in the dashboard
# @pt.condition a two-step planner workflow stops WAITING with Step one in REVIEW and Step two in BACKLOG
# @pt.expected drawer shows workflow objective, progress and sibling navigation; task rows show workflow id and search finds both steps; no JavaScript errors
# @pt.target bridge/static/app.js, bridge/static/app.css
# @pt.method e2e (Playwright)
# @pt.legacy none
@needs_browser
def test_web_workflow(sandbox: Sandbox) -> None:
    from tests.qa.test_e2e_workflows import AGENTS, TWO_STEPS, workflow

    sandbox.orchestrator(AGENTS.format(reviewer="claude"))
    env = {"FAKE_CODEX_PLAN": TWO_STEPS}
    planned = sandbox.ok("plan", "Do two steps", env=env)
    wid = planned["workflow_id"]
    assert wid == "W0001", planned
    planned = workflow(sandbox, wid, {"READY", "FAILED"})
    assert planned["state"] == "READY", planned
    assert [t["state"] for t in planned["tasks"]] == ["READY", "BACKLOG"], planned
    sandbox.ok("run-workflow", wid, env=env)
    waiting = workflow(sandbox, wid, {"WAITING", "DONE", "INCOMPLETE"})
    assert waiting["state"] == "WAITING", waiting
    assert [t["state"] for t in waiting["tasks"]] == ["REVIEW", "BACKLOG"], waiting
    first, second = (t["task_id"] for t in waiting["tasks"])
    proc, url = start_web(sandbox)
    base, _, launch_code = url.partition("/?code=")
    board = Dashboard(sandbox, proc, url, base, int(base.rsplit(":", 1)[1]), launch_code,
                      project_id(str(sandbox.root)), {"first": first, "second": second})
    result = board.browser("workflow")
    assert result["ok"] and not result.get("error"), json.dumps(result, indent=1)[:5000]


# @pt.id QA-E2E-098-web-visual
# @pt.item Dashboard visual regression
# @pt.condition deterministic main views and review drawer in light/dark, plus phone Home
# @pt.expected 15 screenshots match platform baselines within 0.1 percent, or update baselines when requested
# @pt.target bridge/static/app.js, bridge/static/app.css
# @pt.method e2e (Playwright)
# @pt.legacy none
def test_web_visual(dashboard: Dashboard) -> None:
    update = os.environ.get("QA_VISUAL_UPDATE") == "1"
    platform = "win32" if sys.platform == "win32" else sys.platform
    baselines = DRIVER.parent / "visual" / platform
    if not update and not any(baselines.glob("*.png")):
        pytest.skip(
            "No visual baselines for " + platform + "; update with "
            "QA_E2E=1 QA_VISUAL_UPDATE=1 uv run --frozen pytest -q "
            "tests/qa/test_e2e_web.py::test_web_visual")
    if not _playwright():
        pytest.skip("node with playwright not installed")
    result = dashboard.browser("visual", update=update)
    assert result["ok"] and not result.get("error"), json.dumps(result, indent=1)[:5000]


# @pt.id QA-E2E-100-web-actions
# @pt.item Task drawer actions and read-only mode
# @pt.condition Review approval with notes, cancellation of READY, and a read-only server
# @pt.expected Review becomes DONE; cancellation requires confirmation and reason; read-only hides Actions
# @pt.target bridge/static/app.js, bridge/webui.py
# @pt.method e2e (Playwright)
# @pt.legacy none
@needs_browser
def test_web_actions(dashboard: Dashboard) -> None:
    result = dashboard.browser("actions")
    assert result["ok"] and not result.get("error"), json.dumps(result, indent=1)[:5000]
    proc, url = start_web(dashboard.box, read_only=True)
    base, _, code = url.partition("/?code=")
    readonly = Dashboard(dashboard.box, proc, url, base, int(base.rsplit(":", 1)[1]),
                         code, dashboard.pid, dashboard.tasks)
    result = readonly.browser("actions", readOnly=True)
    assert result["ok"] and not result.get("error"), json.dumps(result, indent=1)[:5000]


# @pt.id QA-E2E-101-web-account-scope
# @pt.item Operator switches actual project account scope
# @pt.condition two registered projects with distinct provider account associations
# @pt.expected project scope lists only associated account cards; no provider login probe from web
# @pt.target bridge/static/app.js
# @pt.method e2e (Playwright)
# @pt.legacy none
@needs_browser
def test_web_operator_account_scope(sandbox: Sandbox) -> None:
    from tests.qa.conftest import make_project
    from tests.qa.test_e2e_accounts import claude_accounts
    sandbox.orchestrator(claude_accounts())
    assert sandbox.ok("config-check")["ok"]
    first = sandbox.create("First scope")
    second_root = make_project(sandbox.base / "scope-two")
    assert sandbox.cli("init", cwd=second_root).code == 0
    second = sandbox.ok("create", str(sandbox.spec("Second scope")), cwd=second_root)["task_id"]
    proc, url = start_web(sandbox)
    base, _, launch_code = url.partition("/?code=")
    board = Dashboard(sandbox, proc, url, base, int(base.rsplit(":", 1)[1]), launch_code,
                      project_id(str(sandbox.root)), {"first": first, "second": second})
    result = board.browser("account_scope", secondPid=project_id(str(second_root)))
    assert result["ok"] and not result.get("error"), json.dumps(result, indent=1)[:5000]


@needs_browser
def test_web_explicit_fresh_session(dashboard: Dashboard) -> None:
    box = dashboard.box
    task = box.create("Recover lost provider session")
    first = box.ok("execute", task)
    assert first["state"] == "REVIEW" and first["session_id"]
    assert box.ok("review", task, "--decision", "rework", "--notes", "Carry this rejection")["state"] == "REWORK"
    for path in Path(box.env["FAKE_CODEX_DIR"]).joinpath("sessions").glob("*.txt"):
        path.write_text("")
    lost = box.ok("resume", task)
    assert lost["state"] == "PAUSED" and lost["failure"].startswith("SESSION_LOST:")
    dashboard.tasks["fresh"] = task
    held = box.create("Synthetic held external effect", external_effect={"operation_key": "web-fixture-op",
                      "description": "Controlled local fixture; no actual external dispatch"})
    held_state = box.ok("execute", held)
    assert held_state["state"] == "PAUSED" and held_state["external_effect"]["status"] == "UNKNOWN"
    dashboard.tasks["held"] = held
    result = dashboard.browser("fresh_session", freshAttempts=3)
    assert result["ok"] and not result.get("error"), result
    recovered = box.wait_state(task, {"REVIEW", "BLOCKED", "FAILED"})
    assert recovered["state"] == "REVIEW" and recovered["session_id"] != first["session_id"]
    assert recovered["attempts"] == 3
    call = box.calls()[-1]
    assert call["argv"][:2] != ["exec", "resume"] and "Carry this rejection" in call["prompt"]
    held_after = box.ok("status", held)
    assert held_after["external_effect"]["status"] == "UNKNOWN" and held_after["attempts"] == held_state["attempts"]


@needs_browser
def test_web_mixed_triage(sandbox: Sandbox) -> None:
    """A real disposable runner stops after the owner has review and blocked work."""
    import threading
    from bridge import sandbox as confinement

    if not confinement.backend():
        sandbox.config(verify_sandbox="none")  # disposable fixture only
    review = sandbox.create("Review inventory acceptance")
    out = sandbox.ok("execute", review, env={"FAKE_CODEX_WRITE": "src/app.py=x = 2\n"})
    assert out["state"] == "REVIEW"
    blocked = sandbox.create("Inspect blocked protected-path change")
    out = sandbox.ok("execute", blocked, env={"FAKE_CODEX_WRITE": ".env=fixture-only"})
    assert out["state"] == "BLOCKED", out
    dead = sandbox.create("Investigate interrupted delivery runner")
    runner = sandbox.spawn("execute", dead, env={"FAKE_CODEX_SCENARIO": "hang"})
    try:
        assert sandbox.wait_state(dead, {"RUNNING"})["state"] == "RUNNING"
        fake_pid = Path(sandbox.env["FAKE_CODEX_DIR"]) / "self.pid"
        deadline = time.monotonic() + 15
        while not fake_pid.exists() and time.monotonic() < deadline:
            time.sleep(.1)
        assert fake_pid.exists()
        proc, url = start_web(sandbox, read_only=True)
        base, _, launch_code = url.partition("/?code=")
        board = Dashboard(sandbox, proc, url, base, int(base.rsplit(":", 1)[1]), launch_code,
                          project_id(str(sandbox.root)), {"review": review, "blocked": blocked, "dead": dead})
        # Reap the owned process after the browser driver deliberately kills it;
        # a zombie process still has a PID/start identity on Linux.
        reaper = threading.Thread(target=runner.wait, daemon=True)
        reaper.start()
        result = board.browser("mixed_triage", runnerPid=runner.pid)
        failed = [c for c in result["checks"] if not c["ok"]]
        assert result["ok"] and not result.get("error"), json.dumps({"error": result.get("error"), "failed": failed})
        assert sandbox.ok("status", dead)["state"] == "RUNNING"  # observer is read-only
        assert sandbox.ok("status", review)["state"] == "REVIEW"
    finally:
        if runner.poll() is None:
            runner.kill()
        runner.wait(10)
        # A real CLI recovery cleans the orphaned fake provider in the disposable fixture.
        sandbox.create("Recovery cleanup")


@needs_browser
def test_web_inbox_workbench(sandbox: Sandbox) -> None:
    """Actual CLI tasks, human review actions and mobile/desktop navigation."""
    from bridge import sandbox as confinement

    if not confinement.backend():
        sandbox.config(verify_sandbox="none")
    from tests.qa.conftest import git, make_project
    from tests.conftest import write_runtime_settings

    # Real product behavior and real independent acceptance commands, in disposable Git repos.
    # The provider is scripted, not live inference. Its summary is not used as verification.
    (sandbox.root / "src/app.py").write_text("def reserve(stock, qty):\n    return stock - qty\n")
    git(sandbox.root, "add", "src/app.py")
    git(sandbox.root, "commit", "-qm", "fixture: inventory baseline")
    review = sandbox.create(
        "Inventory · prevent over-reservation",
        acceptance_criteria=["Valid reservation decrements stock", "Reject overdraw and zero quantity"],
        verification_commands=[
            'python3 -c "from src.app import reserve; assert reserve(8,3) == 5"',
            'python3 -c "from src.app import reserve; assert reserve(1,2) is None and reserve(4,0) is None"',
        ],
    )
    result = sandbox.ok("execute", review, env={
        "FAKE_CODEX_WRITE": "src/app.py=def reserve(stock, qty):\n    if qty <= 0 or qty > stock:\n        return None\n    return stock - qty\n",
        "FAKE_CODEX_SUMMARY": "Scripted fixture: reject overdraw and non-positive reservations.",
    })
    assert result["state"] == "REVIEW", result

    second = make_project(sandbox.base / "delivery-service")
    assert sandbox.cli("init", cwd=second).code == 0
    write_runtime_settings(second, retry_backoff_s=0, lock_dir=str(sandbox.base / "locks"),
                           **({"verify_sandbox": "none"} if not confinement.backend() else {}))
    (second / "src/app.py").write_text("def cancellation_refund(status, amount):\n    return amount\n")
    git(second, "add", "src/app.py")
    git(second, "commit", "-qm", "fixture: delivery baseline")
    review2 = sandbox.ok("create", str(sandbox.spec(
        "Delivery · prevent duplicate refunds after repeated cancellation requests",
        acceptance_criteria=["Pending delivery refunds original amount", "Cancelled delivery cannot refund twice"],
        verification_commands=[
            'python3 -c "from src.app import cancellation_refund; assert cancellation_refund(\'pending\',50) == 50"',
            'python3 -c "from src.app import cancellation_refund; assert cancellation_refund(\'cancelled\',50) == 0"',
        ],
    )), cwd=second)["task_id"]
    result = sandbox.ok("execute", review2, cwd=second, env={
        "FAKE_CODEX_WRITE": "src/app.py=def cancellation_refund(status, amount):\n    return 0 if status == 'cancelled' else amount\n",
        "FAKE_CODEX_SUMMARY": "Scripted fixture: already-cancelled deliveries cannot generate a second refund.",
    })
    assert result["state"] == "REVIEW", result
    blocked = sandbox.create("Security · inspect protected configuration change",
                             acceptance_criteria=["Protected configuration must not change"],
                             verification_commands=['python3 -c "from src.app import reserve; assert reserve(8,3) == 5"'])
    assert sandbox.ok("execute", blocked, env={"FAKE_CODEX_WRITE":".env=fixture-only"})["state"] == "BLOCKED"
    sandbox.create("Queued implementation")
    proc, url = start_web(sandbox)
    base, _, launch_code = url.partition("/?code=")
    board = Dashboard(sandbox, proc, url, base, int(base.rsplit(":",1)[1]), launch_code,
                      project_id(str(sandbox.root)), {"review":review,"review2":review2,"blocked":blocked})
    result = board.browser("inbox", secondPid=project_id(str(second)), secondRoot=str(second), axe=_axe_core())
    assert result["ok"] and not result.get("error"), json.dumps(result)
    assert sandbox.ok("status", review2, cwd=second)["state"] == "DONE"
    assert sandbox.ok("status", review)["state"] == "REVIEW"
    assert sandbox.ok("status", blocked)["state"] == "BLOCKED"
