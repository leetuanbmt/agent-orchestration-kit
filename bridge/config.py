"""Project runtime configuration owned by .aok/settings.yaml (legacy .ai is migration input)."""

from __future__ import annotations

import json
import re
import stat
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationError, model_validator

import yaml
from .integration_settings import IntegrationSettings
from .artifact_layout import ArtifactSettings

from . import storage
from .registry import find_root as find_root

AI_DIR = ".aok"
LEGACY_AI_DIR = ".ai"
SETTINGS_FILE = f"{AI_DIR}/settings.yaml"
CONFIG_FILE = "config.json"  # legacy migration input only
LEGACY_SETTINGS = f"{LEGACY_AI_DIR}/{CONFIG_FILE}"
LOCAL_FILES = ("accounts.yaml", "orchestrator.yaml")
_MAX_CONFIG_BYTES = 1024 * 1024
DEFAULT_PROTECTED_PATHS = [
    ".env", ".env.*", "**/.env", "**/.env.*", "*.pem", "*.key", "**/*.pem", "**/*.key",
    ".git/**", ".ai/**", ".mcp.json", ".claude/settings.json", ".claude/settings.local.json",
    # Project-owned harness and IDE control files are reviewed outside ordinary
    # executor tasks. Nested host discovery must not weaken the same safety floor.
    ".aok/**", "**/.aok/**", "aok.yaml", "**/aok.yaml", "**/.ai/**", "**/.git/**",
    "AGENTS.md", "**/AGENTS.md", "AGENTS.override.md", "**/AGENTS.override.md",
    "CLAUDE.md", "**/CLAUDE.md", "CLAUDE.local.md", "**/CLAUDE.local.md",
    "GEMINI.md", "**/GEMINI.md",
    ".claude/**", "**/.claude/**", ".codex/**", "**/.codex/**",
    ".agents/**", "**/.agents/**", ".agent/**", "**/.agent/**",
    ".gemini/**", "**/.gemini/**", ".opencode/**", "**/.opencode/**",
    ".claude-plugin/**", "**/.claude-plugin/**", ".codex-plugin/**", "**/.codex-plugin/**",
    ".antigravity-plugin/**", "**/.antigravity-plugin/**", ".gemini-plugin/**", "**/.gemini-plugin/**",
    ".cursor/**", "**/.cursor/**", ".vscode/**", "**/.vscode/**",
    "**/.mcp.json", "mcp.json", "**/mcp.json", "mcp_config.json", "**/mcp_config.json",
    "opencode.json", "**/opencode.json", "opencode.jsonc", "**/opencode.jsonc",
    "plugin.json", ".envrc", "**/.envrc",
]
DEFAULT_ENV_DENY = ["*_API_KEY", "*_TOKEN", "*_SECRET*", "*PASSWORD*", "AWS_*"]


class AccountConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    codex_home: str


class AutoSwitchConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    min_remaining_pct: float = Field(10.0, ge=0, le=100)
    fallback_accounts: list[str] = []


class ApprovedBusinessSource(BaseModel):
    """Owner-approved digest and deciding authority for one local source snapshot."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    authority: str = Field(min_length=1, max_length=1000)


class BridgeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    _source: str = PrivateAttr(default=SETTINGS_FILE)

    @property
    def source_file(self) -> str:
        return self._source

    accounts: dict[str, AccountConfig] = {}
    default_account: str = "default"
    lock_dir: str | None = None
    auto_switch: AutoSwitchConfig = AutoSwitchConfig()

    codex_bin: str = "codex"
    claude_bin: str = "claude"
    # Owner-supplied hooks-only file: trusted code runs without a sandbox.
    claude_hook_settings: str | None = None
    # Files or directories holding secrets (e.g. the env file a wrapper sources token_env from):
    # denied to Claude agents' reads and Bash and to verification commands, like account homes.
    credential_paths: list[str] = []
    # Owner-managed evidence allowlist; agent declarations alone grant no decision authority.
    business_sources: dict[str, ApprovedBusinessSource] = {}
    # Only these exact owner-approved command strings qualify for risk-based no-review.
    trusted_verification: list[str] = []
    opencode_bin: str = "opencode"
    agy_bin: str = "agy"
    model: str | None = None
    # danger-full-access is deliberately not representable: no silent fallback to unrestricted.
    sandbox: Literal["read-only", "workspace-write"] = "workspace-write"
    # Collaborative owners can require a dedicated linked task checkout. The
    # task checkout itself must still have a single writer; no automatic promotion.
    require_linked_worktree: bool = False
    # Skips ~/.codex/config.toml (user hooks, MCP servers, profiles); auth still comes from CODEX_HOME.
    ignore_user_config: bool = True
    default_timeout_s: int = Field(1800, ge=30)
    max_timeout_s: int = Field(7200, ge=30)
    # 1 initial run + 2 rework rounds.
    max_attempts: int = Field(3, ge=1, le=5)
    network_retries: int = Field(1, ge=0, le=3)
    retry_backoff_s: float = Field(10.0, ge=0)
    verify_timeout_s: int = Field(900, ge=5)
    # Owner location of the verification sandbox settings; orchestrator.yaml workflow.verify_* is
    # deprecated. None means "not set here".
    verify_sandbox: Literal["auto", "strict", "none"] | None = None
    verify_writable: list[str] | None = None
    # Executables a verification command may start (argv[0] basename). No shells.
    verify_allowlist: list[str] = [
        "pytest", "uv", "python", "python3", "ruff", "mypy", "make",
        "npm", "npx", "pnpm", "yarn", "node", "go", "cargo", "git", "true", "false",
    ]
    # Never writable by Codex, never allowed in a task's allowed_paths.
    protected_paths: list[str] = DEFAULT_PROTECTED_PATHS
    # A change touching these forces human approval before DONE.
    sensitive_paths: list[str] = [
        "**/migrations/**", "migrations/**", "**/auth/**", "auth/**", "deploy/**",
        ".github/workflows/**", "**/*secret*", "**/*credential*", "Dockerfile", "**/Dockerfile",
    ]
    # Env var names (fnmatch) stripped from the Codex/verification environment.
    env_deny: list[str] = DEFAULT_ENV_DENY
    env_allow: list[str] = []

    @model_validator(mode="after")
    def enforce_safety_floor(self) -> BridgeConfig:
        self.protected_paths = list(dict.fromkeys([*DEFAULT_PROTECTED_PATHS, *self.protected_paths]))
        self.env_deny = list(dict.fromkeys([*DEFAULT_ENV_DENY, *self.env_deny]))
        return self

    @model_validator(mode="after")
    def validate_credential_paths(self) -> BridgeConfig:
        from .security import rule_unsafe
        paths = [str(Path(p).expanduser()) for p in self.credential_paths]
        for p in paths:
            # Each becomes a Claude Read(...) rule and a Seatbelt literal: no glob, quote or
            # control character may widen or break either.
            if not Path(p).is_absolute() or rule_unsafe([p]) or set(p) & set('*?[]{}!"\\') \
                    or any(ord(c) < 32 or ord(c) == 127 for c in p):
                raise ValueError(f"credential_paths: {p!r} must be an absolute path without "
                                 "spaces, quotes, glob or control characters")
        self.credential_paths = paths
        return self

    @model_validator(mode="after")
    def validate_accounts(self) -> BridgeConfig:
        for name in self.accounts:
            if name == "default" or re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", name) is None:
                raise ValueError(f"invalid or reserved account name: {name}")
        if self.default_account != "default" and self.default_account not in self.accounts:
            raise ValueError(f"unknown default_account: {self.default_account}")
        fallbacks = self.auto_switch.fallback_accounts
        if len(fallbacks) != len(set(fallbacks)):
            raise ValueError("duplicate fallback_accounts")
        for name in fallbacks:
            if name != "default" and name not in self.accounts:
                raise ValueError(f"unknown fallback account: {name}")
        return self


class ProjectSettings(BaseModel):
    """Version 2 owns all project configuration; version 1 is migration input."""

    model_config = ConfigDict(extra="forbid", strict=True)
    version: Literal[1, 2]
    orchestration: dict | None = None
    runtime: BridgeConfig = Field(default_factory=BridgeConfig)
    integrations: IntegrationSettings = Field(default_factory=IntegrationSettings)
    artifacts: ArtifactSettings = Field(default_factory=ArtifactSettings)

    @model_validator(mode="after")
    def safe_artifact_paths(self) -> ProjectSettings:
        if self.version == 1 and "orchestration" in self.model_fields_set:
            raise ValueError("orchestration requires project settings version 2")
        if self.version == 2 and self.runtime.accounts:
            raise ValueError("account homes must use private machine registry login references")
        if self.orchestration is not None:
            allowed = {"version", "accounts", "agents", "roles", "routing", "workflow", "security"}
            if set(self.orchestration) - allowed:
                raise ValueError("unknown orchestration key")
            accounts = self.orchestration.get("accounts") or {}
            if not isinstance(accounts, dict) or any(not isinstance(a, dict) for a in accounts.values()):
                raise ValueError("orchestration.accounts must map names to records")
            if any("home" in a for a in accounts.values()):
                raise ValueError("account homes belong in the private machine registry")
        self.artifacts.validate_protected(self.runtime.protected_paths)
        return self

    @model_validator(mode="before")
    @classmethod
    def version_is_integer(cls, value):
        if not isinstance(value, dict) or type(value.get("version")) is not int:
            raise ValueError("version must be integer 1 or 2")
        return value


class _UniqueYAMLLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        if not isinstance(node, yaml.nodes.MappingNode):
            raise ValueError("expected a mapping")
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str):
                raise ValueError("mapping keys must be strings")
            if key in result:
                raise ValueError("duplicate YAML mapping key")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


def strict_yaml_value(text: str):
    """Reject ambiguous or unsafe YAML, without echoing document contents into logs."""
    if len(text.encode("utf-8")) > _MAX_CONFIG_BYTES:
        raise ValueError("settings document exceeds 1 MiB")
    try:
        for token in yaml.scan(text):
            if isinstance(token, (yaml.tokens.AnchorToken, yaml.tokens.AliasToken, yaml.tokens.TagToken)):
                raise ValueError("YAML anchors, aliases and explicit tags are unsupported")
        raw = yaml.load(text, Loader=_UniqueYAMLLoader)
    except (yaml.YAMLError, RecursionError):
        raise ValueError("invalid or excessively nested YAML") from None
    return raw


def strict_yaml_mapping(text: str) -> dict:
    raw = strict_yaml_value(text)
    if not isinstance(raw, dict):
        raise ValueError("expected a mapping at the top level")
    return raw


def _unique_json_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON mapping key")
        result[key] = value
    return result


def legacy_runtime_mapping(text: str) -> dict:
    try:
        raw = json.loads(text, object_pairs_hook=_unique_json_pairs)
    except (ValueError, RecursionError):
        raise ValueError(f"{LEGACY_SETTINGS}: invalid or ambiguous JSON") from None
    if not isinstance(raw, dict):
        raise ValueError(f"{LEGACY_SETTINGS}: expected a mapping at the top level")
    return raw


def _validation_message(exc: ValidationError) -> str:
    # Do not include raw, untrusted values/errors; in particular never echo credential material.
    return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['type']}" for e in exc.errors())


def parse_project_settings(text: str) -> ProjectSettings:
    try:
        return ProjectSettings.model_validate(strict_yaml_mapping(text))
    except ValidationError as exc:
        raise ValueError(f"{SETTINGS_FILE}: {_validation_message(exc)}") from None
    except ValueError as exc:
        raise ValueError(f"{SETTINGS_FILE}: {exc}") from None


def read_project_config_bytes(root: Path, name: str) -> bytes | None:
    """Bounded, regular, in-project reads; reject symlinked config or parent dirs."""
    path = root / name
    for parent in path.parents:
        if parent == root:
            break
        if parent.is_symlink():
            raise ValueError(f"{name}: symlinked parent is not supported")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"{name}: expected a regular file, not a symlink or directory")
    if info.st_size > _MAX_CONFIG_BYTES:
        raise ValueError(f"{name}: settings document exceeds 1 MiB")
    # O_NOFOLLOW where available; fstat also prevents reading a replaced nonregular file.
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
            raise ValueError(f"{name}: configuration changed while opening")
        data = stream.read(_MAX_CONFIG_BYTES + 1)
    if len(data) > _MAX_CONFIG_BYTES:
        raise ValueError(f"{name}: settings document exceeds 1 MiB")
    return data


def read_project_config_text(root: Path, name: str) -> str | None:
    data = read_project_config_bytes(root, name)
    if data is None:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeError:
        raise ValueError(f"{name}: invalid UTF-8") from None


def config_dir(root: Path) -> str:
    """Select one active configuration namespace; unrelated legacy files do not count."""
    canonical = [root / SETTINGS_FILE, *(root / AI_DIR / p for p in LOCAL_FILES)]
    legacy = [root / LEGACY_SETTINGS, *(root / LEGACY_AI_DIR / p for p in LOCAL_FILES)]
    is_present = lambda p: p.exists() or p.is_symlink()
    new, old = any(map(is_present, canonical)), any(map(is_present, legacy))
    if new and old:
        raise ValueError("ambiguous project settings: both .aok and legacy .ai configuration files exist; "
                         "review and back up the conflicting input before choosing one namespace")
    return LEGACY_AI_DIR if old else AI_DIR


def load_project_settings(root: Path) -> ProjectSettings | None:
    if config_dir(root) == LEGACY_AI_DIR:
        return None
    text = read_project_config_text(root, SETTINGS_FILE)
    if text is None:
        return None
    settings = parse_project_settings(text)
    if settings.version == 2 and any(read_project_config_bytes(root, f"{AI_DIR}/{p}") is not None for p in LOCAL_FILES):
        raise ValueError("ambiguous version 2 settings with old orchestration/account sidecars; inspect migration backup")
    return settings


def config_from_texts(canonical: str | None, legacy: str | None) -> BridgeConfig:
    if canonical is not None and legacy is not None:
        raise ValueError(f"ambiguous project settings: both {SETTINGS_FILE} and {LEGACY_SETTINGS} exist")
    if canonical is not None:
        return parse_project_settings(canonical).runtime
    if legacy is None:
        return BridgeConfig()
    try:
        cfg = BridgeConfig.model_validate(legacy_runtime_mapping(legacy))
    except ValidationError as exc:
        raise ValueError(f"{LEGACY_SETTINGS}: {_validation_message(exc)}") from None
    cfg._source = LEGACY_SETTINGS
    return cfg


def load_config(root: Path) -> BridgeConfig:
    settings = load_project_settings(root)
    if settings is not None:
        return settings.runtime
    return config_from_texts(None, read_project_config_text(root, LEGACY_SETTINGS))


def state_dir(root: Path) -> Path:
    """Create private mutable state for this worktree."""
    path = storage.locate(root, create=True).dir
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.chmod(0o700)
    return path


def ensure_ai_dir(root: Path) -> None:
    path = root / AI_DIR
    if path.is_symlink():
        raise ValueError(f"symlinked {AI_DIR} directory is not supported")
    path.mkdir(parents=True, exist_ok=True)
    try:
        with (path / ".gitignore").open("x") as f:
            f.write("*\n!.gitignore\n!settings.yaml\n")
    except FileExistsError:
        pass
