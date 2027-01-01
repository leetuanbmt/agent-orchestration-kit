"""Canonical settings and intentional legacy migration: one active namespace."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from bridge import cli, install, orchestrator
from bridge.config import (AI_DIR, LEGACY_AI_DIR, LEGACY_SETTINGS, SETTINGS_FILE,
                           config_dir, load_config, load_project_settings)


def write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_authoritative_yaml_with_integrations(tmp_path):
    write(tmp_path, SETTINGS_FILE, "version: 1\nruntime: {network_retries: 2}\nintegrations:\n  hosts: {codex: {format: workspace}}\n")
    assert config_dir(tmp_path) == AI_DIR
    cfg = load_config(tmp_path)
    assert cfg.network_retries == 2 and cfg.source_file == SETTINGS_FILE
    settings = load_project_settings(tmp_path)
    assert settings.integrations.selected("codex").format == "workspace"
    assert settings.integrations.selected("claude") is None


@pytest.mark.parametrize("text", [
    "version: 1\nversion: 1\n",
    "version: 1\nruntime: {network_retries: 1, network_retries: 2}\n",
    "version: true\n",
    "version: '1'\n",
    "version: 1\nunknown: true\n",
    "version: 1\nruntime: {api_key: invisible}\n",
    "version: 1\nintegrations: {hosts: {x: {enabled: true}}}\n",
    "version: 1\nruntime: &a {network_retries: 2}\n",
    "version: 1\nruntime: !!python/object/apply:os.system [false]\n",
])
def test_reject_invalid_yaml(tmp_path, text):
    write(tmp_path, SETTINGS_FILE, text)
    with pytest.raises(ValueError, match="settings.yaml"):
        load_config(tmp_path)


def test_no_silent_cross_namespace_merge(tmp_path):
    write(tmp_path, SETTINGS_FILE, "version: 1\n")
    write(tmp_path, f"{LEGACY_AI_DIR}/accounts.yaml", "accounts: {}\n")
    with pytest.raises(ValueError, match="ambiguous"):
        load_config(tmp_path)
    with pytest.raises(ValueError, match="ambiguous"):
        load_project_settings(tmp_path)


def test_symlinked_settings_rejected(tmp_path):
    target = write(tmp_path, "elsewhere.yaml", "version: 1\n")
    path = tmp_path / SETTINGS_FILE
    path.parent.mkdir(parents=True)
    try:
        path.symlink_to(target)
    except OSError:
        pytest.skip("symlinks unavailable")
    with pytest.raises(ValueError, match="regular file"):
        load_config(tmp_path)


def test_migration_preview_and_apply(tmp_path, monkeypatch):
    raw = '{\n  "network_retries": 2, "verify_sandbox": "none"\n}\n'
    old = write(tmp_path, LEGACY_SETTINGS, raw)
    unrelated = write(tmp_path, f"{LEGACY_AI_DIR}/notes.txt", "keep me\n")
    monkeypatch.setattr(cli, "find_root", lambda *a, **k: tmp_path)
    assert config_dir(tmp_path) == LEGACY_AI_DIR
    before = load_config(tmp_path).model_dump()
    result = cli._config_migrate(argparse.Namespace(apply=False))
    assert result["changed"] and not result["applied"] and SETTINGS_FILE in result
    assert old.read_text() == raw and not (tmp_path / SETTINGS_FILE).exists()
    assert "network_retries" not in str(result)  # don't dump config contents
    result = cli._config_migrate(argparse.Namespace(apply=True))
    assert result["applied"] and result["removed"] == [LEGACY_SETTINGS]
    assert not old.exists() and unrelated.read_text() == "keep me\n"
    assert (Path(result["backup"]) / "config.json").read_text() == raw
    assert load_config(tmp_path).model_dump() == before
    assert load_project_settings(tmp_path) is not None
    assert not cli._config_migrate(argparse.Namespace(apply=True))["changed"]


def test_migration_rolls_back_if_legacy_removal_fails(tmp_path, monkeypatch):
    old = write(tmp_path, LEGACY_SETTINGS, '{"network_retries": 2}')
    monkeypatch.setattr(cli, "find_root", lambda *a, **k: tmp_path)
    original_unlink = Path.unlink
    def fail(path, *a, **kw):
        if path == old:
            raise OSError("injected failure")
        return original_unlink(path, *a, **kw)
    monkeypatch.setattr(Path, "unlink", fail)
    with pytest.raises(OSError, match="injected"):
        cli._config_migrate(argparse.Namespace(apply=True))
    assert not (tmp_path / SETTINGS_FILE).exists() and load_config(tmp_path).network_retries == 2
    backups = list((tmp_path / AI_DIR).glob("backup-*"))
    assert len(backups) == 1 and (backups[0] / "config.json").read_bytes() == old.read_bytes()


def test_legacy_edit_refused_until_migration(tmp_path, monkeypatch):
    old = write(tmp_path, LEGACY_SETTINGS, '{"network_retries": 2}')
    monkeypatch.setattr(cli, "find_root", lambda *a, **k: tmp_path)
    with pytest.raises(ValueError, match="migrate"):
        cli._config_change(argparse.Namespace(key="network_retries", value="1", apply=True), False)
    assert json.loads(old.read_text()) == {"network_retries": 2}
    assert not (tmp_path / SETTINGS_FILE).exists()


def test_config_set_preserves_other_sections(tmp_path, monkeypatch):
    write(tmp_path, SETTINGS_FILE, "version: 1\nintegrations:\n  hosts: {codex: {format: workspace}}\n")
    monkeypatch.setattr(cli, "find_root", lambda *a, **k: tmp_path)
    out = cli._config_change(argparse.Namespace(key="runtime.network_retries", value="2", apply=True), False)
    assert out["file"] == SETTINGS_FILE and load_config(tmp_path).network_retries == 2
    assert load_project_settings(tmp_path).integrations.selected("codex") is not None
    assert not (tmp_path / LEGACY_SETTINGS).exists()

@pytest.mark.parametrize("runtime", [
    {"accounts": {"work": {"codex_home": "/private/machine/home"}}},
    {"auto_switch": {"enabled": True}},
    {"auto_switch": {"min_remaining_pct": 15}},
])
def test_custom_legacy_routing_migration_blocked(tmp_path, monkeypatch, runtime):
    raw = json.dumps(runtime)
    old = write(tmp_path, LEGACY_SETTINGS, raw)
    monkeypatch.setattr(cli, "find_root", lambda *a, **k: tmp_path)
    for apply in (False, True):
        with pytest.raises(ValueError, match="owner-reviewed local profile") as exc:
            cli._config_migrate(argparse.Namespace(apply=apply))
        assert "/private/machine/home" not in str(exc.value)
        assert old.read_text() == raw and not (tmp_path / AI_DIR).exists()
