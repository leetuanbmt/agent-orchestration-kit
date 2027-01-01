"""Operator workspace UX: actual Textual input, fixture stores, no real provider calls."""
from __future__ import annotations

import asyncio
import io

from rich.console import Console
from textual.widgets import DataTable, Input, OptionList, Static

from bridge.render import result_view, status_view
from bridge.tui import ActionMenu, BridgeApp, InfoView, task_actions
from tests.conftest import run, spec


async def settle(pilot):
    await asyncio.wait_for(pilot.app.workers.wait_for_complete(), timeout=15)
    await pilot.pause()


def test_workspace_quick_links_and_empty_sentinel(make_bridge):
    bridge = make_bridge()

    async def drive():
        app = BridgeApp(bridge)
        async with app.run_test(size=(65, 24)) as pilot:
            await settle(pilot)
            assert not app.query_one("#needs", DataTable).display
            assert app.query_one("#empty-tasks", Static).display
            assert "aok create" in str(app.query_one("#empty-tasks", Static).render())
            nav = str(app.query_one("#workspace-nav", Static).render())
            assert all(label in nav for label in ("F1 Tasks", "F2 Evidence", "F3 Accounts",
                                                  "F4 Projects", "F5 Providers"))
            await pilot.press("f4")
            await settle(pilot)
            assert isinstance(app.screen, InfoView)
            assert "read only" in app.screen.body.plain
            assert bridge.store.task_counts() == {}
            await pilot.press("escape", "f5")
            await settle(pilot)
            assert isinstance(app.screen, InfoView)
            body = app.screen.body.plain
            assert "no login probe" in body and "aok provider auth" in body
            assert "verified for live inference" in body and "not authenticated" in body
            await pilot.press("escape")
            await pilot.press("slash")
            assert app.query_one("#search", Input).has_focus

    run(drive())


def test_context_next_action_tracks_selection_and_filter(make_bridge):
    bridge = make_bridge()
    key = run(bridge.create_task(spec(objective="Verify recovery proof in fixture")))["task_id"]

    async def drive():
        app = BridgeApp(bridge)
        async with app.run_test(size=(80, 24)) as pilot:
            await settle(pilot)
            hint = str(app.query_one("#action-context", Static).render())
            assert key in hint and "Run task" in hint and "Enter actions" in hint
            await pilot.press("slash", *"nothing here", "enter")
            await settle(pilot)
            hint = str(app.query_one("#action-context", Static).render())
            assert "No selected row" in hint and "Run task" not in hint
            assert app.query_one("#empty-tasks", Static).display
            await pilot.press("c")
            await pilot.pause()
            assert app.screen is app.screen_stack[0]
            assert bridge.store.get(key)["state"] == "READY"

    run(drive())


def test_account_probe_failure_has_persistent_stale_state_and_recovers(make_bridge, monkeypatch):
    bridge = make_bridge()
    real = bridge.list_accounts
    failed = False
    def listing(*args, **kwargs):
        if failed:
            raise RuntimeError("Planted account discovery failure")
        return real(*args, **kwargs)
    monkeypatch.setattr(bridge, "list_accounts", listing)

    async def drive():
        nonlocal failed
        app = BridgeApp(bridge)
        async with app.run_test(size=(80, 24)) as pilot:
            await settle(pilot)
            await pilot.press("f3")
            failed = True
            await pilot.press("r")
            await settle(pilot)
            assert "REFRESH FAILED (stale)" in str(app.query_one("#probe-state", Static).render())
            assert not app.check_action("login", ())
            assert app.is_running
            failed = False
            await pilot.press("r")
            await settle(pilot)
            assert "REFRESH FAILED" not in str(app.query_one("#probe-state", Static).render())
            assert app.is_running

    run(drive())


def test_external_effect_resume_and_pending_reviewer_are_never_advertised():
    row = {"state": "PAUSED", "id": "T0001", "spec": {"external_effect": {"operation_key": "one"}},
           "external_effect_status": "UNKNOWN"}
    assert "resume_task" not in dict(task_actions(row))
    row["external_effect_status"] = "COMMITTED"
    assert "resume_task" not in dict(task_actions(row))
    row["external_effect_status"] = "NOT_APPLIED"
    assert "resume_task" in dict(task_actions(row))
    assert "review" not in dict(task_actions({"state": "REVIEW"}, review_pending=True))


def test_terminal_result_no_attempt_never_implies_verified(make_bridge):
    bridge = make_bridge()
    key = run(bridge.create_task(spec()))["task_id"]
    data = run(bridge.task_result(key))
    console = Console(width=55, height=24, record=True, file=io.StringIO())
    console.print(result_view(data, width=55))
    rendered = console.export_text()
    assert "quality is not verified" in " ".join(rendered.split())
    assert "Acceptance criteria" in rendered and "--json" in rendered
    assert "PASS" not in rendered
    status = run(bridge.task_status(key))
    console.print(status_view(status, width=55))
    assert f"aok execute {key}" in console.export_text()


def test_result_tty_and_json_remain_distinct(make_bridge, monkeypatch, capsys):
    from bridge import cli
    b = make_bridge()
    key = run(b.create_task(spec()))["task_id"]
    monkeypatch.setenv("BRIDGE_PROJECT_ROOT", str(b.root))
    monkeypatch.setattr(cli.sys.stdout, "isatty", lambda: True)
    cli.main(["result", key])
    rendered = capsys.readouterr().out
    assert "Acceptance criteria" in rendered and "quality is not verified" in " ".join(rendered.split())
    cli.main(["result", key, "--json"])
    import json
    data = json.loads(capsys.readouterr().out)
    assert data["task_id"] == key and data["attempts"] == []


def test_terminal_controls_are_visible_data_not_escape_sequences(make_bridge):
    from bridge.render import safe_display_data
    from bridge.tui import detail_text
    bridge = make_bridge()
    raw = "Objective\x1b]52;c;SGVsbG8=\x07 with controls"
    key = run(bridge.create_task(spec(objective=raw)))["task_id"]
    data = run(bridge.task_result(key))
    assert "\x1b" in data["spec"]["objective"]  # original machine-readable data preserved
    assert "\x1b" not in safe_display_data(data)["spec"]["objective"]
    assert "�" in detail_text(data, 0).plain
    console = Console(width=80, height=24, file=io.StringIO(), color_system=None)
    console.print(result_view(data, width=80))
    assert "\x1b" not in console.file.getvalue()


def test_modal_never_dispatches_workspace_navigation_or_quit(make_bridge):
    bridge = make_bridge()
    key = run(bridge.create_task(spec()))["task_id"]

    async def drive():
        app = BridgeApp(bridge)
        async with app.run_test(size=(80, 24)) as pilot:
            await settle(pilot)
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, ActionMenu)
            await pilot.press("f4", "f5", "f2")
            await pilot.pause()
            assert isinstance(app.screen, ActionMenu)
            assert not app.check_action("quit", ())
            assert bridge.store.get(key)["state"] == "READY"
            await pilot.press("escape")

    run(drive())


def test_resize_from_wide_accounts_to_compact_tasks_uses_full_width(make_bridge):
    bridge = make_bridge()
    objective = "Investigate provider recovery during a long engineering workflow"
    key = run(bridge.create_task(spec(objective=objective)))["task_id"]

    async def drive():
        app = BridgeApp(bridge)
        async with app.run_test(size=(140, 36)) as pilot:
            await settle(pilot)
            await pilot.press("f3")
            await pilot.resize_terminal(80, 24)
            await pilot.press("f1")
            await settle(pilot)
            table = app.query_one("#tasks", DataTable)
            assert app.compact_layout and table.display
            shown = table.get_cell(key, "objective").plain
            assert shown.startswith("Investigate provider recovery during a long")
            assert len(shown) > 40

    run(drive())


def test_visual_workspace_hierarchy(make_bridge, monkeypatch, tmp_path):
    """Capture real Textual render at wide and compact sizes with a selected REVIEW."""
    from bridge import sandbox as confinement
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n")
    bridge = make_bridge(verify_sandbox=None if confinement.backend() else "none")
    key = run(bridge.create_task(spec(objective="Verify inventory reservation before release")))["task_id"]
    run(bridge.execute_task(key, wait=True))
    assert bridge.store.get(key)["state"] == "REVIEW"
    run(bridge.create_task(spec(objective="Check shipment retry behavior")))
    async def drive():
        app = BridgeApp(bridge)
        async with app.run_test(size=(140, 36)) as pilot:
            await settle(pilot)
            assert app.focused.id == "needs"
            assert key in str(app.query_one("#action-context", Static).render())
            assert app.query_one("#needs", DataTable).row_count == 1
            assert app.query_one("#detail").display and app.query_one("#side").display
            app.save_screenshot(str(tmp_path / "tui-wide.svg"))
            await pilot.resize_terminal(80, 24)
            await pilot.press("f1")
            await settle(pilot)
            assert app.query_one("#left").display and not app.query_one("#side").display
            assert key in str(app.query_one("#action-context", Static).render())
            app.save_screenshot(str(tmp_path / "tui-compact.svg"))
            await pilot.press("f2")
            await settle(pilot)
            assert app.query_one("#detail").display and not app.query_one("#left").display
            assert app.query_one("#detail").border_title == f"{key} · REVIEW"
            assert "Verification status: VERIFIED" in str(app.query_one("#detail-text", Static).render())
            app.save_screenshot(str(tmp_path / "tui-evidence.svg"))
    run(drive())

def test_attention_priority_and_runner_truth(make_bridge, tmp_path):
    """Real Textual selection against persisted task states; no process signalling."""
    import os

    bridge = make_bridge()
    review = run(bridge.create_task(spec(objective="Review reservation verification")))["task_id"]
    blocked = run(bridge.create_task(spec(objective="Blocked by protected path")))["task_id"]
    stopped = run(bridge.create_task(spec(objective="Interrupted delivery runner")))["task_id"]
    active = run(bridge.create_task(spec(objective="Active execution")))["task_id"]
    auto = run(bridge.create_task(spec(objective="Automatic approval recorded")))["task_id"]
    # Plant isolated database states, not claimed native execution.
    bridge.store.update(review, state="REVIEW")
    bridge.store.update(blocked, state="BLOCKED")
    bridge.store.update(stopped, state="RUNNING", runner_pid=2_147_483_647, runner_started="dead runner")
    bridge.store.update(active, state="RUNNING", runner_pid=os.getpid())
    bridge.store.update(auto, state="APPROVED", needs_human=0)

    async def drive():
        app = BridgeApp(bridge)
        async with app.run_test(size=(140, 36)) as pilot:
            await settle(pilot)
            table = app.query_one("#needs", DataTable)
            assert [row.value for row in table.rows] == [stopped, blocked, review]
            assert "STOPPED" in str(table.get_cell(stopped, "state"))
            assert "1 active" in str(app.query_one("#summary-bar", Static).render())
            assert "Runner stopped" in str(app.query_one("#detail-text", Static).render())
            assert "STOPPED" in str(app.query_one("#action-context", Static).render())
            app.save_screenshot(str(tmp_path / "tui-inbox-wide.svg"))
            await pilot.press("down")
            await settle(pilot)
            assert app.selected == blocked
            await pilot.resize_terminal(80, 24)
            await pilot.press("f1")
            await settle(pilot)
            assert app.selected == blocked
            app.save_screenshot(str(tmp_path / "tui-inbox-compact.svg"))
            assert bridge.store.get(stopped)["state"] == "RUNNING"

    run(drive())
