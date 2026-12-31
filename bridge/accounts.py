"""Isolated account resolution and credential-free discovery, per provider."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import osutil, registry, security, storage
from . import platforms, runtime, runtime_trust
from .config import BridgeConfig
from .registry import known_projects as known_projects
from .registry import registry_dir
from .registry import remember_project as remember_project
from .state import ConflictError

# Env var that points each provider's CLI at an isolated auth home. agy has no such variable
# and keeps its login under $HOME/.gemini, so its isolated home is a whole HOME (probed on
# agy 1.4.5). opencode has none at all: its only account is the global login.
HOME_ENV = {"openai": "CODEX_HOME", "anthropic": "CLAUDE_CONFIG_DIR", "google": "HOME"}
GLOBAL_HOME = {"openai": ".codex", "anthropic": ".claude", "google": ".gemini"}
# Machine-wide accounts created by `aok account-add`, usable from every project.
_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")


# One name may be reused across providers. The account added second keeps a unique id,
# `<name>@<provider>`, so state, quota, slots and tasks stay keyed by a single string.
def account_id(name: str, provider: str) -> str:
    return f"{name}@{provider}"


def display_name(account: str) -> str:
    return account.partition("@")[0]


def pick_account(name: str, provider: str | None, known: Mapping[str, str]) -> str:
    """The id for a typed account name; `known` maps ids to providers.

    `--provider` (or a typed `name@provider`) chooses between accounts sharing the name."""
    if "@" in name:
        return name
    same = {k: v for k, v in known.items() if display_name(k) == name}
    if provider:
        match = [k for k, v in same.items() if v == provider]
        if not match:
            raise ValueError(f"no {provider} account named {name}")
        return match[0]
    if len(same) > 1:
        raise ValueError(f"{name} is used by {', '.join(sorted(same.values()))}: add "
                         "--provider")
    return next(iter(same), name)


@dataclass(frozen=True)
class Account:
    name: str
    home: Path | None  # None = the provider's inherited global login, used read-only
    provider: str = "openai"
    # Name of a variable in the bridge's own environment holding this account's Claude token
    # (`claude setup-token`); passed to its runs only, as CLAUDE_CODE_OAUTH_TOKEN.
    token_env: str | None = None
    # "keychain": the same token, stored in the macOS Keychain (`account-set-token`); "file":
    # in a 0600 file under ~/.agent-bridge/credentials (hosts without a Keychain).
    credential: str | None = None
    # What that secret is: a setup-token ("oauth_token") or a Console API key ("api_key").
    credential_kind: str = "oauth_token"

    @property
    def codex_home(self) -> Path | None:
        return self.home


def resolve_profile(name: str, provider: str, home: str | None, root: Path | None,
                    token_env: str | None = None, credential: str | None = None,
                    credential_kind: str = "oauth_token") -> Account:
    """`root` is the project the account is used from; None when registering it machine-wide."""
    if home is None:
        return Account(name, None, provider, token_env, credential, credential_kind)
    path = Path(home).expanduser()
    if not path.is_absolute():
        raise ValueError(f"account {name}: home must be absolute")
    path = path.resolve()
    global_home = (Path.home() / GLOBAL_HOME[provider]).resolve()
    snapshots = (Path.home() / ".codex-accounts").resolve()
    shared = (root is not None and path.is_relative_to(root.resolve())) or path == global_home
    shared |= path == Path.home().resolve()
    if provider == "openai":
        # codex-switch snapshot profiles hold copied tokens; only its fresh-login homes count.
        shared |= path.is_relative_to(snapshots) and path.parent != snapshots / "homes"
    else:
        shared |= path.is_relative_to(global_home)
    if shared:
        raise ValueError(f"account {name}: home must be isolated from the project and the "
                         "global login")
    return Account(name, path, provider, token_env, credential, credential_kind)


def resolve(cfg: BridgeConfig, root: Path, name: str | None) -> Account:
    """Legacy `.ai/config.json` accounts: Codex homes keyed by name, plus `default`."""
    name = cfg.default_account if name is None else name
    if name == "default":
        return Account(name, None)
    if name not in cfg.accounts:
        raise ValueError(f"unknown account: {name}")
    try:
        return resolve_profile(name, "openai", cfg.accounts[name].codex_home, root)
    except ValueError as e:
        raise ValueError("codex_home must be isolated from the project and global accounts"
                         if "isolated" in str(e) else "codex_home must be absolute") from e


CLAUDE_TOKEN_ENV = "CLAUDE_CODE_OAUTH_TOKEN"
CLAUDE_TOKEN_PREFIX = "sk-ant-oat"  # what `claude setup-token` prints
CLAUDE_KEY_ENV = "ANTHROPIC_API_KEY"
# credential_kind -> (variable its runs get, prefix the value must have). A value of the other
# kind is never forwarded: a setup-token and an API key bill different sources.
CREDENTIAL_KINDS = {"oauth_token": (CLAUDE_TOKEN_ENV, CLAUDE_TOKEN_PREFIX),
                    "api_key": (CLAUDE_KEY_ENV, "sk-ant-api")}
KEYCHAIN_SERVICE = "agent-bridge"


def keychain_account(acc: Account) -> str:
    """The Keychain item's account field: the auth home, so every project shares one item."""
    return account_key(acc) if acc.home else f"{acc.provider}:account:{acc.name}"


def keychain_executable() -> str | None:
    return "/usr/bin/security" if keychain_available() else None


def keychain(*args: str) -> subprocess.CompletedProcess[str] | None:
    """Run macOS `security` in the bridge's own env, never an account's (an agy account HOME
    has no keychain). Callers never put its output into an error, an event or a log: it can
    hold the secret."""
    exe = keychain_executable()
    if not exe:
        return None
    try:
        return subprocess.run([exe, *args], capture_output=True, text=True,
                              env=runtime_trust.probe_env(os.environ), timeout=20, check=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):  # no `security` (Linux) or a hung prompt
        return None


def keychain_available() -> bool:
    return sys.platform == "darwin"


def _keychain_token(acc: Account) -> str | None:
    found = keychain("find-generic-password", "-s", KEYCHAIN_SERVICE,
                     "-a", keychain_account(acc), "-w")
    return found.stdout.strip() if found is not None and found.returncode == 0 else None


# token_env variables, moved out of os.environ on first sight so no child inherits them even if
# an env_allow entry or a hook's own environment would let one through the scrub.
TOKEN_ENV_RE = re.compile(r"AGENT_BRIDGE_CLAUDE_[A-Z0-9_]{1,40}_TOKEN")
_ENV_SECRETS: dict[str, str] = {}


def capture_env_secrets() -> None:
    """Move every token_env-shaped variable from os.environ into memory (start of each command)."""
    for name in [k for k in os.environ if TOKEN_ENV_RE.fullmatch(k)]:
        _ENV_SECRETS[name] = os.environ.pop(name)
        security.remember_secret(_ENV_SECRETS[name])


def bridge_child_env(env: Mapping[str, str]) -> dict[str, str]:
    """`env` plus the captured token variables, for a bridge CLI child (TUI, web) only."""
    return {**env, **_ENV_SECRETS}


def _env_secret(name: str | None) -> str:
    if not name:
        return ""
    capture_env_secrets()
    return _ENV_SECRETS.get(name, "")


_FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9@._-]{0,79}")


def credential_file(acc: Account) -> Path:
    if not _FILE_NAME.fullmatch(acc.name) or ".." in acc.name:
        raise ValueError(f"account {acc.name!r} cannot name a credential file")
    return registry_dir() / "credentials" / acc.name


def _tilde(path: Path) -> str:
    try:
        return f"~/{path.relative_to(Path.home())}"
    except ValueError:
        return str(path)


def _store_problem(directory: Path) -> str | None:
    if os.name == "nt":
        return "File credential storage requires POSIX permissions; use WSL2 or another supported host"
    try:
        st = directory.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o777 != 0o700:
        return f"{_tilde(directory)} must be a 0700 directory (not a symlink) owned by you"
    return None


def _file_secret(acc: Account) -> tuple[bool, str, str | None]:
    """(present, value, problem). The value is read only from a regular file the user owns that
    no one else can read; a refused file yields "" and the reason, never its content."""
    try:
        path = credential_file(acc)
    except ValueError as e:
        return False, "", str(e)
    if problem := _store_problem(path.parent):
        return os.path.lexists(path), "", problem
    try:
        # O_NOFOLLOW refuses a symlink, O_NONBLOCK a FIFO that would hang; fstat judges the
        # very file that is read.
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return False, "", None
    except OSError:
        return True, "", f"{_tilde(path)} is not a regular file"
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return True, "", f"{_tilde(path)} is not a regular file"
        if st.st_uid != os.geteuid():
            return True, "", f"{_tilde(path)} is not owned by you"
        if st.st_mode & 0o077:
            return True, "", (f"{_tilde(path)} is group- or world-readable (mode "
                              f"{st.st_mode & 0o777:04o}): chmod 600 {_tilde(path)}")
        value = os.read(fd, 65536).decode(errors="replace").strip()
    finally:
        os.close(fd)
    return True, value, None


def store_credential_file(acc: Account, value: str) -> Path:
    """Write the account's secret atomically: 0600 file in a 0700 directory."""
    platforms.require_execution_host()
    path = credential_file(acc)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.parent.is_symlink() and path.parent.stat().st_uid == os.geteuid():
        path.parent.chmod(0o700)
    if problem := _store_problem(path.parent):
        raise ValueError(problem)
    tmp = path.parent / f".{path.name}.{os.getpid()}.tmp"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as out:
            out.write(value + "\n")
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


def delete_credential_file(acc: Account) -> bool:
    platforms.require_execution_host()
    try:
        credential_file(acc).unlink()
    except FileNotFoundError:
        return False
    return True


def _raw_secret(acc: Account) -> str:
    if acc.credential == "keychain":
        secret = _keychain_token(acc) or ""
    elif acc.credential == "file":
        secret = _file_secret(acc)[1]
    else:
        secret = _env_secret(acc.token_env)
    security.remember_secret(secret)
    return secret


def claude_token(acc: Account) -> str | None:
    """The account's secret, only if it has its kind's prefix: a wrong value is never forwarded."""
    secret = _raw_secret(acc)
    return secret if secret.startswith(CREDENTIAL_KINDS[acc.credential_kind][1]) else None


def credential_check(acc: Account) -> dict[str, Any] | None:
    """Where the account's secret comes from and whether it is usable; never the value.
    None when the account relies on its home's own CLI login."""
    problem = None
    if acc.credential == "keychain":
        reference = f"keychain {KEYCHAIN_SERVICE}/{keychain_account(acc)}"
        if not keychain_available():
            problem = "the macOS Keychain is not available on this host: use credential: file"
    elif acc.credential == "file":
        reference = f"file {_tilde(registry_dir() / 'credentials' / acc.name)}"
    elif acc.token_env:
        reference = f"env {acc.token_env}"
    else:
        return None
    if acc.credential == "file":
        present, raw, problem = _file_secret(acc)
        security.remember_secret(raw)
    else:
        raw = _raw_secret(acc)
        present = bool(raw)
    out = {"reference": reference, "kind": acc.credential_kind, "present": present,
           "well_formed": raw.startswith(CREDENTIAL_KINDS[acc.credential_kind][1])}
    return out | ({"problem": problem} if problem else {})


def account_env(acc: Account, base: Mapping[str, str]) -> dict[str, str]:
    env = dict(base)
    if acc.home is not None:
        env[HOME_ENV[acc.provider]] = str(acc.home)
    if acc.token_env or acc.credential:
        # Read from the bridge's memory, the Keychain or the file store, not `base`: scrubbing removed it
        # there, so no other account's run (and no verification command) ever sees it. A key
        # an `env_allow` let through would win over the token in `claude -p`, so it goes too.
        env.pop(CLAUDE_TOKEN_ENV, None)
        env.pop(CLAUDE_KEY_ENV, None)
        if token := claude_token(acc):
            env[CREDENTIAL_KINDS[acc.credential_kind][0]] = token
    return env


def codex_overrides(acc: Account) -> list[str]:
    # File credential store keeps an isolated Codex home off the shared OS keychain entry.
    if acc.provider != "openai" or acc.home is None:
        return []
    return ["-c", 'cli_auth_credentials_store="file"']


def binary(cfg: BridgeConfig, provider: str, *, root: Path | None = None) -> str:
    """Display the configured name; execution must use a resolved trusted path."""
    return getattr(cfg, runtime.PROVIDERS[provider].config_key)


AGY_TOKEN = Path(".gemini") / "antigravity-cli" / "antigravity-oauth-token"


def _probe_cwd() -> Path:
    # A status command should never load the inspected project's configuration or hooks.
    return Path.home()


def account_probe_env(acc: Account, *, root: Path | None = None) -> dict[str, str]:
    base = runtime_trust.probe_env(os.environ, root=root)
    # A user selected an external provider home in their own environment.
    home_key = HOME_ENV.get(acc.provider)
    keys = ([home_key] if home_key and acc.home is None else [])
    if acc.provider == "opencode":
        keys += ["XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"]
    for key in keys:
        value = os.environ.get(key)
        if value and Path(value).is_absolute() and (root is None or
                not Path(value).resolve().is_relative_to(root.resolve())):
            base[key] = value
    return account_env(acc, base)


def login_status(cfg: BridgeConfig, acc: Account, *, root: Path | None = None,
                 allow_credential_probe: bool = False) -> bool | None:
    if platforms.execution_block_reason():
        return None
    # Do not touch a configured secret or start a process until executable trust is established.
    try:
        exe = runtime.resolve_provider(cfg, acc.provider, root)
    except (OSError, ValueError, TypeError):
        return None
    # Missing/malformed credentials are a known false, even if the CLI is not installed.
    if acc.token_env or acc.credential:
        if not claude_token(acc):
            return False
        # Listing/health is not authority to transmit a selected secret. Only
        # explicit account verification or an actual task routing decision probes it.
        if not allow_credential_probe:
            return None
    if not exe:
        return None
    argv = {"openai": [exe, "login", "status", *codex_overrides(acc)],
            "anthropic": [exe, "auth", "status"],
            "google": [exe, "login", "--status"],
            "opencode": [exe, "auth", "list", "--format", "json", "--standalone"]}[acc.provider]
    try:
        result = subprocess.run(argv, cwd=_probe_cwd(), env=account_probe_env(acc, root=root),
                                timeout=20, capture_output=True, text=True, errors="replace",
                                check=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if acc.provider == "anthropic":
        try:
            value = json.loads(result.stdout).get("loggedIn")
            if not isinstance(value, bool) or (value and result.returncode):
                return None
            return value if result.returncode in (0, 1) else None
        except (ValueError, AttributeError):
            return None
    if acc.provider == "opencode":
        if result.returncode:
            return None
        try:
            value = json.loads(result.stdout)
            return bool(value) if isinstance(value, list) and all(
                isinstance(row, dict) for row in value) else None
        except ValueError:
            # Older official CLI releases print a provider list; no output or
            # unexpected format is not evidence of a successful authentication.
            return True if any(line.strip().endswith("stored") for line in result.stdout.splitlines()) else None
    if acc.provider == "google":
        # Official CLI contract is login --status: 0/1, but an unsupported command
        # or broken older CLI must not be inferred to be logged out from any exit 1.
        if result.returncode == 0:
            return True
        text = (result.stdout + result.stderr).lower()
        return False if result.returncode == 1 and any(
            marker in text for marker in ("not logged in", "not authenticated", "logged out", "sign in")) else None
    if result.returncode == 0:
        return True
    text = (result.stdout + result.stderr).lower()
    return False if result.returncode == 1 and "not logged in" in text else None


def login_argv(cfg: BridgeConfig, acc: Account, device_auth: bool = False,
               api_key: bool = False, *, root: Path | None = None) -> list[str]:
    """Interactive, official provider login; never execute an unapproved project override."""
    exe = runtime.resolve_provider(cfg, acc.provider, root)
    if not exe:
        raise ValueError(f"trusted {acc.provider} runtime missing; run aok provider list")
    return {"openai": [exe, "login", *codex_overrides(acc),
                       *(["--device-auth"] if device_auth else []),
                       *(["--with-api-key"] if api_key else [])],
            "anthropic": [exe, "auth", "login"],
            "google": [exe, "login", *(["--no-browser"] if device_auth else [])],
            "opencode": [exe, "auth", "login"]}[acc.provider]


def global_login_marker(cfg: BridgeConfig, provider: str) -> object:
    """Something that changes when the provider's global login changes, read without tokens."""
    if provider == "openai":
        return global_auth_fingerprint()
    if provider == "anthropic":
        return global_claude_identity(cfg)
    if provider == "google":
        token = Path.home() / AGY_TOKEN
        with contextlib.suppress(OSError):
            st = token.stat()
            return st.st_mtime_ns, st.st_size
    return None


# ---- machine-wide registry --------------------------------------------------------------------
# The project list lives in bridge/registry.py; its lock keeps the name callers know here.
_projects_lock = registry.projects_lock


def load_registry() -> dict[str, dict[str, str | None]]:
    registry.adopt_legacy()
    path = registry_dir() / "accounts.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected an object")
    return data


def _save_registry(data: dict[str, dict[str, str | None]]) -> None:
    base = registry_dir()
    base.mkdir(mode=0o700, exist_ok=True)
    tmp = base / f"accounts.json.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as out:
            out.write(json.dumps(data, indent=2, sort_keys=True) + "\n")
        os.replace(tmp, base / "accounts.json")
    finally:
        tmp.unlink(missing_ok=True)


def register(name: str, provider: str, home: str | None = None) -> Account:
    """Record a machine-wide account; without `home`, create a fresh one under the registry."""
    with registry.projects_lock():
        return _register(name, provider, home)


def _register(name: str, provider: str, home: str | None) -> Account:
    if name == "default" or not _NAME.fullmatch(name):
        raise ValueError(f"invalid or reserved account name: {name!r} (use [a-z0-9_-])")
    if provider not in HOME_ENV and provider != "opencode":
        raise ValueError(f"unknown provider {provider!r}")
    data = load_registry()
    if any(display_name(k) == name and e.get("provider") == provider for k, e in data.items()):
        raise ValueError(f"account {name} ({provider}) already exists")
    key = name if name not in data else account_id(name, provider)
    if provider not in HOME_ENV:
        # opencode has no isolated home: the account is its global login, so only one exists.
        if home is not None:
            raise ValueError(f"{provider} has no isolated home; its global login is used")
        if other := next((n for n, e in data.items() if e.get("provider") == provider), None):
            raise ValueError(f"account {other} already uses the global {provider} login")
        data[key] = {"provider": provider, "home": None}
        _save_registry(data)
        return Account(key, None, provider)
    if home is None:
        path = registry_dir() / "homes" / key
        try:
            path.mkdir(mode=0o700, parents=True, exist_ok=False)
        except FileExistsError:
            raise ValueError(
                f"{path} already exists but no registry account owns it; rerun "
                f"`aok account-add --provider {provider} --home {path} {name}` "
                "to keep the login in it, or remove the directory for a fresh one") from None
        if provider == "openai":
            # Interactive `codex` started with this CODEX_HOME must find the file-stored login.
            (path / "config.toml").write_text('cli_auth_credentials_store = "file"\n')
        home = str(path)
    acc = resolve_profile(key, provider, home, None)
    for other, entry in data.items():
        if entry.get("home") and Path(entry["home"]).resolve() == acc.home:
            raise ValueError(f"{acc.home} is already the home of account {other}")
    data[key] = {"provider": provider, "home": str(acc.home)}
    _save_registry(data)
    return acc


def unregister(name: str) -> bool:
    """Forget a registry account; delete its home only when the registry created it."""
    with registry.projects_lock():
        data = load_registry()
        entry = data.pop(name, None)
        if entry is None:
            raise ValueError(f"no registry account {name!r}")
        _save_registry(data)
    home = Path(entry["home"]) if entry.get("home") else None
    owned = home is not None and home.parent == registry_dir() / "homes"
    if owned and home.is_dir() and not home.is_symlink():
        shutil.rmtree(home)
    return owned


def shell_use(acc: Account) -> str:
    """Shell code that points interactive CLIs at this account (`eval "$(...)"`)."""
    var = HOME_ENV.get(acc.provider)
    if acc.provider == "google":
        if acc.home is None:
            return "unset -f agy 2>/dev/null; true"
        return f"agy() {{ HOME={shlex.quote(str(acc.home))} command agy \"$@\"; }}"
    if var is None:
        return "true  # opencode always uses its global login"
    if acc.home is None:
        return f"unset {var}"
    return f"export {var}={shlex.quote(str(acc.home))}"


def claude_switch_profiles(root: Path | None = None) -> dict:
    """claude-switch profiles hold copied tokens: listed so the user knows they exist, never used."""
    exe = runtime_trust.resolve_binary("claude-switch", default="claude-switch", root=root)
    if platforms.execution_block_reason() or not exe:
        return {"installed": bool(exe), "profiles": []}
    try:
        out = subprocess.run([exe, "list"], capture_output=True, text=True,
                             env=runtime_trust.probe_env(os.environ, root=root), cwd=_probe_cwd(),
                             timeout=20, check=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return {"installed": True, "profiles": []}
    profiles = []
    for line in out.stdout.splitlines():
        parts = line.lstrip("* ").split()
        if parts and _NAME.fullmatch(parts[0]):
            profiles.append({"name": parts[0], "email": parts[1] if len(parts) > 1 else None})
    return {"installed": True, "profiles": profiles}


def global_auth_fingerprint() -> str | None:
    try:
        return hashlib.sha256((Path.home() / ".codex" / "auth.json").read_bytes()).hexdigest()
    except FileNotFoundError:
        return None


def global_claude_identity(cfg: BridgeConfig, *, root: Path | None = None) -> str | None:
    """Hash of who the global Claude login is, to detect a login that escaped its own home."""
    env = runtime_trust.probe_env(os.environ, root=root)
    try:
        exe = runtime.resolve_provider(cfg, "anthropic", root)
        if not exe:
            return None
        out = subprocess.run([exe, "auth", "status"], env=env, cwd=_probe_cwd(), timeout=20,
                             capture_output=True, text=True, check=False,
                             stdin=subprocess.DEVNULL)
        data = json.loads(out.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    who = [data.get(k) for k in ("loggedIn", "authMethod", "email", "orgId", "subscriptionType")]
    return hashlib.sha256(json.dumps(who).encode()).hexdigest()


def codex_switch_profiles(root: Path | None = None) -> dict:
    return {
        "installed": runtime_trust.resolve_binary("codex-switch", default="codex-switch", root=root) is not None,
        "profiles": sorted(p.stem for p in (Path.home() / ".codex-accounts").glob("*.json")
                           if not p.name.startswith(".")),
    }


def discover(cfg: BridgeConfig, root: Path, profiles: list[Account] | None = None) -> dict:
    if profiles is None:
        profiles = [resolve(cfg, root, name) for name in ["default", *sorted(cfg.accounts)]]
    accounts = []
    for acc in profiles:
        accounts.append({
            "name": acc.name, "provider": acc.provider,
            "home": str(acc.home) if acc.home else None,
            "codex_home": str(acc.home) if acc.home and acc.provider == "openai" else None,
            "isolated": acc.home is not None, "logged_in": login_status(cfg, acc, root=root),
            "quota": "UNKNOWN",
        })
    switch = codex_switch_profiles(root)
    switch_exe = runtime_trust.resolve_binary("codex-switch", default="codex-switch", root=root)
    homes = []
    homes_error = None
    if switch["installed"] and switch_exe and not platforms.execution_block_reason():
        try:
            result = subprocess.run(
                [switch_exe, "home", "list", "--json"], timeout=20,
                env=runtime_trust.probe_env(os.environ, root=root), cwd=_probe_cwd(),
                stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False,
            )
            if result.returncode != 0:
                homes_error = f"home list exited {result.returncode}"
            else:
                rows = json.loads(result.stdout)
                if not isinstance(rows, list) or any(
                    not isinstance(row, dict)
                    or not isinstance(row.get("name"), str)
                    or not isinstance(row.get("codex_home"), str)
                    or not isinstance(row.get("logged_in"), bool)
                    for row in rows
                ):
                    raise ValueError("invalid homes")
                configured = {a["codex_home"] for a in accounts if a["codex_home"]}
                homes = [{
                    "name": row["name"], "codex_home": row["codex_home"],
                    "logged_in": row["logged_in"],
                    "configured": str(Path(row["codex_home"]).expanduser().resolve()) in configured,
                    "config_snippet": {"accounts": {
                        row["name"]: {"codex_home": row["codex_home"]}}},
                } for row in rows]
        except subprocess.TimeoutExpired:
            homes_error = "home list timed out"
        except OSError:
            homes_error = "home list unavailable"
        except (ValueError, UnicodeError):
            homes_error = "invalid home list JSON"
    return {
        "default_account": cfg.default_account, "accounts": accounts,
        "claude_switch": claude_switch_profiles(root),
        "codex_switch": {
            "installed": switch["installed"],
            "homes": homes,
            **({"homes_error": homes_error} if homes_error else {}),
            "profiles": [{"name": name, "usable": False, "hint":
                          "not isolated; add it as an account with its own home, then a "
                          "human runs: aok account-login <name>"}
                         for name in switch["profiles"]],
        },
    }


def account_key(acc: Account) -> str:
    seed = str(acc.home) if acc.home else "default"
    return f"{acc.provider}:{seed}" if acc.provider != "openai" else seed


class AccountLock:
    """Cross-process slot lock: an account runs at most `slots` agent processes at once."""

    def __init__(self, acc: Account, lock_dir: str | None, slots: int = 1):
        self.acc = acc
        seed = account_key(acc)
        key = hashlib.sha256(seed.encode()).hexdigest()[:16]
        self._default_lock_dir = not lock_dir
        base = Path(lock_dir) if lock_dir else storage.home() / "locks"
        self.paths = [base / (f"agent-bridge-acct-{key}.lock" if i == 0 else
                              f"agent-bridge-acct-{key}-{i}.lock") for i in range(slots)]
        self.path = self.paths[0]
        homes = [Path.home() / home for home in GLOBAL_HOME.values()]
        if acc.home is not None:
            homes.append(acc.home)
        homes += [Path(os.environ[v]) for v in HOME_ENV.values()
                  if v != "HOME" and os.environ.get(v)]
        if any(self.path.resolve().is_relative_to(home.resolve()) for home in homes):
            raise ValueError("lock_dir must be outside the account homes")
        self._file = None

    def acquire(self) -> None:
        if self._file is not None:
            return
        missing = []
        directory = self.path.parent
        while not directory.exists():
            missing.append(directory)
            directory = directory.parent
        for directory in reversed(missing):
            directory.mkdir(mode=0o700, exist_ok=True)
        if self._default_lock_dir:
            self.path.parent.chmod(0o700)
        for path in self.paths:
            handle = path.open("a")
            try:
                osutil.lock_nonblocking(handle)
            except BlockingIOError:
                handle.close()
                continue
            except BaseException:
                handle.close()
                raise
            self._file = handle
            return
        raise ConflictError(f"account {self.acc.name} is busy in another bridge process")

    def free(self) -> bool:
        """True when at least one slot can be locked right now (a probe; holds nothing).

        Locks are per open file description, so slots held by this process count as held too,
        including the one this instance holds.
        """
        for path in self.paths:
            if not path.parent.exists():
                return True
            if self._file is not None and path == Path(self._file.name):
                continue
            handle = path.open("a")
            try:
                osutil.lock_nonblocking(handle)
            except BlockingIOError:
                continue
            finally:
                handle.close()
            return True
        return False

    def fileno(self) -> int | None:
        return self._file.fileno() if self._file is not None else None

    def release(self) -> None:
        if self._file is not None:
            osutil.unlock(self._file)
            # Keep the inode: unlinking would let waiters lock different files for one account.
            self._file.close()
            self._file = None
