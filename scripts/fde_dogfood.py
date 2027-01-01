"""Opt-in real AOK repository pilot; synthetic vendor and business decisions only.

The source snapshot is real committed AOK code. All mutations, commands, Git commits,
and role handoffs take place in a fresh disposable project. No native model, credentials,
production service, network or remote deployment is used.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import pty
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import yaml

from bridge import sandbox
from bridge.business import business_subject_sha256


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    evidence_path = args.evidence.resolve()
    kit = Path(__file__).resolve().parents[1]
    candidate = subprocess.check_output(["git", "-C", str(kit), "rev-parse", "HEAD"], text=True).strip()
    evidence = {"source_snapshot": candidate, "scope": "real AOK code / disposable Git / deterministic fake Codex",
                "business_authority": "synthetic fixture operator, not actual customer approval",
                "native_provider_execution": "NOT_RUN", "production_execution": "NOT_RUN",
                "scenarios": [], "verification_sandbox": sandbox.backend() or "none (fixture only)"}
    with tempfile.TemporaryDirectory(prefix="aok-fde-pilot-") as directory:
        base = Path(directory)
        root = base / "project"
        root.mkdir()
        raw = subprocess.check_output(["git", "-C", str(kit), "archive", candidate])
        with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
            archive.extractall(root, filter="data")
        home, bindir = base / "home", base / "bin"
        home.mkdir(); bindir.mkdir()
        shutil.copy2(kit / "tests/fakes/codex", bindir / "codex")
        (bindir / "codex").chmod(0o755)
        cli = Path(sys.executable).parent / "aok"
        env = {"HOME": str(home), "USERPROFILE": str(home), "AGENT_BRIDGE_HOME": str(base / "state"),
               "PATH": os.pathsep.join([str(bindir), str(cli.parent), "/usr/bin", "/bin"]),
               "FAKE_CODEX_DIR": str(base / "fake"), "FAKE_CODEX_SCENARIO": "ok", "LANG": "C.UTF-8",
               "TERM": "xterm-256color", "NO_COLOR": "1"}

        def git(*cmd: str) -> str:
            return subprocess.check_output(["git", "-C", str(root), "-c", "user.name=Fixture",
                                           "-c", "user.email=fixture@example.invalid", *cmd],
                                           env=env, text=True).strip()

        def call(*cmd: str, extra: dict | None = None, expected: int = 0) -> dict:
            p = subprocess.run([str(cli), *cmd], env=env | (extra or {}), cwd=root,
                               capture_output=True, text=True, timeout=45)
            if p.returncode != expected:
                raise RuntimeError(f"{' '.join(cmd)} exit={p.returncode}: {p.stderr[:500]} {p.stdout[:500]}")
            return json.loads(p.stdout) if p.stdout.strip().startswith(("{", "[")) else {}

        def human(*cmd: str, task: str) -> None:
            master, slave = pty.openpty()
            proc = subprocess.Popen([str(cli), *cmd], cwd=root, env=env,
                                    stdin=slave, stdout=slave, stderr=slave)
            os.close(slave)
            try:
                os.write(master, (task + "\n").encode())
                # These commands print bounded JSON; the PTY needs draining to complete.
                import errno
                import select
                import time
                deadline = time.monotonic() + 20
                while time.monotonic() < deadline:
                    if select.select([master], [], [], 0.1)[0]:
                        try:
                            if not os.read(master, 65536):
                                break
                        except OSError as exc:
                            if exc.errno == errno.EIO:
                                break
                            raise
                    elif proc.poll() is not None:
                        break
                if proc.wait(timeout=2):
                    raise RuntimeError(f"human fixture action failed: {cmd[0]}")
            finally:
                if proc.poll() is None:
                    proc.kill(); proc.wait()
                os.close(master)

        git("init", "-q")
        call("init", "--force")
        # The archived product config is not authority to run agents in this fixture.
        for name in ("orchestrator.yaml", "accounts.yaml"):
            (root / ".aok" / name).unlink(missing_ok=True)
        decisions = root / "docs/artifacts/local-fde-fixture-source.md"
        decisions.write_text("# Synthetic FDE acceptance decision\n"
                             "Fixture lead approves a named local artifact; fixture member records it.\n"
                             "Record each local rollout step and leave production and real accounts untouched.\n"
                             "Only the named local artifact is accepted; reject production deployment.\n"
                             "Hold any conflicting or unapproved request. On interruption, inspect the local "
                             "artifact before claiming delivery.\n")
        sha = hashlib.sha256(decisions.read_bytes()).hexdigest()
        source = str(decisions.relative_to(root))
        config = {"verify_sandbox": "auto" if sandbox.backend() else "none",
                  "retry_backoff_s": 0,
                  "business_sources": {source: {"sha256": sha, "authority": "fixture operator"}}}
        (root / ".aok/settings.yaml").write_text(yaml.safe_dump({"version": 1, "runtime": config}, sort_keys=False))
        git("add", "-A"); git("commit", "-qm", "AOK fixture baseline")
        initial = git("rev-parse", "HEAD")
        # A real source-level entrypoint regression in this copy, not synthetic task state.
        target = root / "bridge/__main__.py"
        original = target.read_text()
        target.write_text("from .cli import main\n")  # remove actual entrypoint call
        git("add", "bridge/__main__.py"); git("commit", "-qm", "Planted bootstrap regression")
        regression = subprocess.run([sys.executable, "-m", "bridge", "--help"], cwd=root, env=env,
                                    capture_output=True, text=True, check=False)
        assert "usage: aok" not in regression.stdout
        todo = [
            ("greenfield", "FDE", "Document onboarding acceptance"),
            ("brownfield", "BA", "Record existing workspace integration"),
            ("change_request", "DEV", "Record provider lifecycle change"),
            ("migration", "DEV", "Record verified migration check"),
            ("bug", "DEV", "Restore the broken actual AOK module entrypoint"),
            ("incident", "DevOps", "Read-only incident assessment of local AOK startup"),
            ("release_readiness", "QC", "Read-only delivery verification of local entrypoint"),
        ]
        for kind, member, objective in todo:
            readonly = kind in {"incident", "release_readiness"}
            if kind == "bug":
                path, value = "bridge/__main__.py", original
            elif readonly:
                path, value = "bridge/__main__.py", None
            else:
                path, value = f"docs/artifacts/fde-pilot-{kind}.md", f"# {objective}\nFixture acceptance recorded.\n"
            if kind == "bug" or readonly:
                cmd = 'python -c "import subprocess,sys; assert \'usage: aok\' in subprocess.check_output([sys.executable,\'-m\',\'bridge\',\'--help\'],text=True)"'
                criterion = "Actual AOK module entrypoint displays help"
            else:
                cmd = f'python -c "from pathlib import Path; assert \'Fixture acceptance recorded.\' in Path(\'{path}\').read_text()"'
                criterion = f"{path} records synthetic acceptance"
            spec = {"kind": kind, "objective": objective, "allowed_paths": [path],
                    "acceptance_criteria": [criterion], "verification_commands": [cmd]}
            if kind in {"greenfield", "brownfield", "change_request", "migration"}:
                spec["business"] = {"flow": "isolated local engineering delivery",
                    "actors": ["fixture lead", "fixture member"],
                    "invariants": ["no production or real account activity"],
                    "transitions": ["approved fixture requirement to verified local evidence"],
                    "exceptions": ["out-of-scope or production work rejected",
                                   "conflicting request held; interruption requires local recheck"],
                    "decisions": [{"source": source, "content_sha256": sha,
                                   "authority": "fixture operator", "status": "approved",
                                   "capture_scope": "synthetic local pilot only"}],
                    "coverage": {"1": [0]}}
                subject = business_subject_sha256(spec)
                scenarios = [
                    {"id": "B01", "category": "boundary", "scenario": "Exactly the named local artifact",
                     "expected": "Accept designated local artifact after verification"},
                    {"id": "N01", "category": "negative", "scenario": "Request production deployment",
                     "expected": "Reject production deployment"},
                    {"id": "C01", "category": "conflict", "scenario": "Unapproved scope conflicts with fixture lead approval",
                     "expected": "Hold conflicting request"},
                    {"id": "R01", "category": "recovery", "scenario": "Interruption after writing local artifact",
                     "expected": "Recheck local artifact before claiming delivery"},
                ]
                challenge = {"version": 1, "subject_sha256": subject, "author": "fixture independent QC",
                             "scenarios": [{**scenario, "criterion": 1, "source": source}
                                           for scenario in scenarios]}
                # Separate synthetic authoring and response; expected values are not copied
                # from the candidate response by the gate.
                challenge_path = f"docs/artifacts/fde-pilot-{kind}-challenge.json"
                response_path = f"docs/artifacts/fde-pilot-{kind}-response.json"

                def pin_evidence(path: str, content: dict) -> dict:
                    file = root / path
                    file.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")
                    digest = hashlib.sha256(file.read_bytes()).hexdigest()
                    config["business_sources"][path] = {"sha256": digest, "authority": "fixture operator"}
                    return {"source": path, "content_sha256": digest, "authority": "fixture operator"}

                challenge_pin = pin_evidence(challenge_path, challenge)
                analysis = [
                    ("actor", "fixture lead", "The lead is the authority for the named artifact."),
                    ("actor", "fixture member", "The member records the approved local artifact only."),
                    ("invariant", "no production or real account activity", "The source explicitly prohibits both."),
                    ("transition", "approved fixture requirement to verified local evidence",
                     "Check the artifact independently before claiming delivery."),
                    ("exception", "out-of-scope or production work rejected", "Only the named local artifact may be written."),
                    ("exception", "conflicting request held; interruption requires local recheck",
                     "Do not override approval or claim delivery before local verification."),
                ]
                response = {
                    "version": 1, "subject_sha256": subject, "challenge_sha256": challenge_pin["content_sha256"],
                    "analyst": "fixture BA", "reviewer": "fixture independent QC", "open_questions": [],
                    "analysis": [{"category": category, "item": item, "source": source, "explanation": why}
                                 for category, item, why in analysis],
                    "answers": [
                        {"id": "B01", "observed": "Accept designated local artifact after verification",
                         "evidence": "The lead's named artifact is the permitted operation."},
                        {"id": "N01", "observed": "Reject production deployment",
                         "evidence": "The synthetic owner expressly prohibits production."},
                        {"id": "C01", "observed": "Hold conflicting request",
                         "evidence": "A member cannot override the lead's approval."},
                        {"id": "R01", "observed": "Recheck local artifact before claiming delivery",
                         "evidence": "Interruption provides no independent verification of delivery."},
                    ],
                }
                response_pin = pin_evidence(response_path, response)
                spec["business"]["understanding"] = {"challenge": challenge_pin, "response": response_pin}
                (root / ".aok/settings.yaml").write_text(yaml.safe_dump({"version": 1, "runtime": config}, sort_keys=False))
                git("add", challenge_path, response_path)
                git("commit", "-qm", f"Fixture owner-reviewed {kind} business evidence")
            path_json = base / "spec.json"
            path_json.write_text(json.dumps(spec))
            task = call("create", str(path_json))["task_id"]
            human("assign-member", task, "--member", member, "--reason", "Pilot task owner", task=task)
            before = git("status", "--porcelain")
            extra = {} if value is None else {"FAKE_CODEX_WRITE": f"{path}={value}"}
            executed = call("execute", task, extra=extra)
            assert executed["state"] == "REVIEW", executed
            human("assign-member", task, "--member", "QC", "--reason", "Independent verification", task=task)
            result = call("result", task)
            assert result["attempts"][-1]["verification"]["passed"] is True
            assert len(result["handoffs"]) == 2 and result["member"] == "QC"
            if readonly:
                assert git("status", "--porcelain") == before
            else:
                assert (root / path).read_text() == value
            review = call("review", task, "--decision", "approve", "--notes", "Fixture evidence checked")
            if review["state"] == "APPROVED":
                human("approve", task, task=task)
            assert call("status", task)["state"] == "DONE"
            if not readonly:
                git("add", path); git("commit", "-qm", f"Fixture {kind} delivery")
            evidence["scenarios"].append({"kind": kind, "task": task, "responsible_member": "QC",
                                          "handoffs": 2, "verified": True, "state": "DONE",
                                          "read_only": readonly})
        branch_packet = call("branch-review", "--base", initial, "--head", "HEAD", "--json")
        assert branch_packet["status"] == "READY_FOR_REVIEW", branch_packet["findings"]
        verified = call("branch-review", "--base", initial, "--head", "HEAD", "--expect-digest",
                        branch_packet["digest"], "--json")
        assert verified["digest"] == branch_packet["digest"]
        evidence["branch_review"] = {"base": initial, "head": branch_packet["head"],
                                     "status": branch_packet["status"], "digest": branch_packet["digest"],
                                     "files": len(branch_packet["files"]), "semantic_approval": "NOT_RUN"}
        evidence["planted_regression"] = "Actual bridge module startup restored; CLI help independently checked"
        evidence["result"] = "VERIFIED_FIXTURE_WORKFLOW"
    evidence_path.write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
