"""Actual installed CLI prompt protocol with only an inert external provider fixture."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from tests.qa.test_e2e_onboarding_pty import fresh, files

EDIT = 'In src/app.py replace "x = 1" with "x = 2"'


def profile(root):
    (root / ".aok").mkdir()
    (root / ".aok/settings.yaml").write_text(
        "version: 2\n"
        "orchestration:\n  accounts: {default: {provider: openai}}\n"
        "  agents: {coder: {adapter: codex-cli, account: default}}\n"
        "  roles: {executor: coder, planner: coder, reviewer: coder}\n"
        "  workflow: {stages: [plan, execute, test, review]}\n")


def run(root, env, *args):
    return subprocess.run([str(Path(sys.executable).parent / "aok"), *args], cwd=root,
                          env=env, stdin=subprocess.DEVNULL, text=True, capture_output=True, timeout=30)


def test_bounded_headless_prompt_and_unattended_answer_denied(fresh):
    root, home, env = fresh
    profile(root)
    before = files(root)
    res = run(root, env, "prompt", EDIT)
    assert res.returncode == 0, res.stderr
    payload = json.loads(res.stdout)
    assert payload["status"] == "NEEDS_INPUT" and payload["question"]["id"]
    assert payload["question"]["kind"] == "authorization"
    qid = payload["question"]["id"]
    answer = run(root, env, "answer", qid)
    assert answer.returncode == 2 and "interactive human" in answer.stderr
    reopened = run(root, env, "prompt", EDIT)
    assert json.loads(reopened.stdout)["question"]["id"] == qid
    assert files(root) == before


def test_read_only_actual_adapter_source_citation(fresh):
    root, home, env = fresh
    profile(root)
    fixture_dir = home / "provider-bin"
    fixture_dir.mkdir(mode=0o700)
    binary = fixture_dir / "codex"
    shutil.copyfile(Path(__file__).parents[1] / "fakes/codex", binary)
    binary.chmod(0o700)
    state = home / "fixture-state"
    state.mkdir()
    env["PATH"] = str(fixture_dir) + os.pathsep + env["PATH"]
    env["FAKE_CODEX_DIR"] = str(state)
    before = files(root)
    result = run(root, env, "prompt", "Explain src/app.py")
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["status"] == "ANSWER", payload
    assert "x = 1" in payload["message"] and payload["sources"][0].startswith("src/app.py @ sha256:")
    assert state.joinpath("calls").read_text() == "1"
    assert files(root) == before
