"""Real filesystem installer integrity tests on the host platform."""

import json
import os
from pathlib import Path
import stat
import subprocess
import sys

import pytest

from bridge import install


def setup_project(repo):
    original = b'{"mcpServers":{"fixture":{"command":"echo","env":{"MARKER":"dummy-example"}}}}\r\n'
    (repo / ".mcp.json").write_bytes(original)
    (repo / ".mcp.json").chmod(0o640)
    return original


def assert_no_journal(repo):
    assert not install._journal_path(install._manifest_path(repo)).exists()


def test_private_backup_and_portable_paths(repo):
    original = setup_project(repo)
    changed = install.install(repo)
    manifest = install._manifest_path(repo)
    backup, = (repo / ".aok").glob("backup-*")
    assert (backup / ".mcp.json").read_bytes() == original
    assert all("\\" not in path for path in changed)
    assert all("\\" not in path for path in json.loads(manifest.read_text())["files"])
    if os.name != "nt":
        assert stat.S_IMODE(backup.stat().st_mode) == 0o700
        assert stat.S_IMODE((backup / ".mcp.json").stat().st_mode) == 0o600
        assert stat.S_IMODE(manifest.stat().st_mode) == 0o600
        assert stat.S_IMODE((repo / ".mcp.json").stat().st_mode) == 0o640
    assert install.install(repo) == []
    install.uninstall(repo)
    assert (repo / ".mcp.json").read_bytes() == original
    assert_no_journal(repo)


def test_interrupted_file_replace_restores_originals(repo, monkeypatch):
    original = setup_project(repo)
    replace = os.replace

    def fail_second(src, dest):
        if Path(dest) == repo / ".claude/settings.json":
            raise OSError("injected write failure")
        return replace(src, dest)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail_second)
        with pytest.raises(OSError, match="injected write failure"):
            install.install(repo)
    assert (repo / ".mcp.json").read_bytes() == original
    assert not (repo / ".claude/settings.json").exists()
    assert not install._manifest_path(repo).exists()
    assert_no_journal(repo)
    assert not list(repo.rglob(".bridge-install-*.tmp"))
    install.install(repo)
    install.uninstall(repo)
    assert (repo / ".mcp.json").read_bytes() == original


def test_failed_upgrade_manifest_preserves_previous_install(repo, monkeypatch):
    original = setup_project(repo)
    install.install(repo)
    existing = (repo / ".mcp.json").read_bytes()
    manifest = install._manifest_path(repo)
    old_manifest = manifest.read_bytes()
    replace = os.replace

    def fail_manifest(src, dest):
        if Path(dest) == manifest:
            raise OSError("fixture: cannot commit manifest")
        return replace(src, dest)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail_manifest)
        with pytest.raises(OSError, match="cannot commit manifest"):
            install.install(repo, force=True, server=install.tool_server())
    assert (repo / ".mcp.json").read_bytes() == existing
    assert manifest.read_bytes() == old_manifest
    assert_no_journal(repo)
    install.uninstall(repo)
    assert (repo / ".mcp.json").read_bytes() == original


def crash_after_first_write(repo):
    # Exit the child process rather than raising a catchable exception. The journal
    # and backup must survive and a new process must release the OS lock on exit.
    code = """
from pathlib import Path
from bridge import install
import os, sys
root = Path(sys.argv[1])
write = install._atomic_write
def crash(path, data, mode=None):
    write(path, data, mode)
    if path == root / '.mcp.json':
        os._exit(17)
install._atomic_write = crash
install.install(root)
"""
    result = subprocess.run([sys.executable, "-c", code, str(repo)], cwd=install.KIT,
                            capture_output=True, timeout=15, check=False)
    assert result.returncode == 17, result.stderr.decode(errors="replace")
    assert install._journal_path(install._manifest_path(repo)).exists()


def test_new_init_recovers_abrupt_process_exit(repo):
    original = setup_project(repo)
    crash_after_first_write(repo)
    assert (repo / ".mcp.json").read_bytes() != original
    install.install(repo)
    assert_no_journal(repo)
    install.uninstall(repo)
    assert (repo / ".mcp.json").read_bytes() == original


def test_recovery_refuses_independent_edit(repo):
    setup_project(repo)
    crash_after_first_write(repo)
    user_edit = b'{"user":"edited independently"}\n'
    (repo / ".mcp.json").write_bytes(user_edit)
    with pytest.raises(ValueError, match="files changed independently"):
        install.install(repo)
    assert (repo / ".mcp.json").read_bytes() == user_edit
    assert install._journal_path(install._manifest_path(repo)).exists()


def test_legacy_windows_manifest_upgrade_preserves_original_and_hash(repo, tmp_path):
    """Pre-port Windows installs serialized skill paths with backslashes."""
    import shutil
    kit = tmp_path / "new-kit"
    shutil.copytree(install.KIT / ".claude", kit / ".claude")
    shutil.copytree(install.KIT / "templates", kit / "templates")
    name = ".claude/skills/agent-orchestration/SKILL.md"
    path = repo / name
    path.parent.mkdir(parents=True)
    original = b"owner skill before first installation\n"
    path.write_bytes(original)
    install.install(repo, force=True)
    manifest_path = install._manifest_path(repo)
    manifest = json.loads(manifest_path.read_bytes())
    manifest["files"][name.replace("/", "\\")] = manifest["files"].pop(name)
    manifest_path.write_bytes(install._dump(manifest))
    new_data = (kit / name).read_bytes() + b"\nUpdated managed skill.\n"
    (kit / name).write_bytes(new_data)
    # No --force: ownership still follows the original exact hash.
    install.install(repo, kit=kit, server=install.uv_server())
    assert path.read_bytes() == new_data
    assert name in json.loads(manifest_path.read_bytes())["files"]
    assert install.install(repo, kit=kit, server=install.uv_server()) == []
    install.uninstall(repo)
    assert path.read_bytes() == original


def test_legacy_windows_manifest_rejects_ambiguous_keys_and_user_edit(repo):
    name = ".claude/skills/agent-orchestration/SKILL.md"
    legacy = name.replace("/", "\\")
    install.install(repo)
    manifest_path = install._manifest_path(repo)
    manifest = json.loads(manifest_path.read_bytes())
    manifest["files"][legacy] = dict(manifest["files"][name])
    manifest_path.write_bytes(install._dump(manifest))
    with pytest.raises(ValueError, match="Ambiguous legacy"):
        install.install(repo)
    manifest["files"].pop(name)
    manifest_path.write_bytes(install._dump(manifest))
    (repo / name).write_bytes(b"independent owner edit")
    with pytest.raises(SystemExit, match="Conflicting file"):
        install.install(repo)
    assert (repo / name).read_bytes() == b"independent owner edit"


def _legacy_managed_server(repo, monkeypatch):
    """Represent the pre-rename managed MCP entry and its historical manifest."""
    with monkeypatch.context() as patch:
        patch.setattr(install, "NAME", "agent-bridge")
        install.install(repo, server=install.tool_server())
    path = install._manifest_path(repo)
    manifest = json.loads(path.read_bytes())
    manifest["json"][".mcp.json"].pop("server_name", None)
    path.write_bytes(install._dump(manifest))
    return path


def test_aok_migrates_owned_server_without_moving_state(repo, monkeypatch):
    original = setup_project(repo)
    manifest = _legacy_managed_server(repo, monkeypatch)
    state = manifest.parent / "identity.fixture"
    state.write_bytes(b"preserve old state directory")
    install.install(repo, server=install.tool_server())
    config = json.loads((repo / ".mcp.json").read_bytes())
    assert config["mcpServers"] == {
        "fixture": json.loads(original)["mcpServers"]["fixture"],
        "aok": install.tool_server(),
    }
    assert json.loads((repo / ".claude/settings.json").read_bytes())["enabledMcpjsonServers"] == ["aok"]
    assert install.install(repo, server=install.tool_server()) == []
    assert state.read_bytes() == b"preserve old state directory"
    install.uninstall(repo)
    assert (repo / ".mcp.json").read_bytes() == original


def test_aok_refuses_modified_legacy_server(repo, monkeypatch):
    manifest = _legacy_managed_server(repo, monkeypatch)
    path = repo / ".mcp.json"
    config = json.loads(path.read_bytes())
    config["mcpServers"]["agent-bridge"] = {"command": "owner-custom-server"}
    before = install._dump(config)
    path.write_bytes(before)
    old_manifest = manifest.read_bytes()
    with pytest.raises(SystemExit, match="Conflicting managed agent-bridge"):
        install.install(repo, server=install.tool_server())
    assert path.read_bytes() == before and manifest.read_bytes() == old_manifest


def test_aok_uninstall_recognizes_unmigrated_manifest(repo, monkeypatch):
    original = setup_project(repo)
    _legacy_managed_server(repo, monkeypatch)
    install.uninstall(repo)
    assert (repo / ".mcp.json").read_bytes() == original


def test_init_preserves_legacy_without_seeding_conflicting_yaml(repo, capsys):
    legacy = repo / ".ai/config.json"
    legacy.parent.mkdir()
    original = b'{"verify_timeout_s": 1500}\n'
    legacy.write_bytes(original)
    install.install(repo)
    assert legacy.read_bytes() == original
    assert not (repo / ".aok/settings.yaml").exists()
    assert "aok config-migrate --apply" in capsys.readouterr().err
    install.uninstall(repo)
    assert legacy.read_bytes() == original


def test_init_refuses_both_config_sources_without_writes(repo):
    legacy = repo / ".ai/config.json"
    legacy.parent.mkdir()
    legacy.write_text("{}")
    yaml_path = repo / ".aok/settings.yaml"
    yaml_path.parent.mkdir()
    yaml_path.write_bytes(install.DEFAULT_SETTINGS)
    with pytest.raises(SystemExit, match="Mixed .aok and .ai active configuration"):
        install.install(repo)
    assert legacy.read_text() == "{}"
    assert yaml_path.read_bytes() == install.DEFAULT_SETTINGS
    assert not (repo / "AGENTS.md").exists()
    assert not install._manifest_path(repo).exists()


@pytest.mark.parametrize("format_name", ["workspace", "plugin", "disabled"])
def test_installer_respects_selected_claude_mode_and_preserves_owner_config(repo, format_name):
    yaml_path = repo / ".aok/settings.yaml"
    selection = ("enabled: false" if format_name == "disabled" else
                 "enabled: true\n      format: " + format_name)
    original = ("# Owner instructions\nversion: 1\nruntime: {}\nintegrations:\n  hosts:\n"
                "    claude:\n      " + selection +
                "\n    codex:\n      enabled: true\n      format: workspace\n"
                "    antigravity:\n      enabled: true\n      format: workspace\n").encode()
    yaml_path.parent.mkdir()
    yaml_path.write_bytes(original)
    install.install(repo)
    assert (repo / "AGENTS.md").is_file()
    assert (repo / ".claude/skills/agent-orchestration/SKILL.md").exists() == (format_name == "workspace")
    assert (repo / ".mcp.json").exists() == (format_name == "workspace")
    assert (repo / "CLAUDE.md").exists() == (format_name == "workspace")
    assert not (repo / ".agents").exists()  # other hosts staged, never silently installed
    assert yaml_path.read_bytes() == original
    assert install.install(repo) == []
    install.uninstall(repo)
    assert yaml_path.read_bytes() == original


def test_owner_change_to_plugin_requires_uninstall_and_keeps_yaml(repo):
    install.install(repo)
    yaml_path = repo / ".aok/settings.yaml"
    edited = install.DEFAULT_SETTINGS.replace(b"format: workspace", b"format: plugin")
    yaml_path.write_bytes(edited)
    with pytest.raises(SystemExit, match="run aok uninstall"):
        install.install(repo)
    assert (repo / ".claude/skills/agent-orchestration/SKILL.md").exists()
    install.uninstall(repo)
    assert yaml_path.read_bytes() == edited
    install.install(repo)
    assert not (repo / ".claude/skills/agent-orchestration/SKILL.md").exists()
    assert yaml_path.read_bytes() == edited


def test_claude_imports_portable_policy_without_duplicate_and_preserves_edits(repo):
    claude = repo / "CLAUDE.md"
    agents = repo / "AGENTS.md"
    original_claude = b"# Claude-specific\n@AGENTS.md\nDo not change owner policy\n"
    original_agents = b"# Existing project\nPayments require owner approval\n"
    claude.write_bytes(original_claude)
    agents.write_bytes(original_agents)
    install.install(repo)
    assert claude.read_bytes().startswith(original_claude)
    assert claude.read_bytes().count(b"@AGENTS.md") == 1
    assert agents.read_bytes().startswith(original_agents)
    for path in (claude, agents):
        with path.open("ab") as stream:
            stream.write(b"Owner addition after install\n")
    install.uninstall(repo)
    assert b"Owner addition after install" in claude.read_bytes()
    assert b"Owner addition after install" in agents.read_bytes()
    assert install.START not in claude.read_bytes()
    assert install.START not in agents.read_bytes()
    assert claude.read_bytes().count(b"@AGENTS.md") == 1


def test_claude_modified_managed_block_is_not_overwritten_or_removed(repo):
    claude = repo / "CLAUDE.md"
    install.install(repo)
    edited = claude.read_bytes().replace(b"@AGENTS.md", b"Owner change within managed block")
    claude.write_bytes(edited)
    with pytest.raises(SystemExit, match="Conflicting managed CLAUDE.md"):
        install.install(repo)
    assert claude.read_bytes() == edited
    install.uninstall(repo)
    assert claude.read_bytes() == edited


def test_invalid_yaml_rejected_before_installation(repo):
    path = repo / ".aok/settings.yaml"
    path.parent.mkdir()
    path.write_bytes(b"version: 1\nversion: 1\n")
    with pytest.raises(SystemExit, match="duplicate YAML mapping key"):
        install.install(repo)
    assert path.read_bytes() == b"version: 1\nversion: 1\n"
    assert not (repo / ".mcp.json").exists()
    assert not (repo / "AGENTS.md").exists()


def test_installed_claude_skill_recovery_contract_and_portable_policy(repo):
    install.install(repo)
    skill = (repo / ".claude/skills/agent-orchestration/SKILL.md").read_text()
    assert "external_effect" in skill and "UNKNOWN/COMMITTED" in skill
    assert "fresh session" in skill and "outside the AOK writer lock" in skill
    assert "without creating, resuming or delegating additional AOK tasks" in skill
    assert (repo / "CLAUDE.md").read_text().count("@AGENTS.md") == 1
    portable = (repo / "AGENTS.md").read_text()
    assert "explicitly orchestrated work" in portable and "Read-only discovery" in portable


def test_example_import_is_not_a_real_claude_policy_import(repo):
    claude = repo / "CLAUDE.md"
    original = b"# Example only\n```text\n@AGENTS.md\n```\n<!-- @AGENTS.md -->\n"
    claude.write_bytes(original)
    install.install(repo)
    managed = claude.read_bytes().split(install.START)[1].split(install.END)[0]
    assert b"\n@AGENTS.md\n" in managed
    install.uninstall(repo)
    assert claude.read_bytes() == original


@pytest.mark.parametrize("legacy_name", ["accounts.yaml", "orchestrator.yaml"])
def test_legacy_only_routing_files_do_not_seed_new_namespace(repo, legacy_name, capsys):
    legacy = repo / ".ai" / legacy_name
    legacy.parent.mkdir()
    original = b"# existing local routing settings\n"
    legacy.write_bytes(original)
    install.install(repo)
    assert legacy.read_bytes() == original
    assert not (repo / ".aok").exists()
    assert "aok config-migrate --apply" in capsys.readouterr().err
    install.uninstall(repo)
    assert legacy.read_bytes() == original


def test_default_uninstall_keeps_seeded_project_policy_and_private_data(repo):
    install.install(repo)
    policy = repo / ".aok/settings.yaml"
    original = policy.read_bytes()
    subprocess.run(["git", "-C", str(repo), "add", ".aok/settings.yaml"], check=True)
    private = repo / ".aok" / "private-state.txt"
    private.write_text("local-only fixture")
    install.uninstall(repo)
    assert policy.read_bytes() == original
    assert private.read_text() == "local-only fixture"
    ignored = subprocess.run(["git", "-C", str(repo), "check-ignore", "-q", str(private)])
    assert ignored.returncode == 0


def test_uninstall_preserves_policy_from_older_manifest(repo):
    install.install(repo)
    policy = repo / ".aok/settings.yaml"
    original = policy.read_bytes()
    import hashlib
    manifest = install._manifest_path(repo)
    old = json.loads(manifest.read_bytes())
    old["files"][".aok/settings.yaml"] = {"original": None,
                                         "sha256": hashlib.sha256(original).hexdigest()}
    manifest.write_bytes(install._dump(old))
    install.uninstall(repo)
    assert policy.read_bytes() == original


def test_init_rejects_symlinked_settings_directory(repo):
    unrelated = repo / "owner-dir"
    unrelated.mkdir()
    try:
        (repo / ".aok").symlink_to(unrelated, target_is_directory=True)
    except OSError:
        pytest.skip("host cannot create directory symlinks")
    with pytest.raises(SystemExit, match="Refusing symlink"):
        install.install(repo)
    assert not list(unrelated.iterdir())
    assert not (repo / "AGENTS.md").exists()


def test_existing_legacy_install_metadata_remains_reversible_after_migration(repo):
    legacy = repo / ".ai/config.json"
    legacy.parent.mkdir()
    legacy.write_text("{}")
    unrelated = legacy.parent / "owner-notes.txt"
    unrelated.write_text("keep")
    install.install(repo)
    manifest_path = install._manifest_path(repo)
    before = json.loads(manifest_path.read_bytes())
    assert ".ai/.gitignore" in before["files"]
    # The migration command owns moving the known configuration files and restoring
    # failed writes; here verify installer ownership survives the namespace switch.
    legacy.unlink()
    canonical = repo / ".aok/settings.yaml"
    canonical.parent.mkdir()
    canonical.write_bytes(install.DEFAULT_SETTINGS)
    install.install(repo)
    after = json.loads(manifest_path.read_bytes())
    assert ".ai/.gitignore" in after["files"]
    assert ".aok/.gitignore" in after["files"]
    install.uninstall(repo)
    assert canonical.read_bytes() == install.DEFAULT_SETTINGS
    assert unrelated.read_text() == "keep"
    assert not (repo / "AGENTS.md").exists()
    assert not (repo / ".mcp.json").exists()


# @pt.id KIT-SETUP-CLAUDE-EDIT-UPGRADE
# @pt.item Retire inert path-scoped Write rules
# @pt.condition Upgrade installer manifest with AOK-owned legacy entries and owner rule
# @pt.expected Only AOK-owned entries removed; Edit denies and owner settings retained, idempotent uninstall
# @pt.target bridge.install
# @pt.method integration
# @pt.legacy none
def test_upgrade_removes_only_aok_owned_inert_claude_write_rules(repo):
    """The kit retires obsolete path-scoped Write, not owner permissions."""
    settings = repo / ".claude/settings.json"
    settings.parent.mkdir(exist_ok=True)
    original = b'{"permissions":{"deny":["Write(/owner/**)"],"allow":["Read"]}}\n'
    settings.write_bytes(original)
    install.install(repo)
    obj = json.loads(settings.read_bytes())
    manifest_path = install._manifest_path(repo)
    manifest = json.loads(manifest_path.read_bytes())
    owned = manifest["json"][".claude/settings.json"]["permissions.deny"]["added"]
    legacy_rules = ["Write(/.aok/**)", "Write(/.ai/**)", "Write(~/.agent-bridge/**)"]
    # Represent the exact three entries a prior AOK installer recorded as owned.
    obj["permissions"]["deny"].extend(legacy_rules)
    owned.extend(legacy_rules)
    settings.write_bytes(install._dump(obj))
    manifest_path.write_bytes(install._dump(manifest))

    install.install(repo)
    result = json.loads(settings.read_bytes())["permissions"]
    assert result["allow"] == ["Read"]
    assert "Write(/owner/**)" in result["deny"]
    assert not any(r in result["deny"] for r in legacy_rules)
    assert all("Edit(" + r[6:] in result["deny"] for r in legacy_rules)
    assert install.install(repo) == []
    install.uninstall(repo)
    assert settings.read_bytes() == original
