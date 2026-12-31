"""Exported host metadata is parseable, project-bound, and uses the installed skill."""
import hashlib
import json
from pathlib import Path
import tomllib

import pytest

from bridge import install
from bridge.integrations import NAME, describe_integrations, export_integration


@pytest.mark.parametrize(("host", "mode", "skill", "config", "agent"), [
    ("claude", "workspace", ".claude/skills", ".mcp.json", ".claude/agents"),
    ("claude", "plugin", "skills", ".mcp.json", "agents"),
    ("codex", "workspace", ".agents/skills", ".codex/config.toml", ".codex/agents"),
    ("codex", "plugin", "skills", "mcp.json", None),
    ("antigravity", "workspace", ".agents/skills", ".agents/mcp_config.json", ".agents/agents"),
    ("antigravity", "plugin", "skills", "mcp.json", "agents"),
    ("opencode", "workspace", ".agents/skills", "opencode.json", ".opencode/agents"),
    ("generic", "workspace", ".agents/skills", "mcp.json", None),
])
def test_pack(repo, tmp_path, host, mode, skill, config, agent):
    before = list(repo.rglob("*"))
    out = tmp_path / "pack"
    result = export_integration(host, out, project=repo, mode=mode)
    assert result["status"] == "EXPORTED_NOT_INSTALLED"
    assert result["project"] == str(repo)
    installed = install.KIT / ".claude" / "skills" / NAME
    for source in installed.rglob("*"):
        if source.is_file():
            assert (out / skill / NAME / source.relative_to(installed)).read_bytes() == source.read_bytes()
    manifest = json.loads((out / "integration-manifest.json").read_text())
    assert manifest["sha256"] == {p.relative_to(out).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                                  for p in out.rglob("*") if p.is_file() and p.name != "integration-manifest.json"}
    if host == "codex" and mode == "workspace":
        data = tomllib.loads((out / config).read_text())["mcp_servers"]["agent-bridge"]
    elif host == "opencode":
        data = json.loads((out / config).read_text())["mcp"]["servers"]["agent-bridge"]
        assert data["command"] == ["agent-bridge", "serve"]
        data = {"command": data["command"][0], "args": data["command"][1:], "env": data["environment"]}
    else:
        data = json.loads((out / config).read_text())["mcpServers"]["agent-bridge"]
    assert data["env"] == {"BRIDGE_PROJECT_ROOT": str(repo)}
    assert data["command"] == "agent-bridge" and data["args"] == ["serve"]
    if agent:
        agents = list((out / agent).iterdir())
        assert len(agents) == 1 and "agent-orchestration skill" in agents[0].read_text()
        assert "model" not in agents[0].read_text()
    if mode == "plugin":
        plugin = out / (".claude-plugin/plugin.json" if host == "claude" else "plugin.json")
        assert json.loads(plugin.read_text())["name"] == NAME
    assert list(repo.rglob("*")) == before
    assert not (Path.home() / ".claude").exists()
    with pytest.raises(ValueError, match="new output"):
        export_integration(host, out, project=repo, mode=mode)


def test_pack_rejects_invalid_destination_and_host(repo, tmp_path):
    out = tmp_path / "new"
    with pytest.raises(ValueError, match="unsupported integration host"):
        export_integration("invalid", out, project=repo)
    with pytest.raises(ValueError, match="does not support"):
        export_integration("generic", out, project=repo, mode="plugin")
    with pytest.raises(ValueError, match="outside"):
        export_integration("claude", repo / "generated", project=repo)
    # A dangling symlink is still forbidden.
    out.symlink_to(tmp_path / "future", target_is_directory=True)
    with pytest.raises(ValueError, match="new output"):
        export_integration("claude", out, project=repo)
    assert not (repo / "generated").exists()


def test_inventory_never_claims_installation():
    hosts = describe_integrations()["hosts"]
    assert {row["host"] for row in hosts} == {"claude", "codex", "antigravity", "opencode", "generic"}
    assert all(row["native_installation"] == "UNVERIFIED" for row in hosts)
