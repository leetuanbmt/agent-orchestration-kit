"""Actual CLI/MCP/SDK navigation and real AOK verification checks over disposable product fixtures."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import pytest

from bridge.sdk import list_features, plan_feature, recorded_coverage
from bridge.models import State
from tests.conftest import run, spec
from tests.unit.test_artifact_layout import cli_run, configure, snapshot, KIT


def write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


@pytest.fixture
def feature(repo):
    configure(repo, {"verification_map": "docs/verification"})
    directory = repo / "docs/verification"
    directory.mkdir(parents=True)
    (repo / "docs/requirement.md").write_text("AC-1: x must be 2.\n")
    (repo / "qc").mkdir()
    driver = repo / "qc/check.py"
    driver.write_text("from pathlib import Path\nassert Path('src/app.py').read_text().strip() == 'x = 2'\n")
    write(directory / "index.json", {"version": 1, "features": [
        {"id": "cap", "title": "Actual cap"},
        {"id": "other", "title": "Other feature, not loaded"},
    ]})
    data = {"version": 1, "id": "cap", "sources": [{"id": "AC-1", "path": "docs/requirement.md"}],
            "preconditions": ["Disposable fixture"], "cases": [
        {"id": "cap-check", "kind": "normal", "surface": "CLI", "requirements": ["AC-1"],
         "entry": "Read actual product", "steps": ["Inspect local result"],
         "expected": "x equals 2", "evidence": ["assertion and exit"], "driver": "qc/check.py",
         "command": "python3 qc/check.py"},
        {"id": "missing-native", "kind": "alternative", "surface": "Native GUI",
         "requirements": ["AC-1"], "entry": "Open native client", "steps": ["Inspect native cap"],
         "expected": "x equals 2", "evidence": ["actual native observation"],
         "blocked_reason": "Native client unavailable"},
    ]}
    write(directory / "cap.json", data)
    # Invalid unrelated feature; scoped plan must not load it.
    (directory / "other.json").write_text("invalid")
    return directory, data


def test_repository_feature_map_resolves_current_sources_and_drivers():
    # Every published project-local feature must read the current tracked
    # sources and actual driver paths, even after a platform/source migration.
    # Planning is deliberately read-only; no driver is executed or marked PASS.
    listed = list_features(KIT)
    assert listed["status"] == "INDEX_ONLY"
    for feature in listed["features"]:
        plan = plan_feature(KIT, feature["id"])
        assert plan["status"] == "PLAN_ONLY"
        assert plan["cases"] and plan["source_sha256"]
        assert all(case["status"] in {"NOT_RUN", "BLOCKED"} for case in plan["cases"])


def test_scoped_index_and_actual_cli_mcp_sdk_are_read_only(repo, feature):
    before = snapshot(repo)
    listed = list_features(repo)
    assert listed["status"] == "INDEX_ONLY" and len(listed["features"]) == 2
    plan = plan_feature(repo, "cap")
    assert plan["status"] == "PLAN_ONLY"
    assert [c["status"] for c in plan["cases"]] == ["NOT_RUN", "BLOCKED"]
    assert plan["verification_commands"] == ["python3 qc/check.py"]
    assert cli_run(repo, "verification", "list", "--json").returncode == 0
    result = cli_run(repo, "verification", "plan", "cap", "--json")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == plan
    assert cli_run(repo, "verification", "plan", "other").returncode != 0

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def mcp():
        params = StdioServerParameters(command=os.sys.executable, args=["-m", "bridge.server"],
                                      cwd=str(repo), env={**os.environ, "PYTHONPATH": str(KIT),
                                                         "BRIDGE_PROJECT_ROOT": str(repo)})
        async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
            await client.initialize()
            value = await client.call_tool("bridge_verification_map",
                                           {"action": "plan", "feature_id": "cap"})
            assert not value.is_error, value.content
            actual = value.structured_content
            if set(actual) == {"result"}:
                actual = actual["result"]
            assert actual == plan
    asyncio.run(mcp())
    assert snapshot(repo) == before


@pytest.mark.parametrize("bad", ["unknown-source", "missing-driver", "shell", "traversal",
                                 "duplicate-case", "false-status", "missing-command"])
def test_invalid_map_fails_without_running_driver(repo, feature, bad):
    directory, data = feature
    case = data["cases"][0]
    if bad == "unknown-source":
        case["requirements"] = ["invented"]
    elif bad == "missing-driver":
        case["driver"] = "qc/missing.py"
    elif bad == "shell":
        case["command"] += " && true"
    elif bad == "traversal":
        data["sources"][0]["path"] = "../outside.md"
    elif bad == "duplicate-case":
        data["cases"].append(case.copy())
    elif bad == "false-status":
        case["status"] = "PASS"
    else:
        case.pop("command")
    write(directory / "cap.json", data)
    before = snapshot(repo)
    with pytest.raises(ValueError):
        plan_feature(repo, "cap")
    assert snapshot(repo) == before


@pytest.mark.skipif(os.name == "nt", reason="Windows observer/symlink privileges")
def test_symlink_driver_and_feature_refused(repo, feature):
    directory, data = feature
    driver = repo / "qc/check.py"
    driver.rename(repo / "qc/real.py")
    driver.symlink_to(repo / "qc/real.py")
    with pytest.raises(ValueError, match="symlink"):
        plan_feature(repo, "cap")
    driver.unlink()
    (repo / "qc/real.py").rename(driver)
    detail = directory / "cap.json"
    detail.rename(directory / "actual.json")
    detail.symlink_to(directory / "actual.json")
    with pytest.raises(ValueError, match="symlink"):
        plan_feature(repo, "cap")


@pytest.mark.parametrize("planted", [False, True])
def test_real_gate_records_correct_and_planted_defective_behavior(repo, feature, make_bridge,
                                                               monkeypatch, planted):
    b = make_bridge(verify_sandbox="none")  # fixture only, real subprocess
    plan = plan_feature(repo, "cap")
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 3\n" if planted else "src/app.py=x = 2\n")
    task = spec(context=plan["binding"], verification_commands=plan["verification_commands"])
    tid = run(b.create_task(task))["task_id"]
    run(b.execute_task(tid, wait=True))
    actual = run(b.task_result(tid))
    report = recorded_coverage(plan, actual)
    assert report["status"] == "RECORDED_ONLY"
    assert report["cases"] == [
        {"id": "cap-check", "status": "RECORDED_CHECK_FAIL" if planted else "RECORDED_CHECK_PASS"},
        {"id": "missing-native", "status": "BLOCKED"}]
    # Actual CLI reads the existing receipt; no second provider execution.
    command_result = cli_run(repo, "verification", "evidence", "cap", "--task-id", tid)
    assert command_result.returncode == 0, command_result.stderr
    assert json.loads(command_result.stdout) == report
    if not planted:
        assert actual["state"] == State.REVIEW
    # Unrelated feature detail is not loaded; changing the bound requirement is stale.
    (feature[0] / "other.json").write_text("other changed")
    assert plan_feature(repo, "cap")["binding"] == plan["binding"]
    (repo / "docs/requirement.md").write_text("AC-1: x must now be 3.\n")
    stale = recorded_coverage(plan_feature(repo, "cap"), actual)
    assert stale["status"] == "STALE_MAP" and stale["cases"][0]["status"] == "STALE_MAP"
    assert run(b.task_result(tid))["attempts"][-1]["verification"] == actual["attempts"][-1]["verification"]


def test_project_driver_refuses_skipped_or_empty_check(repo):
    import subprocess
    import sys

    test_dir = repo / "tests"
    test_dir.mkdir()
    (test_dir / "test_probe.py").write_text(
        "import pytest\ndef test_ok(): assert True\ndef test_skip(): pytest.skip('no driver')\n")
    wrapper = KIT / "scripts/verify_project_checks.py"
    for node, expected in (("test_ok", 0), ("test_skip", 1), ("missing", 4)):
        process = subprocess.run([sys.executable, str(wrapper), f"tests/test_probe.py::{node}"],
                                 cwd=repo, capture_output=True, text=True, timeout=30)
        assert process.returncode == expected, process.stdout + process.stderr
    assert subprocess.run([sys.executable, str(wrapper)], cwd=repo, capture_output=True).returncode == 2


@pytest.mark.parametrize(("host", "prefix"), [
    ("claude", ".claude/skills"), ("codex", ".agents/skills"),
    ("antigravity", ".agents/skills"), ("generic", ".agents/skills"),
])
def test_skill_starter_export_byte_parity(repo, tmp_path, host, prefix):
    from bridge import install
    starter = Path("agent-orchestration/references/project-verification")
    canonical = install.KIT / ".claude/skills" / starter
    output = tmp_path / "host-export"
    r = cli_run(repo, "integrations", "export", host, str(output), "--project", str(repo))
    assert r.returncode == 0, r.stderr
    for source in canonical.iterdir():
        assert (output / prefix / starter / source.name).read_bytes() == source.read_bytes()
    # The starter is not installed as a second globally managed skill.
    assert not (output / prefix / "verify-project").exists()


def test_project_owned_skill_is_never_replaced_or_uninstalled(repo):
    from bridge import install
    local = repo / ".claude/skills/verify-project/SKILL.md"
    local.parent.mkdir(parents=True)
    local.write_text("Project-owned local verification instructions")
    canonical = install.KIT / ".claude/skills/agent-orchestration/references/project-verification"
    for command in ("init", "init"):
        r = cli_run(repo, command, str(repo))
        assert r.returncode == 0, r.stderr
        for source in canonical.iterdir():
            assert (repo / ".claude/skills/agent-orchestration/references/project-verification" /
                    source.name).read_bytes() == source.read_bytes()
        assert local.read_text() == "Project-owned local verification instructions"
    r = cli_run(repo, "uninstall", str(repo))
    assert r.returncode == 0, r.stderr
    assert local.read_text() == "Project-owned local verification instructions"


@pytest.mark.parametrize("filter_source", ["environment", "project_config", "collection_hook"])
def test_project_driver_never_accepts_a_deselected_requested_test(repo, monkeypatch, filter_source):
    import os, subprocess, sys
    test_dir = repo / "tests"
    test_dir.mkdir()
    (test_dir / "test_probe.py").write_text(
        "def test_passing(): assert True\n"
        "def test_planted_failure(): assert False, 'PLANTED_FAILURE_MUST_RUN'\n")
    if filter_source == "environment":
        monkeypatch.setenv("PYTEST_ADDOPTS", "-k passing")
    elif filter_source == "project_config":
        (repo / "pytest.ini").write_text("[pytest]\naddopts = -k passing\n")
    else:
        (test_dir / "conftest.py").write_text(
            "def pytest_collection_modifyitems(config, items):\n"
            "    removed = [item for item in items if 'planted_failure' in item.nodeid]\n"
            "    items[:] = [item for item in items if item not in removed]\n"
            "    config.hook.pytest_deselected(items=removed)\n")
    wrapper = KIT / "scripts/verify_project_checks.py"
    process = subprocess.run([sys.executable, str(wrapper), "tests/test_probe.py::test_passing",
                              "tests/test_probe.py::test_planted_failure"], cwd=repo, env=os.environ.copy(),
                              capture_output=True, text=True, timeout=30)
    assert process.returncode != 0, process.stdout + process.stderr
    if filter_source != "collection_hook":
        assert "PLANTED_FAILURE_MUST_RUN" in process.stdout
    else:
        assert "deselected" in process.stderr


def test_project_driver_reports_exact_parameterized_nodes(repo):
    import subprocess, sys
    test_dir = repo / "tests"
    test_dir.mkdir()
    (test_dir / "test_probe.py").write_text(
        "import pytest\n@pytest.mark.parametrize('n',[1,2],ids=['a','b'])\ndef test_ok(n): assert n > 0\n")
    wrapper = KIT / "scripts/verify_project_checks.py"
    for selector, expected in (("tests/test_probe.py::test_ok", ["a", "b"]),
                               ("tests/test_probe.py::test_ok[b]", ["b"])):
        result = subprocess.run([sys.executable, str(wrapper), selector], cwd=repo,
                                capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stdout + result.stderr
        ids = [line.strip() for line in result.stdout.splitlines() if line.strip().startswith("tests/test_probe.py::")]
        assert set(ids) == {f"tests/test_probe.py::test_ok[{part}]" for part in expected}
