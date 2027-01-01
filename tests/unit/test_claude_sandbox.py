"""Claude Bash confinement settings and owner hook merging."""

import json
from pathlib import Path

import pytest

from bridge.accounts import Account
from bridge.config import BridgeConfig
from bridge.executor import ClaudeAdapter, RunRequest
from bridge.review import verification_read_denies


# @pt.id KIT-SANDBOX-CLAUDE-001
# @pt.item Bash sandbox settings and merged hooks
# @pt.condition Bash enabled with or without owner hooks and multiple account homes
# @pt.expected One settings file enforces confinement, all read denies and security rules
# @pt.target ClaudeAdapter.build
# @pt.method unit
# @pt.legacy Bash had no OS confinement
@pytest.mark.parametrize("hooks", [False, True])
def test_bash_settings(tmp_path, hooks):
    root = tmp_path / "project"
    root.mkdir()
    run_tmp = tmp_path / "run"
    run_tmp.mkdir()
    homes = [tmp_path / "account-one", tmp_path / "account-two"]
    hook_data = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "true"}]}]}}
    hook_file = tmp_path / "hooks.json"
    hook_file.write_text(json.dumps(hook_data))
    req = RunRequest("task", Account("claude", homes[0], "anthropic"), "read-only", 60,
                     allow_bash=True, read_deny=homes,
                     hook_settings=str(hook_file) if hooks else None)
    argv = ClaudeAdapter(BridgeConfig(), root).build(req, run_tmp)
    assert argv.count("--settings") == 1
    generated = Path(argv[argv.index("--settings") + 1])
    assert generated.parent == run_tmp
    settings = json.loads(generated.read_text())
    sandbox = settings.pop("sandbox")
    denies = sandbox.pop("filesystem")
    assert sandbox == {
        "enabled": True, "allowUnsandboxedCommands": False,
        "autoAllowBashIfSandboxed": True, "failIfUnavailable": True,
        "network": {"allowedDomains": []},
    }
    expected = verification_read_denies(root, homes) + [
        str(Path.home() / p) for p in (".codex", ".claude", ".codex-accounts",
                                      ".claude-accounts", ".gemini", ".agent-bridge/homes")]
    assert set(denies["denyRead"]) == set(expected)
    assert settings == (hook_data if hooks else {})
    denied = argv[argv.index("--disallowedTools") + 1].split(",")
    assert "Bash(security:*)" in denied
    assert "Bash(/usr/bin/security:*)" in denied


# @pt.id KIT-SANDBOX-CLAUDE-002
# @pt.item Runs without Bash preserve settings argv
# @pt.condition Bash disabled with or without an owner hook settings path
# @pt.expected No generated files or security rules; original hook path passed unchanged
# @pt.target ClaudeAdapter.build
# @pt.method unit
# @pt.legacy Read/Edit tool permission rules remain unchanged
@pytest.mark.parametrize("hooks", [None, "/owner/hooks.json"])
def test_without_bash(tmp_path, hooks):
    req = RunRequest("task", Account("claude", None, "anthropic"), "read-only", 60,
                     hook_settings=hooks)
    argv = ClaudeAdapter(BridgeConfig(), tmp_path).build(req, tmp_path)
    prefix = ["claude", "-p", "--output-format", "stream-json", "--verbose",
              "--strict-mcp-config", "--setting-sources", ""]
    if hooks:
        prefix += ["--settings", hooks]
    prefix += ["--permission-mode", "dontAsk", "--allowedTools", "Read,Glob,Grep",
               "--json-schema", json.dumps(req.schema), "--disallowedTools"]
    assert argv[:-1] == prefix
    assert "Bash(" not in argv[-1]
    assert not list(tmp_path.iterdir())


# @pt.id KIT-SANDBOX-CLAUDE-003
# @pt.item Invalid owner hook settings fail closed
# @pt.condition Hook settings disappear or contain invalid JSON or non-object data
# @pt.expected Clear claude_hook_settings error and no sandbox settings file
# @pt.target ClaudeAdapter.build
# @pt.method unit
# @pt.legacy Owner hook settings validation remains enforced
@pytest.mark.parametrize("content", [None, "{", "[]", "{}", '{"hooks": []}'])
def test_invalid_hooks(tmp_path, content):
    root = tmp_path / "project"
    root.mkdir()
    hook_file = tmp_path / "hooks.json"
    if content is not None:
        hook_file.write_text(content)
    req = RunRequest("task", Account("claude", None, "anthropic"), "read-only", 60,
                     allow_bash=True, hook_settings=str(hook_file))
    with pytest.raises(ValueError, match="claude_hook_settings"):
        ClaudeAdapter(BridgeConfig(), root).build(req, root)
    assert not list(root.iterdir())


# @pt.id KIT-SEC-CLAUDE-EDIT-PATH
# @pt.item Canonical Claude path permission rules
# @pt.condition Scoped write paths overlap protected paths in a scripted protocol fixture
# @pt.expected Only valid Edit rules; allowed writes land and protected/stray edits refused
# @pt.target bridge.executor.ClaudeAdapter.build
# @pt.method unit
# @pt.legacy none
def test_canonical_edit_rule_covers_write_with_protected_paths(tmp_path):
    """Scripted Claude fixture models native Write consulting Edit(path) only."""
    import os
    import subprocess

    root = tmp_path / "project"
    root.mkdir()
    (root / "src").mkdir()
    (root / ".aok").mkdir()
    (root / ".aok/settings.yaml").write_text("version: 1\n")
    (root / ".env").write_text("FIXTURE=original\n")
    state = tmp_path / "fake"
    adapter = ClaudeAdapter(BridgeConfig(
        claude_bin=str(Path(__file__).resolve().parents[1] / "fakes/claude")), root)
    req = RunRequest("task", Account("claude", None, "anthropic"), "workspace-write", 60,
                     write_paths=["src/**", ".aok/**", ".env"],
                     deny_paths=[".aok/**", ".env"])
    argv = adapter.build(req, tmp_path)
    allow = argv[argv.index("--allowedTools") + 1].split(",")
    deny = argv[argv.index("--disallowedTools") + 1].split(",")
    prefix = f"/{root.resolve()}"
    assert allow == ["Read", "Glob", "Grep", f"Edit({prefix}/src/**)",
                     f"Edit({prefix}/.aok/**)", f"Edit({prefix}/.env)"]
    assert {f"Edit({prefix}/.aok/**)", f"Edit({prefix}/.env)",
            f"Read({prefix}/.env)"}.issubset(deny)
    assert not any(rule.startswith("Write(") for rule in allow + deny)
    env = dict(os.environ, FAKE_CLAUDE_DIR=str(state),
               FAKE_CLAUDE_WRITE="src/new.py=ok;.aok/settings.yaml=bad;.env=bad;outside.txt=bad")
    env.pop("CLAUDE_CONFIG_DIR", None)
    subprocess.run(argv, cwd=root, input="task", text=True, env=env,
                   capture_output=True, check=True)
    assert (root / "src/new.py").read_text() == "ok"
    assert (root / ".aok/settings.yaml").read_text() == "version: 1\n"
    assert (root / ".env").read_text() == "FIXTURE=original\n"
    assert not (root / "outside.txt").exists()
    assert json.loads((state / "denials.jsonl").read_text()) == [
        ".aok/settings.yaml", ".env", "outside.txt"]
