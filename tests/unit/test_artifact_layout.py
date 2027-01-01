"""Owner-controlled artifact guidance; real CLI and MCP without state writes."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

from bridge import cli
from bridge.artifact_layout import resolve_artifact_paths
from bridge.config import load_project_settings
from bridge.sdk import resolve_artifact_paths as sdk_resolve

KIT = Path(__file__).resolve().parents[2]
TYPES = ["detail_design", "user_stories", "task_plan", "testcase"]


def configure(repo, paths, runtime=None):
    settings = repo / ".aok/settings.yaml"
    settings.parent.mkdir(exist_ok=True)
    settings.write_text(yaml.safe_dump({"version": 1, "artifacts": {"paths": paths},
                                       "runtime": runtime or {}}))
    return settings


def snapshot(repo):
    return {str(p.relative_to(repo)): p.read_bytes() for p in repo.rglob("*")
            if p.is_file() and ".git" not in p.relative_to(repo).parts}


def cli_run(repo, *args):
    return subprocess.run([sys.executable, "-m", "bridge.cli", *args], cwd=repo,
                          env={**os.environ, "BRIDGE_PROJECT_ROOT": str(repo), "PYTHONPATH": str(KIT)},
                          capture_output=True, text=True, check=False)


def test_lead_artifacts_preserve_owner_paths_across_entrypoints(repo):
    types = ["project_overview", "traceability", "frontend_common", "backend_common", "api_design"]
    assert resolve_artifact_paths(repo, types)["paths"] == {
        "project_overview": "docs/project", "traceability": "docs/traceability",
        "frontend_common": "docs/common/frontend", "backend_common": "docs/common/backend",
        "api_design": "docs/api",
    }
    paths = {"project_overview": "specs/overview", "traceability": "specs/rtm",
             "frontend_common": "specs/${module}/frontend", "backend_common": "specs/${module}/backend",
             "api_design": "specs/${feature}/api"}
    configure(repo, paths)
    expected = {"project_overview": "specs/overview", "traceability": "specs/rtm",
                "frontend_common": "specs/portal/frontend", "backend_common": "specs/portal/backend",
                "api_design": "specs/billing/api"}
    before = snapshot(repo)
    args = ["artifacts", "resolve", *types, "--module", "portal", "--feature", "billing", "--json"]
    result = cli_run(repo, *args)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["paths"] == expected
    assert sdk_resolve(repo, types, module="portal", feature="billing")["paths"] == expected
    assert snapshot(repo) == before


def test_default_legacy_and_partial(repo):
    expected = {"detail_design": "docs/dd", "user_stories": "docs/user-stories",
                "task_plan": "docs/artifacts", "testcase": "docs/testcase"}
    before = snapshot(repo)
    assert resolve_artifact_paths(repo, TYPES)["paths"] == expected
    assert snapshot(repo) == before
    (repo / ".ai").mkdir()
    (repo / ".ai/config.json").write_text("{}")
    assert resolve_artifact_paths(repo, TYPES)["paths"] == expected


@pytest.mark.parametrize("nested", [False, True], ids=["flat", "feature-first"])
def test_ba_dev_qc_brownfield_exact_scope(repo, nested):
    flat = dict(zip(TYPES, ["docs/dd", "docs/user-stories", "docs/plans", "docs/testcase"]))
    feature = {kind: folder.replace("docs/", "docs/${feature}/") for kind, folder in flat.items()}
    selected, stale = (feature, flat) if nested else (flat, feature)
    configure(repo, selected)
    for mapping, criterion in ((selected, "AC-137"), (stale, "AC-OLD")):
        for path in mapping.values():
            directory = repo / path.replace("${feature}", "billing")
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "billing.md").write_text(criterion)
    before = snapshot(repo)
    args = ["artifacts", "resolve", *TYPES, "--feature", "billing", "--json"]
    result = cli_run(repo, *args)
    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert output == sdk_resolve(repo, TYPES, feature="billing")
    for kind, path in output["paths"].items():
        assert path == selected[kind].replace("${feature}", "billing")
        assert (repo / path / "billing.md").read_text() == "AC-137"
    assert "no permissions granted" in output["note"]
    assert snapshot(repo) == before
    if nested:
        missing = cli_run(repo, "artifacts", "resolve", "testcase", "--json")
        assert missing.returncode != 0 and "explicit feature scope" in (missing.stderr + missing.stdout)
        assert snapshot(repo) == before


@pytest.mark.parametrize("bad", [
    "../docs", "/docs", "C:/docs", "docs\\dd", "docs//dd", "docs/../dd", "docs/.",
    "docs/*", "docs/${unknown}", "docs/x-${feature}", "docs/${feature}/",
    "docs/CON", "docs/LPT9.txt", "docs/trailing.", ".aok/logs", "docs/AGENTS.md",
    "docs/claude.md", "docs/private.key", "docs/COM¹.txt", "docs/日本語 ", "docs/e\u0301",
])
def test_invalid_templates(repo, bad):
    configure(repo, {"testcase": bad})
    with pytest.raises(ValueError):
        load_project_settings(repo)


@pytest.mark.parametrize("scope", ["../outside", "nested/scope", "C:", "", ".aok", "NUL", "a*"])
def test_invalid_scope(repo, scope):
    configure(repo, {"testcase": "docs/${feature}/testcase"})
    with pytest.raises(ValueError):
        resolve_artifact_paths(repo, ["testcase"], feature=scope)


def test_unknown_type_and_placeholder_missing(repo):
    configure(repo, {"unknown": "docs/testcase"})
    with pytest.raises(ValueError):
        load_project_settings(repo)
    configure(repo, {"task_plan": "docs/${module}/${task}/plans"})
    with pytest.raises(ValueError, match="explicit module scope"):
        resolve_artifact_paths(repo, ["task_plan"], task="t-1")
    with pytest.raises(ValueError, match="explicit task scope"):
        resolve_artifact_paths(repo, ["task_plan"], module="billing")
    assert resolve_artifact_paths(repo, ["task_plan"], module="billing", task="t-1")["paths"] == {
        "task_plan": "docs/billing/t-1/plans"}
    with pytest.raises(ValueError, match="unknown artifact type"):
        resolve_artifact_paths(repo, ["unknown"])
    with pytest.raises(ValueError, match="duplicate"):
        resolve_artifact_paths(repo, ["testcase", "testcase"])


def test_symlink_and_protected_template_resolution(repo):
    configure(repo, {"testcase": "docs/${feature}/testcase"},
              {"protected_paths": ["docs/restricted/**"]})
    with pytest.raises(ValueError, match="protected"):
        resolve_artifact_paths(repo, ["testcase"], feature="restricted")
    (repo / "docs").mkdir()
    try:
        (repo / "docs/link").symlink_to(repo / "src", target_is_directory=True)
    except OSError:
        pytest.skip("symlinks unavailable")
    with pytest.raises(ValueError, match="symlink"):
        resolve_artifact_paths(repo, ["testcase"], feature="link")
    assert resolve_artifact_paths(repo, ["testcase"], feature="normal")["paths"] == {
        "testcase": "docs/normal/testcase"}
    assert not (repo / "docs/normal").exists()


def test_config_set_preview_apply_and_invalid(repo, monkeypatch):
    settings = configure(repo, {"testcase": "docs/testcase"})
    monkeypatch.setattr(cli, "find_root", lambda: repo)
    before = settings.read_bytes()
    args = argparse.Namespace(key="artifacts.paths.testcase",
                              value="docs/${feature}/testcase", apply=False)
    assert cli._config_change(args, False)["file"] == ".aok/settings.yaml"
    assert settings.read_bytes() == before
    args.apply = True
    result = cli._config_change(args, False)
    assert result["applied"]
    assert resolve_artifact_paths(repo, ["testcase"], feature="billing")["paths"] == {
        "testcase": "docs/billing/testcase"}
    after = snapshot(repo)
    args.value = "../outside"
    with pytest.raises(ValueError):
        cli._config_change(args, False)
    assert snapshot(repo) == after


def test_actual_mcp_resolution_no_state(repo):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    configure(repo, {"testcase": "docs/${feature}/testcase"})
    before = snapshot(repo)

    async def run():
        params = StdioServerParameters(command=sys.executable, args=["-m", "bridge.server"],
                                      cwd=str(repo), env={**os.environ, "PYTHONPATH": str(KIT),
                                                         "BRIDGE_PROJECT_ROOT": str(repo)})
        async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
            await client.initialize()
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert "bridge_artifact_paths" in tools
            valid = await client.call_tool("bridge_artifact_paths",
                                           {"types": ["testcase", "project_overview", "frontend_common", "backend_common", "api_design"],
                                            "feature": "billing"})
            assert not valid.is_error
            data = valid.structured_content
            if set(data) == {"result"}:
                data = data["result"]
            assert data == sdk_resolve(repo, ["testcase", "project_overview", "frontend_common", "backend_common", "api_design"], feature="billing")
            inspect = await client.call_tool("bridge_artifact_paths",
                {"types": ["testcase"], "feature": "billing", "inspect": True})
            assert not inspect.is_error
            from bridge.sdk import inspect_artifact_paths
            data = inspect.structured_content
            if set(data) == {"result"}:
                data = data["result"]
            assert data == inspect_artifact_paths(repo, ["testcase"], feature="billing")
            missing = await client.call_tool("bridge_artifact_paths", {"types": ["testcase"]})
            assert missing.is_error and "explicit feature scope" in str(missing.content)
    asyncio.run(run())
    assert snapshot(repo) == before


def test_inspect_new_project_missing_ok_no_creation(repo):
    from bridge.sdk import inspect_artifact_paths
    before = snapshot(repo)
    output = inspect_artifact_paths(repo, ["detail_design", "testcase"], feature="billing")
    for entry in output["artifacts"].values():
        assert entry["status"] == "MISSING" and not entry["review_required"]
        assert all(c["status"] == "MISSING" for c in entry["candidates"])
    assert snapshot(repo) == before and not (repo / "docs").exists()


def test_inspect_brownfield_conflict_and_missing_configured(repo):
    from bridge.sdk import inspect_artifact_paths
    configure(repo, {"testcase": "docs/${feature}/testcase"})
    flat = repo / "docs/testcase"
    flat.mkdir(parents=True)
    (flat / "legacy.md").write_text("Do not auto-move or select")
    before = snapshot(repo)
    result = cli_run(repo, "artifacts", "inspect", "testcase", "--feature", "billing", "--json")
    assert result.returncode == 0, result.stderr
    entry = json.loads(result.stdout)["artifacts"]["testcase"]
    assert entry["configured"] == "docs/billing/testcase"
    assert entry["status"] == "ALTERNATIVE_PRESENT" and entry["review_required"]
    assert snapshot(repo) == before
    (repo / entry["configured"]).mkdir(parents=True)
    before = snapshot(repo)
    result = inspect_artifact_paths(repo, ["testcase"], feature="billing")
    assert result["artifacts"]["testcase"]["status"] == "CONFLICT"
    assert snapshot(repo) == before
    with pytest.raises(ValueError, match="explicit feature scope"):
        inspect_artifact_paths(repo, ["testcase"])


def test_multimodule_migration_and_scope_explicit(repo):
    from bridge.sdk import inspect_artifact_paths
    configure(repo, {"module_plan": "docs/${module}/migration-plan",
                     "task_plan": "docs/${module}/${task}/migration",
                     "testcase": "docs/${module}/testcase"})
    for module in ("inventory", "billing"):
        for path in resolve_artifact_paths(repo, ["module_plan", "task_plan", "testcase"],
                                          module=module, task="db-v2")["paths"].values():
            (repo / path).mkdir(parents=True)
            (repo / path / "migration.md").write_text(f"{module}:AC-MIGRATION")
    before = snapshot(repo)
    result = inspect_artifact_paths(repo, ["module_plan", "task_plan", "testcase"],
                                    module="billing", task="db-v2")
    for entry in result["artifacts"].values():
        assert entry["configured"].startswith("docs/billing/")
        assert entry["status"] == "EXISTS"
        assert (repo / entry["configured"] / "migration.md").read_text() == "billing:AC-MIGRATION"
    assert snapshot(repo) == before
    with pytest.raises(ValueError, match="explicit module scope"):
        inspect_artifact_paths(repo, ["module_plan"])


def test_inspect_unsafe_alternate(repo):
    from bridge.sdk import inspect_artifact_paths
    configure(repo, {"testcase": "docs/${feature}/testcase"})
    (repo / "docs").mkdir()
    try:
        (repo / "docs/testcase").symlink_to(repo / "src", target_is_directory=True)
    except OSError:
        pytest.skip("symlinks unavailable")
    result = inspect_artifact_paths(repo, ["testcase"], feature="billing")["artifacts"]["testcase"]
    assert result["status"] == "UNSAFE" and result["review_required"]
    assert {"path": "docs/testcase", "status": "UNSAFE"} in result["candidates"]

def test_existing_unicode_and_spaces(repo):
    configure(repo, {"detail_design": "docs/既存 仕様/${feature}/詳細設計"})
    directory = repo / "docs/既存 仕様/支払い 設定/詳細設計"
    directory.mkdir(parents=True)
    assert resolve_artifact_paths(repo, ["detail_design"], feature="支払い 設定")["paths"] == {
        "detail_design": "docs/既存 仕様/支払い 設定/詳細設計"}
    from bridge.sdk import inspect_artifact_paths
    assert inspect_artifact_paths(repo, ["detail_design"], feature="支払い 設定")["artifacts"][
        "detail_design"]["status"] == "EXISTS"


def test_shipped_default_and_example_expose_all_semantic_paths():
    from bridge.artifact_layout import DEFAULT_PATHS
    from bridge.config import parse_project_settings
    from bridge.install import DEFAULT_SETTINGS, KIT

    assert parse_project_settings(DEFAULT_SETTINGS.decode()).artifacts.paths == DEFAULT_PATHS
    example = (KIT / "templates/aok.example.yaml").read_text(encoding="utf-8")
    assert parse_project_settings(example).artifacts.paths == DEFAULT_PATHS
