"""Independent TUI QC journeys; assertions target expected safe behavior."""
import asyncio
import pytest
from textual.widgets import DataTable, Input, Static, OptionList
from bridge.tui import BridgeApp, Ask, ActionMenu
from bridge.models import State
from tests.conftest import run, spec

async def settle(pilot):
    await asyncio.wait_for(pilot.app.workers.wait_for_complete(), timeout=15)
    await pilot.pause()

def key(table):
    return table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value if table.row_count else None

def test_empty_search_must_not_cancel_hidden_task(make_bridge):
    b = make_bridge()
    task = run(b.create_task(spec()))["task_id"]
    async def drive():
        app=BridgeApp(b)
        async with app.run_test(size=(80,24)) as p:
            await settle(p)
            await p.press("slash", *"no-such-match", "enter")
            await settle(p)
            await p.press("c")
            await p.pause()
            assert not isinstance(app.screen, Ask), "Cancel dialog targets hidden task after empty search"
    run(drive())

def test_switch_to_accounts_without_refresh_must_show_correct_detail(make_orch):
    b = make_orch("""
accounts:
  cx: {provider: openai, home: {home}/cx}
  gm: {provider: google, home: {home}/gm}
agents:
  codex: {adapter: codex-cli, account: cx}
  agy: {adapter: agy-cli, account: gm}
roles: {executor: codex, reviewer: agy}
""")
    run(b.create_task(spec()))
    async def drive():
        app=BridgeApp(b)
        async with app.run_test(size=(80,24)) as p:
            await settle(p)
            await p.press("f3")
            await p.pause()
            title = app.query_one("#detail").border_title
            await p.press("f2")
            await p.pause()
            assert title == "cx", "First account is selected but Detail shows prior task"
    run(drive())

def test_account_row_persists_on_refresh(make_orch):
    b = make_orch("""
accounts:
  cx: {provider: openai, home: {home}/cx}
  gm: {provider: google, home: {home}/gm}
agents:
  codex: {adapter: codex-cli, account: cx}
  agy: {adapter: agy-cli, account: gm}
roles: {executor: codex, reviewer: agy}
""")
    async def drive():
        app=BridgeApp(b)
        async with app.run_test(size=(160,40)) as p:
            await settle(p)
            await p.press("f3", "down")
            await p.pause()
            table=app.query_one("#accounts",DataTable)
            assert key(table)=="gm"
            await p.press("r")
            await settle(p)
            assert key(table)=="gm", "Refresh loses selected account; destructive commands may target wrong account"
    run(drive())

def test_task_row_persists_on_timer_refresh(make_bridge):
    b=make_bridge()
    first=run(b.create_task(spec(objective="first")) )["task_id"]
    second=run(b.create_task(spec(objective="second")))["task_id"]
    async def drive():
        app=BridgeApp(b)
        async with app.run_test(size=(80,24)) as p:
            await settle(p)
            await p.press("down")
            await p.pause()
            table=app.query_one("#tasks",DataTable)
            before=key(table)
            assert before==first
            await asyncio.sleep(3.2)
            await settle(p)
            assert key(table)==before and app.selected==before
    run(drive())

def test_task_action_uses_focused_row_after_tab_switch(make_bridge, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n")
    b=make_bridge(verify_sandbox="none")
    review=run(b.create_task(spec(objective="Review pending")))["task_id"]
    run(b.execute_task(review,wait=True))
    pending=run(b.create_task(spec(objective="New task")))["task_id"]
    async def drive():
        app=BridgeApp(b)
        async with app.run_test(size=(80,24)) as p:
            await settle(p)
            assert app.focused.id=="needs"
            await p.press("tab")
            await p.pause()
            assert app.focused.id=="tasks"
            table=app.query_one("#tasks",DataTable)
            target=key(table)
            await p.press("enter")
            await p.pause()
            assert isinstance(app.screen,ActionMenu)
            menu=app.screen.query_one(OptionList)
            for i in range(menu.option_count):
                if menu.get_option_at_index(i).id=="cancel_task":
                    await p.press(*(["down"]*i), "enter")
                    break
            await p.pause()
            assert app.screen.title_text==f"Cancel {target}", "Menu title and action target mismatch"
    run(drive())

def test_empty_patch_never_represents_unverified_as_no_changes(make_bridge):
    b=make_bridge()
    task=run(b.create_task(spec()))["task_id"]
    async def drive():
        app=BridgeApp(b)
        async with app.run_test(size=(80,24)) as p:
            await settle(p)
            await p.press("p")
            await settle(p)
            assert not app.screen.patch and "No recorded attempt" in app.screen.note
    run(drive())

def test_account_actions_bind_to_row_when_probe_finishes_during_menu(make_orch, monkeypatch):
    import threading
    b = make_orch("""
accounts:
  cx: {provider: openai, home: {home}/cx}
  gm: {provider: google, home: {home}/gm}
agents:
  codex: {adapter: codex-cli, account: cx}
  agy: {adapter: agy-cli, account: gm}
roles: {executor: codex, reviewer: agy}
""")
    calls=[]
    probe = b.list_accounts
    ready = threading.Event()
    release = threading.Event()
    slow = False
    def delayed(*args,**kwargs):
        if slow:
            ready.set()
            release.wait(timeout=10)
        return probe(*args,**kwargs)
    monkeypatch.setattr(b,"list_accounts",delayed)
    async def drive():
        nonlocal slow
        app=BridgeApp(b)
        monkeypatch.setattr(app,"_human_cmd",lambda *args: calls.append(args))
        async with app.run_test(size=(80,24)) as p:
            await settle(p)
            await p.press("f3","down")
            await p.pause()
            assert key(app.query_one("#accounts",DataTable))=="gm"
            slow=True
            await p.press("r")
            assert await asyncio.to_thread(ready.wait,2)
            await p.press("enter")
            await p.pause()
            assert isinstance(app.screen,ActionMenu)
            assert app.screen.title_text=="gm"
            release.set()
            await p.pause(0.5)
            await p.press("enter")
            await settle(p)
            assert calls==[("account-login","gm")], "Open account menu invokes login on different row after refresh"
    run(drive())

def test_retry_auth_quota_journey_shows_recovery_command(make_bridge, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_SCENARIO","quota")
    b=make_bridge()
    task=run(b.create_task(spec()))["task_id"]
    run(b.execute_task(task,wait=True))
    assert b.store.get(task)["state"]==State.PAUSED
    async def drive():
        app=BridgeApp(b)
        async with app.run_test(size=(80,24)) as p:
            await settle(p)
            assert app.focused.id=="needs"
            await p.press("f2")
            await p.pause()
            detail=str(app.query_one("#detail-text",Static).render())
            await p.press("f1", "enter")
            await p.pause()
            menu=app.screen.query_one(OptionList)
            offered=[str(menu.get_option_at_index(i).prompt) for i in range(menu.option_count)]
            assert any("resume" in s.lower() or "retry" in s.lower() for s in offered) or f"aok resume {task}" in detail
    run(drive())

def test_move_option_only_when_service_accepts_state(make_bridge, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_WRITE","src/app.py=x = 2\n")
    b=make_bridge(verify_sandbox="none")
    task=run(b.create_task(spec()))["task_id"]
    run(b.execute_task(task,wait=True))
    assert b.store.get(task)["state"]==State.REVIEW
    async def drive():
        app=BridgeApp(b)
        async with app.run_test(size=(160,40)) as p:
            await settle(p)
            await p.press("enter")
            await p.pause()
            menu=app.screen.query_one(OptionList)
            offered=[menu.get_option_at_index(i).id for i in range(menu.option_count)]
            assert "move" not in offered, "UI advertises move that service rejects"
    run(drive())

def test_empty_account_probe_failure_does_not_close_tui(make_bridge, monkeypatch):
    b=make_bridge()
    def fail():
        raise RuntimeError("planted account discovery failure")
    monkeypatch.setattr(b,"list_accounts",fail)
    async def drive():
        app=BridgeApp(b)
        async with app.run_test(size=(80,24)) as p:
            await p.pause(0.5)
            assert app.is_running
            await p.press("slash")
            await p.pause()
            assert app.focused.id=="search"
    run(drive())

def test_safe_keyboard_cancel_reason_and_escape(make_bridge):
    b=make_bridge()
    task=run(b.create_task(spec()))["task_id"]
    async def drive():
        app=BridgeApp(b)
        async with app.run_test(size=(80,24)) as p:
            await settle(p)
            await p.press("c","escape")
            await settle(p)
            assert b.store.get(task)["state"]==State.READY
            await p.press("c")
            await p.pause()
            await p.press("enter")
            await p.pause()
            assert isinstance(app.screen,Ask)
            await p.press(*"obsolete request", "enter")
            await settle(p)
            assert b.store.get(task)["state"]==State.CANCELLED
    run(drive())

def test_observer_can_read_existing_patch_with_no_mutation(make_bridge, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_WRITE","src/app.py=x = 2\n")
    b=make_bridge(verify_sandbox="none")
    task=run(b.create_task(spec()))["task_id"]
    run(b.execute_task(task,wait=True))
    assert b.store.get(task)["state"]==State.REVIEW
    monkeypatch.setattr("bridge.tui.platforms.execution_block_reason",lambda:"Windows observer")
    async def drive():
        app=BridgeApp(b)
        async with app.run_test(size=(80,24)) as p:
            await settle(p)
            await p.press("p")
            await p.pause()
            assert getattr(app.screen,"patch",None) and "+x = 2" in app.screen.patch
            assert b.store.get(task)["state"]==State.REVIEW
    run(drive())


@pytest.mark.parametrize("fresh_session", [False, True])
def test_real_keyboard_run_review_and_resume(make_bridge, monkeypatch, fake_codex, fresh_session):
    """The operator uses Run, explicit review choice, then resumes the same task."""
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n")
    b = make_bridge(verify_sandbox="none")
    task = run(b.create_task(spec()))["task_id"]

    async def drive():
        from textual.widgets import Select
        app = BridgeApp(b)
        async with app.run_test(size=(80, 24)) as p:
            await settle(p)
            await p.press("g")
            await p.pause()
            assert (await b.task_status(task, wait_s=20))["state"] == State.REVIEW
            old_session = b.store.get(task)["session_id"]
            await p.press("r")
            await settle(p)
            await p.press("f1", "v")
            await p.pause()
            assert isinstance(app.screen, Ask)
            app.screen.query_one("#text", Input).value = "Please rework"
            # Required notes are insufficient without a deliberate review decision.
            await p.click("#ok")
            await p.pause()
            assert isinstance(app.screen, Ask) and b.store.get(task)["state"] == State.REVIEW
            app.screen.query_one("#choice", Select).value = "rework"
            await p.pause()
            app.screen.query_one("#text", Input).focus()
            await p.press("enter")
            await p.pause()
            assert not isinstance(app.screen, Ask)
            await settle(p)
            assert b.store.get(task)["state"] == State.REWORK
            await p.press("t")
            await p.pause()
            assert isinstance(app.screen, Ask)
            if fresh_session:
                for file in (fake_codex / "sessions").glob("*.txt"):
                    file.write_text("")
                app.screen.query_one("#choice", Select).value = "Fresh provider session"
            await p.click("#ok")  # optional feedback
            await p.pause()
            assert (await b.task_status(task, wait_s=20))["state"] == State.REVIEW
            assert (b.store.get(task)["session_id"] != old_session) is fresh_session
            assert b.store.get(task)["attempts"] == 2
            attempts = (await b.task_result(task))["attempts"]
            assert attempts[-1]["verification"]["passed"] is True
    run(drive())


def test_quit_parks_tui_owned_hanging_run(make_bridge, fake_codex, monkeypatch):
    """A real fake-provider process is not left running when its UI owner closes."""
    monkeypatch.setenv("FAKE_CODEX_SCENARIO", "hang")
    b = make_bridge(verify_sandbox="none")
    task = run(b.create_task(spec()))["task_id"]
    async def drive():
        from bridge.tui import Confirm
        app = BridgeApp(b)
        async with app.run_test(size=(80, 24)) as p:
            await settle(p)
            await p.press("g")
            for _ in range(50):
                await p.pause(.1)
                if (fake_codex / "child.pid").exists():
                    break
            assert b.store.get(task)["state"] == State.RUNNING
            await p.press("q")
            await p.pause()
            assert isinstance(app.screen, Confirm)
            await p.press("escape")
            await p.pause()
            assert b.store.get(task)["state"] == State.RUNNING
            await p.press("q")
            await p.pause()
            app.screen.query_one("#yes").focus()
            await p.press("enter")
            for _ in range(100):
                if b.store.get(task)["state"] == State.PAUSED:
                    break
                await asyncio.sleep(.1)
        assert b.store.get(task)["state"] == State.PAUSED
        assert b.store.get(task)["failure"].startswith("INTERRUPTED")
    run(drive())
