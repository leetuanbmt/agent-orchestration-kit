"""Shared fixtures: a throwaway git repo and the fake `codex`/`claude` binaries first on PATH."""

from __future__ import annotations

import asyncio
import os
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

from bridge import accounts, progress, security
from bridge.config import BridgeConfig
from bridge.executor import AGENT_ENV
from bridge.orchestrator import parse
from bridge.service import Bridge

FAKES = Path(__file__).parent / "fakes"


@pytest.fixture(autouse=True)
def isolated_home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    if os.name == "nt":
        monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("AGENT_BRIDGE_HOME", raising=False)
    # The suite may itself run inside an agent the bridge started.
    monkeypatch.delenv(AGENT_ENV, raising=False)
    # The dashboard caches git topology for seconds; every test starts from a fresh repo layout.
    monkeypatch.setattr(progress, "_TOPOLOGY", {})
    # Captured token variables and remembered secret values are per process: per test here.
    monkeypatch.setattr(accounts, "_ENV_SECRETS", {})
    monkeypatch.setattr(security, "_LOADED_SECRETS", set())


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), "-c", "user.email=t@t", "-c", "user.name=t", *args],
                   check=True, capture_output=True)


def write_runtime_settings(root: Path, **values: object) -> Path:
    """Write modern fixture settings, preserving other namespaces and runtime values."""
    path = root / ".aok" / "settings.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    settings = yaml.safe_load(path.read_text()) if path.exists() else {"version": 1}
    settings["runtime"] = {**settings.get("runtime", {}), **values}
    path.write_text(yaml.safe_dump(settings, sort_keys=False))
    return path


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / "src").mkdir(parents=True)
    (root / "src" / "app.py").write_text("x = 1\n")
    (root / ".gitignore").write_text(".env\n")
    (root / ".env").write_text("SECRET_TOKEN=abc\n")
    git(root, "init", "-q")
    # No background gc/maintenance after commits: it races tests that copy the repo
    # (a vanished .git/objects/maintenance.lock failed copytree on CI).
    git(root, "config", "gc.auto", "0")
    if os.name == "nt":
        git(root, "config", "core.autocrlf", "false")
    git(root, "config", "maintenance.auto", "false")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "init")
    return root.resolve()


@pytest.fixture
def fake_codex(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    exe = FAKES / "codex"
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    state = tmp_path / "fake_state"
    monkeypatch.setenv("PATH", f"{FAKES}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_CODEX_DIR", str(state))
    monkeypatch.setenv("FAKE_CODEX_SCENARIO", "ok")
    return state


@pytest.fixture
def fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_codex: Path) -> Path:
    exe = FAKES / "claude"
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    state = tmp_path / "fake_claude"
    monkeypatch.setenv("FAKE_CLAUDE_DIR", str(state))
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "ok")
    return state


@pytest.fixture
def fake_others(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_codex: Path) -> Path:
    """Fake opencode and agy (on PATH through fake_codex); agy is logged in under $HOME."""
    for name in ("opencode", "agy"):
        exe = FAKES / name
        exe.chmod(exe.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    state = tmp_path / "fake_others"
    monkeypatch.setenv("FAKE_OPENCODE_DIR", str(state / "opencode"))
    monkeypatch.setenv("FAKE_AGY_DIR", str(state / "agy"))
    token = Path(os.environ["HOME"]) / ".gemini/antigravity-cli/antigravity-oauth-token"
    token.parent.mkdir(parents=True, exist_ok=True)
    token.write_text("fake")
    return state


@pytest.fixture
def make_bridge(repo: Path, fake_codex: Path):
    def make(**cfg: object) -> Bridge:
        return Bridge(repo, BridgeConfig(**{"retry_backoff_s": 0, "lock_dir": str(fake_codex / "locks"), **cfg}))  # type: ignore[arg-type]
    return make


@pytest.fixture
def make_orch(repo: Path, fake_codex: Path, fake_claude: Path, fake_others: Path):
    """Bridge driven by an orchestrator.yaml text; `{home}` expands to a per-test directory."""
    homes = fake_codex.parent / "homes"

    def make(text: str, **cfg: object) -> Bridge:
        orch = parse(text.replace("{home}", str(homes)))
        for profile in orch.accounts.values():
            if profile.home:
                Path(profile.home).mkdir(parents=True, exist_ok=True)
                marker = {"openai": "auth.json", "anthropic": ".credentials.json",
                          "google": ".gemini/antigravity-cli/antigravity-oauth-token"}
                path = Path(profile.home) / marker[profile.provider]
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
        return Bridge(repo, BridgeConfig(**{"retry_backoff_s": 0,  # type: ignore[arg-type]
                                            "lock_dir": str(fake_codex / "locks"), **cfg}), orch)
    return make


def run(coro):  # noqa: ANN001, ANN201 - tiny sync shim; no pytest-asyncio dependency
    return asyncio.run(coro)


def spec(**over: object) -> dict:
    base = {
        "objective": "Set x to 2 in src/app.py",
        "allowed_paths": ["src/**"],
        "acceptance_criteria": ["src/app.py contains x = 2"],
        "verification_commands": [
            "python3 -c \"import pathlib,sys; "
            "sys.exit(0 if 'x = 2' in pathlib.Path('src/app.py').read_text() else 1)\""
        ],
    }
    return {**base, **over}
