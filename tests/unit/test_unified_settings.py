"""Version 2 settings: canonical ownership, migration safety, private login bindings."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest
import yaml

from bridge import cli, orchestrator, project_settings
from bridge.accounts import load_registry
from bridge.config import SETTINGS_FILE, load_config, load_project_settings
from bridge.registry import registry_dir


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path / "project"
    (root / ".aok").mkdir(parents=True)
    monkeypatch.setattr(cli, "find_root", lambda: root)
    return root


def data():
    return {"version": 2, "runtime": {}, "orchestration": {
        "accounts": {"local": {"provider": "openai"}},
        "agents": {"codex": {"adapter": "codex-cli", "account": "local"},
                   "client": {"adapter": "client"}},
        "roles": {"executor": "codex", "reviewer": "client"},
        "workflow": {"stages": ["execute", "test", "review"]},
    }}


def write(root, raw):
    (root / SETTINGS_FILE).write_text(yaml.safe_dump(raw))


def current(root):
    return yaml.safe_load((root / SETTINGS_FILE).read_text())


def test_single_file_mutations(workspace):
    write(workspace, data())
    before = (workspace / SETTINGS_FILE).read_bytes()
    args = argparse.Namespace(key="accounts.local.max_concurrency", value="2", apply=False)
    out = cli._config_change(args, unset=False)
    assert out["file"] == SETTINGS_FILE and out["changed"]
    assert (workspace / SETTINGS_FILE).read_bytes() == before
    args.apply = True
    cli._config_change(args, unset=False)
    assert current(workspace)["orchestration"]["accounts"]["local"]["max_concurrency"] == 2
    after = orchestrator.load(workspace, load_config(workspace))
    assert after.accounts["local"].max_concurrency == 2
    assert not (workspace / ".aok/orchestrator.yaml").exists()
    assert not (workspace / ".aok/accounts.yaml").exists()
    with pytest.raises(ValueError, match="settings.yaml"):
        cli._config_change(argparse.Namespace(key="accounts.local.home", value="/private/home", apply=True),
                           unset=False)
    assert current(workspace)["orchestration"]["accounts"]["local"].get("home") is None


def test_account_and_agent_commands_stay_canonical(workspace):
    write(workspace, data())
    registry = registry_dir()
    registry.mkdir(parents=True, exist_ok=True)
    (registry / "accounts.json").write_text(json.dumps({"reviewer-login": {"provider": "anthropic", "home": None}}))
    cli._project_account_add(argparse.Namespace(name="review-account", agent=None, login="reviewer-login",
        provider=None, home=None, credential=None, token_env=None, credential_kind="oauth_token",
        five_hour_pct=None, weekly_pct=None, model=None, executor=False))
    cli._project_agent_add(argparse.Namespace(agent="reviewer-agent", account="review-account",
        model=None, role="reviewer", default=True, allow_bash=False, apply=True))
    cli._project_account_limits(argparse.Namespace(name="review-account", five_hour_pct=80,
        weekly_pct=None, clear=False))
    result = current(workspace)["orchestration"]
    assert result["accounts"]["review-account"] == {"login": "reviewer-login", "limits": {"five_hour_pct": 80}}
    assert result["roles"]["reviewer"]["default"] == "reviewer-agent"
    assert not (workspace / ".aok/accounts.yaml").exists()


def test_v2_mixed_duplicate_or_unknown_inputs_fail_closed(workspace):
    write(workspace, data())
    sidecar = workspace / ".aok/accounts.yaml"
    sidecar.write_text("accounts: {}\n")
    original = (workspace / SETTINGS_FILE).read_bytes()
    with pytest.raises(ValueError, match="ambiguous"):
        load_project_settings(workspace)
    with pytest.raises(ValueError, match="conflicting"):
        project_settings.plan_migration(workspace)
    assert (workspace / SETTINGS_FILE).read_bytes() == original
    sidecar.unlink()
    invalid = data()
    invalid["orchestration"]["unknown_policy"] = True
    write(workspace, invalid)
    with pytest.raises(ValueError, match="settings.yaml"):
        orchestrator.load(workspace, load_config(workspace))
    (workspace / SETTINGS_FILE).write_text("version: 2\nversion: 2\n")
    with pytest.raises(ValueError, match="duplicate"):
        load_project_settings(workspace)


def test_v1_migration_preserves_effective_state_and_private_homes(workspace, tmp_path):
    home = tmp_path / "private-user-home"
    write(workspace, {"version": 1, "runtime": {"verify_timeout_s": 55}})
    (workspace / ".aok/orchestrator.yaml").write_text(yaml.safe_dump({
        "agents": {"cx": {"adapter": "codex-cli", "account": "work"}},
        "roles": {"executor": "cx", "reviewer": "cx"},
        "workflow": {"stages": ["execute", "test"], "verify_sandbox": "strict"},
    }))
    (workspace / ".aok/accounts.yaml").write_text(yaml.safe_dump(
        {"accounts": {"work": {"provider": "openai", "home": str(home)}}}))
    before = orchestrator.load(workspace, load_config(workspace)).model_dump()
    original = project_settings.snapshot(workspace)
    preview = cli._config_migrate(argparse.Namespace(apply=False))
    assert preview["changed"] and not preview["applied"]
    assert project_settings.snapshot(workspace) == original
    assert not (registry_dir() / "accounts.json").exists()
    done = cli._config_migrate(argparse.Namespace(apply=True))
    assert done["applied"]
    assert str(home) not in (workspace / SETTINGS_FILE).read_text()
    assert current(workspace)["orchestration"]["accounts"]["work"]["login"] == "work"
    assert load_registry()["work"]["home"] == str(home)
    assert orchestrator.load(workspace, load_config(workspace)).model_dump() == before
    for name in ("orchestrator.yaml", "accounts.yaml", "settings.yaml"):
        assert (Path(done["backup"]) / name).read_bytes() == original[f".aok/{name}"]
    assert not cli._config_migrate(argparse.Namespace(apply=True))["changed"]


def test_migration_snapshot_change_rolls_back_registry(workspace, tmp_path):
    write(workspace, {"version": 1, "runtime": {}})
    (workspace / ".aok/orchestrator.yaml").write_text(yaml.safe_dump({
        "agents": {"cx": {"adapter": "codex-cli", "account": "work"}},
        "roles": {"executor": "cx", "reviewer": "cx"}}))
    (workspace / ".aok/accounts.yaml").write_text(yaml.safe_dump(
        {"accounts": {"work": {"provider": "openai", "home": str(tmp_path / "home")}}}))
    original, changes, _, registry_before, registry_after = project_settings.plan_migration(workspace)
    (workspace / SETTINGS_FILE).write_text("version: 1\nruntime: {verify_timeout_s: 60}\n")
    with pytest.raises(ValueError, match="changed during planning"):
        project_settings.with_registry(registry_before, registry_after,
            lambda: cli._write_config_changes(workspace, changes, original))
    assert not (registry_dir() / "accounts.json").exists()
    assert current(workspace)["runtime"]["verify_timeout_s"] == 60
    assert (workspace / ".aok/accounts.yaml").exists()


def test_abrupt_migration_retry_after_registry_binding(workspace, tmp_path):
    """A real process exit releases registry lock; retry reuses the unconsumed binding."""
    import subprocess
    import sys

    write(workspace, {"version": 1, "runtime": {}})
    (workspace / ".aok/orchestrator.yaml").write_text(yaml.safe_dump({
        "agents": {"cx": {"adapter": "codex-cli", "account": "work"}},
        "roles": {"executor": "cx", "reviewer": "cx"}}))
    (workspace / ".aok/accounts.yaml").write_text(yaml.safe_dump(
        {"accounts": {"work": {"provider": "openai", "home": str(tmp_path / "home")}}}))
    originals = project_settings.snapshot(workspace)
    child = """
import os, sys
from pathlib import Path
from bridge.project_settings import plan_migration, with_registry
root = Path(sys.argv[1])
_, _, _, before, after = plan_migration(root)
with_registry(before, after, lambda: os._exit(23))
"""
    execution = subprocess.run([sys.executable, "-c", child, str(workspace)], check=False)
    assert execution.returncode == 23
    assert project_settings.snapshot(workspace) == originals
    assert set(load_registry()) == {"work"}
    assert cli._config_migrate(argparse.Namespace(apply=True))["applied"]
    assert set(load_registry()) == {"work"}
    assert current(workspace)["orchestration"]["accounts"]["work"]["login"] == "work"


def test_abrupt_migration_after_settings_write_holds_mixed_authority(workspace, tmp_path):
    """Actual kill-point after atomic canonical write: loader refuses until owner recovery."""
    import subprocess
    import sys

    write(workspace, {"version": 1, "runtime": {"verify_timeout_s": 70}})
    (workspace / ".aok/orchestrator.yaml").write_text(yaml.safe_dump({
        "agents": {"cx": {"adapter": "codex-cli", "account": "work"}},
        "roles": {"executor": "cx", "reviewer": "cx"}}))
    (workspace / ".aok/accounts.yaml").write_text(yaml.safe_dump(
        {"accounts": {"work": {"provider": "openai", "home": str(tmp_path / "home")}}}))
    original = project_settings.snapshot(workspace)
    child = """
import os, sys
from pathlib import Path
from bridge import cli, install
from bridge.project_settings import plan_migration, with_registry
root = Path(sys.argv[1])
original, changes, _, before, after = plan_migration(root)
atomic = install._atomic_write
def interrupt(path, data, mode=None):
    atomic(path, data, mode)
    if path == root / ".aok/settings.yaml":
        os._exit(24)
install._atomic_write = interrupt
with_registry(before, after, lambda: cli._write_config_changes(root, changes, original))
"""
    execution = subprocess.run([sys.executable, "-c", child, str(workspace)], check=False)
    assert execution.returncode == 24
    with pytest.raises(ValueError, match="ambiguous"):
        load_project_settings(workspace)
    backups = list((workspace / ".aok").glob("backup-*"))
    assert len(backups) == 1
    for name in ("settings.yaml", "orchestrator.yaml", "accounts.yaml"):
        assert (backups[0] / name).read_bytes() == original[f".aok/{name}"]
    # Explicit owner-reviewed restoration of the original config. No automatic overwrite.
    (workspace / SETTINGS_FILE).write_bytes((backups[0] / "settings.yaml").read_bytes())
    assert project_settings.snapshot(workspace) == original
    assert cli._config_migrate(argparse.Namespace(apply=True))["applied"]
    assert load_project_settings(workspace).version == 2
    assert set(load_registry()) == {"work"}
