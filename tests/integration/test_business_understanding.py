"""Gate tests with separate owner-approved oracle and reviewed synthetic assessment."""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys

import pytest

from bridge.business import business_subject_sha256
from bridge.config import BridgeConfig
from bridge.executor import PLAN_SCHEMA
from bridge.models import State, TaskSpec
from bridge.orchestrator import parse
from bridge.service import Bridge
from tests.business_fixture import authored_business_spec, pin
from tests.conftest import run, spec, write_runtime_settings


@pytest.fixture
def case(repo):
    return authored_business_spec(repo, spec(kind="feature"))


def repin(repo, task, approved, field, payload):
    ref = pin(repo, f"{field}.json", payload)
    task["business"]["understanding"][field] = ref
    approved[ref["source"]] = {"sha256": ref["content_sha256"], "authority": ref["authority"]}
    return ref


def test_valid_proof_is_bound_to_actual_runtime_task(case, make_bridge, repo, fake_codex, monkeypatch):
    task, approved, _, _ = case
    b = make_bridge(business_sources=approved, verify_sandbox="none")
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n")
    tid = run(b.create_task(task))["task_id"]
    assert run(b.execute_task(tid, wait=True))["state"] == State.REVIEW
    result = run(b.task_result(tid))
    assert result["attempts"][-1]["verification"]["passed"]
    assert (repo / "src/app.py").read_text() == "x = 2\n"
    log = json.loads((fake_codex / "log.jsonl").read_text().splitlines()[0])
    assert "owner-approved evidence references" in log["prompt"]
    assert "Do not change or re-author" in log["prompt"]
    assert all(f"- {source}" in log["prompt"] for source in approved)
    assert run(b.review_task(tid, "approve", "Fixture independent review"))["state"] == State.DONE


@pytest.mark.parametrize(("mutation", "message"), [
    ("wrong_answer", "challenge mismatch"),
    ("missing_answer", "exactly one answer"),
    ("duplicate_answer", "exactly one answer"),
    ("unknown_source", "analysis must reference"),
    ("missing_exception_analysis", "analysis must cover"),
    ("self_review", "independent"),
    ("same_as_author", "independent"),
    ("open_question", "unresolved questions"),
    ("wrong_subject", "subject changed"),
    ("wrong_challenge", "different challenge snapshot"),
    ("extra_field", "malformed business"),
    ("invalid_type", "malformed business"),
])
def test_owner_pin_alone_never_accepts_defective_response(case, make_bridge, repo, fake_codex,
                                                        mutation, message):
    task, approved, challenge, response = case
    if mutation == "wrong_answer":
        response["answers"][0]["observed"] = "Accept cap 3"
    elif mutation == "missing_answer":
        response["answers"].pop()
    elif mutation == "duplicate_answer":
        response["answers"].append(response["answers"][0])
    elif mutation == "unknown_source":
        response["analysis"][0]["source"] = "made-up.md"
    elif mutation == "missing_exception_analysis":
        response["analysis"] = [item for item in response["analysis"] if item["category"] != "exception"]
    elif mutation == "self_review":
        response["reviewer"] = response["analyst"]
    elif mutation == "same_as_author":
        response["analyst"] = challenge["author"]
    elif mutation == "open_question":
        response["open_questions"] = ["Who owns the cap?"]
    elif mutation == "wrong_subject":
        response["subject_sha256"] = "0" * 64
    elif mutation == "wrong_challenge":
        response["challenge_sha256"] = "0" * 64
    elif mutation == "extra_field":
        response["invented_pass"] = True
    elif mutation == "invalid_type":
        response["answers"][0]["observed"] = 2
    repin(repo, task, approved, "response", response)
    b = make_bridge(business_sources=approved)
    # A too-short valid response is also refused at schema validation, before any provider.
    with pytest.raises(ValueError, match=message + "|malformed business"):
        run(b.create_task(task))
    assert b.store.count() == 0 and not (fake_codex / "calls").exists()


@pytest.mark.parametrize("mutation", ["missing_category", "criterion_gap", "duplicate_id"])
def test_defective_oracle_rejected_even_if_response_bound(case, make_bridge, repo, mutation):
    task, approved, challenge, response = case
    if mutation == "missing_category":
        challenge["scenarios"][0]["category"] = "negative"
    elif mutation == "criterion_gap":
        challenge["scenarios"][0]["criterion"] = 2
    else:
        challenge["scenarios"][0]["id"] = challenge["scenarios"][1]["id"]
    ref = repin(repo, task, approved, "challenge", challenge)
    response["challenge_sha256"] = ref["content_sha256"]
    repin(repo, task, approved, "response", response)
    with pytest.raises(ValueError, match="challenges require|acceptance criterion|unique challenges"):
        run(make_bridge(business_sources=approved).create_task(task))


def test_unapproved_alias_and_scope_overlap_refused(case, make_bridge, repo):
    task, approved, _, _ = case
    del approved["response.json"]
    with pytest.raises(ValueError, match="not owner-approved"):
        run(make_bridge(business_sources=approved).create_task(task))
    ref = task["business"]["understanding"]["response"]
    approved[ref["source"]] = {"sha256": ref["content_sha256"], "authority": ref["authority"]}
    task["business"]["understanding"]["response"] = task["business"]["understanding"]["challenge"]
    with pytest.raises(ValueError, match="distinct"):
        run(make_bridge(business_sources=approved).create_task(task))
    task["business"]["understanding"]["response"] = ref
    task["allowed_paths"].append("response.json")
    with pytest.raises(ValueError, match="outside the task's allowed write scope"):
        run(make_bridge(business_sources=approved).create_task(task))


@pytest.mark.skipif(os.name == "nt", reason="Windows observer / symlink privileges")
def test_symlinked_evidence_parent_rejected(case, make_bridge, repo):
    task, approved, _, _ = case
    directory = repo / "real"
    directory.mkdir()
    (repo / "response.json").rename(directory / "response.json")
    (repo / "alias").symlink_to(directory, target_is_directory=True)
    ref = task["business"]["understanding"]["response"]
    ref["source"] = "alias/response.json"
    approved[ref["source"]] = approved.pop("response.json")
    with pytest.raises(ValueError, match="source unavailable"):
        run(make_bridge(business_sources=approved).create_task(task))


def test_legacy_queued_business_task_cannot_execute_or_be_resubmitted(case, make_bridge, fake_codex):
    task, approved, _, _ = case
    task["business"].pop("understanding")
    b = make_bridge(business_sources=approved)
    with pytest.raises(ValueError, match="legacy contract"):
        run(b.create_task(task))
    # Simulate an old stored task, using the same store insertion as older code.
    legacy = TaskSpec.model_validate(task)
    row, _ = b.store.create(legacy, "legacy-test", agent="default", account="default")
    with pytest.raises(ValueError, match="legacy contract"):
        run(b.execute_task(row["id"], wait=True))
    assert b.store.get(row["id"])["state"] == State.READY
    assert not (fake_codex / "calls").exists()
    # Read-only discovery can use primary source pins before an approved assessment exists.
    task["kind"] = "review"
    discovery = run(b.create_task(task))
    assert b.store.get(discovery["task_id"])["spec"]["sandbox"] == "read-only"


@pytest.mark.parametrize("stage", ["run", "resume", "approve"])
def test_proof_drift_invalidates_all_boundaries(case, make_bridge, repo, fake_codex, monkeypatch, stage):
    task, approved, _, _ = case
    b = make_bridge(business_sources=approved, verify_sandbox="none")
    tid = run(b.create_task(task))["task_id"]
    if stage in ("resume", "approve"):
        monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n")
        assert run(b.execute_task(tid, wait=True))["state"] == State.REVIEW
        if stage == "resume":
            run(b.review_task(tid, "rework", "Fixture rework"))
    before = (fake_codex / "calls").read_text() if (fake_codex / "calls").exists() else "0"
    (repo / "response.json").write_text("stale or tampered", encoding="utf-8")
    with pytest.raises(ValueError, match="content changed"):
        if stage == "run":
            run(b.execute_task(tid, wait=True))
        elif stage == "resume":
            run(b.resume_task(tid, wait=True))
        else:
            run(b.review_task(tid, "approve", "stale review"))
    after = (fake_codex / "calls").read_text() if (fake_codex / "calls").exists() else "0"
    assert before == after


def test_current_business_source_drift_retains_historical_green(case, make_bridge, repo,
                                                               fake_codex, monkeypatch):
    """A valid link/ID does not make outdated acceptance evidence current."""
    task, approved, _, _ = case
    b = make_bridge(business_sources=approved, verify_sandbox="none")
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n")
    tid = run(b.create_task(task))["task_id"]
    assert run(b.execute_task(tid, wait=True))["state"] == State.REVIEW
    historical = run(b.task_result(tid))
    assert historical["attempts"][-1]["verification"]["passed"]
    stored = historical["spec"]
    # Negative control at the business-source boundary, not the whole-tree approval gate.
    (repo / "unrelated-notes.md").write_text("Unrelated project prose.\n", encoding="utf-8")
    b._validate_business_sources(stored)
    # Change authoritative acceptance text in place; the path and scenario IDs still match.
    decision = repo / "decision.md"
    before = decision.read_text(encoding="utf-8")
    assert "Cap 2 is valid" in before
    decision.write_text(before.replace("Cap 2 is valid", "Cap 2 is no longer valid"),
                        encoding="utf-8")
    prior_calls = (fake_codex / "calls").read_text()
    with pytest.raises(ValueError, match="content changed"):
        run(b.review_task(tid, "approve", "Stale source must not approve"))
    current = run(b.task_result(tid))
    assert current["state"] == State.REVIEW
    assert current["spec"] == stored
    assert current["attempts"][-1]["verification"] == historical["attempts"][-1]["verification"]
    assert (fake_codex / "calls").read_text() == prior_calls


def test_actual_provider_tampering_cannot_reach_review(case, make_bridge, repo, fake_codex, monkeypatch):
    task, approved, _, _ = case
    b = make_bridge(business_sources=approved, verify_sandbox="none")
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n;response.json=changed")
    tid = run(b.create_task(task))["task_id"]
    assert run(b.execute_task(tid, wait=True))["state"] == State.BLOCKED
    attempt = run(b.task_result(tid))["attempts"][-1]
    assert attempt["verification"]["status"] == "BUSINESS_UNDERSTANDING_HOLD"
    assert not attempt["verification"]["passed"] and attempt["verification"]["checks"] == []


def test_revoked_disk_approval_cannot_be_hidden_by_stale_bridge(case, repo, fake_codex):
    task, approved, _, _ = case
    write_runtime_settings(repo, business_sources=approved, verify_sandbox="none")
    b = Bridge(repo)
    tid = run(b.create_task(task))["task_id"]
    del approved["response.json"]
    write_runtime_settings(repo, business_sources=approved, verify_sandbox="none")
    # No reload_config() call: gate must check live owner pins itself.
    with pytest.raises(ValueError, match="not owner-approved"):
        run(b.execute_task(tid, wait=True))
    assert not (fake_codex / "calls").exists()


def test_subject_digest_cli_and_normalized_scope(case, tmp_path):
    task, _, _, _ = case
    task["allowed_paths"] = [" ./src//** "]
    clean = copy.deepcopy(task)
    clean["allowed_paths"] = ["src/**"]
    expected = business_subject_sha256(clean)
    path = tmp_path / "business-spec.json"
    path.write_text(json.dumps(task))
    result = subprocess.run([sys.executable, "-m", "bridge", "business-digest", str(path)],
                            capture_output=True, text=True, check=True)
    assert json.loads(result.stdout) == {"subject_sha256": expected,
                                         "status": "UNAPPROVED_SUBJECT_DIGEST"}
    task["acceptance_criteria"] = ["A different criterion"]
    assert business_subject_sha256(task) != expected
    assert business_subject_sha256(clean | {"risk_level": "high", "agent": "another"}) == expected


def test_planner_declared_intent_cannot_be_downgraded(case, repo, fake_codex, monkeypatch):
    task, approved, _, _ = case
    cfg = BridgeConfig(lock_dir=str(fake_codex / "locks"), retry_backoff_s=0,
                       business_sources=approved)
    orch = parse("""version: 1
accounts: {default: {provider: openai}}
agents: {codex: {adapter: codex-cli, account: default}}
roles: {planner: codex, executor: codex, reviewer: codex}
workflow: {stages: [plan, execute, test, review]}
""")
    b = Bridge(repo, cfg, orch)
    routine = spec(kind="routine", depends_on=[])
    monkeypatch.setenv("FAKE_CODEX_PLAN", json.dumps([routine]))
    wf = run(b.plan("Declared feature", wait=True, kind="feature"))
    assert wf["state"] == "FAILED" and wf["tasks"] == []
    assert "cannot downgrade" in wf["detail"]["error"]
    monkeypatch.setenv("FAKE_CODEX_PLAN", json.dumps([routine, task]))
    wf = run(b.plan("Declared feature", wait=True, kind="feature"))
    assert wf["state"] == "FAILED" and wf["tasks"] == []
    monkeypatch.setenv("FAKE_CODEX_PLAN", json.dumps([task]))
    wf = run(b.plan("Declared feature", wait=True, kind="feature"))
    assert wf["state"] == "READY" and len(wf["tasks"]) == 1
    assert b.store.count() == 1
    business_schema = PLAN_SCHEMA["properties"]["tasks"]["items"]["properties"]["business"]["anyOf"][1]
    assert {"exceptions", "understanding"} <= set(business_schema["required"])
