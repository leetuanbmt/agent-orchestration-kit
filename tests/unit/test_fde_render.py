from bridge.tui import detail_text
from bridge.render import branch_review_view


def test_tui_shows_responsibility_and_intent():
    result = {"agent": "codex", "account": "work", "max_attempts": 3, "state": "READY",
              "spec": {"objective": "Investigate incident", "kind": "incident",
                       "risk_level": "high"}, "kind": "incident", "member": "QA Linh",
              "handoffs": [{"reason": "Verify recovery"}], "attempts": []}
    text = detail_text(result, 0).plain
    assert "Intent: incident" in text and "Responsible member (local label): QA Linh" in text
    assert "Latest handoff: Verify recovery" in text


def test_branch_review_view_keeps_approval_boundary():
    from rich.console import Console
    packet = {"status": "READY_FOR_REVIEW", "base": "a"*40, "head": "b"*40,
              "files": [{"path": "src/app.py"}], "findings": [], "digest": "f"*64,
              "note": "No semantic approval."}
    console = Console(record=True, width=100)
    console.print(branch_review_view(packet))
    output = console.export_text()
    assert "semantic review still required" in output
    assert "No semantic approval" in output
