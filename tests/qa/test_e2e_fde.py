"""Lead's local handoff, incident intent and real Web member detail."""
from __future__ import annotations

from tests.qa.conftest import Sandbox, git
from tests.qa.test_e2e_provider import terminal
from tests.qa.test_e2e_web import Dashboard, needs_browser, start_web
from bridge.progress import project_id


@needs_browser
def test_lead_member_review_and_web(sandbox: Sandbox):
    git(sandbox.root, "branch", "stack-parent")
    (sandbox.root / "src" / "app.py").write_text("x = 2\n")
    git(sandbox.root, "commit", "-qam", "member bugfix")
    packet = sandbox.ok("branch-review", "--base", "stack-parent", "--head", "HEAD", "--json")
    assert packet["status"] == "READY_FOR_REVIEW"
    assert [file["path"] for file in packet["files"]] == ["src/app.py"]
    assert sandbox.ok("branch-review", "--base", "stack-parent", "--head", "HEAD",
                      "--expect-digest", packet["digest"], "--json")["digest"] == packet["digest"]
    task = sandbox.create("Investigate an incident in the staging fixture", kind="incident")
    code, output = terminal(sandbox, "assign-member", task, "--member", "QA Linh",
                            "--reason", "Verify negative and recovery cases", reply=task)
    assert code == 0, output
    result = sandbox.ok("result", task)
    assert result["kind"] == "incident" and result["member"] == "QA Linh"
    assert result["state"] == "READY" and result["spec"]["risk_level"] == "high"
    assert result["handoffs"][-1]["reason"] == "Verify negative and recovery cases"
    proc, url = start_web(sandbox)
    base, _, launch_code = url.partition("/?code=")
    dash = Dashboard(sandbox, proc, url, base, int(base.rsplit(":", 1)[1]), launch_code,
                     project_id(str(sandbox.root)), {"fde": task})
    assert dash.request("GET", "/api/overview")[0] == 200
    assert dash.browser("fde_member", memberLabel="QA Linh")["ok"]
    # Untrusted but printable local label stays text, never HTML.
    hostile = "<img src=x onerror=window.__fdeXss=1>"
    code, output = terminal(sandbox, "assign-member", task, "--member", hostile,
                            "--reason", "XSS regression fixture", reply=task)
    assert code == 0, output
    assert dash.browser("fde_member", memberLabel=hostile)["ok"]
