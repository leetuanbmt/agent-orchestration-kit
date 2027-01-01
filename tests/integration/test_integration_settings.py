"""Canonical project integration selection and static coexistence preflight."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

from bridge import cli
from bridge.config import SETTINGS_FILE
from bridge.integrations import NAME, check_integrations, export_integration


def configure(repo: Path, hosts: str) -> None:
    (repo / SETTINGS_FILE).parent.mkdir(parents=True, exist_ok=True)
    (repo / SETTINGS_FILE).write_text("version: 1\nruntime: {}\nintegrations:\n  hosts:\n" + hosts)


def copy_payload(pack: Path, repo: Path) -> None:
    manifest = json.loads((pack / "integration-manifest.json").read_text())
    for name in manifest["sha256"]:
        if name == "README.md":
            continue
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            assert target.read_bytes() == (pack / name).read_bytes()
        else:
            shutil.copyfile(pack / name, target)


def test_legacy_exports_remain_explicit(repo, tmp_path):
    report = check_integrations(repo)
    assert report["settings"] == "LEGACY_UNDECLARED"
    assert report["ok"]
    assert report["native_installation"] == "UNVERIFIED"
    assert export_integration("codex", tmp_path / "pack", project=repo)["format"] == "workspace"


def test_selection_is_authoritative(repo, tmp_path):
    configure(repo, "    codex: {enabled: true, format: plugin}\n"
                    "    claude: {enabled: false}\n")
    assert export_integration("codex", tmp_path / "pack", project=repo)["format"] == "plugin"
    with pytest.raises(ValueError, match="not enabled"):
        export_integration("claude", tmp_path / "disabled", project=repo)
    with pytest.raises(ValueError, match="not enabled"):
        export_integration("antigravity", tmp_path / "omitted", project=repo)
    with pytest.raises(ValueError, match="format conflicts"):
        export_integration("codex", tmp_path / "wrong-format", project=repo, mode="workspace")
    assert not (tmp_path / "disabled").exists()
    assert not (tmp_path / "wrong-format").exists()


@pytest.mark.parametrize("hosts", [
    "    unknown: {enabled: true}\n",
    "    codex: {enabled: 'true'}\n",
    "    codex: {format: plugin, credentials: SECRET_CANARY}\n",
    "    codex: {format: rogue}\n",
    "    generic: {format: plugin}\n",
    "    codex: {enabled: true}\n    codex: {enabled: false}\n",
])
def test_invalid_settings_fail_closed(repo, tmp_path, hosts):
    configure(repo, hosts)
    report = check_integrations(repo)
    assert report["status"] == "BLOCKED"
    assert report["findings"][0]["code"] == "PROJECT_SETTINGS_INVALID"
    assert "SECRET_CANARY" not in json.dumps(report)
    with pytest.raises(ValueError):
        export_integration("codex", tmp_path / "out", project=repo)
    assert not (tmp_path / "out").exists()


def test_shared_workspace_formats_coexist(repo, tmp_path):
    configure(repo, "    codex: {}\n    antigravity: {}\n")
    for host in ("codex", "antigravity"):
        path = tmp_path / host
        export_integration(host, path, project=repo)
        copy_payload(path, repo)
    report = check_integrations(repo)
    assert report["ok"]
    for row in report["hosts"]:
        if row["host"] in ("codex", "antigravity"):
            assert row["workspace_status"] == "PRESENT_UNVERIFIED"
            assert row["native_installation"] == "UNVERIFIED"
    # The shared skill is a single root copy, not two competing files.
    assert not any(f["code"] == "DUPLICATE_WORKSPACE_SKILL" for f in report["findings"])


def test_shared_plugin_workspace_conflict(repo, tmp_path):
    configure(repo, "    codex: {format: plugin}\n    antigravity: {}\n")
    report = check_integrations(repo)
    assert not report["ok"]
    assert report["findings"][0]["code"] == "SHARED_SKILL_FORMAT_CONFLICT"
    with pytest.raises(ValueError, match="share the AOK skill namespace"):
        export_integration("codex", tmp_path / "out", project=repo)


def test_wrong_project_and_stale_skill_and_nested_duplicates(repo, tmp_path):
    configure(repo, "    codex: {}\n")
    pack = tmp_path / "pack"
    export_integration("codex", pack, project=repo)
    copy_payload(pack, repo)
    (repo / ".codex/config.toml").write_text(
        '[mcp_servers.aok]\ncommand = "aok"\nargs = ["serve"]\n'
        'env = { BRIDGE_PROJECT_ROOT = "/other-project", API_KEY = "SECRET_CANARY" }\n')
    skill = repo / ".agents/skills" / NAME / "SKILL.md"
    skill.write_text("stale")
    rogue = repo / "src/.agents/skills/alternate/SKILL.md"
    rogue.parent.mkdir(parents=True)
    rogue.write_text("---\nname: agent-orchestration\n---\n")
    report = check_integrations(repo)
    assert report["status"] == "BLOCKED"
    codes = {f["code"] for f in report["findings"]}
    assert {"MCP_SERVER_CONFLICT", "STALE_WORKSPACE_SKILL", "DUPLICATE_WORKSPACE_SKILL"} <= codes
    assert "SECRET_CANARY" not in json.dumps(report)


def test_unrelated_mcp_entry_and_user_rules_are_untouched(repo, tmp_path):
    configure(repo, "    codex: {}\n")
    pack = tmp_path / "pack"
    export_integration("codex", pack, project=repo)
    copy_payload(pack, repo)
    config = repo / ".codex/config.toml"
    config.write_text(config.read_text() + '\n[mcp_servers.other]\ncommand = "other"\n')
    rule = repo / "AGENTS.md"
    rule.write_text("Owner rules\n")
    before = config.read_bytes(), rule.read_bytes()
    assert check_integrations(repo)["ok"]
    assert (config.read_bytes(), rule.read_bytes()) == before


def test_settings_mode_changed_after_workspace_install(repo, tmp_path):
    configure(repo, "    claude: {}\n")
    pack = tmp_path / "pack"
    export_integration("claude", pack, project=repo)
    copy_payload(pack, repo)
    configure(repo, "    claude: {format: plugin}\n")
    assert "PLUGIN_WORKSPACE_CONFLICT" in {f["code"] for f in check_integrations(repo)["findings"]}
    configure(repo, "    claude: {enabled: false}\n")
    assert "DISABLED_HOST_PRESENT" in {f["code"] for f in check_integrations(repo)["findings"]}


@pytest.mark.skipif(sys.platform == "win32", reason="Windows symlink privileges vary")
def test_symlinked_configuration_is_not_read(repo, tmp_path):
    configure(repo, "    codex: {}\n")
    outside = tmp_path / "secret.toml"
    outside.write_text('SECRET_CANARY = "outside"')
    (repo / ".codex").mkdir()
    (repo / ".codex/config.toml").symlink_to(outside)
    report = check_integrations(repo)
    assert report["status"] == "BLOCKED"
    assert "SECRET_CANARY" not in json.dumps(report)
    assert "MCP_CONFIG_UNREADABLE" in {f["code"] for f in report["findings"]}


def test_cli_check_exit_and_json(repo, capsys):
    configure(repo, "    codex: {}\n")
    cli.main(["integrations", "check", "--project", str(repo)])
    assert json.loads(capsys.readouterr().out)["ok"]
    (repo / ".codex").mkdir()
    (repo / ".codex/config.toml").write_text("malformed!")
    with pytest.raises(SystemExit) as failure:
        cli.main(["integrations", "check", "--project", str(repo)])
    assert failure.value.code == 1
    assert json.loads(capsys.readouterr().out)["status"] == "BLOCKED"


def test_managed_claude_import_prevents_portable_rules_shadow(repo):
    from bridge import install

    configure(repo, "    claude: {}\n")
    (repo / "AGENTS.md").write_text("Owner rules\n")
    (repo / "CLAUDE.md").write_bytes(install.START + b"\nlegacy\n" + install.END)
    assert "CLAUDE_AGENTS_SHADOW" in {f["code"] for f in check_integrations(repo)["findings"]}
    (repo / "CLAUDE.md").write_bytes(install.START + b"\n@AGENTS.md\n" + install.END)
    assert check_integrations(repo)["ok"]
    configure(repo, "    codex: {}\n")
    assert "CLAUDE_WORKSPACE_INSTRUCTIONS_CONFLICT" in {
        f["code"] for f in check_integrations(repo)["findings"]}


def test_missing_worktree_execution_profile_reports_actionable_warning(repo):
    configure(repo, "    codex: {}\n    antigravity: {}\n")
    report = check_integrations(repo)
    warning = next(f for f in report["findings"] if f["code"] == "EXECUTION_PROFILE_UNCONFIGURED")
    assert warning["severity"] == "warning"
    assert warning["path"] == ".aok/orchestrator.yaml"
    assert "single-agent" in warning["action"] and "single-claude" in warning["action"]
    assert report["ok"] and report["native_installation"] == "UNVERIFIED"
    assert not (repo / warning["path"]).exists()
    # This is only a presence check; validity/auth remain config-check/health.
    (repo / warning["path"]).write_text("agents: {}\n")
    assert "EXECUTION_PROFILE_UNCONFIGURED" not in {
        finding["code"] for finding in check_integrations(repo)["findings"]}


def test_own_checkout_portable_self_host_entry(repo, tmp_path, monkeypatch):
    from bridge import install

    configure(repo, "    claude: {}\n")
    pack = tmp_path / "pack"
    export_integration("claude", pack, project=repo)
    copy_payload(pack, repo)
    config = repo / ".mcp.json"
    portable = install.uv_server(Path("${CLAUDE_PROJECT_DIR:-.}"))
    config.write_text(json.dumps({"mcpServers": {"aok": portable}}))
    assert "MCP_SERVER_CONFLICT" in {f["code"] for f in check_integrations(repo)["findings"]}

    # Simulate the checker being supplied by this same checkout. Retain the
    # real canonical kit files locally, as an editable source install would.
    (repo / ".claude/rules").mkdir(parents=True)
    (repo / ".claude/rules/orchestration.md").write_text("test")
    monkeypatch.setattr(install, "KIT", repo)
    monkeypatch.setattr(install, "CHECKOUT", True)
    report = check_integrations(repo)
    assert report["ok"]
    claude = next(row for row in report["hosts"] if row["host"] == "claude")
    assert claude["workspace_status"] == "PRESENT_UNVERIFIED"
    assert claude["native_installation"] == "UNVERIFIED"

    portable["env"]["BRIDGE_PROJECT_ROOT"] = "/other-project"
    config.write_text(json.dumps({"mcpServers": {"aok": portable}}))
    assert "MCP_SERVER_CONFLICT" in {f["code"] for f in check_integrations(repo)["findings"]}
