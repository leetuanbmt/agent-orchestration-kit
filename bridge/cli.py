"""Command-line front for the same bridge service (`aok ...`).

Without a subcommand it opens the prompt-first terminal for the current project. `approve` is
the human gate: it requires an interactive terminal and a typed confirmation.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import getpass
import json
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any, get_args

from . import install, orchestrator, osutil, project_settings
from . import platforms, runtime, runtime_trust
from .accounts import (Account, CREDENTIAL_KINDS, KEYCHAIN_SERVICE, account_env, capture_env_secrets,
                       delete_credential_file, global_auth_fingerprint, keychain_available,
                       global_claude_identity, global_login_marker, keychain, keychain_account, keychain_executable,
                       load_registry, login_argv, login_status,
                       pick_account, register, resolve_profile, shell_use,
                       store_credential_file, unregister)
from .config import (AI_DIR, LEGACY_AI_DIR, SETTINGS_FILE, LEGACY_SETTINGS, BridgeConfig, config_dir, ensure_ai_dir, find_root,
                     load_config, config_from_texts, read_project_config_bytes,
                     strict_yaml_mapping, strict_yaml_value, load_project_settings, parse_project_settings)
from .executor import AGENT_ENV
from .models import TaskKind
from .registry import registry_dir
from .service import Bridge, dumps, project_tasks, resolve_account


def _human_confirm(task_id: str) -> bool:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("refused: human action needs an interactive terminal (human approval only)",
              file=sys.stderr)
        return False
    typed = input(f"Type the task id to confirm {task_id}: ").strip()
    return typed == task_id


def _server_entry() -> dict[str, Any]:
    """Call the installed tool by name when this process is it; otherwise go through uv."""
    on_path = shutil.which(install.NAME)
    if not install.CHECKOUT or (on_path and
                                Path(on_path).resolve() == Path(sys.argv[0]).resolve()):
        return install.tool_server()  # a wheel install has no checkout for `uv run --project`
    return install.uv_server()


# Commands a person reads: a table in a terminal, JSON with --json or through a pipe.
VIEWS = {"branch-review": "branch_review_view", "doctor": "doctor_view", "account-list": "accounts_view", "health": "health_view", "agents": "agents_view",
         "list": "tasks_view", "tasks": "projects_view", "usage": "usage_view",
         "status": "status_view", "result": "result_view",
         "config-check": "config_view", "config-migrate": "migrate_view",
         "project-account-add": "account_added_view", "config-set": "config_change_view",
         "config-unset": "config_change_view", "project-agent-add": "agent_change_view",
         "project-agent-remove": "agent_change_view"}
HUMAN_ACCOUNT_CMDS = {"account-login", "account-add", "account-remove", "account-set-token",
                      "project-account-add", "project-account-remove",
                      "project-agent-add", "project-agent-remove",
                      "project-account-limits", "config-set", "config-unset"}
# Adapter per provider for `project-account-add`; google and opencode only plan and review.
_PROVIDER_ADAPTER = {"openai": "codex-cli", "anthropic": "claude-cli", "google": "agy-cli",
                     "opencode": "opencode-cli"}
EXAMPLES = install.KIT / "examples"


def _example_files() -> list[Path]:
    """The orchestrator examples, sorted; each `<name>.accounts.yaml` is their companion."""
    return sorted(p for p in EXAMPLES.glob("*.yaml") if not p.name.endswith(".accounts.yaml"))


# Commands that drive agent runs: a stop signal lets them kill their agent and park the task.
RUN_CMDS = {"execute", "resume", "plan", "run-workflow"}
# A caller's timeout (SIGALRM from `alarm`, SIGTERM from `timeout`) or Ctrl-C; the default action
# would end the bridge at once and leave its agent's process group running with the task RUNNING.
STOP_SIGNALS = tuple(getattr(signal, name) for name in ("SIGTERM", "SIGINT", "SIGHUP", "SIGALRM")
                     if hasattr(signal, name))
_signalled: list[int] = []


def _on_stop_signals(stop: Any) -> None:
    def handler(signum: int) -> None:
        _signalled.append(signum)
        stop()
    loop = asyncio.get_running_loop()
    for sig in STOP_SIGNALS:
        # ponytail: Windows event loops have no signal handlers; Ctrl-C keeps its default there.
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, handler, sig)


def _config_here() -> Any:
    try:
        return load_config(find_root())
    except RuntimeError:  # account-add works outside a project too
        return BridgeConfig()


def _pick(args: argparse.Namespace, known: dict[str, str]) -> str:
    """The account id `args.name` means; `--provider` settles a name shared by providers."""
    return pick_account(args.name, getattr(args, "provider", None), known)


def _login(cfg: Any, acc: Any, device_auth: bool, api_key: bool = False) -> Any:
    """Run the provider's own login inside the account's home; refuse if the global one moved."""
    project_root = None
    with contextlib.suppress(RuntimeError):
        project_root = find_root()
    if api_key and (acc.provider != "openai" or acc.home is None):
        raise ValueError("--with-api-key is for an openai account with its own home")
    argv = login_argv(cfg, acc, device_auth, api_key, root=project_root)
    key = None
    if api_key:
        # Typed here and piped to codex: never on a command line, in the env or in a log.
        key = getpass.getpass("OpenAI API key (not echoed): ").strip()
        if not key.startswith("sk-"):
            raise ValueError("that is not an OpenAI API key (sk-...); nothing was changed")
    if acc.home is not None:
        acc.home.mkdir(mode=0o700, parents=True, exist_ok=True)
    markers = {"openai": lambda: global_auth_fingerprint(),
               "anthropic": lambda: global_claude_identity(cfg, root=project_root),
               "google": lambda: global_login_marker(cfg, "google")}
    marker = markers.get(acc.provider) if acc.home is not None else None
    if acc.provider == "google":
        print("agy: sign in in the window that opens, then quit it (Ctrl+D twice).",
              file=sys.stderr)
    before = marker() if marker else None
    try:
        subprocess.run(argv, env=account_env(acc, runtime_trust.probe_env(os.environ, root=project_root)),
                       cwd=Path.home(), check=False, input=key, text=True)
    finally:
        if marker and marker() != before:
            print("ERROR: global auth was modified", file=sys.stderr)
            raise SystemExit(3)
    return login_status(cfg, acc, root=project_root, allow_credential_probe=True)


def _providers(orch: Any) -> dict[str, str]:
    """Provider by account name: the project's accounts plus the unreferenced registry ones."""
    return {k: a.provider for k, a in {**orch.catalog, **orch.accounts}.items()}


def _set_token(args: argparse.Namespace) -> dict[str, Any]:
    root = find_root()
    cfg = load_config(root)
    orch = orchestrator.load(root, cfg)
    name = _pick(args, _providers(orch))
    acc = resolve_account(orch, cfg, root, name)
    if acc.credential not in ("keychain", "file"):
        raise ValueError(f"account {name} needs `credential: file` (or `credential: keychain` "
                         f"on macOS) in {orchestrator.account_owner(orch, name)}")
    if acc.credential == "file":
        return _set_file_token(args, cfg, acc, root=root)
    if not keychain_available():
        raise ValueError("the macOS Keychain is not available on this host: set `credential: "
                         f"file` for {name} in {orchestrator.account_owner(orch, name)}")
    item = ["-s", KEYCHAIN_SERVICE, "-a", keychain_account(acc)]
    if args.delete:
        done = keychain("delete-generic-password", *item)
        return {"account": name, "deleted": done is not None and done.returncode == 0}
    print("Paste the Anthropic Console API key (sk-ant-api...)" if acc.credential_kind == "api_key"
          else "Paste the token `claude setup-token` printed", "; it is not echoed.",
          sep="", file=sys.stderr)
    # -w last: `security` prompts on the terminal itself, so the token never passes through
    # argv or this process.
    exe = keychain_executable()
    if not exe:
        raise ValueError("system Keychain command is unavailable")
    done = subprocess.run([exe, "add-generic-password", "-U", *item,
                           "-l", f"aok {name}", "-w"],
                          env=runtime_trust.probe_env(os.environ, root=root), check=False)
    if done.returncode != 0:
        raise SystemExit(done.returncode)
    return {"account": name, "stored": True, "logged_in": login_status(cfg, acc, root=root, allow_credential_probe=True) is True}


def _set_file_token(args: argparse.Namespace, cfg: BridgeConfig, acc: Any, *, root: Path) -> dict[str, Any]:
    """The value comes from a no-echo prompt or a pipe, never argv, and is checked before it
    replaces the stored one."""
    if args.delete:
        return {"account": acc.name, "deleted": delete_credential_file(acc)}
    prefix = CREDENTIAL_KINDS[acc.credential_kind][1]
    what = ("the Anthropic Console API key" if acc.credential_kind == "api_key"
            else "the token `claude setup-token` printed")
    if sys.stdin.isatty():
        value = getpass.getpass(f"Paste {what} (not echoed): ")
    else:
        value = sys.stdin.readline()
    value = value.strip()
    if not value.startswith(prefix):
        raise ValueError(f"that is not {what}: it must start with {prefix}; nothing was stored")
    path = store_credential_file(acc, value)
    return {"account": acc.name, "stored": True, "file": str(path),
            "logged_in": login_status(cfg, acc, root=root, allow_credential_probe=True) is True}


def _managed_paths() -> tuple[Path, Path, Path]:
    root = find_root()
    if config_dir(root) == LEGACY_AI_DIR:
        raise ValueError("legacy .ai configuration is migration-only; run aok config-migrate --apply first")
    ai = root / AI_DIR
    settings = load_project_settings(root)
    if settings is not None and settings.version == 2:
        if settings.orchestration is None:
            raise ValueError("no explicit execution profile; use aok config-init or guided setup first")
        return root, root / SETTINGS_FILE, root / SETTINGS_FILE
    if not (ai / orchestrator.ORCHESTRATOR_FILE).exists():
        raise ValueError(f"{ai / orchestrator.ORCHESTRATOR_FILE} is missing: start one with "
                         "`aok config-init` first")
    return root, ai / orchestrator.ORCHESTRATOR_FILE, ai / orchestrator.MANAGED_FILE


def _read_managed(path: Path, root: Path) -> tuple[dict, dict | None]:
    if path == root / SETTINGS_FILE:
        originals = project_settings.snapshot(root)
        raw = strict_yaml_mapping(originals[SETTINGS_FILE].decode())
        return {"accounts": dict(raw["orchestration"].get("accounts") or {})}, originals
    return orchestrator.load_managed(path), None


def _write_managed(yaml_path: Path, path: Path, data: dict, *, root: Path,
                   originals: dict | None) -> None:
    """Only a merged config that loads is written, and atomically."""
    import yaml
    if originals is not None:
        raw = strict_yaml_mapping(originals[SETTINGS_FILE].decode())
        raw["orchestration"]["accounts"] = data.get("accounts") or {}
        content = project_settings.serialize(raw, load_registry(), root)
        _write_config_changes(root, {SETTINGS_FILE: content}, originals)
        return
    orchestrator.parse(yaml_path.read_text(), str(yaml_path), load_registry(), data, str(path))
    tmp = path.with_suffix(".yaml.tmp")
    tmp.write_text("# Project accounts. Managed by `aok project-account-*`; agents and "
                   "roles live in orchestrator.yaml.\n"
                   + yaml.safe_dump(data, sort_keys=True))
    os.replace(tmp, path)


_MANAGED_HEADER = ("# Project accounts. Managed by `aok project-account-*`; agents and "
                   "roles live in orchestrator.yaml.\n")


def _config_migrate(args: argparse.Namespace) -> dict[str, Any]:
    root = find_root()
    original, changes, moves, registry_before, registry_after = project_settings.plan_migration(root)
    if not changes:
        return {"changed": False, "applied": False, "moves": [],
                "note": "already on the canonical layout, or no configuration exists"}
    if not args.apply:
        return {"changed": True, "applied": False, "moves": moves,
                SETTINGS_FILE: "# Validated migration output; content omitted from preview for privacy.\n",
                "note": "Nothing was written. Applying saves private backups, then retires legacy files. "
                        "Review project account references before sharing the tracked settings."}
    backup = project_settings.with_registry(registry_before, registry_after,
        lambda: _write_config_changes(root, changes, original))
    return {"changed": True, "applied": True, "backup": str(backup) if backup else None,
            "moves": moves, "written": [name for name, value in changes.items() if value is not None],
            "removed": [name for name, value in changes.items() if value is None]}


# --- Reusable helpers for commands that change .ai files after a preview ---------------------

def _write_config_changes(root: Path, changes: dict[str, bytes | None],
                          originals: dict[str, bytes | None]) -> Path | None:
    """Serialize config-set/migrate writers before rechecking the prepared snapshot."""
    ensure_ai_dir(root)
    lock = root / AI_DIR / ".config.lock"
    if lock.is_symlink() or (lock.exists() and not lock.is_file()):
        raise ValueError("unsafe project configuration lock")
    fd = os.open(lock, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "r+b") as handle:
        if os.fstat(handle.fileno()).st_size == 0:
            handle.write(b"\0")  # Windows region locking needs one byte
            handle.flush()
        osutil.lock(handle)
        try:
            return _write_config_changes_locked(root, changes, originals)
        finally:
            osutil.unlock(handle)


def _write_config_changes_locked(root: Path, changes: dict[str, bytes | None],
                                 originals: dict[str, bytes | None]) -> Path | None:
    """Back up validated file changes; roll back on ordinary error without replacing
    independently edited files. Every name is a fixed project-relative config path."""
    import datetime
    import stat
    if any(read_project_config_bytes(root, name) != before for name, before in originals.items()):
        raise ValueError("configuration changed during planning; retry the preview")
    if (root / AI_DIR).is_symlink():
        raise ValueError(f"symlinked {AI_DIR} directory is not supported")
    ensure_ai_dir(root)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    existing = [name for name in changes if originals[name] is not None]
    backup = root / AI_DIR / f"backup-{stamp}" if existing else None
    modes = {name: stat.S_IMODE((root / name).stat().st_mode) for name in existing}
    if backup is not None:
        backup.mkdir(mode=0o700)
        for name in existing:
            install._atomic_write(backup / Path(name).name, originals[name], mode=0o600)
    applied: list[str] = []
    try:
        for name, data in changes.items():
            if read_project_config_bytes(root, name) != originals[name]:
                raise ValueError(f"{name} changed during migration; retry the preview")
            if data is None:
                (root / name).unlink()
            else:
                install._atomic_write(root / name, data, mode=modes.get(name))
            applied.append(name)
    except BaseException:
        conflicts = []
        for name in reversed(applied):
            try:
                if read_project_config_bytes(root, name) != changes[name]:
                    conflicts.append(name)
                elif originals[name] is None:
                    (root / name).unlink(missing_ok=True)
                else:
                    install._atomic_write(root / name, originals[name], mode=modes.get(name))
            except (ValueError, OSError):
                conflicts.append(name)
        if conflicts:
            raise ValueError(f"configuration rollback incomplete for {', '.join(conflicts)}; "
                             f"inspect backup {backup} before retrying") from None
        raise
    return backup


def _backup_and_write(root: Path, texts: dict[str, str]) -> Path | None:
    changes = {(SETTINGS_FILE if name == SETTINGS_FILE else f"{AI_DIR}/{name}"): text.encode("utf-8")
               for name, text in texts.items()}
    originals = {name: read_project_config_bytes(root, name) for name in changes}
    return _write_config_changes(root, changes, originals)


def _read_text(path: Path) -> str | None:
    return path.read_text() if path.exists() else None


def _load_layout(texts: dict[str, str | None]) -> tuple[Any, BridgeConfig]:
    """Load the whole configuration from in-memory file texts (name -> text or None when the
    file is absent), exactly as `orchestrator.load` does from disk. ValueError names the problem."""
    import yaml
    cfg = config_from_texts(texts.get(SETTINGS_FILE), texts.get("config.json"))
    registry = load_registry()
    canonical = texts.get(SETTINGS_FILE)
    if canonical is not None:
        settings = parse_project_settings(canonical)
        if settings.version == 2:
            if any(texts.get(n) is not None for n in (orchestrator.ORCHESTRATOR_FILE, orchestrator.MANAGED_FILE, "config.json")):
                raise ValueError("version 2 settings conflicts with legacy configuration")
            return project_settings.resolve_orchestration(settings, registry), cfg
    orch_text = texts.get(orchestrator.ORCHESTRATOR_FILE)
    if orch_text is None:
        return orchestrator.with_verify_settings(orchestrator.legacy(cfg, registry), cfg), cfg
    if cfg.accounts or cfg.auto_switch.enabled:
        raise ValueError(f"{cfg.source_file}: accounts and auto_switch moved to orchestrator.yaml; "
                         f"remove them from {cfg.source_file}")
    try:
        managed = yaml.safe_load(texts.get(orchestrator.MANAGED_FILE) or "") or {}
    except yaml.YAMLError as e:
        raise ValueError(f"{AI_DIR}/accounts.yaml: invalid YAML: {e}") from None
    if not isinstance(managed, dict) or set(managed) - orchestrator.MANAGED_KEYS:
        raise ValueError(f"{AI_DIR}/accounts.yaml: expected only "
                         f"{sorted(orchestrator.MANAGED_KEYS)}")
    orch = orchestrator.parse(orch_text, f"{AI_DIR}/{orchestrator.ORCHESTRATOR_FILE}", registry,
                              managed, f"{AI_DIR}/{orchestrator.MANAGED_FILE}")
    return orchestrator.with_verify_settings(orch, cfg), cfg


_ORCH_KEYS = ("version", "agents", "roles", "routing", "workflow", "security")
_SECURITY_KEYS = frozenset({"sandbox", "require_linked_worktree", "verify_sandbox", "verify_writable", "verify_allowlist",
                            "protected_paths", "sensitive_paths", "env_deny", "env_allow",
                            "claude_hook_settings", "ignore_user_config"})
_SECURITY_NOTE = "security setting: .aok/settings.yaml is tracked, so this applies to every clone"
_MISSING = object()


def _file_of(first: str, legacy: bool) -> str:
    """The file that owns a key's first segment."""
    config_keys = [k for k in BridgeConfig.model_fields if k != "accounts"]
    if first in ("runtime", "integrations", "artifacts", *config_keys):
        return SETTINGS_FILE
    if legacy:
        raise ValueError(f"{first!r} is not a .aok/settings.yaml setting and this project has no "
                         f".aok/orchestrator.yaml (legacy mode); start one with `aok "
                         f"config-init`. runtime keys: {', '.join(config_keys)}")
    if first == "accounts":
        return orchestrator.MANAGED_FILE
    if first in _ORCH_KEYS:
        return orchestrator.ORCHESTRATOR_FILE
    raise ValueError(f"unknown setting {first!r}; the first segment must be one of: accounts "
                     f"(.aok/accounts.yaml), {', '.join(_ORCH_KEYS)} (.aok/orchestrator.yaml), "
                     f"runtime, integrations, artifacts, {', '.join(config_keys)} (.aok/settings.yaml)")


def _dig(data: Any, parts: list[str]) -> Any:
    for part in parts:
        if not isinstance(data, dict) or part not in data:
            return _MISSING
        data = data[part]
    return data


def _put(data: dict, parts: list[str], value: Any) -> None:
    node = data
    for depth, part in enumerate(parts[:-1]):
        nxt = node.get(part)
        if nxt is None:
            nxt = node[part] = {}
        elif isinstance(nxt, str) and parts[0] == "roles" and depth == 1:
            nxt = node[part] = {"agents": [nxt]}  # `executor: codex` -> `{agents: [codex]}`
        if not isinstance(nxt, dict):
            raise ValueError(f"cannot set {'.'.join(parts)}: {'.'.join(parts[:depth + 1])} "
                             f"is {type(nxt).__name__}, not a mapping")
        node = nxt
    node[parts[-1]] = value


def _drop(data: dict, parts: list[str]) -> None:
    chain = [data]
    for part in parts[:-1]:
        chain.append(chain[-1][part])
    del chain[-1][parts[-1]]
    # A mapping left empty below the top level goes too (limits: {} means nothing).
    for depth in range(len(parts) - 1, 1, -1):
        if chain[depth] != {}:
            break
        del chain[depth - 1][parts[depth - 1]]


def _config_change(args: argparse.Namespace, unset: bool) -> dict[str, Any]:
    """`config-set` and `config-unset`: change one key in the file that owns it, validated as a
    whole before anything is written."""
    import yaml
    root = find_root()
    if config_dir(root) == LEGACY_AI_DIR:
        raise ValueError("legacy .ai configuration is migration-only; run aok config-migrate --apply first")
    ai = root / AI_DIR
    parts = args.key.split(".")
    if not all(parts):
        raise ValueError(f"bad key {args.key!r}: use a dotted path such as roles.executor.default")
    last = parts[-1].lower()
    if last != "token_env" and any(w in last for w in ("token", "secret", "password")):
        raise ValueError(f"refused: {args.key} looks like a secret; project config files may be tracked and "
                         "hold no secrets (a variable name goes in token_env)")
    value: Any = None
    if not unset:
        try:
            value = strict_yaml_value(args.value)
        except (ValueError, yaml.YAMLError) as e:
            raise ValueError(f"value is not valid YAML: {e}") from None
    settings = load_project_settings(root)
    unified = settings is not None and settings.version == 2
    legacy = not (ai / orchestrator.ORCHESTRATOR_FILE).exists()
    name = SETTINGS_FILE if unified else _file_of(parts[0], legacy)
    names = (orchestrator.ORCHESTRATOR_FILE, orchestrator.MANAGED_FILE, "config.json", SETTINGS_FILE)
    paths = {n: (n if n == SETTINGS_FILE else LEGACY_SETTINGS if n == "config.json" else f"{AI_DIR}/{n}")
             for n in names}
    originals = {rel: read_project_config_bytes(root, rel) for rel in
                 [*paths.values(), *(f"{LEGACY_AI_DIR}/{p}" for p in (orchestrator.ORCHESTRATOR_FILE, orchestrator.MANAGED_FILE))]}
    texts = {n: originals[rel].decode("utf-8") if originals[rel] is not None else None
             for n, rel in paths.items()}
    if texts[SETTINGS_FILE] is not None and texts["config.json"] is not None:
        raise ValueError(f"ambiguous project settings: both {SETTINGS_FILE} and {LEGACY_SETTINGS} exist")
    if name == SETTINGS_FILE:
        if texts["config.json"] is not None:
            raise ValueError(f"{LEGACY_SETTINGS} is migration-only; run aok config-migrate --apply first")
        if unified and parts[0] in ("accounts", *_ORCH_KEYS):
            parts = ["orchestration", *parts]
        elif parts[0] not in ("runtime", "integrations", "artifacts", "orchestration"):
            parts = ["runtime", *parts]
    try:
        old_orch, old_cfg = _load_layout(texts)
    except ValueError:
        old_orch = old_cfg = None  # an already broken config may be what this change repairs
    try:
        if name == SETTINGS_FILE:
            data = strict_yaml_mapping(texts[name]) if texts[name] is not None else {"version": 1}
        else:
            data = yaml.safe_load(texts[name] or "") or {}
    except (ValueError, yaml.YAMLError) as e:
        raise ValueError(f"{paths[name]}: invalid YAML: {e}") from None
    if not isinstance(data, dict):
        raise ValueError(f"{paths[name]}: expected a mapping at the top level")
    if unified and parts[:2] == ["orchestration", "accounts"] and len(parts) > 2 and old_orch is not None:
        name_key = parts[2]
        if name_key in old_orch.accounts_from_registry and name_key not in ((data.get("orchestration") or {}).get("accounts") or {}) and (unset or len(parts) > 3):
            raise ValueError("registry account must be explicitly declared by login reference first")
    if parts[0] == "accounts" and len(parts) > 1:
        account = parts[1]
        raw_orch = yaml.safe_load(texts[orchestrator.ORCHESTRATOR_FILE] or "") or {}
        declared_here = isinstance(raw_orch.get("accounts"), dict) and account in raw_orch["accounts"]
        from_registry = (old_orch is not None and account in old_orch.accounts_from_registry
                         and account not in (data.get("accounts") or {}))
        if declared_here or (from_registry and (unset or len(parts) > 2)):
            owner = (f"accounts.{account} in .aok/orchestrator.yaml" if declared_here else
                     "the machine registry")
            raise ValueError(f"account {account} is declared outside .aok/accounts.yaml (owner: "
                             f"{owner}); run `aok config-migrate` to move it there")
    old = _dig(data, parts)
    if unset:
        if old is _MISSING:
            return {"file": paths[name], "key": args.key, "changed": False, "applied": False,
                    "removed": False, "old": None,
                    "note": "the key is not set; nothing written"}
        _drop(data, parts)
    else:
        if old is not _MISSING and old == value:
            return {"file": paths[name], "key": args.key, "changed": False, "applied": False,
                    "old": old, "new": value, "note": "unchanged; nothing written"}
        _put(data, parts, value)
    if name == orchestrator.MANAGED_FILE:
        new_text = _MANAGED_HEADER + yaml.safe_dump(data, sort_keys=True)
    else:
        new_text = yaml.safe_dump(data, sort_keys=False)
    new_texts = {**texts, name: new_text}
    new_orch, new_cfg = _load_layout(new_texts)
    if unified:
        project_settings.serialize(data, load_registry(), root)
    before = (set(orchestrator.deprecated(old_orch, old_cfg)) if old_orch is not None else set())
    created = [d for d in orchestrator.deprecated(new_orch, new_cfg) if d not in before]
    if created:
        raise ValueError("refused: this change would create an outdated layout: "
                         + "; ".join(created))
    out: dict[str, Any] = {"file": paths[name], "key": args.key, "changed": True,
                           "old": None if old is _MISSING else old,
                           "removed": unset, "applied": bool(args.apply)}
    if not unset:
        out["new"] = value
    if name == SETTINGS_FILE and parts[0] == "runtime" and (len(parts) == 1 or parts[1] in _SECURITY_KEYS):
        out["security"] = True
        out["security_note"] = _SECURITY_NOTE
    out["comments_note"] = f"comments in {paths[name]} are not kept"
    if args.apply:
        backup = _write_config_changes(root, {paths[name]: new_text.encode("utf-8")}, originals)
        out["backup"] = str(backup) if backup else None
    else:
        out["note"] = ("Nothing was written. --apply backs the file up to .aok/backup-<UTC "
                       "stamp>/ and writes it.")
    return out


def _project_account_add(args: argparse.Namespace) -> dict[str, Any]:
    root, yaml_path, path = _managed_paths()
    data, originals = _read_managed(path, root)
    current = orchestrator.load(root, load_config(root))
    agent = args.agent or f"agent-{args.name}"
    if args.name in current.accounts_in_orchestrator or args.name in (data.get("accounts") or {}):
        raise ValueError(f"account {args.name} already exists; pick another name "
                         f"(change it in {orchestrator.account_owner(current, args.name)})")
    if agent in current.agents:
        raise ValueError(f"agent {agent} already exists; pick another name")
    login = getattr(args, "login", None)
    provider = args.provider
    home = None
    if login:
        target = load_registry().get(login)
        if target is None:
            raise ValueError(f"unknown login {login!r}; registry logins: "
                             f"{sorted(load_registry())}")
        if provider not in (None, target.get("provider")):
            raise ValueError(f"--provider {provider} does not match login {login} "
                             f"({target.get('provider')})")
        if args.home:
            raise ValueError("--login supplies the home; drop --home")
        provider = target.get("provider")
        account: dict[str, Any] = {"login": login}
        resolve_home = target.get("home")
    else:
        if provider is None:
            raise ValueError("give --provider (or --login to use a machine registry login)")
        home = Path(args.home).expanduser() if args.home else None
        if home is None and provider != "opencode":
            home = registry_dir() / "homes" / args.name  # a fresh login home, like account-add
        account = {"provider": provider}
        if home is not None:
            account["home"] = str(home.resolve())
        resolve_home = account.get("home")
    if args.credential:
        account["credential"] = args.credential
    if args.token_env:
        account["token_env"] = args.token_env
    if args.credential_kind != "oauth_token":
        account["credential_kind"] = args.credential_kind
    if limits := _window_limits(args):
        account["limits"] = limits
    adapter = _PROVIDER_ADAPTER[provider]
    spec: dict[str, Any] = {"adapter": adapter, "account": args.name}
    if adapter not in orchestrator.READ_ONLY_ADAPTERS:
        spec["allow_write"] = True
    if args.model:
        spec["model"] = args.model
    # Only the account goes into accounts.yaml; agents and roles are the human's to paste.
    registry_before = load_registry()
    registry_after = dict(registry_before)
    if originals is not None:
        account = project_settings.bind_home(root, args.name, account, registry_after)
    data = {**data, "accounts": {**(data.get("accounts") or {}), args.name: account}}
    paste = {"agents": f"{agent}: {json.dumps(spec)}"}
    command = f"aok project-agent-add {agent} --account {args.name} --role executor --apply"
    if args.executor:
        paste["roles.executor"] = f"put {agent} first in the agents list of roles.executor"
    # The isolation check routing applies, before anything is written.
    resolve_profile(args.name, provider, resolve_home, root, args.token_env,
                    args.credential, args.credential_kind)
    if originals is not None:
        project_settings.with_registry(registry_before, registry_after,
            lambda: _write_managed(yaml_path, path, data, root=root, originals=originals))
    else:
        _write_managed(yaml_path, path, data, root=root, originals=originals)
    if home is not None and not home.exists():
        home.mkdir(mode=0o700, parents=True)
        if provider == "openai":
            (home / "config.toml").write_text('cli_auth_credentials_store = "file"\n')
    if args.credential in ("keychain", "file"):
        step = f"aok account-set-token {args.name}"
    elif args.token_env:
        step = (f"set {args.token_env} only in the environment of the process that starts the "
                "bridge, never in a shell profile (or use --credential file)")
    else:
        step = f"aok account-login {args.name}"
    return {"account": args.name, "agent": agent, "home": resolve_home,
            "executor": args.executor, "file": str(path), "paste": paste, "next": step,
            "agent_command": command}


_BASH_WARNING = ("allow_bash lets this agent run shell commands in Claude Code's sandbox (writes "
                 "only to the worktree and $TMPDIR, no network); the macOS Keychain stays "
                 "reachable, so give it trusted work only")


def _edit_orchestrator(args: argparse.Namespace, edit: Any) -> dict[str, Any]:
    """Run `edit(data, orch)` on a copy of orchestrator.yaml's data, validate the whole result,
    and preview it (or back it up and write it with --apply). Nothing is written on any error."""
    import copy

    import yaml
    root, path, managed = _managed_paths()
    unified = path == root / SETTINGS_FILE
    originals = project_settings.snapshot(root) if unified else None
    raw = strict_yaml_mapping(originals[SETTINGS_FILE].decode()) if unified else None
    try:
        data = raw["orchestration"] if unified else yaml.safe_load(path.read_text()) or {}
    except yaml.YAMLError as e:
        raise ValueError(f"{path}: invalid YAML: {e}") from None
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a mapping at the top level")
    new = copy.deepcopy(data)
    out = edit(new, orchestrator.load(root, load_config(root)))
    out |= {"file": path.relative_to(root).as_posix(), "applied": False}
    if new == data:
        return out | {"changed": False, "note": "unchanged; nothing written"}
    if unified:
        raw["orchestration"] = new
        content = project_settings.serialize(raw, load_registry(), root)
        backup = _write_config_changes(root, {SETTINGS_FILE: content}, originals) if args.apply else None
        return out | {"changed": True, "applied": bool(args.apply), "backup": str(backup) if backup else None}
    new_text = yaml.safe_dump(new, sort_keys=False)
    orchestrator.parse(new_text, str(path), load_registry(), orchestrator.load_managed(managed),
                       str(managed))
    out |= {"changed": True, "applied": bool(args.apply),
            "comments_note": f"comments in .aok/{orchestrator.ORCHESTRATOR_FILE} are not kept"}
    if args.apply:
        backup = _backup_and_write(root, {orchestrator.ORCHESTRATOR_FILE: new_text})
        out["backup"] = str(backup) if backup else None
    else:
        out["note"] = ("Nothing was written. --apply backs the file up to .aok/backup-<UTC "
                       "stamp>/ and writes it.")
    return out


def _project_agent_add(args: argparse.Namespace) -> dict[str, Any]:
    def edit(data: dict, orch: Any) -> dict[str, Any]:
        name = args.agent
        if name in orch.agents:
            raise ValueError(f"agent {name} already exists; pick another name")
        if args.default and not args.role:
            raise ValueError("--default needs --role")
        if args.account:
            profile = orch.accounts.get(args.account)
            if profile is None:
                raise ValueError(f"unknown account {args.account!r}; known: "
                                 f"{sorted(orch.accounts)} (declare it with `aok "
                                 "project-account-add`)")
            adapter = _PROVIDER_ADAPTER[profile.provider]
            spec: dict[str, Any] = {"adapter": adapter, "account": args.account}
            if adapter not in orchestrator.READ_ONLY_ADAPTERS:
                spec["allow_write"] = True
        else:
            adapter, spec = "client", {"adapter": "client"}
            if args.model:
                raise ValueError("a client agent takes no model")
        if args.model:
            spec["model"] = args.model
        out: dict[str, Any] = {"action": "add", "agent": name, "spec": spec, "roles": {},
                               "warnings": []}
        if args.allow_bash:
            if adapter != "claude-cli":
                raise ValueError("--allow-bash only applies to claude-cli agents")
            spec["allow_bash"] = True
            out["warnings"].append(_BASH_WARNING)
        data.setdefault("agents", {})[name] = spec
        if args.role:
            roles = data.setdefault("roles", {})
            cur = roles.get(args.role)
            if cur is None:
                roles[args.role] = ({"agents": [name], "default": name} if args.default else name)
            else:
                role = {"agents": [cur]} if isinstance(cur, str) else cur
                if not isinstance(role, dict) or not isinstance(role.get("agents"), list):
                    raise ValueError(f"roles.{args.role} has an unexpected shape; edit it with "
                                     "config-set")
                role["agents"] = ([name, *role["agents"]] if args.default
                                  else [*role["agents"], name])
                if args.default:
                    role["default"] = name
                roles[args.role] = role
            now = roles[args.role]
            out["roles"][args.role] = ([now] if isinstance(now, str) else now["agents"])
            out["default"] = name if args.default else None
        return out
    return _edit_orchestrator(args, edit)


def _pinned_tasks(agent: str) -> list[str]:
    """Unfinished tasks pinned to `agent`; empty when the bridge state cannot be read."""
    try:
        from .models import TERMINAL
        root = find_root()
        b = Bridge(root, load_config(root), create=False)
        return [r["id"] for r in b.store.list(None, 200)
                if r["agent"] == agent and r["state"] not in TERMINAL]
    except Exception:  # noqa: BLE001 - a warning only; the change does not depend on it
        return []


def _project_agent_remove(args: argparse.Namespace) -> dict[str, Any]:
    def edit(data: dict, orch: Any) -> dict[str, Any]:
        name = args.agent
        agents = data.get("agents") or {}
        if name not in agents:
            if name in orch.agents:
                raise ValueError(f"agent {name} is not declared in the project orchestration profile; "
                                 f"change it in .aok/{orchestrator.MANAGED_FILE}")
            return {"action": "remove", "agent": name, "roles": {}, "pinned_tasks": []}
        roles = data.get("roles") or {}
        out: dict[str, Any] = {"action": "remove", "agent": name, "roles": {}}
        for role, cur in list(roles.items()):
            if cur == name:
                raise ValueError(f"refused: roles.{role} would be left with no agent; give it "
                                 f"another agent first (config-set roles.{role}.agents ...)")
            if isinstance(cur, dict) and name in (cur.get("agents") or []):
                left = [a for a in cur["agents"] if a != name]
                if not left:
                    raise ValueError(f"refused: roles.{role} would be left with no agent; give "
                                     f"it another agent first (config-set roles.{role}.agents "
                                     "...)")
                cur["agents"] = left
                out["roles"][role] = left
            if isinstance(cur, dict) and cur.get("default") == name:
                del cur["default"]
                out["roles"].setdefault(role, cur["agents"])
        del agents[name]
        out["pinned_tasks"] = _pinned_tasks(name)
        return out
    return _edit_orchestrator(args, edit)


def _own_account(name: str, accounts: dict, path: Path, root: Path) -> None:
    """Refuse an account accounts.yaml does not own, saying which file does."""
    if name in accounts:
        return
    orch = orchestrator.load(root, load_config(root))
    if name in orch.accounts_in_orchestrator or name in orch.accounts_from_registry:
        raise ValueError(f"{name} is not in {path}; change it in "
                         f"{orchestrator.account_owner(orch, name)}")
    raise ValueError(f"{name} is not in {path}")


def _window_limits(args: argparse.Namespace) -> dict[str, float]:
    """The provider-window limits typed on the command line (percent used that stops work)."""
    return {key: value for key, value in (("five_hour_pct", args.five_hour_pct),
                                          ("weekly_pct", args.weekly_pct)) if value is not None}


def _project_account_limits(args: argparse.Namespace) -> dict[str, Any]:
    """Set or clear the 5-hour and weekly limits of an account in .aok/accounts.yaml; other
    limit keys (budget_usd, pricing, ...) are kept."""
    root, yaml_path, path = _managed_paths()
    data, originals = _read_managed(path, root)
    accounts = dict(data.get("accounts") or {})
    _own_account(args.name, accounts, path, root)
    entry = dict(accounts[args.name])
    limits = dict(entry.get("limits") or {})
    if args.clear:
        limits.pop("five_hour_pct", None)
        limits.pop("weekly_pct", None)
    new = _window_limits(args)
    if not new and not args.clear:
        raise ValueError("give --five-hour-pct, --weekly-pct or --clear")
    limits |= new
    if limits:
        entry["limits"] = limits
    else:
        entry.pop("limits", None)
    accounts[args.name] = entry
    _write_managed(yaml_path, path, {**data, "accounts": accounts}, root=root, originals=originals)
    return {"account": args.name, "limits": entry.get("limits") or {}}


def _project_account_remove(args: argparse.Namespace) -> dict[str, Any]:
    root, yaml_path, path = _managed_paths()
    data, originals = _read_managed(path, root)
    accounts = dict(data.get("accounts") or {})
    _own_account(args.name, accounts, path, root)
    legacy_agents = data.get("agents") or {}
    users = sorted(n for n, a in orchestrator.load(root, load_config(root)).agents.items()
                   if a.account == args.name and n not in legacy_agents)
    if users:
        raise ValueError(f"account {args.name} is still used by agent(s) {', '.join(users)}; "
                         "remove them first: "
                         + "; ".join(f"aok project-agent-remove {u} --apply"
                                     for u in users))
    typed = input(f"Type the account name to remove {args.name}: ").strip()
    if typed != args.name:
        raise SystemExit(2)
    cfg = load_config(root)
    acc = resolve_account(orchestrator.load(root, cfg), cfg, root, args.name)
    entry = accounts.pop(args.name)
    agents = {k: v for k, v in (data.get("agents") or {}).items()
              if v.get("account") != args.name}
    gone = set(data.get("agents") or {}) - set(agents)
    executor = [a for a in data.get("executor") or [] if a not in gone]
    data = {"accounts": accounts, **({"agents": agents} if agents else {}),
            **({"executor": executor} if executor else {})}
    _write_managed(yaml_path, path, data, root=root, originals=originals)
    deleted = False
    if entry.get("credential") == "keychain":
        done = keychain("delete-generic-password", "-s", KEYCHAIN_SERVICE,
                        "-a", keychain_account(acc))
        deleted = done is not None and done.returncode == 0
    elif entry.get("credential") == "file":
        deleted = delete_credential_file(acc)
    # The home may hold a login worth keeping, so it is never deleted here.
    return {"account": args.name, "agents_removed": sorted(gone), "token_deleted": deleted,
            "home_kept": entry.get("home")}


def _limit_warnings(orch: orchestrator.OrchestratorConfig) -> list[str]:
    """Budgets that fail closed on every run whose cost is unknown, and budgets on logins whose
    costs are only list-price estimates."""
    out = []
    for name, profile in sorted(orch.accounts.items()):
        limits = profile.limits
        if limits is None or not limits.enabled or limits.budget_usd is None:
            continue
        if limits.pricing is None and limits.reserve_usd == 0:
            out.append(f"accounts.{name}.limits: budget_usd without pricing or reserve_usd: a run "
                       "whose CLI reports no cost (Codex) or that fails before reporting blocks "
                       "the budget until the period resets")
        if profile.provider in ("anthropic", "openai"):
            out.append(f"accounts.{name}.limits: budget_usd counts list-price estimates (the "
                       "CLI's total_cost_usd or your pricing), not your bill; on a subscription "
                       "login (Pro, Max, ChatGPT) they are not charges, so use the *_pct limits")
    return out


def _read_spec(path: str) -> dict[str, Any]:
    """The task spec in a JSON file, or a ValueError the CLI prints as one line."""
    try:
        data = json.loads(Path(path).read_text())
    except OSError as e:
        raise ValueError(f"cannot read spec {path}: {e.strerror or e}") from None
    except ValueError as e:  # not JSON, or not UTF-8
        raise ValueError(f"spec {path} is not valid JSON: {e}") from None
    if not isinstance(data, dict):
        raise ValueError(f"spec {path} must be a JSON object, not {type(data).__name__}")
    return data


# Public CLI names are the tools users recognize; internal provider IDs in
# existing accounts/configuration and immutable runtime receipts do not change.
PROVIDER_COMMANDS = {spec.command: name for name, spec in runtime.PROVIDERS.items()}


def _provider_context() -> tuple[BridgeConfig, Path | None]:
    root = None
    with contextlib.suppress(RuntimeError, OSError):
        root = find_root()
    return (load_config(root) if root else BridgeConfig()), root


def _provider_account(cfg: BridgeConfig, root: Path | None, provider: str,
                      name: str | None = None, *, create: bool = False) -> Account:
    command = runtime.PROVIDERS[provider].command
    desired = name or f"{command}-work"
    # Never source machine registration/auth homes from inside this checkout.
    if root is not None and registry_dir().resolve().is_relative_to(root):
        raise ValueError("provider account registry must be outside the worktree")
    if root is not None:
        orch = orchestrator.load(root, cfg)
        choices = {k: a.provider for k, a in {**orch.catalog, **orch.accounts}.items()}
        same = {k: v for k, v in choices.items() if v == provider}
        selected = pick_account(desired, None, same)
        if selected in same:
            return resolve_account(orch, cfg, root, selected)
    registry = load_registry()
    same = {k: e["provider"] for k, e in registry.items() if e["provider"] == provider}
    selected = pick_account(desired, None, same)
    if selected not in same and provider == "opencode" and same and name is None:
        selected = next(iter(same))
    if selected in same:
        return resolve_profile(selected, provider, registry[selected].get("home"), root)
    if name is not None:
        raise ValueError(f"unknown {command} account {name!r}")
    if create:
        return register(desired, provider)
    return Account("global", None, provider)


def _provider_health(cfg: BridgeConfig, root: Path | None,
                     provider: str | None = None, *, probe: bool = True) -> list[dict]:
    rows = runtime.status(cfg, root)
    rows = [row for row in rows if provider is None or row["provider"] == provider]
    for row in rows:
        row["account"] = None
        if not probe or not row["executable"]:
            continue
        try:
            acc = _provider_account(cfg, root, row["provider"])
            row["account"] = acc.name
            # Passive probes must never read/forward checkout-selected credentials.
            if acc.token_env or acc.credential:
                row["auth_status"] = "NOT_CHECKED"
                continue
            value = login_status(cfg, acc, root=root)
            row["auth_status"] = ("AUTHENTICATED" if value is True else
                                  "NOT_AUTHENTICATED" if value is False else "UNKNOWN")
        except (OSError, ValueError, RuntimeError, TypeError) as exc:
            row["auth_status"] = "UNKNOWN"
            row["account_error"] = str(exc)
    return rows


def _provider_update(cfg: BridgeConfig, root: Path | None, provider: str | None) -> dict:
    platforms.require_execution_host()
    results = []
    for row in runtime.status(cfg, root):
        if provider is not None and row["provider"] != provider:
            continue
        name = row["provider"]
        result = {"provider": row["command"], "source": row["source"]}
        if row["source"] != "managed":
            if row.get("error") and row["error"] != "runtime not installed or executable override is not trusted":
                results.append({**result, "status": "FAILED", "reason": row["error"]})
                continue
            results.append({**result, "status": "SKIPPED" if provider is None else "BLOCKED",
                            "reason": "Not AOK-managed; use the official vendor update/installer.",
                            "guide": row["install_url"]})
            continue
        try:
            active = runtime.active_runtime(name, root=root)
            installed = runtime.install_runtime(name, root=root)
            results.append({**result, "status": "UNCHANGED" if str(active) == installed["path"]
                            else "UPDATED", "version": installed["version"]})
        except (OSError, ValueError, RuntimeError) as exc:
            results.append({**result, "status": "FAILED", "reason": str(exc)})
    return {"providers": results, "ok": all(r["status"] not in ("FAILED", "BLOCKED") for r in results),
            "note": "Only already selected AOK-managed packages are updated; no login or model calls."}


async def _run(args: argparse.Namespace) -> Any:
    if args.cmd == "verification":
        from .verification_map import list_features, plan_feature, recorded_coverage
        scope = {"scope_feature": args.scope_feature, "module": args.module}
        if args.verification_cmd == "list":
            return list_features(None, **scope)
        plan = plan_feature(None, args.feature_id, **scope)
        if args.verification_cmd == "plan":
            return plan
        result = await Bridge(create=False).task_result(args.task_id)
        return recorded_coverage(plan, result)
    if args.cmd == "artifacts":
        from .artifact_layout import resolve_artifact_paths, inspect_artifact_paths
        resolver = inspect_artifact_paths if args.artifact_cmd == "inspect" else resolve_artifact_paths
        return resolver(None, args.types, feature=args.feature,
                                      module=args.module, task=args.task)
    if args.cmd == "doctor":
        cfg, root = _provider_context()
        return platforms.capabilities(_provider_health(cfg, root, probe=not args.no_auth))
    if args.cmd == "provider":
        cfg, project_root = _provider_context()
        command = getattr(args, "provider", None)
        provider = PROVIDER_COMMANDS.get(command)
        action = args.provider_cmd
        if action == "list":
            return runtime.status(cfg, project_root)
        if action == "health":
            return _provider_health(cfg, project_root, provider)
        if action == "guide":
            return runtime.guide(provider)
        if action == "plan":
            return runtime.release_plan(provider, args.version)
        if action == "install":
            if not runtime._platform_asset(provider):
                if args.version == "latest" and (path := runtime.resolve_provider(cfg, provider, project_root)):
                    return {"provider": command, "status": "DETECTED", "path": path,
                            "note": "Already available; vendor-managed, not installed by AOK."}
                raise ValueError(f"{command} uses its official vendor installer on this host: "
                                 f"{runtime.PROVIDERS[provider].install_url}; "
                                 f"then run aok provider auth {command}")
            return runtime.install_runtime(provider, args.version, root=project_root)
        if action == "auth":
            platforms.require_execution_host()
            if not (sys.stdin.isatty() and sys.stdout.isatty()):
                raise ValueError("provider auth requires an interactive terminal (human only)")
            if not runtime.resolve_provider(cfg, provider, project_root):
                raise ValueError(f"trusted {command} executable missing; run aok provider install {command}")
            acc = _provider_account(cfg, project_root, provider, args.account, create=True)
            if acc.home is None and provider != "opencode":
                raise ValueError("provider auth requires an isolated named account")
            if acc.token_env or acc.credential:
                raise ValueError("use aok account-set-token or account-verify for credential-backed accounts")
            logged_in = (login_status(cfg, acc, root=project_root) is True or
                         _login(cfg, acc, args.device_auth))
            return {"provider": command, "account": acc.name, "logged_in": logged_in,
                    "ok": logged_in is True}
        if action == "update":
            return _provider_update(cfg, project_root, provider)
        if action == "use":
            return runtime.use_runtime(provider, args.version, root=project_root)
        if action == "adopt":
            return runtime_trust.adopt_binary(provider, Path(args.path), root=project_root)
        if action == "forget":
            return {"provider": command, "forgotten": runtime_trust.clear_adoption(
                provider, root=project_root)}
    if args.cmd == "integrations":
        from .integrations import check_integrations, describe_integrations, export_integration
        if args.integration_cmd == "list":
            return describe_integrations()
        if args.integration_cmd == "check":
            return check_integrations(args.project)
        return export_integration(args.host, args.output, project=args.project, mode=args.format)
    if args.cmd in RUN_CMDS | {"create", "review", "approve", "cancel", "reassign", "assign-member", "reconcile-effect",
                               "account-clear", "account-login", "account-use", "account-set-token",
                               "account-add", "account-remove", "project-account-remove"}:
        platforms.require_execution_host()
    if args.cmd == "business-digest":
        from .business import business_subject_sha256
        return {"subject_sha256": business_subject_sha256(_read_spec(args.spec)),
                "status": "UNAPPROVED_SUBJECT_DIGEST"}
    if args.cmd == "branch-review":
        from .lead import branch_review, review_protected_paths, review_root
        root = review_root(Path(os.environ.get("BRIDGE_PROJECT_ROOT") or os.getcwd()))
        return branch_review(root, args.base, args.head, review_protected_paths(root),
                             expected_digest=args.expect_digest)
    if args.cmd == "reconcile-effect":
        print(f"Reconcile {args.task_id}: {args.outcome}. This is a human evidence assertion, not task approval.",
              file=sys.stderr)
        if not _human_confirm(args.task_id):
            raise SystemExit(2)
        b = Bridge()
        b.recover()
        return b.human_reconcile_effect(args.task_id, args.outcome, args.evidence)
    if args.cmd == "assign-member":
        if not _human_confirm(args.task_id):
            raise SystemExit(2)
        return Bridge().assign_member(args.task_id, args.member, args.reason)
    if args.cmd == "serve":
        from .server import _serve
        # Cancelling the server runs its shutdown, which stops and parks every run it owns.
        _on_stop_signals(asyncio.current_task().cancel)  # type: ignore[union-attr]
        await _serve()
        return None
    if args.cmd == "init":
        changed = install.install(Path(args.dir), args.force, _server_entry())
        print("\n".join(f"updated {c}" for c in changed) or "already up to date")
        print("next steps:\n"
              "  1. aok doctor       check platform capabilities\n"
              "  2. aok health       check project configuration and agent CLIs\n"
              "  3. aok integrations list   inspect AI tool adapter exports\n"
              "  4. aok              prompt-first terminal; aok tui for the task dashboard\n"
              "     aok web --open   localhost web workspace\n"
              "     aok desktop      optional native desktop workspace\n"
              "     aok companion    project-scoped read-only HTTPS pairing")
        if reason := platforms.execution_block_reason():
            print(reason)
        return None
    if args.cmd == "uninstall":
        install.uninstall(Path(args.dir), args.purge)
        return None
    if args.cmd == "logs":
        from .project_logs import project_logs, validate_task_id
        validate_task_id(args.task_id)
        if args.export:
            print("Export a private diagnostic snapshot; redaction is best effort, not safe for sharing.",
                  file=sys.stderr)
            if not _human_confirm(args.task_id):
                raise SystemExit(2)
        return project_logs(Path(os.environ.get("BRIDGE_PROJECT_ROOT") or os.getcwd()),
                            args.task_id, export=args.export)
    if args.cmd == "storage":
        from . import storage
        if args.storage_cmd == "relink":
            return storage.relink(args.old_root, Path(args.new_root), apply=args.apply)
        if args.storage_cmd == "prune":
            return storage.prune(apply=args.apply)
        if args.storage_cmd == "gc":
            return storage.gc(args.logs_older_than, apply=args.apply)
        if args.storage_cmd == "rollback":
            return storage.rollback(Path(args.root), yes=args.yes)
        if args.storage_cmd == "cleanup-legacy":
            return storage.cleanup_legacy(apply=args.apply)
        try:
            here = find_root()
        except RuntimeError:
            here = None
        return storage.migrate(here, apply=getattr(args, "apply", False))
    if args.cmd == "tasks":  # works anywhere: reads every known project's tasks
        try:
            here = find_root()
        except RuntimeError:
            here = None
        return project_tasks(args.state, args.limit, here)
    if args.cmd == "config-check":
        root = find_root()
        cfg_here = load_config(root)
        orch = orchestrator.load(root, cfg_here)
        settings = load_project_settings(root)
        migration_required = (config_dir(root) == LEGACY_AI_DIR or bool(settings and settings.version == 1)
                              or any(read_project_config_bytes(root, f"{AI_DIR}/{n}") is not None
                                     for n in (orchestrator.ORCHESTRATOR_FILE, orchestrator.MANAGED_FILE)))
        out: dict[str, Any] = {
            "ok": True, "source": orch.source, "runtime_source": cfg_here.source_file,
            "migration_required": migration_required,
            "execution_profile_unconfigured": orch.source.startswith("legacy"),
            "settings_status": ("MIGRATION_REQUIRED" if migration_required else
                                "VALID" if (root / SETTINGS_FILE).is_file() else "MISSING"),
            "stages": orch.workflow.stages,
            "review_policy": orch.workflow.review_policy,
            "accounts": sorted(orch.accounts), "agents": sorted(orch.agents),
            "roles": {r: orch.role(r).agents for r in orch.roles}}
        warnings = _limit_warnings(orch) + [
            f"accounts.{name}: token_env {p.token_env} keeps the token in the environment of "
            "whatever starts the bridge; move it to the file store: set `credential: file`, run "
            f"`aok account-set-token {name}`, then unset the variable"
            for name, p in sorted(orch.accounts.items()) if p.token_env]
        if warnings:
            out["warnings"] = warnings
        moved = orchestrator.deprecated(orch, cfg_here)
        if migration_required:
            moved.insert(0, "legacy configuration: preview aok config-migrate, then apply to consolidate settings")
        if moved:
            out["deprecated"] = moved
        errors = []
        for name in sorted(orch.accounts):
            try:  # the same isolation check routing applies, so a bad home fails here first
                resolve_account(orch, load_config(root), root, name)
            except ValueError as e:
                errors.append(str(e))
        if errors:
            out |= {"ok": False, "errors": errors}
        return out
    if args.cmd == "config-init" and args.example is None:
        for path in _example_files():
            header = []
            for line in path.read_text().splitlines():
                if not line.startswith("#"):
                    break
                header.append(line.lstrip("# "))
            print(f"{path.stem:<16} {' '.join(header).split('. ')[0].rstrip('.')}")
        print(f"\nProject settings example for {SETTINGS_FILE}: {install.KIT / 'templates' / 'aok.example.yaml'}")
        return None
    # Choosing roles, accounts and fallback is the user's decision, like the account commands.
    if ((args.cmd in HUMAN_ACCOUNT_CMDS or args.cmd in ("config-init", "config-migrate"))
            # account-set-token may read the token from a pipe; its output still needs a terminal.
            and not (sys.stdout.isatty() and (sys.stdin.isatty() or args.cmd == "account-set-token"))):
        print(f"refused: {args.cmd} needs an interactive terminal (human only)", file=sys.stderr)
        raise SystemExit(2)
    if args.cmd == "config-init":
        root = find_root()
        if config_dir(root) == LEGACY_AI_DIR:
            raise ValueError("legacy configuration is migration-only; run aok config-migrate --apply")
        originals = project_settings.snapshot(root)
        if any(originals[f"{AI_DIR}/{p}"] is not None for p in
               (orchestrator.ORCHESTRATOR_FILE, orchestrator.MANAGED_FILE)):
            raise ValueError("existing orchestration profile; migrate it instead of overwriting")
        raw = strict_yaml_mapping(originals[SETTINGS_FILE].decode()) if originals[SETTINGS_FILE] else {"version": 2}
        if raw.get("orchestration") is not None:
            raise ValueError("existing orchestration profile; edit it instead")
        profile = strict_yaml_mapping((EXAMPLES / f"{args.example}.yaml").read_text())
        accounts_source = EXAMPLES / f"{args.example}.accounts.yaml"
        if accounts_source.exists():
            orchestrator._with_managed(profile, strict_yaml_mapping(accounts_source.read_text()))
        raw["version"] = 2
        for key in orchestrator.VERIFY_KEYS:
            if key in (profile.get("workflow") or {}):
                example_value = profile["workflow"].pop(key)
                raw.setdefault("runtime", {}).setdefault(key, example_value)
        registry_before = load_registry()
        registry_after = dict(registry_before)
        raw["orchestration"] = project_settings.bind_profile(root, profile, registry_after)
        content = project_settings.serialize(raw, registry_after, root)
        project_settings.with_registry(registry_before, registry_after,
            lambda: _write_config_changes(root, {SETTINGS_FILE: content}, originals))
        print(f"wrote {root / SETTINGS_FILE}\nReview orchestration.accounts and orchestration.agents; run aok config-check")
        return None
    if args.cmd == "config-migrate":
        return _config_migrate(args)
    if args.cmd in ("config-set", "config-unset"):
        return _config_change(args, unset=args.cmd == "config-unset")
    if args.cmd == "account-set-token":
        return _set_token(args)
    if args.cmd == "project-account-add":
        return _project_account_add(args)
    if args.cmd == "project-account-remove":
        return _project_account_remove(args)
    if args.cmd == "project-agent-add":
        return _project_agent_add(args)
    if args.cmd == "project-agent-remove":
        return _project_agent_remove(args)
    if args.cmd == "project-account-limits":
        return _project_account_limits(args)
    if args.cmd == "account-add":
        acc = register(args.name, args.provider, args.home)
        print(f"registered {acc.name} ({acc.provider}) at {acc.home or 'its global login'}")
        cfg = _config_here()
        project_root = None
        with contextlib.suppress(RuntimeError):
            project_root = find_root()
        logged_in = login_status(cfg, acc, root=project_root) is True or _login(cfg, acc, args.device_auth)
        return {"account": acc.name, "provider": acc.provider, "logged_in": logged_in}
    if args.cmd == "account-remove":
        name = _pick(args, {k: e["provider"] for k, e in load_registry().items()})
        typed = input(f"Type the account name to remove {args.name}: ").strip()
        if typed != args.name:
            raise SystemExit(2)
        return {"account": name, "home_deleted": unregister(name)}
    if args.cmd in {"account-list", "account-login", "account-use"}:
        try:
            root = find_root()
        except RuntimeError:
            # Outside a project only machine-wide accounts exist; switching is the common case.
            if args.cmd != "account-use":
                raise
            registry = load_registry()
            name = _pick(args, {k: e["provider"] for k, e in registry.items()})
            if name not in registry:
                raise
            root, cfg = None, BridgeConfig()
            acc = resolve_profile(name, registry[name]["provider"], registry[name].get("home"),
                                  None)
        if root is not None:
            cfg = load_config(root)
            if args.cmd == "account-list":
                return Bridge(root, cfg, create=False).list_accounts()
            orch = orchestrator.load(root, cfg)
            name = _pick(args, {k: a.provider for k, a in orch.accounts.items()})
            acc = resolve_account(orch, cfg, root, name)
        if args.cmd == "account-use":
            if args.shell:
                if acc.provider == "google":
                    # agy's account home is a whole HOME; a shell inside it would lose yours.
                    raise ValueError(f'use: eval "$(aok account-use {acc.name})"')
                shell = os.environ.get("SHELL", "/bin/sh")
                print(f"aok: {shell} using account {acc.name}; exit to return",
                      file=sys.stderr)
                subprocess.run([shell], env=account_env(acc, os.environ), check=False)
                return None
            print(shell_use(acc))
            return None
        if acc.home is None and acc.provider != "opencode":
            raise ValueError("account-login requires a configured named account (with its own "
                             "home)")
        return _login(cfg, acc, args.device_auth, getattr(args, "with_api_key", False))
    readonly = args.cmd in {"health", "status", "result", "list", "agents", "workflow-status",
                            "usage", "account-show", "account-verify"}
    if args.cmd == "status" and args.wait > 0 and not platforms.execution_block_reason():
        readonly = False
    b = Bridge(create=False) if readonly else Bridge()
    if args.cmd in {"execute", "resume", "run-workflow"}:
        b.progress = lambda line: print(line, file=sys.stderr, flush=True)
    if not readonly and args.cmd not in {"approve", "reassign"}:
        b.recover()
    if args.cmd in RUN_CMDS:
        _on_stop_signals(b.stop)
    elif args.cmd not in {"approve", "reassign"}:  # those wait on input(); keep the default
        _on_stop_signals(asyncio.current_task().cancel)  # type: ignore[union-attr]
    match args.cmd:
        case "account-clear":
            return b.clear_account(_pick(args, _providers(b.orch)))
        case "account-show":
            return b.show_account(_pick(args, _providers(b.orch)))
        case "account-verify":
            return b.verify_account(_pick(args, _providers(b.orch)))
        case "health":
            return await b.health()
        case "create":
            return await b.create_task(_read_spec(args.spec))
        case "execute":
            return await b.execute_task(args.task_id, wait=True)
        case "resume":
            return await b.resume_task(args.task_id, args.feedback, wait=True, fresh_session=args.fresh_session)
        case "status":
            return await b.task_status(args.task_id, args.wait)
        case "result":
            return await b.task_result(args.task_id)
        case "list":
            args.task_total = await b.count_tasks(args.state)
            return await b.list_tasks(args.state, args.limit)
        case "agents":
            return b.list_agents()
        case "usage":
            return b.usage_report(args.account)
        case "plan":
            return await b.plan(args.objective, args.context, wait=True,
                                external_effect=_read_spec(args.external_effect) if args.external_effect else None,
                                kind=args.kind, source_paths=args.business_source)
        case "run-workflow":
            return await b.run_workflow(args.workflow_id, wait=True)
        case "workflow-status":
            return await b.workflow_status(args.workflow_id, brief=args.brief)
        case "cancel":
            return await b.cancel_task(args.task_id, args.reason)
        case "review":
            return await b.review_task(args.task_id, args.decision, args.notes)
        case "reassign":
            if not _human_confirm(args.task_id):
                raise SystemExit(2)
            return b.reassign_account(args.task_id, args.agent)
        case "approve":
            if not _human_confirm(args.task_id):
                raise SystemExit(2)
            return b.human_approve(args.task_id)
    return None


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(
        prog="aok", formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="getting started:\n"
               "  aok doctor        check host capabilities\n"
               "  aok init          set up the kit in this git repository\n"
               "  aok health        check agent CLIs, logins and quota\n"
               "  aok integrations list   inspect supported host exports\n"
               "\n"
               "docs: https://github.com/leetuanbmt/agent-orchestration-kit#quick-start")
    p.add_argument("--mode", choices=["auto", "hybrid", "safe"], default="hybrid",
                   help="execution policy for the prompt-first session")
    sub = p.add_subparsers(dest="cmd", metavar="<command>")
    i = sub.add_parser("init", help="install the kit into a project (default: this directory)")
    i.add_argument("dir", nargs="?", default=".")
    i.add_argument("--force", action="store_true", help="overwrite conflicting kit files")
    u = sub.add_parser("uninstall", help="remove the kit from a project, keeping user edits")
    u.add_argument("dir", nargs="?", default=".")
    u.add_argument("--purge", action="store_true", help="also delete .aok/ (config); task history stays in the bridge state directory")
    sub.add_parser("tui", help="explicit task dashboard (bare aok opens the prompt)")
    prompt = sub.add_parser("prompt", help="headless read-only prompt or bounded proposal; returns NEEDS_INPUT without writing")
    prompt.add_argument("text", help="one natural-language question or exact scoped literal change")
    answer = sub.add_parser("answer", help="HUMAN ONLY: respond to a pending prompt decision in a trusted terminal")
    answer.add_argument("question_id")
    web = sub.add_parser("web", help="localhost progress dashboard")
    web.add_argument("--port", type=int, default=8765,
                     help="port on 127.0.0.1; 0 picks a free one (default 8765)")
    web.add_argument("--open", action="store_true", help="open the dashboard in a browser")
    web.add_argument("--read-only", action="store_true", help="view only: no actions from the page")
    companion = sub.add_parser("companion", help="read-only HTTPS Web/mobile pairing on a private network")
    companion.add_argument("--project", action="append", required=True, help="explicit project worktree (repeatable)")
    companion.add_argument("--bind", default="127.0.0.1", help="explicit IPv4 loopback or private network address")
    companion.add_argument("--host", required=True, help="HTTPS hostname or IPv4 address on certificate")
    companion.add_argument("--port", type=int, default=8766, help="0 selects an ephemeral port")
    companion.add_argument("--cert", required=True, help="TLS certificate chain PEM")
    companion.add_argument("--key", required=True, help="TLS private key PEM")
    desktop = sub.add_parser("desktop", help="optional native desktop workspace (local only)")
    desktop.add_argument("--port", type=int, default=0,
                         help="loopback port; 0 picks a free port (default)")
    desktop.add_argument("--read-only", action="store_true", help="view only: no task actions")
    desktop.add_argument("--engine", choices=("gtk", "qt"),
                         help="explicit Linux native renderer; default selects platform renderer")
    sub.add_parser("serve", help="run the MCP stdio server")
    from .artifact_layout import ARTIFACT_TYPES
    artifacts = sub.add_parser("artifacts", help="resolve project artifact directory guidance")
    artifact_commands = artifacts.add_subparsers(dest="artifact_cmd", required=True)
    for name, description in (("resolve", "resolve selected types with explicit scope"),
                              ("inspect", "inspect configured and conventional locations without selecting")):
        cmd = artifact_commands.add_parser(name, help=f"read-only: {description}")
        cmd.add_argument("types", nargs="+", choices=ARTIFACT_TYPES)
        cmd.add_argument("--feature")
        cmd.add_argument("--module")
        cmd.add_argument("--task")
        cmd.add_argument("--json", action="store_true", help="print JSON")
    verification = sub.add_parser("verification", help="read project feature maps and recorded verification coverage")
    verification_commands = verification.add_subparsers(dest="verification_cmd", required=True)
    for name, description in (("list", "list feature IDs without loading case files"),
                              ("plan", "read one feature's verification plan; do not execute it"),
                              ("evidence", "compare one feature with an existing AOK task receipt")):
        cmd = verification_commands.add_parser(name, help=description)
        if name != "list":
            cmd.add_argument("feature_id")
        if name == "evidence":
            cmd.add_argument("--task-id", required=True)
        cmd.add_argument("--scope-feature")
        cmd.add_argument("--module")
        cmd.add_argument("--json", action="store_true", help="print JSON")
    sub.add_parser("doctor", help="report host capabilities and execution prerequisites (no project or login required)")
    sub.choices["doctor"].add_argument("--no-auth", action="store_true",
                                        help="discover tools without provider login-status probes")
    providers = sub.add_parser("provider", help="discover, install, authenticate and update AI providers")
    rt = providers.add_subparsers(dest="provider_cmd", required=True)
    choices = sorted(PROVIDER_COMMANDS)
    rt.add_parser("list", help="show local provider installations without login or network")
    health = rt.add_parser("health", help="check trusted provider authentication (no model calls)")
    health.add_argument("provider", nargs="?", choices=choices)
    for name in ("list", "health"):
        rt.choices[name].add_argument("--json", action="store_true", help="print JSON")
    guide = rt.add_parser("guide", help="show the selected provider's official onboarding steps")
    guide.add_argument("provider", choices=choices)
    for action, helptext in (
            ("plan", "resolve an official stable release and checksum without installing"),
            ("install", "install a verified native package or identify the official vendor installer")):
        op = rt.add_parser(action, help=helptext)
        op.add_argument("provider", choices=choices)
        op.add_argument("--version", default="latest", help="stable release tag, or latest")
    auth = rt.add_parser("auth", help="sign in with the provider's own interactive login")
    auth.add_argument("provider", choices=choices)
    auth.add_argument("--account", help="existing project or machine account (default: <provider>-work)")
    auth.add_argument("--device-auth", action="store_true", help="device or no-browser login where supported")
    update = rt.add_parser("update", help="update only already selected AOK-managed providers")
    update.add_argument("provider", nargs="?", choices=choices)
    use = rt.add_parser("use", help="activate an already installed version; does not delete or download")
    use.add_argument("provider", choices=choices)
    use.add_argument("version")
    adopt = rt.add_parser("adopt", help="explicitly pin an existing absolute external executable")
    adopt.add_argument("provider", choices=choices)
    adopt.add_argument("path")
    forget = rt.add_parser("forget", help="forget an external pin; never delete its binary")
    forget.add_argument("provider", choices=choices)
    integrations = sub.add_parser("integrations", help="describe or export AI tool adapters without modifying global settings")
    integration_sub = integrations.add_subparsers(dest="integration_cmd", required=True)
    integration_sub.add_parser("list", help="list supported host configuration formats and verification boundaries")
    integration_check = integration_sub.add_parser("check", help="static project-local adapter and settings preflight")
    integration_check.add_argument("--project", required=True, help="path of target Git project")
    export = integration_sub.add_parser("export", help="export canonical skills, agent and MCP configuration to a new directory")
    from .integrations import HOSTS
    export.add_argument("host", choices=HOSTS)
    export.add_argument("output")
    export.add_argument("--project", required=True, help="absolute or relative path of the target Git project")
    export.add_argument("--format", choices=["workspace", "plugin"], default=None,
                        help=f"defaults to {SETTINGS_FILE} selection or workspace for a legacy project")
    sub.add_parser("health", help="adapters, logins, quota and task counts; exit 1 when "
                              "not OK")
    sub.add_parser("config-check", help="validate .aok/settings.yaml and local accounts/orchestrator configuration (or legacy-only input)")
    sub.add_parser("config-init", help="HUMAN ONLY: start an orchestration profile in .aok/settings.yaml from an "
                                       "example; without one, list the examples").add_argument(
        "example", nargs="?", choices=[p.stem for p in _example_files()])
    sub.add_parser("config-migrate", help="HUMAN ONLY: migrate legacy runtime JSON to .aok/settings.yaml and split local "
                                          "accounts/agents/roles; previews "
                                          "unless --apply").add_argument(
        "--apply", action="store_true", help="write the files after a backup")
    cset = sub.add_parser("config-set", help="HUMAN ONLY: set one setting (dotted key, YAML "
                                             "value) in the file that owns it; previews "
                                             "unless --apply")
    cset.add_argument("key", help="e.g. roles.executor.default, accounts.cx.limits.weekly_pct, "
                                  "runtime.verify_sandbox or integrations.hosts.codex.enabled")
    cset.add_argument("value", help="parsed as YAML: 5, true, null, [a, b], {k: v} or a string")
    cunset = sub.add_parser("config-unset", help="HUMAN ONLY: remove one setting from the "
                                                 "file that owns it; previews unless --apply")
    cunset.add_argument("key")
    for cmd in (cset, cunset):
        cmd.add_argument("--apply", action="store_true", help="write the file after a backup")
    sub.add_parser("agents", help="list agents, roles and availability")
    sub.add_parser("usage", help="per-account usage, limits, remaining quota and reset "
                                 "times").add_argument("account", nargs="?")
    sub.add_parser("account-list", help="usable accounts on this machine").add_argument(
        "--all", action="store_true",
        help="also list switch profiles, homes not added and CLIs without an account")
    sub.add_parser("account-show", help="one account: credential reference (never the "
                   "value), login, quota, limits, agents, role defaults").add_argument("name")
    sub.add_parser("account-verify", help="check an account's login and credential; exit 1 "
                   "if it cannot run").add_argument("name")
    clear = sub.add_parser("account-clear", help="clear a QUOTA/AUTH unavailable mark on an "
                                                 "account after a human fixed it")
    clear.add_argument("name")
    login = sub.add_parser("account-login", help="HUMAN ONLY: log in an isolated account")
    login.add_argument("name")
    how = login.add_mutually_exclusive_group()
    how.add_argument("--device-auth", action="store_true")
    how.add_argument("--with-api-key", action="store_true",
                     help="openai: log Codex in with an API key, typed at a hidden prompt")
    add = sub.add_parser("account-add", help="HUMAN ONLY: create a machine-wide account and "
                                             "log in (fresh login in its own home)")
    add.add_argument("name")
    add.add_argument("--provider", required=True,
                     choices=["openai", "anthropic", "google", "opencode"])
    add.add_argument("--home", help="register an existing isolated home (e.g. a codex-switch "
                                    "home) instead of creating one")
    add.add_argument("--device-auth", action="store_true")
    padd = sub.add_parser("project-account-add", help="HUMAN ONLY: declare an account in "
                                                      ".aok/accounts.yaml and print the agent line to "
                                                      "paste into .aok/orchestrator.yaml")
    padd.add_argument("name")
    padd.add_argument("--provider", choices=sorted(_PROVIDER_ADAPTER),
                      help="required unless --login names a registry login")
    padd.add_argument("--login", help="use this machine registry login (provider and home come "
                                      "from it; no new home is created)")
    padd.add_argument("--home", help="auth home (default: a new ~/.agent-bridge/homes/<name>)")
    cred = padd.add_mutually_exclusive_group()
    cred.add_argument("--credential", choices=["file", "keychain"],
                      help="anthropic: keep a setup-token in a 0600 file under "
                           "~/.agent-bridge/credentials (file) or the macOS Keychain")
    cred.add_argument("--token-env", help="anthropic: AGENT_BRIDGE_CLAUDE_<NAME>_TOKEN")
    padd.add_argument("--credential-kind", choices=["oauth_token", "api_key"],
                      default="oauth_token", help="anthropic: what the secret is: a "
                      "`claude setup-token` token (default) or a Console API key")
    padd.add_argument("--agent", help="agent name (default: agent-<name>)")
    padd.add_argument("--model")
    padd.add_argument("--executor", action="store_true",
                      help="also print a hint to put the agent first in roles.executor "
                           "(writes nothing)")
    plim = sub.add_parser("project-account-limits", help="HUMAN ONLY: set or clear the 5-hour and "
                                                         "weekly limits of an account in "
                                                         ".aok/accounts.yaml")
    plim.add_argument("name")
    plim.add_argument("--clear", action="store_true", help="remove both window limits first")
    for cmd in (padd, plim):
        cmd.add_argument("--five-hour-pct", type=float,
                         help="stop taking work at this percent of the 5-hour window used")
        cmd.add_argument("--weekly-pct", type=float,
                         help="stop taking work at this percent of the weekly window used")
    sub.add_parser("project-account-remove", help="HUMAN ONLY: remove an account from "
                                                  ".aok/accounts.yaml and its Keychain token; "
                                                  "its home is kept"
                   ).add_argument("name")
    pag = sub.add_parser("project-agent-add", help="HUMAN ONLY: add an agent to .aok/settings.yaml "
                                                   "(and to a role); previews unless --apply")
    pag.add_argument("agent")
    target = pag.add_mutually_exclusive_group(required=True)
    target.add_argument("--account", help="the project account the agent runs on (its provider "
                                          "picks the adapter)")
    target.add_argument("--adapter", choices=["client"],
                        help="client: the MCP caller itself, no account")
    pag.add_argument("--model")
    pag.add_argument("--allow-bash", action="store_true",
                     help="claude-cli only; Bash runs in Claude Code's sandbox (see security.md)")
    pag.add_argument("--role", help="also add the agent to this role")
    pag.add_argument("--default", action="store_true", help="make it the role's default (first)")
    prem = sub.add_parser("project-agent-remove", help="HUMAN ONLY: remove an agent and its role "
                                                       "entries from .aok/settings.yaml; "
                                                       "previews unless --apply")
    prem.add_argument("agent")
    for cmd in (pag, prem):
        cmd.add_argument("--apply", action="store_true", help="write the file after a backup")
    token = sub.add_parser("account-set-token", help="HUMAN ONLY: store a setup-token or API "
                                                     "key for an account with `credential: "
                                                     "file` (a 0600 file; read from a no-echo "
                                                     "prompt or stdin) or `credential: keychain`")
    token.add_argument("name")
    token.add_argument("--delete", action="store_true", help="remove the stored token")
    sub.add_parser("account-remove", help="HUMAN ONLY: forget a machine-wide account and "
                                          "delete the home it created").add_argument("name")
    use = sub.add_parser("account-use", help="point your interactive CLI at an account: "
                                             'eval "$(aok account-use <name>)"')
    use.add_argument("name")
    use.add_argument("--shell", action="store_true", help="open a subshell using the account")
    for cmd in (clear, login, use, token, sub.choices["account-remove"]):
        cmd.add_argument("--provider", help="which account, when one name is used by several "
                                            "providers")
    c = sub.add_parser("create", help="create a task from a JSON spec file")
    c.add_argument("spec")
    digest = sub.add_parser("business-digest", help="read-only business subject digest for independent evidence authoring (not approval)")
    digest.add_argument("spec")
    for name, text in (("execute", "start the executor agent on a READY task"),
                       ("result", "full evidence of a task: patch, checks, scope violations, "
                                  "reviews")):
        sub.add_parser(name, help=text).add_argument("task_id")
    logs = sub.add_parser("logs", help="list attempt logs; optional human-only private diagnostic export")
    logs.add_argument("task_id")
    logs.add_argument("--export", action="store_true",
                      help="save completed logs to .aok/logs/ without changing live state")
    r = sub.add_parser("resume", help="re-run a REWORK, FAILED or PAUSED task, continuing its "
                                      "session")
    r.add_argument("task_id")
    r.add_argument("--feedback", default="", help="notes for the agent's next run")
    r.add_argument("--fresh-session", action="store_true",
                   help="start a new provider session with the same task, evidence and remaining attempt budget")
    s = sub.add_parser("status", help="compact status of a task; --wait blocks until it leaves "
                                      "RUNNING/VERIFYING")
    s.add_argument("task_id")
    s.add_argument("--wait", type=float, default=0, help="seconds to wait, at most 55")
    st = sub.add_parser("storage", help="where bridge state lives; migrate, relink, prune and "
                                        "clean it up").add_subparsers(dest="storage_cmd",
                                                                      required=True)
    st.add_parser("status", help="show the state location and any legacy storage")
    sl = st.add_parser("relink", help="A human runs this after moving a repository")
    sl.add_argument("old_root")
    sl.add_argument("new_root")
    sl.add_argument("--apply", action="store_true")
    sm = st.add_parser("migrate", help="A human runs this after closing every Claude session, TUI, Web, Desktop and Companion")
    sm.add_argument("--apply", action="store_true")
    sr = st.add_parser("rollback", help="A human runs this to move a migrated central store aside")
    sr.add_argument("root")
    sr.add_argument("--yes", action="store_true")
    sc = st.add_parser("cleanup-legacy", help="A human runs this to back up verified legacy files")
    sc.add_argument("--apply", action="store_true")
    sp = st.add_parser("prune", help="Preview removal of missing project roots from the registry")
    sp.add_argument("--apply", action="store_true")
    sg = st.add_parser("gc", help="Preview deletion of old logs of finished tasks")
    sg.add_argument("--logs-older-than", type=float, required=True)
    sg.add_argument("--apply", action="store_true")
    tk = sub.add_parser("tasks", help="tasks of every project and worktree aok has "
                                      "run in, grouped by project")
    tk.add_argument("--state")
    tk.add_argument("--limit", type=int, default=10, help="tasks shown per project")
    ls = sub.add_parser("list", help="tasks of this project, newest first")
    ls.add_argument("--state")
    ls.add_argument("--limit", type=int, default=50)
    x = sub.add_parser("cancel", help="cancel a task that is not DONE or CANCELLED")
    x.add_argument("task_id")
    x.add_argument("--reason", required=True, help="why the task is cancelled")
    v = sub.add_parser("review", help="record the client review of a task in REVIEW")
    v.add_argument("task_id")
    v.add_argument("--decision", choices=["approve", "rework", "block"], required=True)
    v.add_argument("--notes", required=True)
    pl = sub.add_parser("plan", help="run the planner agent on an objective")
    pl.add_argument("objective")
    pl.add_argument("--context", default="")
    pl.add_argument("--kind", choices=get_args(TaskKind),
                    help="explicit caller intent; material and read-only plans cannot be downgraded")
    pl.add_argument("--business-source", action="append", metavar="PATH",
                    help="repeat exact owner-approved source paths to restrict planner context")
    pl.add_argument("--external-effect", metavar="DECLARATION.json",
                    help="explicit stable operation_key and description; grants no execution permission")
    for name, text in (("run-workflow", "run the tasks of a planned workflow in dependency "
                                         "order"),
                       ("workflow-status", "status of a workflow and its tasks")):
        sub.add_parser(name, help=text).add_argument("workflow_id")
    sub.choices["workflow-status"].add_argument("--brief", action="store_true", help="bounded current workflow snapshot")
    sub.add_parser("approve", help="HUMAN ONLY: close an APPROVED task").add_argument("task_id")
    effect = sub.add_parser("reconcile-effect", help="HUMAN ONLY: record independent external-effect evidence")
    effect.add_argument("task_id")
    effect.add_argument("--outcome", choices=["unknown", "not_applied", "committed"], required=True)
    effect.add_argument("--evidence", required=True, help="Non-secret durable source/receipt/query evidence")

    reass = sub.add_parser("reassign", help="HUMAN ONLY: move a task to another agent or account")
    reass.add_argument("task_id")
    reass.add_argument("agent")
    assign = sub.add_parser("assign-member", help="HUMAN ONLY: label local member responsibility (not access control)")
    assign.add_argument("task_id")
    target = assign.add_mutually_exclusive_group(required=True)
    target.add_argument("--member")
    target.add_argument("--clear", action="store_true")
    assign.add_argument("--reason", required=True)
    branch_review = sub.add_parser("branch-review", help="read-only committed diff evidence for lead review")
    branch_review.add_argument("--base", required=True, help="explicit base ref or commit")
    branch_review.add_argument("--head", required=True, help="explicit head ref or commit")
    branch_review.add_argument("--expect-digest", help="fail if evidence no longer matches prior digest")
    for name in VIEWS:
        sub.choices[name].add_argument("--json", action="store_true",
                                       help="print the data as JSON")
    args = p.parse_args(argv)
    if args.mode != "hybrid" and args.cmd not in (None, "prompt", "answer"):
        p.error("--mode applies only to the prompt-first interface")
    if os.environ.get(AGENT_ENV):
        print("refused: the bridge cannot run inside an agent it started", file=sys.stderr)
        raise SystemExit(2)
    # Token variables leave os.environ before anything starts a child; on Linux no same-user
    # process can then read them from /proc/<pid>/environ or this process's memory.
    capture_env_secrets()
    osutil.disable_dumps()
    if args.cmd == "web":
        from . import webui

        webui.serve(args.port, args.open, read_only=args.read_only)
        return
    if args.cmd == "companion":
        from . import companion
        try:
            companion.serve(args.project, args.bind, args.host, args.port, args.cert, args.key)
        except (OSError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            raise SystemExit(1) from None
        return
    if args.cmd == "desktop":
        from . import desktop

        desktop.run_desktop(port=args.port, read_only=args.read_only, engine=args.engine)
        return
    if args.cmd in ("prompt", "answer"):
        from dataclasses import asdict
        from .prompt_ui import inspect_workspace
        from .prompt_session import PromptSession, PromptResult
        from .security import redact_obj
        if args.cmd == "answer" and not (sys.stdin.isatty() and sys.stdout.isatty()):
            print("refused: answer requires an interactive human terminal", file=sys.stderr)
            raise SystemExit(2)
        workspace = inspect_workspace()
        if workspace.status.startswith(("SETUP_NEEDED", "MIGRATION_REQUIRED", "NOT_GIT")):
            print(dumps(asdict(PromptResult("BLOCKED", "Set up canonical project settings using bare aok first."))))
            return

        async def conversation():
            bridge = Bridge(workspace.root, initialize_project=False)
            session = PromptSession(bridge, args.mode)
            try:
                if args.cmd == "prompt":
                    result = await session.submit(args.text, headless=True)
                else:
                    q = session.pending
                    if q is None or q.id != args.question_id:
                        result = PromptResult("BLOCKED", "Missing, expired or foreign pending question.")
                    else:
                        from .render import safe_display_data
                        print(dumps(safe_display_data(redact_obj(asdict(q)))))
                        typed = input(f"Type question ID {q.id} to respond: ").strip()
                        if typed != q.id:
                            return PromptResult("BLOCKED", "Question identity not confirmed.")
                        choice = input("Choice ID, free text, defer or cancel: ").strip()
                        result = await session.answer(q.id, choice)
                        if result.task_id and result.task_id in bridge._runs:
                            await bridge._runs[result.task_id]
                            state = await bridge.task_status(result.task_id)
                            result = PromptResult(state["state"], "Task reached recorded state; inspect evidence.",
                                                  task_id=result.task_id)
                return result
            finally:
                await session.shutdown()
        try:
            print(dumps(redact_obj(asdict(asyncio.run(conversation())))))
        except (ValueError, RuntimeError, OSError) as exc:
            from .security import redact
            print(dumps(asdict(PromptResult("BLOCKED", redact(str(exc), 1000)))))
        return
    if args.cmd in (None, "tui"):
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            p.print_help()
            raise SystemExit(0 if args.cmd is None else 2)
        if args.cmd is None:
            from .prompt_ui import run_prompt
            run_prompt(args.mode)
        else:
            from .tui import run_tui
            run_tui()
        return
    try:
        out = asyncio.run(_run(args))
    except asyncio.CancelledError:
        if not _signalled:
            raise
        raise SystemExit(128 + _signalled[0]) from None
    except (ValueError, KeyError, RuntimeError, OSError) as e:
        message = str(e)
        if sys.stderr.isatty():
            from .render import terminal_safe
            message = terminal_safe(message)
        print(f"error: {message}", file=sys.stderr)
        raise SystemExit(1) from e
    if out is not None:
        view = VIEWS.get(args.cmd)
        if args.cmd == "provider" and args.provider_cmd in ("list", "health"):
            view = "provider_view"
        if view and not getattr(args, "json", False) and sys.stdout.isatty():
            from rich.console import Console

            from . import render
            console = Console()
            extra = ({"width": console.width, "show_all": args.all}
                     if args.cmd == "account-list" else
                     {"project": str(find_root()), "total": args.task_total,
                      "width": console.width}
                     if args.cmd == "list" else
                     {"width": console.width}
                     if args.cmd in ("tasks", "health", "agents", "status", "result", "provider", "doctor") else {})
            console.print(getattr(render, view)(render.safe_display_data(out), **extra))
        else:
            print(dumps(out))
            if args.cmd == "list" and len(out) < args.task_total:
                from .render import task_list_notice
                print(task_list_notice(len(out), args.task_total), file=sys.stderr)
    if args.cmd == "integrations" and args.integration_cmd == "check" and not out["ok"]:
        raise SystemExit(1)
    if args.cmd == "branch-review" and out["status"] == "BLOCKED":
        raise SystemExit(1)
    if args.cmd == "storage" and any(e["status"] in ("failed", "corrupt", "changed")
                                     for e in out.get("sources", []) + out.get("entries", [])):
        raise SystemExit(1)
    if _signalled:
        raise SystemExit(128 + _signalled[0])  # the run was stopped; its task is PAUSED
    if args.cmd == "provider" and args.provider_cmd in ("auth", "update") and not out["ok"]:
        raise SystemExit(1)
    if args.cmd in ("health", "config-check", "account-verify") and not out["ok"]:
        raise SystemExit(1)  # scripts and CI can gate on both


if __name__ == "__main__":
    main()
