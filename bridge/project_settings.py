"""Canonical version-2 settings and lossless migration from the historical layout."""
from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from . import install, orchestrator, registry as machine_registry
from .accounts import resolve_profile, load_registry, _save_registry
from .config import (
    AI_DIR, LEGACY_AI_DIR, LEGACY_SETTINGS, SETTINGS_FILE, BridgeConfig, ProjectSettings,
    config_dir, config_from_texts, parse_project_settings, read_project_config_bytes,
    strict_yaml_mapping, legacy_runtime_mapping,
)
from .registry import REGISTRY_DIR, registry_dir


def onboarding_registry() -> dict:
    """Read existing registry without adopting historical files or probing any provider."""
    path = registry_dir() / "accounts.json"
    if not path.exists():
        path = Path.home() / REGISTRY_DIR / "accounts.json"
    if not path.exists():
        return {}
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024 * 1024:
        raise ValueError("unsafe machine account registry")
    def unique(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise ValueError("duplicate machine account registry key")
            out[key] = value
        return out
    value = json.loads(path.read_text(), object_pairs_hook=unique)
    if not isinstance(value, dict) or any(not isinstance(e, dict) for e in value.values()):
        raise ValueError("machine account registry must map login names to account records")
    return value


def resolve_orchestration(settings: ProjectSettings, registry: dict) -> orchestrator.OrchestratorConfig:
    cfg = settings.runtime
    if settings.version == 2 and cfg.accounts:
        raise ValueError("version 2 runtime cannot hold account homes; use machine registry login references")
    if settings.orchestration is None:
        return orchestrator.with_verify_settings(orchestrator.legacy(cfg, registry), cfg)
    if cfg.accounts or cfg.default_account != "default" or cfg.auto_switch.enabled:
        raise ValueError("runtime account routing conflicts with orchestration; keep one authority")
    if "source" in settings.orchestration:
        raise ValueError("orchestration.source is reserved")
    accounts = settings.orchestration.get("accounts") or {}
    if not isinstance(accounts, dict):
        raise ValueError("orchestration.accounts must be a mapping")
    for account in accounts.values():
        if isinstance(account, dict) and "home" in account:
            raise ValueError("account homes belong in the private machine registry; use login references")
    orch = orchestrator.parse(yaml.safe_dump(settings.orchestration), SETTINGS_FILE, registry)
    return orchestrator.with_verify_settings(orch, cfg)


def serialize(data: dict, registry: dict, root: Path | None = None) -> bytes:
    """Validate complete configuration before saving; no provider invocation."""
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    settings = parse_project_settings(text)
    orch = resolve_orchestration(settings, registry)
    if root is not None:
        for name, profile in orch.accounts.items():
            resolve_profile(name, profile.provider, profile.home, root, profile.token_env,
                            profile.credential, profile.credential_kind)
    return text.encode("utf-8")


def snapshot(root: Path) -> dict[str, bytes | None]:
    names = (SETTINGS_FILE, LEGACY_SETTINGS,
             *(f"{d}/{p}" for d in (AI_DIR, LEGACY_AI_DIR)
               for p in (orchestrator.ORCHESTRATOR_FILE, orchestrator.MANAGED_FILE)))
    return {name: read_project_config_bytes(root, name) for name in names}


def bind_home(root: Path, name: str, entry: dict, registry: dict) -> dict:
    """Replace a legacy/local home with an explicit machine registry login; mutate only a copy."""
    if entry.get("home") is None:
        return {k: v for k, v in entry.items() if k != "home"}
    if entry.get("login") is not None:
        raise ValueError("login and home cannot both be authoritative")
    acc = resolve_profile(name, entry.get("provider"), entry["home"], root)
    matches = [key for key, value in registry.items()
               if value.get("provider") == acc.provider and value.get("home") is not None
               and Path(value["home"]).expanduser().resolve() == acc.home]
    if len(matches) > 1:
        raise ValueError("multiple registry logins use the same account home; resolve manually")
    if matches:
        login = matches[0]
    else:
        login = name
        if login in registry:
            raise ValueError(f"project account {name} conflicts with an existing registry binding; resolve manually")
        registry[login] = {"provider": acc.provider, "home": str(acc.home)}
    return {**{k: v for k, v in entry.items() if k != "home"}, "login": login}


def bind_profile(root: Path, profile: dict, registry: dict) -> dict:
    out = copy.deepcopy(profile)
    out["accounts"] = {n: bind_home(root, n, a, registry)
                       for n, a in (out.get("accounts") or {}).items()}
    return out


def with_registry(before: dict, after: dict, writer):
    """Only commit bindings after human confirmation; restore prior registry on config failure."""
    with machine_registry.projects_lock():
        current = load_registry()
        if current != before:
            raise ValueError("machine account registry changed since planning; retry the preview")
        if after == before:
            return writer()
        registry_path = registry_dir() / "accounts.json"
        existed = registry_path.exists()
        _save_registry(after)
        try:
            return writer()
        except BaseException:
            if load_registry() == after:
                if existed:
                    _save_registry(before)
                else:
                    registry_path.unlink()
            else:
                raise ValueError("configuration failed and registry changed concurrently; inspect private registry")
            raise


def plan_migration(root: Path) -> tuple[dict[str, bytes | None], dict[str, bytes | None], list[str], dict, dict]:
    """No writes. Keep raw declarations, login references, order, limits and permissions."""
    directory = config_dir(root)
    original = snapshot(root)
    canonical = original[SETTINGS_FILE]
    historical = original[LEGACY_SETTINGS]
    data = strict_yaml_mapping(canonical.decode()) if canonical is not None else {
        "version": 1, "runtime": legacy_runtime_mapping(historical.decode()) if historical is not None else {},
    }
    settings = parse_project_settings(yaml.safe_dump(data))
    sidecars = [f"{d}/{p}" for d in (AI_DIR, LEGACY_AI_DIR)
                for p in (orchestrator.ORCHESTRATOR_FILE, orchestrator.MANAGED_FILE)]
    if settings.version == 2:
        if any(original[n] is not None for n in sidecars):
            raise ValueError("version 2 settings with legacy sidecars: resolve the conflicting authority")
        return original, {}, [], {}, {}
    if not any(v is not None for v in original.values()):
        return original, {}, [], {}, {}
    cfg = config_from_texts(canonical.decode() if canonical is not None else None,
                            historical.decode() if historical is not None else None)
    registry = onboarding_registry()
    updated_registry = copy.deepcopy(registry)
    orch_name = f"{directory}/{orchestrator.ORCHESTRATOR_FILE}"
    managed_name = f"{directory}/{orchestrator.MANAGED_FILE}"
    old_orch = original[orch_name]
    old_managed = original[managed_name]
    data["version"] = 2
    if old_orch is None:
        if old_managed is not None:
            # Previously ignored account data must not silently disappear.
            raise ValueError("accounts sidecar has no matching orchestration; inspect and resolve manually")
        before = orchestrator.with_verify_settings(orchestrator.legacy(cfg, registry), cfg)
        defaults = BridgeConfig()
        if (cfg.accounts or cfg.default_account != defaults.default_account or cfg.auto_switch != defaults.auto_switch):
            raise ValueError("legacy runtime account/routing settings require an owner-reviewed local profile; no files changed")
    else:
        raw_orch = strict_yaml_mapping(old_orch.decode())
        raw_managed = strict_yaml_mapping(old_managed.decode()) if old_managed else {}
        if set(raw_managed) - orchestrator.MANAGED_KEYS:
            raise ValueError("unsupported keys in legacy account sidecar")
        if cfg.accounts or cfg.default_account != "default" or cfg.auto_switch.enabled:
            raise ValueError("overlapping runtime and orchestration account authority; resolve manually")
        before = orchestrator.with_verify_settings(
            orchestrator.parse(old_orch.decode(), orch_name, registry, raw_managed, managed_name), cfg)
        merged = copy.deepcopy(raw_orch)
        # Reject previously ignored managed executor entries rather than losing owner intent.
        if any(a not in (merged.get("agents") or {}) and a not in (raw_managed.get("agents") or {})
               for a in (raw_managed.get("executor") or [])):
            raise ValueError("legacy account file references unknown executor; resolve manually")
        orchestrator._with_managed(merged, raw_managed)
        for key in orchestrator.VERIFY_KEYS:
            if key in (merged.get("workflow") or {}):
                data.setdefault("runtime", {})[key] = merged["workflow"].pop(key)
        # Explicit references to registry-used accounts preserve limits and ownership.
        for name in before.accounts_from_registry:
            reg = registry[name]
            merged.setdefault("accounts", {})[name] = {"login": name, **{
                k: copy.deepcopy(reg[k]) for k in ("limits", "max_concurrency") if k in reg}}
        data["orchestration"] = bind_profile(root, merged, updated_registry)
    text = serialize(data, updated_registry, root)
    after = resolve_orchestration(parse_project_settings(text.decode()), updated_registry)
    def comparable(value):
        out = value.model_dump()
        for profile in out.get("accounts", {}).values():
            if profile.get("home"):
                profile["home"] = str(Path(profile["home"]).expanduser().resolve())
        return out
    if comparable(after) != comparable(before):
        raise ValueError("migration would change effective orchestration; no files changed")
    changes: dict[str, bytes | None] = {SETTINGS_FILE: text}
    moves = [f"{SETTINGS_FILE}: version 2"]
    for name in (LEGACY_SETTINGS, *sidecars):
        if original[name] is not None:
            changes[name] = None
            moves.append(f"{name} -> {SETTINGS_FILE}; retire only after private backup")
    if updated_registry != registry:
        moves.append("isolated account homes -> private machine account registry; settings contain login references only")
    return original, changes, moves, registry, updated_registry


@dataclass(frozen=True)
class OnboardingPlan:
    originals: dict
    registry_before: dict
    registry_after: dict
    seed: bytes
    selected_name: str
    login_reference: str | None
    executor_account: str
    fresh_home: Path | None


def plan_onboarding(root: Path, account_mode: str, provider: str, login: str | None = None,
                    account_name: str | None = None, home: str | None = None) -> OnboardingPlan:
    """Prepare the exact prospective setup with no filesystem writes or provider calls."""
    originals = snapshot(root)
    existing = originals[SETTINGS_FILE]
    if any(v is not None for n, v in originals.items() if n != SETTINGS_FILE):
        raise ValueError("project setup already exists; use settings/migration instead")
    if existing is not None:
        current = parse_project_settings(existing.decode())
        if current.version != 2 or current.orchestration is not None:
            raise ValueError("project execution profile already exists; use settings/migration instead")
    adapter = next((a for a, p in orchestrator.ADAPTER_PROVIDERS.items() if p == provider), None)
    if adapter is None:
        raise ValueError("unknown provider")
    registry = onboarding_registry()
    updated_registry = copy.deepcopy(registry)
    name = account_name or login or f"{provider}-login"
    fresh_home = None
    if account_mode == "registry":
        if not login or login not in registry or registry[login].get("provider") != provider or home is not None:
            raise ValueError("selected registry login no longer matches; restart setup")
        account = {"login": login}
    elif account_mode == "inherited":
        if home is not None or login is not None:
            raise ValueError("inherited login takes no home or registry name")
        account = {"provider": provider}
        # Existing registry account with the same login home must be referenced, not duplicated.
        matching = [k for k, e in registry.items() if e.get("provider") == provider and not e.get("home")]
        if len(matching) == 1:
            name, account = matching[0], {"login": matching[0]}
        elif matching:
            raise ValueError("ambiguous inherited login; choose a registry account")
    elif account_mode == "project":
        if (not account_name or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", account_name)
                or account_name == "default" or provider in orchestrator.GLOBAL_ONLY_PROVIDERS
                or login is not None):
            raise ValueError("isolated project account requires a valid name and a supporting provider")
        if not home:
            parent = registry_dir() / "homes"
            if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
                raise ValueError("unsafe private account homes directory")
            target = parent / account_name
            if target.is_symlink():
                raise ValueError("refusing symlinked private account home")
            if target.exists():
                previous = registry.get(account_name) or {}
                if previous.get("provider") != provider or previous.get("home") != str(target):
                    raise ValueError("unbound auth directory already exists; enter its exact path to reuse it")
                if not target.is_dir():
                    raise ValueError("private auth home is not a directory")
            else:
                fresh_home = target
            home = str(target)
        acc = resolve_profile(name, provider, home, root)
        if fresh_home is None and (not acc.home or not acc.home.is_dir()):
            raise ValueError("selected existing auth home must be a directory outside this repository")
        account = bind_home(root, name, {"provider": provider, "home": home}, updated_registry)
    else:
        raise ValueError("unknown account mode")
    if name in registry and account.get("login") != name:
        raise ValueError("account name conflicts with the machine registry; select it or choose another name")
    # Non-writing adapters may plan/review, but never become a writing executor.
    selected = {"adapter": adapter, "account": name}
    if adapter == "claude-cli":
        selected["allow_write"] = True
    accounts = {name: account}
    agents = {"selected": selected}
    executor = "selected"
    executor_account = name
    if adapter in orchestrator.READ_ONLY_ADAPTERS:
        defaults = [k for k, e in registry.items() if e.get("provider") == "openai" and not e.get("home")]
        if len(defaults) > 1:
            raise ValueError("ambiguous default Codex login; configure an explicit execution profile")
        codex = defaults[0] if defaults else "codex-executor"
        if codex == name or (codex in registry and not defaults):
            raise ValueError("Codex executor name conflicts; choose another project account name")
        accounts[codex] = {"login": codex} if defaults else {"provider": "openai"}
        agents["executor"] = {"adapter": "codex-cli", "account": codex}
        executor = "executor"
        executor_account = codex
    data = strict_yaml_mapping((existing or install.DEFAULT_SETTINGS).decode())
    data["version"] = 2
    data["orchestration"] = {
        "accounts": accounts,
        "agents": agents,
        "roles": {"planner": "selected", "executor": executor, "reviewer": "selected"},
        "workflow": {"stages": ["plan", "execute", "test", "review"]},
    }
    seed = serialize(data, updated_registry, root)
    return OnboardingPlan(originals, registry, updated_registry, seed, name, account.get("login"),
                          executor_account, fresh_home)


def apply_onboarding(root: Path, account_mode: str, provider: str, login: str | None = None,
                     account_name: str | None = None, home: str | None = None, *,
                     expected_plan: OnboardingPlan | None = None) -> list[str]:
    """Apply the exact owner-reviewed plan; official authentication is a separate action."""
    from .cli import _server_entry, _write_config_changes
    plan = plan_onboarding(root, account_mode, provider, login, account_name, home)
    if expected_plan is not None and plan != expected_plan:
        raise ValueError("project or machine account binding changed during review; review again")

    def write():
        made = False
        marker = None
        try:
            if plan.fresh_home is not None:
                if plan.fresh_home.parent.is_symlink() or plan.fresh_home.is_symlink():
                    raise ValueError("private auth home changed during setup")
                plan.fresh_home.mkdir(mode=0o700, parents=True, exist_ok=False)
                made = True
                if provider == "openai":
                    marker = plan.fresh_home / "config.toml"
                    with marker.open("x", encoding="utf-8") as stream:
                        stream.write('cli_auth_credentials_store = "file"\n')
            if plan.originals[SETTINGS_FILE] is not None:
                _write_config_changes(root, {SETTINGS_FILE: plan.seed}, plan.originals)
                return [SETTINGS_FILE]
            return install.install(root, server=_server_entry(), settings_seed=plan.seed)
        except BaseException:
            # Never delete an existing auth home or concurrent login. Restore only the new,
            # still-empty directory and exact non-secret marker created by this attempt.
            if made:
                try:
                    if marker is not None and marker.is_file() and not marker.is_symlink() and marker.read_text() == 'cli_auth_credentials_store = "file"\n':
                        marker.unlink()
                    plan.fresh_home.rmdir()
                except OSError:
                    pass
            raise

    return with_registry(plan.registry_before, plan.registry_after, write)
