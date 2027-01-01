"""Project setup diagnostics and deliberate selection of configuration edit targets."""
from __future__ import annotations

from contextlib import nullcontext

import pytest
from bridge import tui
from bridge.service import Bridge
from tests.conftest import run


def _write(root, path, content):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)
    return target


def test_settings_lists_each_owner_and_intent(repo):
    _write(repo, ".aok/settings.yaml", "version: 1\nintegrations:\n  hosts:\n    codex: {enabled: true}\n")
    _write(repo, ".aok/accounts.yaml", "accounts: {}\n")
    # Use the service's actual default routing; optional files need not exist.
    app = tui.BridgeApp(Bridge(repo))
    body = app._settings_body().plain
    assert ".aok/settings.yaml  [present]" in body
    assert ".aok/orchestrator.yaml  [optional / not configured]" in body
    assert ".aok/accounts.yaml  [present]" in body
    assert "codex (workspace)" in body and "claude (workspace)" not in body
    assert "native discovery unverified" in body and "aok integrations check --project ." in body
    assert "aok config-check" in body and "aok health" in body


def test_settings_no_silent_legacy_selection_or_mixed_edit(repo):
    app = tui.BridgeApp(Bridge(repo))
    assert "Project settings missing" in app._settings_body().plain
    _write(repo, ".ai/config.json", "{}")
    assert "Migration required" in app._settings_body().plain
    _write(repo, ".aok/settings.yaml", "version: 1")
    body = app._settings_body().plain
    assert "Configuration blocked" in body and "ambiguous" in body
    assert "aok config-check" in body


def test_settings_key_selects_correct_existing_file(repo, monkeypatch):
    settings = _write(repo, ".aok/settings.yaml", "version: 1\n")
    app = tui.BridgeApp(Bridge(repo))
    # Stub editor only. Dashboard and file checking are real.
    accounts = _write(repo, ".aok/accounts.yaml", "accounts: {}\n")
    monkeypatch.setenv("VISUAL", "editor")
    called = []
    monkeypatch.setattr(app, "suspend", nullcontext)
    original = tui.subprocess.run
    monkeypatch.setattr(tui.subprocess, "run",
                        lambda args, **kwargs: called.append((args, kwargs)) if args[0] == "editor"
                        else original(args, **kwargs))
    async def drive():
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            await pilot.press("s", "1")
            await pilot.pause()
            assert called[-1][0] == ["editor", str(settings)]
            await pilot.press("3")
            await pilot.pause()
            assert called[-1][0] == ["editor", str(accounts)]
            before = len(called)
            await pilot.press("2")
            await pilot.pause()
            assert len(called) == before  # no implicit new file or editor target
    run(drive())


@pytest.mark.parametrize("kind", ["legacy", "mixed"])
def test_startup_refuses_ambiguous_or_legacy_without_install(repo, monkeypatch, kind):
    _write(repo, ".ai/config.json", "{}")
    if kind == "mixed":
        _write(repo, ".aok/settings.yaml", "version: 1")
    monkeypatch.setattr(tui, "find_root", lambda: repo)
    monkeypatch.setattr(tui.install, "install", lambda *a, **kw: pytest.fail("must not install"))
    with pytest.raises(SystemExit, match="config-migrate" if kind == "legacy" else "Configuration blocked"):
        tui.run_tui()
