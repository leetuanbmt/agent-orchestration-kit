"""Export explicit, reviewable local-host integration packs without installing them."""
from __future__ import annotations

import hashlib
import json
import shutil
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Literal

from . import install
from .registry import find_root

Host = Literal["claude", "codex", "antigravity", "opencode", "generic"]
Mode = Literal["workspace", "plugin"]
NAME = "agent-orchestration"
SERVER = "agent-bridge"
SCHEMA = "https://agent-plugins.org/schemas/1.0.0"
DESCRIPTION = "Coordinate and verify project tasks through the local agent-bridge runtime."
# Thin host-facing persona: the canonical SKILL.md owns workflow and evidence policy.
AGENT = ("Use the agent-orchestration skill for project tasks and call the configured agent-bridge "
         "MCP server. If that server is unavailable, report the blocker. Do not bypass the bridge "
         "or human-only actions.")
HOSTS = ("claude", "codex", "antigravity", "opencode", "generic")
PLUGIN_HOSTS = ("claude", "codex", "antigravity")


def _json(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _text(value: str) -> bytes:
    return (value.rstrip() + "\n").encode("utf-8")


def _version() -> str:
    try:
        return version("agent-orchestration-kit")
    except PackageNotFoundError:
        # Source-only use (e.g. project templates being inspected before install).
        return "0.0.0"


def _files_for(host: str, mode: str, project: Path) -> dict[str, bytes]:
    if host not in HOSTS:
        raise ValueError(f"unsupported integration host: {host}")
    if mode not in ("workspace", "plugin") or (mode == "plugin" and host not in PLUGIN_HOSTS):
        raise ValueError(f"{host} does not support {mode} export; select workspace or a supported plugin host")
    root = str(project)
    # Clients differ in variable interpolation. Refuse ambiguous names rather than create
    # a manifest that could activate a different project on another host.
    if any(ord(c) < 32 or ord(c) == 127 for c in root) or any(c in root for c in ("${", "{", "}")):
        raise ValueError("project path contains ambiguous host configuration characters")
    server = {"command": SERVER, "args": ["serve"], "env": {"BRIDGE_PROJECT_ROOT": root}}
    files: dict[str, bytes] = {}
    if mode == "plugin" and host == "claude":
        files[".claude-plugin/plugin.json"] = _json({
            "name": NAME, "version": _version(), "description": DESCRIPTION,
        })
        files[".mcp.json"] = _json({"mcpServers": {SERVER: server}})
        files[f"agents/{NAME}.md"] = _text(
            f"---\nname: {NAME}\ndescription: {DESCRIPTION}\n---\n\n{AGENT}")
        skill_prefix = f"skills/{NAME}"
    elif mode == "plugin":
        files["plugin.json"] = _json({
            "$schema": f"{SCHEMA}/plugin.schema.json", "name": NAME,
            "version": _version(), "description": DESCRIPTION,
        })
        files["mcp.json"] = _json({
            "$schema": f"{SCHEMA}/mcp.schema.json",
            "mcpServers": {SERVER: {"type": "stdio", **server}},
        })
        if host == "antigravity":
            files[f"agents/{NAME}.md"] = _text(
                f"---\nname: {NAME}\ndescription: {DESCRIPTION}\n"
                f"mainAgent: true\nsubagent: true\ninheritMcp: true\n---\n\n{AGENT}")
        # Agent Plugins 1.0 does not standardize Codex custom agent discovery inside a
        # plugin. Use the separately generated workspace agent for the Codex host.
        skill_prefix = f"skills/{NAME}"
    else:
        skill_prefix = f".agents/skills/{NAME}"
        if host == "claude":
            skill_prefix = f".claude/skills/{NAME}"
            files[".mcp.json"] = _json({"mcpServers": {SERVER: server}})
            files[f".claude/agents/{NAME}.md"] = _text(
                f"---\nname: {NAME}\ndescription: {DESCRIPTION}\n---\n\n{AGENT}")
        elif host == "codex":
            # JSON-quoted strings are valid TOML basic strings for our validated path.
            quote = lambda value: json.dumps(value, ensure_ascii=False)
            files[".codex/config.toml"] = _text(
                f'[mcp_servers.{SERVER}]\ncommand = "{SERVER}"\nargs = ["serve"]\n'
                f"env = {{ BRIDGE_PROJECT_ROOT = {quote(root)} }}")
            files[f".codex/agents/{NAME}.toml"] = _text(
                f"name = {quote(NAME)}\ndescription = {quote(DESCRIPTION)}\n"
                f"developer_instructions = {quote(AGENT)}")
        elif host == "antigravity":
            files[".agents/mcp_config.json"] = _json({"mcpServers": {SERVER: server}})
            files[f".agents/agents/{NAME}.md"] = _text(
                f"---\nname: {NAME}\ndescription: {DESCRIPTION}\n"
                f"mainAgent: true\nsubagent: true\ninheritMcp: true\n---\n\n{AGENT}")
        elif host == "opencode":
            # OpenCode V2 MCP format. V1 migration is an explicit user step.
            files["opencode.json"] = _json({
                "$schema": "https://opencode.ai/config.json",
                "mcp": {"servers": {SERVER: {"type": "local", "command": [SERVER, "serve"],
                                            "environment": server["env"]}}},
            })
            files[f".opencode/agents/{NAME}.md"] = _text(
                f"---\ndescription: {DESCRIPTION}\nmode: all\n---\n\n{AGENT}")
        else:
            # Explicit neutral config: other hosts may import/translate it, never auto-discover.
            files["mcp.json"] = _json({"$schema": f"{SCHEMA}/mcp.schema.json",
                                      "mcpServers": {SERVER: {"type": "stdio", **server}}})
    # Exactly one source of skill instructions, whether running from checkout or installed wheel.
    canonical = install.KIT / ".claude" / "skills" / NAME
    if not (canonical / "SKILL.md").is_file():
        raise ValueError("canonical agent-orchestration skill not found in installed kit")
    for source in sorted(canonical.rglob("*")):
        if source.is_symlink():
            raise ValueError("canonical skill must not contain symlinks")
        if source.is_file():
            files[f"{skill_prefix}/{source.relative_to(canonical).as_posix()}"] = source.read_bytes()
    return files


def describe_integrations() -> dict:
    """Static host-pack support, plus tool PATH discovery; never a native installation claim."""
    names = {"claude": "claude", "codex": "codex", "antigravity": "agy", "opencode": "opencode"}
    return {
        "cli": {"command": SERVER, "path": shutil.which(SERVER)},
        "mcp": {"transport": "stdio", "command": SERVER, "args": ["serve"]},
        "sdk": {"module": "bridge.sdk", "client": "BridgeClient", "transport": "in-process"},
        "hosts": [{"host": host,
                   "formats": ["workspace", "plugin"] if host in PLUGIN_HOSTS else ["workspace"],
                   "binary_path": shutil.which(names[host]) if host in names else None,
                   "status": "EXPORT_SUPPORTED", "native_installation": "UNVERIFIED"}
                  for host in HOSTS],
        "note": "Local installed runtime required; no provider login, plugin install, or hosted MCP is performed.",
    }


def export_integration(host: str, output: str | Path, *, project: str | Path,
                       mode: str = "workspace") -> dict:
    """Create a new staging directory. Never merge into config, overwrite, or install a plugin."""
    rooted = find_root(project)
    files = _files_for(host, mode, rooted)
    out = Path(output).expanduser().absolute()
    if out.exists() or out.is_symlink():
        raise ValueError("integration export requires a new output directory")
    if not out.parent.is_dir():
        raise ValueError("integration export needs an existing parent directory")
    out = out.parent.resolve() / out.name
    # A new output tree cannot overwrite a host configuration. Do not place it in the
    # selected project or an ancestor: that would alter the workspace being authorized.
    if out.is_relative_to(rooted):
        raise ValueError("export into a staging directory outside the selected project")
    instructions = (
        "This is a local, project-bound staging pack, not an installed or verified host plugin.\n"
        "It starts only agent-bridge serve via the host's local stdio transport. Review every file; "
        "manually merge workspace settings, or install from the host's supported local plugin workflow. "
        "Never replace existing user configuration. Do not install both forms simultaneously. "
        "Run agent-bridge health in the intended repository and verify the MCP tools on the actual host.\n"
        "The bridge runtime must already be installed on this machine and support execution. "
        "The pack includes no credentials, shell hooks, provider installation, or remote endpoint. "
        "Regenerate if the project moves; do not publish this pack containing a local project path.\n"
    )
    files["README.md"] = _text(instructions)
    digests = {name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())}
    manifest = {"schema": 1, "host": host, "format": mode, "project": str(rooted),
                "runtime_version": _version(), "status": "EXPORTED_NOT_INSTALLED", "sha256": digests}
    files["integration-manifest.json"] = _json(manifest)
    out.mkdir(mode=0o700, exist_ok=False)
    for name, data in sorted(files.items()):
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
    return {"output": str(out), **manifest}
