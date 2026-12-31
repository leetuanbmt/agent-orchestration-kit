"""Provider CLI contract and human diagnostic view (no live login or network)."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from rich.console import Console

from bridge import cli, runtime, render
from bridge.config import BridgeConfig


@pytest.fixture(autouse=True)
def outside_project(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "find_root", lambda: (_ for _ in ()).throw(RuntimeError("outside Git")))
    monkeypatch.setenv("PATH", str(tmp_path / "missing"))


def test_provider_names_and_doctor_json(capsys):
    cli.main(["provider", "list", "--json"])
    rows = json.loads(capsys.readouterr().out)
    assert {r["command"] for r in rows} == {"codex", "claude", "agy", "opencode"}
    assert all(r["auth_status"] == "NOT_CHECKED" for r in rows)
    cli.main(["doctor", "--no-auth", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert "capabilities" in data
    console = Console(record=True, width=76, color_system=None)
    console.print(render.doctor_view(data))
    output = console.export_text()
    assert "aok doctor" in output and "Git" in output and "Execution sandbox" in output
    assert "MCP (local stdio)" in output and "0/4 providers authenticated" in output
    assert "Gemini API" not in output  # no unimplemented readiness assertion
    with pytest.raises(SystemExit) as exc:
        cli.main(["runtime", "list"])
    assert exc.value.code == 2


@pytest.mark.skipif(os.name == "nt", reason="Windows observer only")
def test_auth_requires_human_and_installed_executable(capsys, monkeypatch):
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: False)
    with pytest.raises(SystemExit) as exc:
        cli.main(["provider", "auth", "claude"])
    assert exc.value.code == 1 and "interactive terminal" in capsys.readouterr().err
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(cli.sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr(runtime, "resolve_provider", lambda *a: None)
    with pytest.raises(SystemExit) as exc:
        cli.main(["provider", "auth", "claude"])
    assert exc.value.code == 1 and "provider install claude" in capsys.readouterr().err
    assert cli.load_registry() == {}


@pytest.mark.skipif(os.name == "nt", reason="Windows observer only")
def test_auth_and_health_share_account_without_real_login(capsys, monkeypatch):
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(cli.sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr(runtime, "resolve_provider", lambda *a: "/trusted/claude" if a[1] == "anthropic" else None)
    monkeypatch.setattr(cli, "login_status", lambda cfg, acc, **kw: False)
    accounts = []
    monkeypatch.setattr(cli, "_login", lambda cfg, acc, device: accounts.append(acc) or True)
    cli.main(["provider", "auth", "claude"])
    assert accounts[0].name == "claude-work"
    assert accounts[0].home and accounts[0].home.is_absolute()
    assert json.loads(capsys.readouterr().out)["logged_in"] is True
    monkeypatch.setattr(cli, "login_status", lambda cfg, acc, **kw: acc.home == accounts[0].home)
    cli.main(["provider", "health", "claude", "--json"])
    row, = json.loads(capsys.readouterr().out)
    assert row["account"] == "claude-work" and row["auth_status"] == "AUTHENTICATED"
    assert len(accounts) == 1


def test_vendor_install_is_not_fake_success(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["provider", "install", "claude"])
    assert exc.value.code == 1
    assert "https://code.claude.com/docs/en/setup" in capsys.readouterr().err


@pytest.mark.skipif(os.name == "nt", reason="Windows observer only")
def test_update_only_selected_managed(capsys, monkeypatch):
    monkeypatch.setattr(runtime, "status", lambda *a: [
        {"provider": "openai", "command": "codex", "source": "managed", "install_url": "official"},
        {"provider": "anthropic", "command": "claude", "source": "host", "install_url": "official"}])
    monkeypatch.setattr(runtime, "active_runtime", lambda *a, **kw: Path("/old"))
    calls = []
    monkeypatch.setattr(runtime, "install_runtime", lambda name, **kw: calls.append(name) or
                        {"path": "/new", "version": "rust-v2.0.0"})
    cli.main(["provider", "update"])
    result = json.loads(capsys.readouterr().out)
    assert calls == ["openai"]
    assert [r["status"] for r in result["providers"]] == ["UPDATED", "SKIPPED"]
    with pytest.raises(SystemExit) as exc:
        cli.main(["provider", "update", "claude"])
    assert exc.value.code == 1
    assert json.loads(capsys.readouterr().out)["providers"][0]["status"] == "BLOCKED"


def test_metadata_token_is_origin_scoped_and_not_redirected(monkeypatch):
    import urllib.request
    sent = []
    class Opener:
        def open(self, request, timeout):
            sent.append(request)
    monkeypatch.setattr(urllib.request, "build_opener", lambda *a: Opener())
    runtime._open("https://api.github.com/repos/openai/codex/releases/latest", metadata_token="synthetic")
    assert sent[0].get_header("Authorization") == "Bearer synthetic"
    redirected = runtime._Redirect().redirect_request(sent[0], None, 302, "redirect", {},
                                                       "https://github.com/openai/codex")
    assert redirected.get_header("Authorization") is None
    with pytest.raises(ValueError, match="GitHub API"):
        runtime._open("https://github.com/openai/codex", metadata_token="synthetic")


def test_public_install_routes_to_internal_provider(capsys, monkeypatch):
    monkeypatch.setattr(runtime, "_platform_asset", lambda p: "official")
    calls = []
    monkeypatch.setattr(runtime, "install_runtime", lambda provider, version, **kw:
                        calls.append((provider, version)) or {"version": version})
    cli.main(["provider", "install", "codex", "--version", "0.180.0"])
    assert calls == [("openai", "0.180.0")]
    assert json.loads(capsys.readouterr().out)["version"] == "0.180.0"


def test_health_does_not_probe_account_with_secret(capsys, monkeypatch):
    from bridge.accounts import Account
    monkeypatch.setattr(runtime, "resolve_provider",
                        lambda *a: "/trusted/claude" if a[1] == "anthropic" else None)
    monkeypatch.setattr(cli, "_provider_account",
                        lambda *a: Account("claude-work", None, "anthropic", token_env="SENSITIVE"))
    monkeypatch.setattr(cli, "login_status", lambda *a, **k: pytest.fail("credential probe"))
    cli.main(["provider", "health", "claude", "--json"])
    row, = json.loads(capsys.readouterr().out)
    assert row["auth_status"] == "NOT_CHECKED"
