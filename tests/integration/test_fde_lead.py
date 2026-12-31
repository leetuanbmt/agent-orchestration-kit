"""Local FDE/lead workflows: real Git commit evidence and accountable handoff."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from bridge.lead import branch_review
from bridge.models import State
from bridge.review import EvidenceError
from bridge.service import Bridge
from tests.conftest import git, run, spec


def commit(repo: Path, path: str, text: str, msg: str) -> str:
    file = repo / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8", newline="\n")
    git(repo, "add", "-f", path)
    git(repo, "commit", "-qm", msg)
    return subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()


def digest_tree(repo: Path) -> dict[str, str]:
    return {str(p.relative_to(repo)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in repo.rglob("*") if p.is_file() and not p.is_symlink()}


def test_stacked_branch_review_exact_range_and_no_mutation(repo):
    git(repo, "branch", "original-base")
    base = commit(repo, "src/base_only.py", "base = 1\n", "stack parent")
    git(repo, "branch", "stack-parent")
    head = commit(repo, "src/app.py", "x = 2\n", "member change")
    (repo / "src" / "app.py").write_text("x = 999\n")  # dirty local work not part of committed review
    before = digest_tree(repo)
    packet = branch_review(repo, "stack-parent", "HEAD", [".env"])
    assert packet["status"] == "READY_FOR_REVIEW", packet["findings"]
    assert (packet["base"], packet["head"]) == (base, head)
    assert [f["path"] for f in packet["files"]] == ["src/app.py"]
    assert "+x = 2" in packet["patch"] and "999" not in packet["patch"]
    assert "base_only" not in packet["patch"] and packet["diff_check_exit_code"] == 0
    assert digest_tree(repo) == before
    assert branch_review(repo, "stack-parent", "HEAD", [".env"], expected_digest=packet["digest"])["digest"] == packet["digest"]
    commit(repo, "src/app.py", "x = 3\n", "member updates")
    with pytest.raises(EvidenceError, match="evidence changed"):
        branch_review(repo, "stack-parent", "HEAD", [".env"], expected_digest=packet["digest"])


def test_branch_review_planted_whitespace_and_protected_change(repo):
    git(repo, "branch", "base")
    commit(repo, "src/app.py", "x = 2  \n", "whitespace")
    synthetic = "SYNTHETIC_PROTECTED_VALUE_NOT_FOR_PATCH"
    commit(repo, ".env", synthetic + "\n", "protected change")
    packet = branch_review(repo, "base", "HEAD", [".env"])
    assert packet["status"] == "BLOCKED" and packet["patch_redacted_or_omitted"]
    assert synthetic not in json.dumps(packet)
    assert any(f["path"] == ".env" and f["severity"] == "high" for f in packet["findings"])
    assert any(f["path"] == "src/app.py" and f["line"] == 1 for f in packet["findings"])


def test_branch_review_preserves_repository_crlf_whitespace_policy(repo):
    # Windows Path.write_text translates newlines unless requested otherwise.
    # Deliberately commit identical CRLF bytes on every OS. Git's whitespace
    # policy, not the observer platform, decides whether CR-at-EOL is accepted.
    git(repo, "config", "core.autocrlf", "false")
    git(repo, "config", "core.whitespace", "blank-at-eol,blank-at-eof,space-before-tab")
    git(repo, "branch", "crlf-base")
    (repo / "src" / "app.py").write_bytes(b"x = 2\r\n")
    git(repo, "commit", "-qam", "CRLF edit")
    packet = branch_review(repo, "crlf-base", "HEAD", [])
    assert packet["status"] == "BLOCKED"
    assert any("trailing whitespace" in f["message"] for f in packet["findings"])
    git(repo, "config", "core.whitespace", "blank-at-eol,blank-at-eof,space-before-tab,cr-at-eol")
    accepted = branch_review(repo, "crlf-base", "HEAD", [])
    assert accepted["status"] == "READY_FOR_REVIEW", accepted["findings"]
    assert packet["digest"] != accepted["digest"]  # changed check evidence cannot replay


def test_branch_review_no_changes_invalid_and_divergence(repo):
    assert branch_review(repo, "HEAD", "HEAD", [])["status"] == "NO_CHANGES"
    with pytest.raises(ValueError):
        branch_review(repo, "--help", "HEAD", [])
    git(repo, "branch", "other")
    commit(repo, "src/app.py", "x = 2\n", "first")
    git(repo, "branch", "first")
    git(repo, "checkout", "other")
    commit(repo, "src/app.py", "x = 3\n", "second")
    with pytest.raises(EvidenceError, match="not an ancestor"):
        branch_review(repo, "first", "HEAD", [])


@pytest.mark.parametrize("kind", ["incident", "release_readiness", "review"])
def test_high_risk_intents_preserve_business_contract_and_scope(make_bridge, kind):
    b = make_bridge()
    task = run(b.create_task(spec(kind=kind, verification_commands=[])))
    row = b.store.get(task["task_id"])
    assert row["spec"]["risk_level"] == "high" and row["needs_human"]
    if kind in {"review", "incident", "release_readiness"}:
        assert row["spec"]["sandbox"] == "read-only"
        with pytest.raises(ValueError, match="read-only"):
            run(b.create_task(spec(kind=kind, sandbox="workspace-write")))
    with pytest.raises(ValueError, match="source-backed"):
        run(b.create_task(spec(kind="change_request")))


def test_context_risk_floor_and_routine_bug_compatibility(make_bridge):
    b = make_bridge()
    material = run(b.create_task(spec(kind="bug", objective="Adjust behavior",
                                      context="production identity migration", scope="financial reporting")))
    assert b.store.get(material["task_id"])["spec"]["risk_level"] == "high"
    routine = run(b.create_task(spec(kind="bug", objective="Fix typo", context="", scope="")))
    assert b.store.get(routine["task_id"])["spec"]["risk_level"] == "low"


def test_readonly_assessment_rejects_mutating_provider(make_bridge, repo, monkeypatch):
    # This deliberate fixture bypasses the fake CLI's read-only behavior, to
    # exercise the independent scope gate even if a provider misbehaves.
    monkeypatch.setenv("FAKE_CODEX_SCENARIO", "outside")
    monkeypatch.setenv("FAKE_CODEX_OUTSIDE", str(repo / "src/app.py"))
    b = make_bridge()
    task = run(b.create_task(spec(kind="review", verification_commands=[])))["task_id"]
    result = run(b.execute_task(task, wait=True))
    assert result["state"] in (State.REWORK, State.BLOCKED)
    last = run(b.task_result(task))["attempts"][-1]
    assert any("read-only assessment changed file" in v for v in last["verification"]["scope_violations"])
    assert not last["verification"]["passed"]


def test_local_member_handoff_does_not_change_contract_or_provider(make_bridge):
    b = make_bridge()
    tid = run(b.create_task(spec()))["task_id"]
    before = b.store.get(tid)
    a = b.assign_member(tid, "BA Nguyen", "clarify acceptance")
    second = b.assign_member(tid, "QC Tran", "verify error handling")
    assert a["member"] == "BA Nguyen" and second["member"] == "QC Tran"
    after = b.store.get(tid)
    assert all(after[k] == before[k] for k in ("spec", "spec_hash", "agent", "account", "state", "needs_human"))
    packet = run(b.task_result(tid))
    assert packet["member"] == "QC Tran"
    assert [(e["from"], e["to"]) for e in packet["handoffs"]] == [(None, "BA Nguyen"), ("BA Nguyen", "QC Tran")]
    assert all(e["actor"] == "human" and e["identity"] == "local_label_not_authenticated" for e in packet["handoffs"])
    assert b.assign_member(tid, None, "unassigned")["member"] is None
    with pytest.raises(ValueError, match="printable"):
        b.assign_member(tid, "BA\nadmin", "bad label")


def test_real_cli_branch_review_and_noninteractive_assignment_denied(repo):
    git(repo, "branch", "review-base")
    commit(repo, "src/app.py", "x = 2\n", "review change")
    kit = Path(__file__).resolve().parents[2]
    env = {**os.environ, "PYTHONPATH": str(kit)}
    out = subprocess.run([sys.executable, "-m", "bridge", "branch-review", "--base", "review-base", "--head", "HEAD"],
                         cwd=repo, env=env, capture_output=True, text=True, timeout=20, check=True)
    assert json.loads(out.stdout)["status"] == "READY_FOR_REVIEW"
    b = Bridge(repo)
    tid = run(b.create_task(spec()))["task_id"]
    refused = subprocess.run([sys.executable, "-m", "bridge", "assign-member", tid, "--member", "Dev",
                              "--reason", "fixture"], cwd=repo, env=env, input="", capture_output=True,
                             text=True, timeout=20)
    assert refused.returncode == 2 and "interactive terminal" in refused.stderr
    assert b.store.get(tid).get("member") is None
    commit(repo, "src/app.py", "x = 3  \n", "planted whitespace")
    blocked = subprocess.run([sys.executable, "-m", "bridge", "branch-review",
                              "--base", "review-base", "--head", "HEAD"],
                             cwd=repo, env=env, capture_output=True, text=True, timeout=20)
    assert blocked.returncode == 1 and json.loads(blocked.stdout)["status"] == "BLOCKED"



def test_branch_review_redacts_credential_shaped_content(repo):
    git(repo, "branch", "base")
    marker = "sk-proj-1234567890abcdefghijklmnopqrstuv"
    commit(repo, "src/app.py", f'x = "{marker}"\n', "synthetic credential-shaped fixture")
    packet = branch_review(repo, "base", "HEAD", [])
    assert packet["status"] == "BLOCKED" and packet["patch_redacted_or_omitted"]
    assert marker not in json.dumps(packet) and "[REDACTED]" in packet["patch"]


def test_branch_review_output_limit_fails_closed(repo, monkeypatch):
    from bridge import lead
    git(repo, "branch", "base")
    commit(repo, "src/app.py", "x = '" + "a" * 5000 + "'\n", "large fixture")
    monkeypatch.setattr(lead, "MAX_OUTPUT", 1024)
    with pytest.raises(EvidenceError, match="output exceeded"):
        branch_review(repo, "base", "HEAD", [])


@pytest.mark.skipif(os.name != "posix", reason="interactive PTY used by this fixture")
def test_human_cli_assign_member_requires_typed_confirmation(repo):
    import pty
    import select
    import time
    b = Bridge(repo)
    tid = run(b.create_task(spec()))["task_id"]
    kit = Path(__file__).resolve().parents[2]
    master, slave = pty.openpty()
    proc = subprocess.Popen([sys.executable, "-m", "bridge", "assign-member", tid,
                             "--member", "QA Linh", "--reason", "Independent verification"],
                            cwd=repo, env={**os.environ, "PYTHONPATH": str(kit)},
                            stdin=slave, stdout=slave, stderr=slave)
    os.close(slave)
    try:
        transcript = b""
        deadline = time.monotonic() + 10
        while b"Type the task id to confirm" not in transcript and time.monotonic() < deadline:
            if select.select([master], [], [], 0.2)[0]:
                transcript += os.read(master, 4096)
        assert b"Type the task id to confirm" in transcript
        os.write(master, (tid + "\n").encode())
        assert proc.wait(timeout=10) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        os.close(master)
    assert b.store.get(tid)["member"] == "QA Linh"
    assert b.store.handoffs(tid)[-1]["reason"] == "Independent verification"


@pytest.mark.parametrize("extra", [
    {"context": "authorization is affected"},
    {"scope": "customer privacy"},
    {"acceptance_criteria": ["Credential rotation is safe"]},
    {"allowed_paths": ["src/production_config.py"]},
])
def test_each_material_impact_field_independently_requires_human(make_bridge, extra):
    b = make_bridge()
    task = run(b.create_task(spec(kind="bug", objective="Adjust behavior", **extra)))
    stored = b.store.get(task["task_id"])
    assert stored["spec"]["risk_level"] == "high" and stored["needs_human"]


def test_handoff_preserves_existing_verification_and_review_evidence(make_bridge, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n")
    b = make_bridge()
    tid = run(b.create_task(spec(verification_commands=[])))["task_id"]
    assert run(b.execute_task(tid, wait=True))["state"] == State.REVIEW
    assert run(b.review_task(tid, "approve", "Read-only evidence reviewed"))["state"] == State.APPROVED
    before = run(b.task_result(tid))
    b.assign_member(tid, "Lead", "Human approval pending")
    after = run(b.task_result(tid))
    assert all(after[key] == before[key] for key in ("spec", "attempts", "reviews", "state", "agent", "account"))
    assert after["handoffs"][-1]["to"] == "Lead"


@pytest.mark.skipif(os.name != "posix", reason="executable trust and loader env fixture")
def test_branch_review_ignores_checkout_git_and_scrubs_loader_env(repo, monkeypatch, tmp_path, request):
    import shutil
    import tempfile
    real_git = shutil.which("git")
    assert real_git
    git(repo, "branch", "base")
    commit(repo, "src/app.py", "x = 2\n", "review change")
    checkout_bin = repo / "bin"
    checkout_bin.mkdir()
    marker = tmp_path / "checkout-executed"
    malicious = checkout_bin / "git"
    malicious.write_text(f"#!{sys.executable}\nfrom pathlib import Path\nPath({str(marker)!r}).touch()\nraise SystemExit(3)\n")
    malicious.chmod(0o700)
    external = tempfile.TemporaryDirectory(prefix="aok-git-trust-")
    request.addfinalizer(external.cleanup)
    trusted = Path(external.name).resolve()
    wrapper = trusted / "git"
    audit = tmp_path / "probe-env.json"
    keys = ["LD_PRELOAD", "DYLD_INSERT_LIBRARIES", "PYTHONPATH", "OPENAI_API_KEY"]
    wrapper.write_text(f"#!{sys.executable}\nimport os,json,sys\nfrom pathlib import Path\n"
                       f"Path({str(audit)!r}).write_text(json.dumps({{k: k in os.environ for k in {keys!r}}}))\n"
                       f"os.execv({real_git!r}, [{real_git!r}, *sys.argv[1:]])\n")
    wrapper.chmod(0o700)
    monkeypatch.setenv("PATH", os.pathsep.join([str(checkout_bin), str(trusted), os.environ["PATH"]]))
    for key in keys:
        monkeypatch.setenv(key, "/synthetic-not-a-real-library-or-secret")
    packet = branch_review(repo / "src", "base", "HEAD", [])
    assert packet["status"] == "READY_FOR_REVIEW"
    assert not marker.exists()
    assert json.loads(audit.read_text()) == {key: False for key in keys}
    # CLI's initial project discovery must not invoke checkout-controlled Git either.
    from bridge.cli import main
    monkeypatch.chdir(repo / "src")
    main(["branch-review", "--base", "base", "--head", "HEAD"])
    assert not marker.exists() and json.loads(audit.read_text()) == {key: False for key in keys}


def test_branch_review_default_protected_paths_cannot_be_removed(repo):
    git(repo, "branch", "base")
    secret = "SYNTHETIC_DONT_INCLUDE_PROTECTED_FILE_BYTES"
    commit(repo, ".env", secret + "\n", "protected change")
    packet = branch_review(repo, "base", "HEAD", [])
    assert packet["status"] == "BLOCKED" and packet["patch_redacted_or_omitted"]
    assert secret not in json.dumps(packet)


def test_explicit_readonly_provider_can_assess_not_implement(make_orch, fake_others, repo):
    from tests.integration.test_other_agents import CONFIG_F
    b = make_orch(CONFIG_F)
    with pytest.raises(ValueError, match="requiring write"):
        run(b.create_task(spec(kind="bug", agent="agy")))
    tid = run(b.create_task(spec(kind="release_readiness", agent="agy", verification_commands=[])))["task_id"]
    result = run(b.execute_task(tid, wait=True))
    assert result["state"] == State.REVIEW and result["agent"] == "agy"
    assert (repo / "src" / "app.py").read_text() == "x = 1\n"
    assert result["needs_human_approval"]
    task = run(b.create_task(spec(kind="incident", objective="Read-only incident assessment",
                                  agent="codex", verification_commands=[])))["task_id"]
    assert b.reassign_account(task, "agy")["agent"] == "agy"
    assert run(b.execute_task(task, wait=True))["state"] == State.REVIEW
    ordinary = run(b.create_task(spec(kind="bug", objective="Bounded fix", agent="codex")))["task_id"]
    with pytest.raises(ValueError, match="requiring write"):
        b.reassign_account(ordinary, "agy")
