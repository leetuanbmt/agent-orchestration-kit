"""Install the kit into a project (`aok init`) and remove it (`aok uninstall`).

The fresh/default setup path is stdlib-only. Custom YAML settings require the installed
runtime parser; use `aok init` when running without those dependencies.
Every change is recorded in an install manifest inside the git directory so uninstall can
restore the original bytes and keep anything the user edited afterwards.
"""

from __future__ import annotations

import base64
import contextlib
import datetime
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import stat
import tempfile
from pathlib import Path

from . import osutil

KIT = Path(__file__).resolve().parent.parent
# A checkout (editable install) keeps the kit files at its root; a wheel carries them in
# bridge/kit/ with the same layout (pyproject force-include) and has no checkout to run from.
CHECKOUT = (KIT / ".claude/rules/orchestration.md").is_file()
if not CHECKOUT:
    KIT = Path(__file__).resolve().parent / "kit"
# Separate from the repo's own .claude/settings.json so relaxing rules here does not change what projects get.
SETTINGS_TEMPLATE = "templates/claude-settings.json"
NAME = "aok"
# Persistent names are not CLI/MCP aliases. Preserve existing task history, lock and
# ownership-manifest locations across the public command rename.
STATE_NAME = "agent-bridge"
OLD_NAME = "codex-bridge"
LEGACY_SERVER_NAMES = (STATE_NAME, OLD_NAME)
START, END = b"<!-- agent-bridge:start -->", b"<!-- agent-bridge:end -->"
OLD_START, OLD_END = b"<!-- codex-bridge:start -->", b"<!-- codex-bridge:end -->"
AOK_DIR = ".aok"
LEGACY_DIR = ".ai"
SETTINGS_FILE = ".aok/settings.yaml"
LEGACY_SETTINGS = ".ai/config.json"
LEGACY_ACTIVE = (LEGACY_SETTINGS, ".ai/accounts.yaml", ".ai/orchestrator.yaml")
CANONICAL_ACTIVE = (SETTINGS_FILE, ".aok/accounts.yaml", ".aok/orchestrator.yaml")
DEFAULT_SETTINGS = (
    b"# Project-owned AOK settings. Never store credentials here.\n"
    b"version: 2\nruntime: {}\nintegrations:\n  hosts:\n"
    b"    claude:\n      enabled: true\n      format: workspace\n"
    b"artifacts:\n"
    b"  paths:\n"
    b"    requirements: docs/requirements\n"
    b"    detail_design: docs/dd\n"
    b"    user_stories: docs/user-stories\n"
    b"    traceability: docs/traceability\n"
    b"    architecture: docs/architecture\n"
    b"    adr: docs/adr\n"
    b"    api_design: docs/api\n"
    b"    ui_design: docs/design\n"
    b"    module_plan: docs/artifacts\n"
    b"    task_plan: docs/artifacts\n"
    b"    testcase: docs/testcase\n"
    b"    test_plan: docs/artifacts\n"
    b"    test_results: docs/artifacts\n"
    b"    e2e_evidence: docs/artifacts\n"
    b"    fde: docs/artifacts\n"
    b"    lead_review: docs/artifacts\n"
    b"    devops: docs/artifacts\n"
    b"    security: docs/artifacts\n"
    b"    business_understanding: docs/artifacts\n"
    b"    business_challenges: docs/artifacts\n"
    b"    data_design: docs/artifacts\n"
    b"    test_data: docs/artifacts\n"
    b"    regression_evidence: docs/artifacts\n"
    b"    fde_discovery: docs/artifacts\n"
    b"    uat: docs/artifacts\n"
    b"    lead_handoff: docs/artifacts\n"
    b"    runbook: docs/artifacts\n"
    b"    release: docs/artifacts\n"
    b"    incident: docs/artifacts\n"
    b"    project_overview: docs/project\n"
    b"    frontend_common: docs/common/frontend\n"
    b"    backend_common: docs/common/backend\n"
    b"    verification_map: docs/verification\n"
    b"    project_knowledge: docs/knowledge\n"
)
AGENTS_BLOCK = START + (
    b"\nUse project-owned requirements and safety rules. For explicitly orchestrated work, "
    b"load the agent-orchestration skill for this host. The Bridge owns task state and verification; "
    b"do not start redundant agents, write concurrently, re-enter AOK from an executor, access "
    b"credentials, self-approve or bypass gates. Hold unresolved business decisions. "
    b"For direct work, follow project rules and verify independently; do not claim AOK evidence. "
    b"Read-only discovery needs no delegation.\n") + END
CLAUDE_BODY = (
    b"Use the agent-orchestration skill only for explicitly orchestrated work; roles, providers and "
    b"accounts come from project configuration. Approvals and account actions are human-only.\n")
# Files earlier kit versions installed under codex-* names: removed while they are unedited.
RETIRED = [*(f".claude/rules/codex-{n}.md" for n in ("orchestration", "delegation", "review",
                                                     "security")),
           ".claude/skills/codex-delegation/SKILL.md"]


def git_dir(root: Path) -> Path:
    return Path(subprocess.run(["git", "-C", str(root), "rev-parse", "--absolute-git-dir"],
                               check=True, capture_output=True, text=True).stdout.strip())


def bridge_dir(gdir: Path) -> Path:
    """`<git dir>/agent-bridge`, taking over the directory an older kit named codex-bridge."""
    new, old = gdir / STATE_NAME, gdir / OLD_NAME
    if not new.exists() and old.is_dir() and not old.is_symlink():
        os.replace(old, new)
    return new


def uv_server(kit: Path = KIT) -> dict:
    return {"command": "uv", "args": ["run", "--project", str(kit), NAME, "serve"],
            "env": {"BRIDGE_PROJECT_ROOT": "${CLAUDE_PROJECT_DIR:-.}"}}


def tool_server() -> dict:
    """The server entry for an `uv tool install`ed aok: no path to the kit checkout."""
    return {"command": NAME, "args": ["serve"],
            "env": {"BRIDGE_PROJECT_ROOT": "${CLAUDE_PROJECT_DIR:-.}"}}


class _Target:
    def __init__(self, target: Path):
        self.root = target

    def path(self, name: str) -> Path:
        """A directory symlink is followed while it stays in the work tree (a shared
        `.claude/skills -> ../.agents/skills`); the file itself must not be a link."""
        p = self.root / name
        real = p.resolve()
        if (not real.is_relative_to(self.root) or real.is_relative_to(self.root / ".git")
                or p.is_symlink()):
            sys.exit("Refusing symlink or external path: " + name)
        return p

    def read(self, name: str) -> bytes | None:
        p = self.path(name)
        return p.read_bytes() if p.exists() else None


def _encode(data: bytes | None) -> str | None:
    return None if data is None else base64.b64encode(data).decode()


def _decode(value: str | None) -> bytes | None:
    return None if value is None else base64.b64decode(value)


def _dump(obj: object) -> bytes:
    return (json.dumps(obj, indent=2) + "\n").encode()


def _manifest_path(target: Path) -> Path:
    mdir = bridge_dir(git_dir(target))
    path = mdir / "install-manifest.json"
    if mdir.is_symlink() or path.is_symlink():
        sys.exit("Refusing symlinked install manifest")
    return path


def _canonical_manifest_paths(manifest: dict) -> None:
    """Migrate the historical Windows skill keys without weakening ownership hashes."""
    files = manifest["files"]
    prefix = ".claude\\skills\\agent-orchestration\\"
    for name in list(files):
        if not name.startswith(prefix):
            continue
        canonical = name.replace("\\", "/")
        if canonical in files:
            raise ValueError("Ambiguous legacy install manifest path: " + canonical)
        files[canonical] = files.pop(name)


def _digest(data: bytes | None) -> str | None:
    return hashlib.sha256(data).hexdigest() if data is not None else None


def _atomic_write(path: Path, data: bytes, mode: int | None = None) -> None:
    """Stage on the same filesystem, then replace. New files start private.

    Existing project mode bits are retained on POSIX. Windows permissions follow the
    native ACL of the directory; chmod alone cannot make a Windows file private.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    if mode is None and path.is_file() and os.name != "nt":
        mode = stat.S_IMODE(path.stat().st_mode)
    fd, temporary = tempfile.mkstemp(prefix=".bridge-install-", dir=path.parent)
    tmp = Path(temporary)
    try:
        with os.fdopen(fd, "wb") as out:
            if mode is not None and os.name != "nt":
                os.fchmod(out.fileno(), mode)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


@contextlib.contextmanager
def _install_guard(target: Path):
    """Serialise init/uninstall, including recovery of another interrupted init."""
    lock = git_dir(target) / "agent-bridge-install.lock"
    if lock.is_symlink() or (lock.exists() and not lock.is_file()):
        raise ValueError("Refusing unsafe installer lock")
    fd = os.open(lock, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "r+b") as handle:
        # Region locking on Windows needs a byte at offset zero.
        if os.fstat(handle.fileno()).st_size == 0:
            handle.write(b"\0")
            handle.flush()
        osutil.lock(handle)
        try:
            yield
        finally:
            osutil.unlock(handle)


def _journal_path(manifest: Path) -> Path:
    journal = manifest.with_name("install-journal.json")
    if journal.is_symlink():
        raise ValueError("Refusing symlinked install journal")
    return journal


def _recover_install(target: Path, manifest: Path, *, rollback: bool = False) -> None:
    """Recover an interrupted install without overwriting independently edited files.

    The manifest is committed last. If it already changed to the new version the
    installation committed. For an unchanged manifest, verify the entire new file set.
    An incomplete operation can be undone only when files are exactly old or installed
    bytes. On a conflict leave the journal/backup intact for human resolution.
    """
    journal = _journal_path(manifest)
    if not journal.exists():
        return
    record = json.loads(journal.read_bytes())
    if record.get("version") != 1:
        raise ValueError("Unknown install journal version; inspect the journal and backups")
    t = _Target(target)
    current_manifest = _digest(manifest.read_bytes() if manifest.exists() else None)
    plans = record["changes"]
    actual = {name: _digest(t.read(name)) for name in plans}
    before, after = record["manifest_before"], record["manifest_after"]
    if not rollback and current_manifest == after and (
            before != after or all(actual[name] == plan["after"] for name, plan in plans.items())):
        journal.unlink()
        return
    if current_manifest != before:
        raise ValueError("Install recovery refused: manifest changed; inspect journal and backups")
    conflicts = [name for name, plan in plans.items()
                 if actual[name] not in (_digest(_decode(plan["before"])), plan["after"])]
    if conflicts:
        raise ValueError("Install recovery refused: files changed independently: "
                         + ", ".join(conflicts) + "; inspect journal and backups")
    for name, plan in reversed(list(plans.items())):
        original = _decode(plan["before"])
        if actual[name] == _digest(original):
            continue
        dest = t.path(name)
        if original is None:
            dest.unlink(missing_ok=True)
        else:
            _atomic_write(dest, original, plan["mode"])
    journal.unlink()


def install(target: Path, force: bool = False, server: dict | None = None,
            kit: Path = KIT, *, settings_seed: bytes | None = None) -> list[str]:
    """Install rules, skill, settings, MCP server and managed instructions."""
    target = target.resolve()
    if target == kit or subprocess.run(
            ["git", "-C", str(target), "rev-parse", "--is-inside-work-tree"],
            capture_output=True).stdout.strip() != b"true":
        sys.exit("Target must be a git work tree other than the kit")
    if not (kit / ".claude/rules/orchestration.md").is_file():
        sys.exit(f"Kit files not found under {kit}; install the tool with: "
                 "uv tool install --editable <kit checkout>")
    with _install_guard(target):
        _recover_install(target, _manifest_path(target))
        return _install(target, force, server, kit, settings_seed)


def _managed_server_name(record: dict, servers: dict) -> str:
    """Identify the server key owned by old manifests, which did not store its name."""
    explicit = record.get("server_name")
    if explicit in (NAME, *LEGACY_SERVER_NAMES):
        return explicit
    installed = record.get("server_installed")
    if isinstance(installed, dict):
        candidates = [installed.get("command"), *installed.get("args", [])]
        for name in (NAME, *LEGACY_SERVER_NAMES):
            if name in candidates:
                return name
    matching = [name for name in (NAME, *LEGACY_SERVER_NAMES)
                if name in servers and servers[name] == installed]
    if len(matching) == 1:
        return matching[0]
    # Previous agent-bridge manifests stored a single managed entry. Never
    # claim ownership of an unrelated key merely by its name.
    return STATE_NAME if installed is not None else NAME


def _workspace_selection(t: _Target) -> tuple[bool, bytes | None, bytes | None, str]:
    """Select only Claude workspace installation; other hosts are staged explicitly."""
    for directory in (AOK_DIR, LEGACY_DIR):
        location = t.path(directory)
        if location.exists() and not location.is_dir():
            sys.exit("Expected a directory: " + directory)

    def active(names: tuple[str, ...]) -> list[str]:
        found = []
        for name in names:
            p = t.path(name)
            if p.exists():
                if not p.is_file():
                    sys.exit("Expected a regular file: " + name)
                if p.parent.is_symlink():
                    sys.exit("Refusing symlinked settings directory: " + name)
                found.append(name)
        return found

    current_names = active(CANONICAL_ACTIVE)
    legacy_names = active(LEGACY_ACTIVE)
    if current_names and legacy_names:
        sys.exit("Mixed .aok and .ai active configuration; resolve the conflict before aok init")
    current = t.path(SETTINGS_FILE)
    if not current.exists():
        if legacy_names:
            print("Legacy .ai configuration retained; run aok config-migrate --apply to migrate",
                  file=sys.stderr)
            return True, None, None, LEGACY_DIR
        return True, None, (DEFAULT_SETTINGS if not current_names else DEFAULT_SETTINGS.replace(b"version: 2", b"version: 1", 1)), AOK_DIR
    if current.stat().st_size > 1024 * 1024:
        sys.exit(SETTINGS_FILE + " exceeds 1 MiB")
    raw = current.read_bytes()
    # Keep historical setup.sh usable without importing dependencies for the exact
    # immutable default seed. All owner-authored YAML uses the shared strict parser.
    if raw == DEFAULT_SETTINGS:
        if len(current_names) > 1:
            sys.exit("Version 2 settings conflicts with legacy sidecars; inspect migration backups")
        return True, raw, None, AOK_DIR
    try:
        from .config import load_project_settings
    except ImportError:
        sys.exit("Custom .aok/settings.yaml requires runtime dependencies; use the installed aok init")
    try:
        settings = load_project_settings(t.root)
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
    if settings is None:
        sys.exit(SETTINGS_FILE + " changed during installation")
    selected = settings.integrations.selected("claude")
    return bool(selected and selected.format == "workspace"), raw, None, AOK_DIR


def _managed_span(content: bytes, name: str) -> tuple[int, int] | None:
    spans = []
    for start, end in [(START, END), (OLD_START, OLD_END)]:
        if start in content or end in content:
            if (content.count(start) != 1 or content.count(end) != 1
                    or content.index(end) < content.index(start)):
                sys.exit("Malformed managed block: " + name)
            spans.append((content.index(start), content.index(end) + len(end)))
    if len(spans) > 1:
        sys.exit("Conflicting managed blocks: " + name)
    return spans[0] if spans else None


def _has_agents_import(content: bytes) -> bool:
    """Recognition of literal imports, not examples inside Markdown code/comments."""
    content = re.sub(rb"<!--.*?(?:-->|$)", b"", content, flags=re.S)
    fenced = False
    fence_marker = b""
    for line in content.splitlines():
        match = re.match(rb"^\s*(```+|~~~+)", line)
        if match:
            if not fenced:
                fenced, fence_marker = True, match[1][:1]
            elif match[1][:1] == fence_marker:
                fenced = False
            continue
        if not fenced:
            line = re.sub(rb"`+[^`]*`+", b"", line)
            if re.search(rb"(?<![\w@])@(?:\./)?AGENTS\.md(?:\s|$)", line):
                return True
    return False


def _managed_text(content: bytes, span: tuple[int, int] | None, block: bytes) -> bytes:
    if span is None:
        return content + (b"\n" if content and not content.endswith(b"\n") else b"") + block + b"\n"
    return content[:span[0]] + block + content[span[1]:]


def _install(target: Path, force: bool, server: dict | None, kit: Path,
             settings_seed: bytes | None = None) -> list[str]:
    t = _Target(target)
    server = server or uv_server(kit)
    manifest_path = _manifest_path(target)
    old_manifest = manifest_path.read_bytes() if manifest_path.exists() else None
    manifest = json.loads(old_manifest) if old_manifest else {"files": {}, "json": {}}
    _canonical_manifest_paths(manifest)
    changes: dict[str, bytes | None] = {}
    claude_workspace, config_before, seed, metadata_dir = _workspace_selection(t)
    if settings_seed is not None:
        if config_before is not None or metadata_dir != AOK_DIR or any(t.read(n) is not None for n in CANONICAL_ACTIVE):
            raise ValueError("project configuration changed; restart guided setup")
        from .config import parse_project_settings
        new_settings = parse_project_settings(settings_seed.decode("utf-8"))
        selected = new_settings.integrations.selected("claude")
        claude_workspace = bool(selected and selected.format == "workspace")
        seed = settings_seed
    if not claude_workspace and ("claude" in manifest or manifest["json"] or any(
            name.startswith(".claude/") for name in manifest["files"])):
        sys.exit("Claude workspace files were previously managed by AOK; run aok uninstall, "
                 "review remaining files, then aok init for the selected host settings")

    def plan(name: str, data: bytes | None) -> None:
        if t.read(name) != data:
            changes[name] = data

    for name in ([".mcp.json", ".claude/settings.json"] if claude_workspace else []):
        raw = t.read(name)
        try:
            obj = json.loads(raw) if raw is not None else {}
        except (ValueError, UnicodeError):
            sys.exit("Invalid JSON: " + name)
        record = manifest["json"].setdefault(name, {"created": raw is None,
                                                    "original": _encode(raw)})
        before = json.loads(json.dumps(obj))
        if name == ".mcp.json":
            servers = obj.setdefault("mcpServers", {})
            # Migrate a previously managed legacy key, but never remove a
            # user's independent server or overwrite a modified legacy entry.
            if "server_previous" in record:
                managed_name = _managed_server_name(record, servers)
                if managed_name != NAME:
                    if managed_name in servers:
                        if servers[managed_name] != record.get("server_installed"):
                            sys.exit(f"Conflicting managed {managed_name} server; inspect .mcp.json before aok init")
                        previous = record["server_previous"]
                        if previous["present"]:
                            servers[managed_name] = previous["value"]
                        else:
                            del servers[managed_name]
                    record.pop("server_previous")
                    record.pop("server_installed")
                    record.pop("server_name", None)
            existing = servers.get(NAME)
            if NAME in servers and existing != server and not force:
                sys.exit(f"Conflicting {NAME} server; use --force")
            if existing != server:
                record.setdefault("server_previous", {"present": NAME in servers,
                                                      "value": existing})
                record["server_installed"] = server
                record["server_name"] = NAME
                record.setdefault("container_created", "mcpServers" not in before)
                servers[NAME] = server
        else:
            kit_settings = json.loads((kit / SETTINGS_TEMPLATE).read_bytes())
            for keys, values in [(("enabledMcpjsonServers",), [NAME]),
                                 (("permissions", "deny"), kit_settings["permissions"]["deny"])]:
                cursor = obj
                for key in keys[:-1]:
                    cursor = cursor.setdefault(key, {})
                entries = cursor.setdefault(keys[-1], [])
                addition = record.setdefault(".".join(keys), {
                    "added": [],
                    "key_created": keys[-1] not in (before if len(keys) == 1
                                                    else before.get("permissions", {}))})
                if len(keys) == 2:
                    record.setdefault("permissions_created", "permissions" not in before)
                # Entries an older kit added and this one no longer ships (old server name).
                for value in [v for v in addition["added"] if v not in values]:
                    if value in entries:
                        entries.remove(value)
                    addition["added"].remove(value)
                for value in values:
                    if value not in entries:
                        entries.append(value)
                        if value not in addition["added"]:
                            addition["added"].append(value)
        if obj != before:
            plan(name, _dump(obj))

    copies = {}
    if claude_workspace:
        copies = {f".claude/rules/{n}.md": kit / f".claude/rules/{n}.md"
                  for n in ["orchestration", "delegation", "security"]}
        for source in (kit / ".claude/skills/agent-orchestration").rglob("*"):
            if source.is_file():
                copies[source.relative_to(kit).as_posix()] = source
    for name in RETIRED:
        record = manifest["files"].get(name)
        if record is None:
            continue
        old = t.read(name)
        if old is None:
            continue
        if hashlib.sha256(old).hexdigest() != record["sha256"]:
            print("Warning: keeping modified retired file: " + name, file=sys.stderr)
            continue
        plan(name, _decode(record["original"]))
        del manifest["files"][name]
    for name, source in copies.items():
        data = source.read_bytes()
        old = t.read(name)
        managed = manifest["files"].get(name)
        known = old is not None and managed is not None and hashlib.sha256(old).hexdigest() == managed.get("sha256")
        if old is not None and old != data and not force and not known:
            sys.exit("Conflicting file: " + name + "; use --force")
        if old != data:
            record = manifest["files"].setdefault(name, {"original": _encode(old)})
            record["sha256"] = hashlib.sha256(data).hexdigest()
            plan(name, data)

    if claude_workspace:
        raw = t.read("CLAUDE.md")
        content = raw or b""
        span = _managed_span(content, "CLAUDE.md")
        outside = content if span is None else content[:span[0]] + content[span[1]:]
        # Respect an existing canonical import instead of adding a second one.
        # An explicit @AGENTS.md import avoids shadowing the portable project rules.
        imported = _has_agents_import(outside)
        block = START + b"\n" + (b"" if imported else b"@AGENTS.md\n") + CLAUDE_BODY + END
        updated = _managed_text(content, span, block)
        record = manifest.get("claude")
        if span is not None and record is not None and updated != content and not force:
            installed = _decode(record["installed"]) or b""
            prior = _managed_span(installed, "CLAUDE.md")
            if prior is None or content[span[0]:span[1]] != installed[prior[0]:prior[1]]:
                sys.exit("Conflicting managed CLAUDE.md block; review before using --force")
        if updated != raw:
            manifest.setdefault("claude", {"original": _encode(raw)})
            manifest["claude"]["installed"] = _encode(updated)
            plan("CLAUDE.md", updated)

    # Portable rules are host-independent; leave host-specific configuration to the
    # selected workspace or the user's explicit staged export.
    name = "AGENTS.md"
    raw_agents = t.read(name)
    content_agents = raw_agents or b""
    span = _managed_span(content_agents, name)
    updated_agents = _managed_text(content_agents, span, AGENTS_BLOCK)
    if updated_agents != raw_agents:
        record = manifest["files"].get(name)
        if span is not None and raw_agents is not None and not force:
            known = record and (hashlib.sha256(raw_agents).hexdigest() == record.get("sha256")
                                or _decode(record.get("managed_block")) == content_agents[span[0]:span[1]])
            if not known:
                sys.exit("Conflicting managed AGENTS.md block; use --force only after checking project instructions")
        record = manifest["files"].setdefault(name, {"original": _encode(raw_agents)})
        record["sha256"] = hashlib.sha256(updated_agents).hexdigest()
        record["managed_block"] = _encode(AGENTS_BLOCK)
        plan(name, updated_agents)
    if seed is not None:
        # Seed through the installation transaction, but ownership immediately
        # belongs to the project. A normal uninstall must not remove policy data.
        plan(SETTINGS_FILE, seed)
    ignore = metadata_dir + "/.gitignore"
    if t.read(ignore) is None:
        data = b"*\n!.gitignore\n" + (b"!settings.yaml\n" if metadata_dir == AOK_DIR else b"")
        plan(ignore, data)
        manifest["files"][ignore] = {"original": None, "sha256": hashlib.sha256(data).hexdigest()}
    if t.read(SETTINGS_FILE) != config_before:
        sys.exit(SETTINGS_FILE + " changed during installation")
    manifest_data = _dump(manifest)
    manifest_changed = old_manifest != manifest_data
    # Validate every destination before creating backups or changing the target.
    for name in changes:
        t.path(name)
    if changes or manifest_changed:
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup = t.path(metadata_dir + "/backup-" + stamp)
        plans = {}
        for name, data in changes.items():
            old = t.read(name)
            mode = stat.S_IMODE(t.path(name).stat().st_mode) if old is not None else None
            plans[name] = {"before": _encode(old), "after": _digest(data), "mode": mode}
        # The original bytes may contain credentials from a pre-existing settings file.
        # Protect backup directory and files on POSIX; do not pretend this sets Windows ACLs.
        if any(plan["before"] is not None for plan in plans.values()) or (
                manifest_changed and old_manifest is not None):
            backup.mkdir(mode=0o700, parents=True, exist_ok=False)
            for name, plan in plans.items():
                if plan["before"] is not None:
                    dest = backup / name
                    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    _atomic_write(dest, _decode(plan["before"]), 0o600)
            if manifest_changed and old_manifest is not None:
                _atomic_write(backup / "manifest.previous", old_manifest, 0o600)
        manifest_path.parent.mkdir(mode=0o700, exist_ok=True)
        journal = _journal_path(manifest_path)
        _atomic_write(journal, _dump({"version": 1, "manifest_before": _digest(old_manifest),
                                      "manifest_after": _digest(manifest_data),
                                      "changes": plans}), 0o600)
        try:
            for name, data in changes.items():
                dest = t.path(name)
                # Refuse to overwrite edits since the pre-write snapshot.
                if _digest(t.read(name)) != _digest(_decode(plans[name]["before"])):
                    raise ValueError("Project file changed during installation: " + name)
                if data is None:
                    dest.unlink()
                else:
                    _atomic_write(dest, data, plans[name]["mode"])
            if manifest_changed:
                _atomic_write(manifest_path, manifest_data, 0o600)
        except BaseException:
            _recover_install(target, manifest_path, rollback=True)
            raise
        journal.unlink()
        # Empty retired directories are incidental cleanup, not part of the commit.
        for name, data in changes.items():
            if data is None:
                parent = t.path(name).parent
                while parent != target and not parent.is_symlink():
                    try:
                        parent.rmdir()
                    except OSError:
                        break
                    parent = parent.parent
    return sorted(changes)


def uninstall(target: Path, purge: bool = False) -> None:
    """Undo `install` from its manifest, keeping files and values the user changed since."""
    target = target.resolve()
    with _install_guard(target):
        _recover_install(target, _manifest_path(target))
        _uninstall(target, purge)


def _uninstall(target: Path, purge: bool) -> None:
    t = _Target(target)
    mp = _manifest_path(target)
    if not mp.is_file():
        sys.exit("No install manifest found")
    m = json.loads(mp.read_bytes())
    _canonical_manifest_paths(m)
    # Validate all manifest paths before removing anything.
    for name in [*m["files"], *m["json"], "CLAUDE.md", AOK_DIR, LEGACY_DIR]:
        t.path(name)
    for name, record in m["json"].items():
        p = t.path(name)
        if not p.exists():
            continue
        obj = json.loads(p.read_bytes())
        before = json.loads(json.dumps(obj))
        if name == ".mcp.json" and "server_previous" in record:
            servers = obj.get("mcpServers", {})
            managed_name = _managed_server_name(record, servers)
            if servers.get(managed_name) == record["server_installed"]:
                previous = record["server_previous"]
                if previous["present"]:
                    servers[managed_name] = previous["value"]
                else:
                    servers.pop(managed_name, None)
                if not servers and record["container_created"]:
                    obj.pop("mcpServers", None)
            else:
                print(f"Warning: keeping modified {managed_name} server", file=sys.stderr)
        elif name == ".claude/settings.json":
            for label, keys in [("enabledMcpjsonServers", ("enabledMcpjsonServers",)),
                                ("permissions.deny", ("permissions", "deny"))]:
                addition = record[label]
                cursor = obj if len(keys) == 1 else obj.get("permissions", {})
                if keys[-1] in cursor:
                    cursor[keys[-1]] = [v for v in cursor[keys[-1]] if v not in addition["added"]]
                    if not cursor[keys[-1]] and addition["key_created"]:
                        cursor.pop(keys[-1])
            if not obj.get("permissions") and record.get("permissions_created"):
                obj.pop("permissions", None)
        if not obj and record["created"]:
            p.unlink()
        elif obj != before:
            original = _decode(record["original"])
            _atomic_write(p, original if original is not None and obj == json.loads(original)
                          else _dump(obj))
    if "claude" in m:
        p = t.path("CLAUDE.md")
        record = m["claude"]
        if p.exists():
            data = p.read_bytes()
            installed = _decode(record["installed"])
            original = _decode(record["original"])
            if data == installed:
                _restore(p, original)
            else:
                _remove_unchanged_block(p, data, installed, original)
    for name, record in m["files"].items():
        if name == SETTINGS_FILE:
            # Compatibility with installers that recorded a seeded settings file.
            continue
        p = t.path(name)
        if not p.exists():
            continue
        if hashlib.sha256(p.read_bytes()).hexdigest() == record["sha256"]:
            if name in (f"{AOK_DIR}/.gitignore", f"{LEGACY_DIR}/.gitignore") and record["original"] is None:
                # The ignore is an intentional safety marker: uninstall retains
                # runtime state and backup files; do not expose them to Git.
                continue
            _restore(p, _decode(record["original"]))
            parent = p.parent
            while parent != target and parent.name not in (AOK_DIR, LEGACY_DIR) and not parent.is_symlink():
                try:
                    parent.rmdir()
                except OSError:
                    break
                parent = parent.parent
        elif name == "AGENTS.md" and record.get("managed_block"):
            _remove_unchanged_block(p, p.read_bytes(), _decode(record["managed_block"]),
                                    _decode(record["original"]))
        else:
            print("Warning: keeping modified file: " + name, file=sys.stderr)
    mp.unlink()
    if purge:
        # Purge is explicit for AOK-owned local state only. Legacy .ai may contain
        # unrelated project metadata and must be migrated or cleaned separately.
        canonical_dir = t.path(AOK_DIR)
        if canonical_dir.is_dir():
            shutil.rmtree(canonical_dir)


def _remove_unchanged_block(p: Path, current: bytes, installed: bytes | None,
                            original: bytes | None) -> None:
    """Remove only the exact block AOK installed, retaining independent policy edits."""
    try:
        current_span = _managed_span(current, p.name)
        installed_span = _managed_span(installed or b"", p.name)
        original_span = _managed_span(original or b"", p.name)
    except SystemExit:
        current_span = installed_span = original_span = None
    if (current_span is None or installed_span is None or
            current[current_span[0]:current_span[1]] != installed[installed_span[0]:installed_span[1]]):
        print("Warning: keeping modified file: " + p.name, file=sys.stderr)
        return
    previous = original[original_span[0]:original_span[1]] if original_span else b""
    _atomic_write(p, current[:current_span[0]] + previous + current[current_span[1]:])


def _restore(p: Path, data: bytes | None) -> None:
    if data is None:
        p.unlink(missing_ok=True)
    else:
        _atomic_write(p, data)


def main(argv: list[str]) -> None:
    """Entry point of scripts/setup.sh and scripts/uninstall.sh (kept for existing users)."""
    cmd, args = argv[0], argv[1:]
    flag = "--force" if cmd == "setup" else "--purge"
    if len(args) not in (1, 2) or (len(args) == 2 and args[1] != flag):
        sys.exit(f"Usage: {cmd}.sh <target_dir> [{flag}]")
    target = Path(args[0]).resolve()
    if cmd == "uninstall":
        uninstall(target, purge=len(args) == 2)
        return
    install(target, force=len(args) == 2)
    print("Review project settings and trust the selected host workspace before enabling MCP.")
    print("BRIDGE_PROJECT_ROOT=" + shlex.quote(str(target)) + " uv run --project "
          + shlex.quote(str(KIT)) + f" {NAME} health")


if __name__ == "__main__":
    main(sys.argv[1:])
