"""Export explicit, reviewable local-host integration packs without installing them."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tomllib
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from . import install
from .config import SETTINGS_FILE
from .integration_settings import HOSTS, PLUGIN_HOSTS, IntegrationSettings
from .registry import find_root

NAME = "agent-orchestration"
SERVER = "aok"
SCHEMA = "https://agent-plugins.org/schemas/1.0.0"
DESCRIPTION = "Coordinate and verify project tasks through the local aok runtime."
# Thin host-facing persona: the canonical SKILL.md owns workflow and evidence policy.
AGENT = ("Use the agent-orchestration skill for project tasks and call the configured aok "
         "MCP server. If that server is unavailable, report the blocker. Do not bypass the bridge "
         "or human-only actions.")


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
                       mode: str | None = None) -> dict:
    """Create a new staging directory. Never merge into config, overwrite, or install a plugin."""
    rooted = find_root(project)
    settings = _project_integrations(rooted)
    if settings is not None:
        selection = settings.selected(host)
        if selection is None:
            raise ValueError(f"{host} is not enabled in {SETTINGS_FILE}")
        if mode is not None and mode != selection.format:
            raise ValueError(f"{host} format conflicts with {SETTINGS_FILE} ({selection.format})")
        mode = selection.format
        conflicts = _selection_conflicts(settings)
        if conflicts:
            raise ValueError(conflicts[0]["message"])
    mode = mode or "workspace"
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
        "It starts only aok serve via the host's local stdio transport. Review every file; "
        "manually merge workspace settings, or install from the host's supported local plugin workflow. "
        "Never replace existing user configuration. Do not install both forms simultaneously. "
        "Run aok health in the intended repository and verify the MCP tools on the actual host.\n"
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


def _project_integrations(root: Path) -> IntegrationSettings | None:
    # Import lazily: config owns the single YAML parser and runtime validation.
    from .config import load_project_settings

    settings = load_project_settings(root)
    return settings.integrations if settings is not None else None


def _finding(code: str, severity: str, message: str, action: str, *,
             host: str | None = None, path: str | None = None) -> dict:
    item = {"code": code, "severity": severity, "message": message, "action": action}
    if host is not None:
        item["host"] = host
    if path is not None:
        item["path"] = path
    return item


def _selection_conflicts(settings: IntegrationSettings) -> list[dict]:
    # Codex and Antigravity discover the same workspace skills. A plugin with
    # that name plus a shared workspace copy would create shadow/duplicate risk.
    shared = ("codex", "antigravity", "opencode", "generic")
    workspace = [host for host in shared if (selection := settings.selected(host))
                 and selection.format == "workspace"]
    plugins = [host for host in shared if (selection := settings.selected(host))
               and selection.format == "plugin"]
    if workspace and plugins:
        return [_finding(
            "SHARED_SKILL_FORMAT_CONFLICT", "error",
            "plugin and workspace selections would share the AOK skill namespace",
            "Choose workspace for all shared-skill hosts, or plugin without a shared workspace skill.",
        )]
    return []


_MAX_SCAN_DIRS = 10_000
_CONFIG_PATHS = {
    "claude": (".mcp.json", ("mcpServers",)),
    "codex": (".codex/config.toml", ("mcp_servers",)),
    "antigravity": (".agents/mcp_config.json", ("mcpServers",)),
    "opencode": ("opencode.json", ("mcp", "servers")),
    "generic": ("mcp.json", ("mcpServers",)),
}


def _local_file(root: Path, relative: str) -> bytes | None:
    """Use the bounded, no-follow project configuration reader."""
    from .config import read_project_config_bytes

    return read_project_config_bytes(root, relative)


def _unique_json(pairs: list[tuple[str, object]]) -> dict:
    result: dict = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _load_config_bytes(data: bytes, name: str) -> dict:
    parsed = (tomllib.loads(data.decode("utf-8")) if name.endswith(".toml")
              else json.loads(data, object_pairs_hook=_unique_json))
    if not isinstance(parsed, dict):
        raise ValueError("configuration must be an object")
    return parsed


def _server_entry(data: bytes, path: str, host: str) -> tuple[bool, object]:
    config = _load_config_bytes(data, path)
    for key in _CONFIG_PATHS[host][1]:
        if key not in config:
            return False, None
        config = config[key]
        if not isinstance(config, dict):
            raise ValueError("MCP server section must be an object")
    if SERVER not in config:
        return False, None
    return True, config[SERVER]


def _matches_server(host: str, actual: object, expected: object, project: Path) -> bool:
    if actual == expected:
        return True
    # aok init's own Claude server uses host-supported project-root expansion.
    # Recognize the exact generated form, including source-checkout uv mode.
    if host == "claude" and actual in (install.tool_server(), install.uv_server()):
        return True
    # The source checkout's committed self-host entry uses the same host
    # root variable for uv's project and the server's project. Restrict
    # this exception to the checkout supplying our actual runtime/kit;
    # metadata claims in an unrelated project are not sufficient.
    if host == "claude" and install.CHECKOUT and project == install.KIT:
        portable = install.uv_server(Path("${CLAUDE_PROJECT_DIR:-.}"))
        if actual == portable:
            return True
    return False


def _scan_skill_locations(project: Path) -> tuple[set[str], bool]:
    """Find AOK-named workspace skills in nested/root local host directories.

    Scope is project files only; no user/global/plugin registry reads. Follow
    neither symlink directories nor generated dependency/cache trees.
    """
    locations: set[str] = set()
    visited = 0
    # These trees are not source/workspace discovery roots; native discovery is
    # explicitly unverified. Bound the scan for very large repositories.
    ignored = {".git", ".ai", ".venv", "node_modules", "__pycache__", ".pytest_tmp",
               ".pytest_cache", ".mypy_cache", ".ruff_cache"}
    inaccessible = False

    def record_error(_error: OSError) -> None:
        nonlocal inaccessible
        inaccessible = True

    for current, directories, _files in os.walk(project, followlinks=False, onerror=record_error):
        visited += 1
        if visited > _MAX_SCAN_DIRS:
            return locations, False
        parent = Path(current)
        for host_dir in (".agents", ".claude"):
            if host_dir not in directories:
                continue
            base = parent / host_dir / "skills"
            if (parent / host_dir).is_symlink() or base.is_symlink():
                # A linked host root is relevant even if its target is unknown.
                locations.add((base / NAME).relative_to(project).as_posix())
                continue
            if not base.is_dir():
                continue
            try:
                for candidate in base.iterdir():
                    if candidate.name == NAME:
                        locations.add(candidate.relative_to(project).as_posix())
                        continue
                    if candidate.is_symlink():
                        inaccessible = True
                        continue
                    if not candidate.is_dir():
                        continue
                    rel = candidate.relative_to(project).as_posix()
                    try:
                        skill = _local_file(project, f"{rel}/SKILL.md")
                        if skill is not None:
                            # Only identify the exact frontmatter name; don't
                            # parse arbitrary foreign YAML or expose text.
                            lines = skill.decode("utf-8").splitlines()
                            if lines and lines[0].strip() == "---":
                                end = next((i for i, line in enumerate(lines[1:], 1)
                                            if line.strip() == "---"), 0)
                                for line in lines[1:end] if end else []:
                                    if re.fullmatch(r'name:\s*["\']?agent-orchestration["\']?\s*', line):
                                        locations.add(rel)
                                        break
                    except (OSError, ValueError, UnicodeError):
                        inaccessible = True
            except OSError:
                inaccessible = True
        directories[:] = [name for name in directories if name not in ignored
                          and name not in {".agents", ".claude", ".codex", ".opencode"}
                          and not (parent / name).is_symlink()]
    return locations, not inaccessible



def _skill_inventory_matches(root: Path, prefix: str, expected: set[str]) -> bool:
    local = root / prefix
    count = 0
    actual: set[str] = set()
    try:
        if local.is_symlink() or not local.is_dir():
            return False
        for parent, directories, files in os.walk(local, followlinks=False):
            count += 1 + len(directories) + len(files)
            if count > _MAX_SCAN_DIRS:
                return False
            folder = Path(parent)
            if any((folder / name).is_symlink() for name in directories):
                return False
            actual.update((folder / name).relative_to(root).as_posix() for name in files)
        return actual == expected
    except OSError:
        return False

def check_integrations(project: str | Path) -> dict:
    """Static, read-only workspace preflight; not host discovery or enforcement."""
    root = find_root(project)
    findings: list[dict] = []
    try:
        settings = _project_integrations(root)
    except (ValueError, OSError):
        return {
            "project": str(root), "settings": "INVALID", "status": "BLOCKED",
            "ok": False, "hosts": [], "native_installation": "UNVERIFIED",
            "scope": "static project workspace files only",
            "findings": [_finding(
                "PROJECT_SETTINGS_INVALID", "error", "canonical project settings are invalid or ambiguous",
                "Run config-check and resolve the settings/migration before staging adapters.",
                path=SETTINGS_FILE,
            )],
        }
    if settings is not None:
        findings.extend(_selection_conflicts(settings))
    # Host activation config does not select a provider/account executor. A new
    # clone/worktree typically lacks the ignored local execution profile.
    from .config import config_dir, load_project_settings

    project_settings = load_project_settings(root)
    local_profile = root / config_dir(root) / "orchestrator.yaml"
    if not (project_settings and project_settings.orchestration is not None) and not local_profile.exists() and not local_profile.is_symlink():
        findings.append(_finding(
            "EXECUTION_PROFILE_UNCONFIGURED", "warning",
            "no explicit orchestration profile; IDE host selection does not select the executor provider/account",
            "Choose a local profile intentionally (aok config-init single-agent or single-claude), "
            "then run config-check, agents and health. If using the legacy route, verify that choice instead.",
            path=local_profile.relative_to(root).as_posix(),
        ))
    locations, complete = _scan_skill_locations(root)
    if not complete:
        findings.append(_finding(
            "SKILL_SCAN_INCOMPLETE", "error", "workspace skill scan was incomplete",
            "Inspect inaccessible paths or reduce workspace size; do not claim collision-free.",
        ))
    canonical_locations = {f".claude/skills/{NAME}", f".agents/skills/{NAME}"}
    for location in sorted(locations - canonical_locations):
        findings.append(_finding(
            "DUPLICATE_WORKSPACE_SKILL", "error",
            "additional AOK-named workspace skill could shadow the canonical root skill",
            "Review and retain only the intended canonical skill for its discovery scope.",
            path=location,
        ))

    # Claude may prefer CLAUDE.md over AGENTS.md. An older managed block
    # without the explicit import can silently hide project-owned rules.
    try:
        claude_rules = _local_file(root, "CLAUDE.md")
        has_agents = (root / "AGENTS.md").is_file()
        managed = claude_rules is not None and any(
            marker in claude_rules for marker in (install.START, install.OLD_START)
        )
        if managed and has_agents and not re.search(
                rb"(?<![\w@])@(?:\./)?AGENTS\.md(?:\s|$)", claude_rules):
            findings.append(_finding(
                "CLAUDE_AGENTS_SHADOW", "error",
                "managed CLAUDE.md has no explicit AGENTS.md import",
                "Review/update the managed block so Claude retains portable project rules.",
                host="claude", path="CLAUDE.md",
            ))
        elif managed and settings is not None and (
                (selection := settings.selected("claude")) is None or selection.format != "workspace"):
            findings.append(_finding(
                "CLAUDE_WORKSPACE_INSTRUCTIONS_CONFLICT", "error",
                "managed Claude workspace instructions remain while workspace format is inactive",
                "Review the existing managed installation and uninstall before switching formats.",
                host="claude", path="CLAUDE.md",
            ))
    except (ValueError, OSError):
        if settings is None or settings.selected("claude"):
            findings.append(_finding(
                "CLAUDE_INSTRUCTIONS_UNREADABLE", "error",
                "Claude project instructions cannot be safely inspected",
                "Resolve linked, oversized, malformed or unreadable instructions.",
                host="claude", path="CLAUDE.md",
            ))

    checked_skills: set[str] = set()
    stale_skills: set[str] = set()
    rows = []
    for host in HOSTS:
        selection = settings.selected(host) if settings is not None else None
        requested_format = selection.format if selection is not None else None
        expected = _files_for(host, "workspace", root)
        config_path = _CONFIG_PATHS[host][0]
        skill_prefix = f".claude/skills/{NAME}" if host == "claude" else f".agents/skills/{NAME}"
        server_present = False
        skill_present = skill_prefix in locations
        host_errors = False
        try:
            actual_data = _local_file(root, config_path)
            if actual_data is not None:
                server_present, entry = _server_entry(actual_data, config_path, host)
                _, expected_entry = _server_entry(expected[config_path], config_path, host)
                if server_present and not _matches_server(host, entry, expected_entry, root):
                    findings.append(_finding(
                        "MCP_SERVER_CONFLICT", "error",
                        "AOK MCP entry differs from the expected local project binding",
                        "Review the entry and merge the staged adapter without overwriting unrelated settings.",
                        host=host, path=config_path,
                    ))
                    host_errors = True
        except (ValueError, OSError, UnicodeError, KeyError, TypeError):
            findings.append(_finding(
                "MCP_CONFIG_UNREADABLE", "error",
                "host MCP configuration cannot be safely inspected",
                "Resolve malformed, ambiguous, oversized, linked or unreadable configuration.",
                host=host, path=config_path,
            ))
            host_errors = True

        if skill_present and skill_prefix not in checked_skills:
            checked_skills.add(skill_prefix)
            skill_files = {path: data for path, data in expected.items()
                           if path.startswith(skill_prefix + "/")}
            stale_path = skill_prefix
            stale = False
            for path, data in sorted(skill_files.items()):
                try:
                    actual = _local_file(root, path)
                except (ValueError, OSError):
                    actual = None
                if actual != data:
                    stale = True
                    stale_path = path
                    break
            if stale or not _skill_inventory_matches(root, skill_prefix, set(skill_files)):
                findings.append(_finding(
                    "STALE_WORKSPACE_SKILL", "error",
                    "canonical AOK skill content/inventory is missing, linked or differs from this runtime",
                    "Review and synchronize the canonical skill copy before use.",
                    path=stale_path,
                ))
                stale_skills.add(skill_prefix)
        if skill_prefix in stale_skills:
            host_errors = True

        agent_present = False
        for path, data in expected.items():
            if path == config_path or path.startswith(skill_prefix + "/"):
                continue
            try:
                actual = _local_file(root, path)
                if actual is None:
                    continue
                agent_present = True
                if actual == data:
                    continue
            except (ValueError, OSError):
                agent_present = True
            findings.append(_finding(
                "STALE_WORKSPACE_AGENT", "error",
                "AOK host agent differs from the expected adapter",
                "Review and synchronize the agent adapter; preserve unrelated agents.",
                host=host, path=path,
            ))
            host_errors = True

        if settings is not None and selection is None and (server_present or agent_present):
            findings.append(_finding(
                "DISABLED_HOST_PRESENT", "error",
                f"workspace AOK adapter exists for a host disabled by {SETTINGS_FILE}",
                "Review and remove the AOK adapter or enable the intended host.",
                host=host, path=config_path,
            ))
            host_errors = True
        if requested_format == "plugin" and (server_present or agent_present or skill_present):
            findings.append(_finding(
                "PLUGIN_WORKSPACE_CONFLICT", "error",
                "plugin format was selected but a workspace AOK adapter/skill is present",
                "Choose only one format per host; review/remove the unintended workspace copy.",
                host=host, path=config_path,
            ))
            host_errors = True
        if requested_format == "workspace" and not (server_present and skill_present):
            findings.append(_finding(
                "WORKSPACE_NOT_CONFIGURED", "warning",
                "selected workspace integration has missing AOK server or skill",
                "Export the configured host to staging and review the necessary merge.",
                host=host, path=config_path,
            ))
        rows.append({
            "host": host,
            "enabled": selection is not None if settings is not None else None,
            "format": requested_format,
            "workspace_server_present": server_present,
            "workspace_skill_present": skill_present,
            "workspace_agent_present": agent_present,
            "workspace_status": "CONFLICT" if host_errors else
                "PRESENT_UNVERIFIED" if server_present and skill_present else "NOT_CONFIGURED",
            "native_installation": "UNVERIFIED",
        })

    # Explicit local plugin manifests are observable; external/global host plugin
    # installation and discovery are intentionally not inspected.
    for path in (".claude-plugin/plugin.json", "plugin.json"):
        try:
            raw = _local_file(root, path)
            if raw is None:
                continue
            manifest = _load_config_bytes(raw, path)
            if manifest.get("name") != NAME:
                continue
        except (ValueError, OSError, UnicodeError):
            findings.append(_finding(
                "PLUGIN_MANIFEST_UNREADABLE", "warning",
                "local plugin manifest could not be safely inspected",
                "Review it manually; native plugin state remains unknown.", path=path,
            ))
            continue
        prefix = (f".claude/skills/{NAME}" if path.startswith(".claude-plugin/")
                  else f".agents/skills/{NAME}")
        if prefix in locations:
            findings.append(_finding(
                "LOCAL_PLUGIN_WORKSPACE_DUPLICATE", "error",
                "AOK-named local plugin manifest and workspace skill coexist",
                "Use one activation format and verify host discovery.", path=path,
            ))

    blocked = any(f["severity"] == "error" for f in findings)
    return {
        "project": str(root),
        "settings": SETTINGS_FILE if settings is not None else "LEGACY_UNDECLARED",
        "status": "BLOCKED" if blocked else "WORKSPACE_CHECKED",
        "ok": not blocked,
        "hosts": rows,
        "findings": findings,
        "scope": "static project workspace files only",
        "native_installation": "UNVERIFIED",
        "limitations": [
            "User/global plugins and IDE discovery are not inspected.",
            "This check does not enforce direct IDE writes or establish model/host capability.",
        ],
    }
