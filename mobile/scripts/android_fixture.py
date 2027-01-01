"""Disposable Android dogfood data from real AOK CLI, one scripted provider only."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

from companion_fixture import run

KIT = Path(__file__).resolve().parents[2]


def seed(root: Path, aok: str, objectives: tuple[str, str, str]):
    home = root / "home"
    home.mkdir()
    bin_dir = root / "bin"
    bin_dir.mkdir()
    scripted = bin_dir / "codex"
    shutil.copy2(KIT / "tests/fakes/codex", scripted)
    scripted.chmod(0o755)
    cli_bin = str(Path(aok).resolve().parent)
    # No ambient provider credentials, auth homes or arbitrary executable paths.
    env = {
        "PATH": os.pathsep.join((str(bin_dir), cli_bin, "/usr/bin", "/bin", "/usr/local/bin")),
        "HOME": str(home), "USERPROFILE": str(home),
        "AGENT_BRIDGE_HOME": str(root / "state"),
        "FAKE_CODEX_DIR": str(root / "scripted"), "FAKE_CODEX_SCENARIO": "ok",
        "FAKE_CODEX_SUMMARY": "Fixture repaired exact sample and independent verifier ran.",
        "LANG": "C.UTF-8",
    }
    fixtures = []
    receipts = []
    for name, objective in zip(("alpha", "beta", "hidden"), objectives):
        fixture = root / ("native-" + name)
        fixture.mkdir()
        source = fixture / "sample.py"
        source.write_text(f"def name():\n    return {'broken' if name == 'alpha' else name!r}\n")

        def git(*args):
            return run(["git", *args], cwd=fixture, env=env)

        def cli(*args, extra=None):
            raw = run([aok, *args], cwd=fixture, env=env | (extra or {}))
            return json.loads(raw)

        git("init", "-q")
        run([aok, "init", str(fixture)], env=env)
        # This disposable verifier runs the known Python assertion only.
        # Do not claim sandbox confinement or change any production setting.
        for file in ("orchestrator.yaml", "accounts.yaml"):
            (fixture / ".aok" / file).unlink(missing_ok=True)
        (fixture / ".aok/settings.yaml").write_text("version: 1\nruntime:\n  verify_sandbox: none\n  retry_backoff_s: 0\n")
        if name == "beta":
            # The isolated marker only satisfies the scripted CLI fixture; no real token.
            provider_home = root / "beta-scripted-home"
            provider_home.mkdir()
            (provider_home / "auth.json").write_text("{}")
            (fixture / ".aok/accounts.yaml").write_text(
                f"accounts:\n  scripted: {{provider: openai, home: {provider_home}}}\n")
            (fixture / ".aok/orchestrator.yaml").write_text(
                "version: 1\nagents:\n  scripted: {adapter: codex-cli, account: scripted}\n"
                "roles:\n  planner: scripted\n  executor: scripted\n  reviewer: scripted\n"
                "workflow: {stages: [plan, execute, test, review]}\n")
        git("add", "-A")
        git("-c", "user.email=aok@example.invalid", "-c", "user.name=AOK QC", "commit", "-qm", "fixture baseline")
        spec = {"objective": objective, "allowed_paths": ["sample.py"],
                "acceptance_criteria": ["Inspect exact checkout evidence"]}
        if name == "alpha":
            verifier = "python -B -c \"from sample import name; assert name() == 'alpha'\""
            spec.update(kind="bug", verification_commands=[verifier],
                        acceptance_criteria=["Sample name returns alpha"], max_attempts=2)
        path = root / f"{name}.json"
        path.write_text(json.dumps(spec))
        created = cli("create", str(path))
        assert created["task_id"] == "T0001" and created["state"] == "READY" and created["attempts"] == 0
        expected_state, attempts = "READY", 0
        planned_workflow = None
        if name == "alpha":
            # Independent RED and GREEN assertion, real AOK runner/verification.
            command = [str(Path(cli_bin) / "python"), "-B", "-c", "from sample import name; assert name() == 'alpha'"]
            assert subprocess.run(command, cwd=fixture, env=env, capture_output=True).returncode != 0
            fixed = "def name():\n    return 'alpha'\n"
            executed = cli("execute", "T0001", extra={"FAKE_CODEX_WRITE": "sample.py=" + fixed})
            assert executed["state"] == "REVIEW", executed
            result = cli("result", "T0001")
            assert result["attempts"][-1]["verification"]["passed"] is True
            assert source.read_text() == fixed
            assert git("diff", "--name-only").decode().strip() == "sample.py"
            assert subprocess.run(command, cwd=fixture, env=env, capture_output=True).returncode == 0
            expected_state, attempts = "REVIEW", 1
        elif name == "beta":
            steps = []
            for index in range(2):
                steps.append({"objective": f"Inspect workflow step {index + 1}", "context": "", "scope": "",
                              "allowed_paths": ["sample.py"], "excluded_paths": [],
                              "acceptance_criteria": ["Inspect exact sample"], "verification_commands": [],
                              "depends_on": [] if index == 0 else [0], "risk_level": "low", "kind": "routine",
                              "business": None, "external_effect": None})
            planned = cli("plan", "Plan Android beta evidence", extra={"FAKE_CODEX_PLAN": json.dumps(steps)})
            assert planned["state"] == "READY", planned
            assert planned["workflow_id"] == "W0001"
            assert [t["task_id"] for t in planned["tasks"]] == ["T0002", "T0003"]
            planned_workflow = {"id": planned["workflow_id"], "tasks": [
                {"task_id": t["task_id"], "state": t["state"], "attempts": t["attempts"]}
                for t in planned["tasks"]]}
        fixtures.append(fixture)
        receipts.append({
            "pid": hashlib.sha256(str(fixture.resolve()).encode()).hexdigest()[:12],
            "head": git("rev-parse", "HEAD").decode().strip(),
            "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "status": git("status", "--porcelain").decode(),
            "state": expected_state, "attempts": attempts, "workflow": planned_workflow,
        })
    assert (root / "scripted/calls").read_text().strip() == "2"
    return fixtures, receipts, env


def unchanged(aok, fixtures, receipts, env):
    for fixture, receipt in zip(fixtures, receipts):
        state = json.loads(run([aok, "status", "T0001"], cwd=fixture, env=env))
        assert state["state"] == receipt["state"] and state["attempts"] == receipt["attempts"]
        assert run(["git", "rev-parse", "HEAD"], cwd=fixture, env=env).decode().strip() == receipt["head"]
        assert run(["git", "status", "--porcelain"], cwd=fixture, env=env).decode() == receipt["status"]
        assert hashlib.sha256((fixture / "sample.py").read_bytes()).hexdigest() == receipt["source_sha256"]
        if receipt["workflow"] is not None:
            flow = json.loads(run([aok, "workflow-status", receipt["workflow"]["id"]], cwd=fixture, env=env))
            assert flow["state"] == "READY"
            assert [{"task_id": t["task_id"], "state": t["state"], "attempts": t["attempts"]}
                     for t in flow["tasks"]] == receipt["workflow"]["tasks"]
