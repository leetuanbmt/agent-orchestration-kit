"""PILOT0 presenter and bounded config gate checks; no real provider inference."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from bridge.prompt_session import PromptResult
from bridge.prompt_ui import Composer, PromptApp, Workspace, inspect_workspace, prepare_config, apply_config


def canonical(root: Path) -> None:
    (root / ".aok").mkdir(exist_ok=True)
    (root / ".aok/settings.yaml").write_text(
        "version: 2\nruntime: {max_attempts: 2}\n"
        "orchestration:\n  accounts: {default: {provider: openai}}\n"
        "  agents: {coder: {adapter: codex-cli, account: default}}\n"
        "  roles: {executor: coder, planner: coder, reviewer: coder}\n"
        "  workflow: {stages: [plan, execute, test, review]}\n")


def test_empty_project_bare_composer_and_menu(repo):
    async def run():
        workspace = inspect_workspace(repo)
        assert workspace.status == "SETUP_NEEDED"
        app = PromptApp(workspace)
        async with app.run_test(size=(80, 24)) as pilot:
            assert app.query_one("#composer", Composer).text == ""
            await pilot.press("/", "h", "e")
            assert app.query_one("#commands").option_count == 1
            await pilot.press("escape")
            assert app.query_one("#composer", Composer).text == "/he"
            assert not app.query_one("#commands").has_class("visible")
            app.query_one("#composer", Composer).load_text("/help")
            await pilot.press("enter")
            await pilot.pause()
            assert any("Show usable commands" in x for x in app.history)
            assert app.session is None
        assert not (repo / ".aok").exists()
    asyncio.run(run())


def test_real_prompt_preserves_multiline_and_no_fake_result(repo):
    canonical(repo)
    sent = []
    class Session:
        pending = None
        task_id = None
        mode = "hybrid"
        async def submit(self, text):
            sent.append(text)
            return PromptResult("BLOCKED", "Fixture adapter not qualified")
        def set_mode(self, mode):
            self.mode = mode
    async def run():
        app = PromptApp(inspect_workspace(repo), session_factory=lambda *_: Session())
        async with app.run_test(size=(80, 24)) as pilot:
            phrase = "Giải thích luồng ứng dụng\n   giữ nguyên khoảng trắng  "
            app.query_one("#composer", Composer).load_text(phrase)
            await pilot.press("enter")
            await pilot.pause()
            assert sent == [phrase]
            assert any("BLOCKED" in line for line in app.history)
            assert not any("success" in line.lower() for line in app.history)
    asyncio.run(run())


def test_setup_request_retains_draft_and_no_mutation(repo):
    async def run():
        app = PromptApp(inspect_workspace(repo))
        phrase = "Check this project\nbefore editing"
        async with app.run_test(size=(80,24)) as pilot:
            app.query_one("#composer", Composer).load_text(phrase)
            await pilot.press("enter")
        assert app.return_value.setup is True
        assert app.return_value.draft == phrase
        assert not (repo / ".aok").exists()
    asyncio.run(run())


def test_scoped_config_preview_and_stale_refusal(repo):
    canonical(repo)
    settings = repo / ".aok/settings.yaml"
    before = settings.read_bytes()
    proposal = prepare_config(repo, "artifacts.paths.detail_design docs/${feature}/dd")
    assert settings.read_bytes() == before
    assert not (repo / "docs").exists()
    settings.write_bytes(before + b"# concurrent owner edit\n")
    with pytest.raises(ValueError, match="changed"):
        apply_config(repo, proposal)
    assert settings.read_bytes() == before + b"# concurrent owner edit\n"
    fresh = prepare_config(repo, "artifacts.paths.detail_design docs/${feature}/dd")
    apply_config(repo, fresh)
    assert b"docs/${feature}/dd" in settings.read_bytes()
    assert not (repo / "docs").exists()
    with pytest.raises(ValueError, match="outside"):
        prepare_config(repo, "runtime.env_allow [OPENAI_API_KEY]")


def test_active_run_blocks_mode_config_and_requires_exit_confirmation(repo):
    canonical(repo)
    class Session:
        mode = "hybrid"
        task_id = "T0001"
        pending = None
        def set_mode(self, mode):
            raise AssertionError("active run mode must never be changed")
        async def shutdown(self):
            pass
    async def run():
        app = PromptApp(inspect_workspace(repo), session_factory=lambda *_: Session())
        async with app.run_test(size=(80, 24)) as pilot:
            active = asyncio.create_task(asyncio.sleep(60))
            app.session = Session()
            app.bridge = type("FixtureBridge", (), {"_runs": {"T0001": active}})()
            try:
                app._set_mode("safe")
                assert app.mode == "hybrid"
                await app._dispatch("/config runtime.max_attempts 3")
                assert "BLOCKED" in app.history[-1] and "active run" in app.history[-1]
                await pilot.press("ctrl+c")
                await pilot.pause()
                from bridge.tui import Confirm
                assert isinstance(app.screen, Confirm)
                await pilot.click("#no")
                assert not active.done()
            finally:
                active.cancel()
                try:
                    await active
                except asyncio.CancelledError:
                    pass
    asyncio.run(run())


def test_recorded_verification_vocabulary_and_stale_bytes(repo, monkeypatch):
    from bridge import prompt_ui
    from bridge.review import content_hashes, current_head
    row = {"state": "REVIEW"}
    head = current_head(repo)
    attempt = {"changes": {"verified_head": head, "after_hashes": content_hashes(repo, ["src/app.py"])},
               "verification": {"status": "VERIFIED", "checks": [{"passed": True, "exit_code": 0}]}}
    monkeypatch.setattr(prompt_ui, "_task_row", lambda *_: (row, attempt))
    text = prompt_ui.inspect_task(repo, "/evidence", "T0001")
    assert "Verification: VERIFIED" in text
    (repo / "src/app.py").write_text("x = 9\n")
    assert "STALE (changed input)" in prompt_ui.inspect_task(repo, "/evidence", "T0001")
