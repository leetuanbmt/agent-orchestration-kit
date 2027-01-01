"""Host-control write protection is enforced by AOK, not by a foreign IDE."""

from __future__ import annotations

import json

import pytest

from bridge.config import BridgeConfig, DEFAULT_PROTECTED_PATHS
from bridge.lead import branch_review
from bridge.models import State, TransitionError
from bridge.review import diff, snapshot
from bridge.security import guard_matches
from tests.conftest import git, run, spec


@pytest.mark.parametrize("path", [
    ".aok/settings.yaml", "pkg/.AOK/settings.yaml", ".aok/logs/evidence.json",
    "aok.yaml", "pkg/AOK.YAML", ".ai/config.json",
    "AGENTS.md", "pkg/agents.override.md", "pkg/CLAUDE.local.md", "GEMINI.md",
    ".claude/rules/orchestration.md", "pkg/.claude/skills/agent-orchestration/SKILL.md",
    ".codex/config.toml", "pkg/.codex/agents/agent-orchestration.toml",
    ".agents/mcp_config.json", "pkg/.AGENTS/rules/aok.md",
    "pkg/.agents/skills/agent-orchestration/SKILL.md", ".agent/rules/aok.md",
    ".opencode/agents/agent-orchestration.md", "pkg/opencode.jsonc",
    "pkg/.mcp.json", "mcp.json", "plugin.json", ".antigravity-plugin/plugin.json",
    "pkg/.vscode/settings.json", "pkg/.cursor/rules/aok.md",
])
def test_host_controls_are_immutable_default_write_floor(make_bridge, path):
    bridge = make_bridge(protected_paths=["extra/**"])
    assert guard_matches(path, BridgeConfig(protected_paths=[]).protected_paths)
    assert guard_matches(path, bridge.cfg.protected_paths)
    with pytest.raises(ValueError, match="protected or over-broad path"):
        run(bridge.create_task(spec(allowed_paths=[path])))


@pytest.mark.parametrize("path", [
    ".codex/**", ".claude/rules/*.md", "pkg/.agents/skills/**",
    "**/.agents/**", "**/.claude/**", "**/.codex/**",
])
def test_explicit_host_directory_globs_are_refused(make_bridge, path):
    bridge = make_bridge()
    with pytest.raises(ValueError, match="protected or over-broad path"):
        run(bridge.create_task(spec(allowed_paths=[path])))


@pytest.mark.parametrize(("path", "ignored"), [
    ("src/AGENTS.md", False), ("src/.codex/config.toml", True),
])
def test_broad_product_scope_does_not_authorize_nested_controls(make_bridge, repo,
                                                                monkeypatch, path, ignored):
    if ignored:
        (repo / ".gitignore").write_text(f".env\n{path}\n")
        git(repo, "add", ".gitignore")
        git(repo, "commit", "-qm", "ignore local host config")
    bridge = make_bridge(verify_sandbox="none")
    # The provider's fixture deliberately violates its allowed write scope;
    # this tests our deterministic post-run gate even without OS confinement.
    tid = run(bridge.create_task(spec(allowed_paths=["src/**"])))["task_id"]
    monkeypatch.setenv("FAKE_CODEX_WRITE", f"src/app.py=x = 2\n;{path}=SYNTHETIC-CONTROL\n")
    result = run(bridge.execute_task(tid, wait=True))
    assert result["state"] == State.BLOCKED
    assert path in result["failure"]
    attempted = bridge.store.attempts(tid)[-1]
    assert any(f"protected file changed: {path}" in message
               for message in attempted["verification"]["scope_violations"])
    assert not attempted["verification"]["checks"]
    assert (repo / path).exists()  # detected and blocked, not falsely claimed prevented


def test_old_queued_scope_cannot_launch_after_upgrade(make_bridge):
    bridge = make_bridge()
    # Simulate an already-stored task from the previous less restrictive floor.
    bridge.cfg.protected_paths = [".git/**", ".ai/**"]
    tid = run(bridge.create_task(spec(allowed_paths=["AGENTS.md"])))["task_id"]
    bridge.cfg.protected_paths = list(DEFAULT_PROTECTED_PATHS)
    with pytest.raises(ValueError, match="protected or over-broad path"):
        run(bridge.execute_task(tid, wait=True))
    assert bridge.store.get(tid)["state"] == State.READY
    assert not bridge.store.attempts(tid)


def test_old_evidence_cannot_approve_newly_protected_descendant(make_bridge, repo, monkeypatch):
    bridge = make_bridge(verify_sandbox="none")
    bridge.cfg.protected_paths = [".git/**", ".ai/**"]  # fixture-only prior release
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n;src/AGENTS.md=old-policy\n")
    tid = run(bridge.create_task(spec(allowed_paths=["src/**"])))["task_id"]
    assert run(bridge.execute_task(tid, wait=True))["state"] == State.REVIEW
    approved = run(bridge.review_task(tid, "approve", "old release approval"))
    assert approved["state"] == State.APPROVED  # prior floor treated controls as sensitive
    bridge.cfg.protected_paths = list(DEFAULT_PROTECTED_PATHS)
    with pytest.raises(TransitionError, match="prior evidence touches currently protected files"):
        bridge.human_approve(tid)
    assert bridge.store.get(tid)["state"] == State.APPROVED


def test_branch_review_omits_protected_host_content(repo):
    git(repo, "branch", "base")
    path = repo / "src" / "AGENTS.md"
    marker = "SYNTHETIC-ONLY-HOST-CONTROL-CONTENT"
    path.write_text(marker + "\n")
    git(repo, "add", "src/AGENTS.md")
    git(repo, "commit", "-qm", "owner control change")
    packet = branch_review(repo, "base", "HEAD", [])
    assert packet["status"] == "BLOCKED"
    assert packet["patch_redacted_or_omitted"]
    assert any(f["path"] == "src/AGENTS.md" for f in packet["findings"])
    assert marker not in json.dumps(packet)


def test_stable_controls_do_not_block_normal_product_diff(repo):
    path = repo / "src" / "AGENTS.md"
    path.write_text("Existing owner policy\n")
    git(repo, "add", "src/AGENTS.md")
    git(repo, "commit", "-qm", "owner policy")
    before = snapshot(repo, BridgeConfig().protected_paths)
    (repo / "src" / "app.py").write_text("x = 2\n")
    changes = diff(repo, before, BridgeConfig().protected_paths)
    assert changes["files"] == ["src/app.py"]
    assert "src/AGENTS.md" not in changes["patch"]


def test_staged_host_control_bytes_not_in_task_patch(repo):
    path = repo / "src" / "AGENTS.md"
    path.write_text("Old owner policy\n")
    git(repo, "add", "src/AGENTS.md")
    git(repo, "commit", "-qm", "owner policy")
    before = snapshot(repo, BridgeConfig().protected_paths)
    marker = "SYNTHETIC-ONLY-STAGED-HOST-CONTROL"
    path.write_text(marker + "\n")
    git(repo, "add", "src/AGENTS.md")
    (repo / "src" / "app.py").write_text("x = 2\n")
    changes = diff(repo, before, BridgeConfig().protected_paths)
    assert "src/AGENTS.md" in changes["files"] and "src/AGENTS.md" in changes["index_changed"]
    assert "src/AGENTS.md" in changes["patch_omitted_files"]
    assert marker not in changes["patch"]
    assert "x = 2" in changes["patch"]


@pytest.mark.parametrize("safe", [False, True])
def test_symlinked_control_tree_cannot_point_into_product_scope(make_bridge, repo, safe):
    target = repo / (".agents/skills" if safe else "src")
    target.mkdir(parents=True, exist_ok=True)
    control = repo / ".claude" / "skills"
    control.parent.mkdir()
    try:
        control.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("filesystem cannot create directory symlinks")
    git(repo, "add", ".claude/skills")
    git(repo, "commit", "-qm", "host skill alias")
    bridge = make_bridge()
    if safe:
        tid = run(bridge.create_task(spec()))["task_id"]
        assert bridge.store.get(tid)["state"] == State.READY
    else:
        with pytest.raises(ValueError, match="protected control link targets an unprotected or external path"):
            run(bridge.create_task(spec()))


def test_new_control_alias_after_task_creation_prevents_launch(make_bridge, repo, fake_codex):
    bridge = make_bridge()
    tid = run(bridge.create_task(spec()))["task_id"]
    control = repo / ".claude" / "skills"
    control.parent.mkdir()
    try:
        control.symlink_to(repo / "src", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("filesystem cannot create directory symlinks")
    result = run(bridge.execute_task(tid, wait=True))
    assert result["state"] == State.PAUSED
    row = bridge.store.get(tid)
    assert "protected control link targets an unprotected" in row["failure"]
    assert row["attempts"] == 0
    assert bridge.store.attempts(tid)[-1]["outcome"] == "evidence_error"
    # Resuming without fixing the underlying conflict is refused at the same gate.
    resumed = run(bridge.resume_task(tid, wait=True))
    assert resumed["state"] == State.PAUSED
    assert bridge.store.get(tid)["attempts"] == 0
    assert bridge.store.attempts(tid)[-1]["outcome"] == "evidence_error"
    assert not (fake_codex / "log.jsonl").exists()
