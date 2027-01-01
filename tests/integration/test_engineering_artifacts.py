"""Engineering artifact discovery/distribution through actual AOK entry points."""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

from bridge import install

SKILL = Path(".claude/skills/agent-orchestration")
ARTIFACTS = Path("references/engineering-artifacts")
REQUIRED = {
    "README.md", "fde-discovery.md", "requirements.md", "user-stories.md",
    "detail-design.md", "traceability.md", "architecture.md", "ui-ux-design.md",
    "module-plan.md", "task-plan.md", "debugging-migration.md", "test-plan.md",
    "testcase.md", "qa-evidence.md", "lead-review.md", "operations.md", "security.md",
    "business-challenge.json", "business-response.json",
    "project-overview.md", "frontend-common.md", "backend-common.md", "api-contract.md",
    "project-knowledge.md",
}


def _run(*args: str) -> None:
    result = subprocess.run([sys.executable, "-m", "bridge", *args], capture_output=True,
                            text=True, check=False, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


def _sources() -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in (install.KIT / SKILL / ARTIFACTS).iterdir()
            if p.is_file()}


def _assert_pack(directory: Path) -> None:
    sources = _sources()
    assert REQUIRED <= sources.keys()
    for name, data in sources.items():
        assert (directory / name).read_bytes() == data


def test_role_catalog_and_relative_links():
    directory = install.KIT / SKILL / ARTIFACTS
    sources = _sources()
    assert REQUIRED <= sources.keys()
    index = (directory / "README.md").read_text(encoding="utf-8")
    linked = set(re.findall(r"\]\(([^)]+)\)", index))
    assert REQUIRED - {"README.md"} <= linked
    for name in linked:
        assert (directory / name).is_file(), name
    for name in sources:
        if name.endswith(".md"):
            markup = sources[name].decode("utf-8")
            for relative in re.findall(r"\]\(([^)]+)\)", markup):
                assert (directory / relative).is_file(), (name, relative)
    skill = (install.KIT / SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert "references/engineering-artifacts/README.md" in skill
    assert "read only" in index.lower() or "only the relevant" in index.lower()


def test_json_starters_are_separate_and_incomplete():
    sources = _sources()
    challenge = json.loads(sources["business-challenge.json"])
    response = json.loads(sources["business-response.json"])
    assert challenge["version"] == response["version"] == 1
    assert {row["category"] for row in challenge["scenarios"]} == {
        "boundary", "negative", "conflict", "recovery"}
    assert {row["id"] for row in challenge["scenarios"]} == {
        row["id"] for row in response["answers"]}
    assert all("expected" in row and "observed" not in row for row in challenge["scenarios"])
    assert all("observed" in row and "expected" not in row for row in response["answers"])
    assert {row["category"] for row in response["analysis"]} == {
        "actor", "invariant", "transition", "effect", "exception"}
    # A distributed starter must never be usable as owner approval/proof.
    for digest in (challenge["subject_sha256"], response["subject_sha256"],
                   response["challenge_sha256"]):
        assert not re.fullmatch(r"[a-f0-9]{64}", digest)
    assert response["open_questions"]


def test_init_copies_role_templates_and_preserves_project_artifact(repo):
    _run("init", str(repo))
    installed = repo / SKILL / ARTIFACTS
    _assert_pack(installed)
    # A user's authored document is separate from the managed template.
    project_copy = repo / "docs" / "artifacts" / "user-stories.md"
    project_copy.parent.mkdir(parents=True)
    shutil.copyfile(installed / "user-stories.md", project_copy)
    project_copy.write_text("# Actual project user stories\n", encoding="utf-8")
    _run("init", str(repo))
    _assert_pack(installed)
    _run("uninstall", str(repo))
    assert not (installed / "user-stories.md").exists()
    assert project_copy.read_text(encoding="utf-8") == "# Actual project user stories\n"


@pytest.mark.parametrize(("host", "skill_root"), [
    ("claude", ".claude/skills"), ("codex", ".agents/skills"),
    ("antigravity", ".agents/skills"), ("generic", ".agents/skills"),
])
def test_cli_exports_role_templates(repo, tmp_path, host, skill_root):
    output = tmp_path / "pack"
    _run("integrations", "export", host, str(output), "--project", str(repo))
    _assert_pack(output / skill_root / SKILL.name / ARTIFACTS)
    assert not (repo / SKILL / ARTIFACTS).exists()
