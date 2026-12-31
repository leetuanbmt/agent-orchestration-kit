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
    backup, = (repo / ".ai").glob("backup-*")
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
