"""Synthetic owner/reviewer fixture for a bounded business cap change.

Expected outcomes are specified independently from the simulated analyst answers.
No native model inference or human customer validation is claimed.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from bridge.business import business_subject_sha256

AUTHORITY = "fixture product owner"


def pin(root: Path, source: str, data: dict | None = None) -> dict:
    path = root / source
    if data is not None:
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return {"source": source, "content_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "authority": AUTHORITY}


def pins(*refs: dict) -> dict:
    return {ref["source"]: {"sha256": ref["content_sha256"], "authority": ref["authority"]}
            for ref in refs}


def authored_business_spec(root: Path, task: dict) -> tuple[dict, dict, dict, dict]:
    """Prepare separate approved inputs and reviewed analyst report, never an auto-pass oracle."""
    (root / "decision.md").write_text(
        "The product owner approves local cap x=2. The operator may update only src/app.py.\n"
        "Cap 2 is valid; exceeding it is invalid. A conflicting request to raise it is held.\n"
        "If interrupted, the operator must recheck the cap before claiming completed.\n",
        encoding="utf-8")
    decision = pin(root, "decision.md")
    business = {"flow": "change local cap", "actors": ["product owner", "operator"],
                "invariants": ["cap is 2", "only the approved path may be changed"],
                "transitions": ["approved request to verified local cap"],
                "effects": ["local cap updated to 2"],
                "exceptions": ["over-cap and conflicting requests rejected",
                               "interruption requires checking local state"],
                "decisions": [{**decision, "status": "approved", "capture_scope": "fixture cap policy"}],
                "coverage": [{"criterion": i, "commands": [0]}
                             for i in range(1, len(task["acceptance_criteria"]) + 1)]}
    task = {**task, "business": business}
    subject = business_subject_sha256(task)
    expected = [
        ("B01", "boundary", "The proposed cap is exactly 2", "Accept cap 2"),
        ("N01", "negative", "The proposed cap is 3", "Reject cap 3"),
        ("C01", "conflict", "A later unapproved request asks for cap 4", "Hold conflicting request"),
        ("R01", "recovery", "Execution is interrupted before QC", "Recheck actual local cap; no completion claim"),
    ]
    challenge = {"version": 1, "subject_sha256": subject, "author": "independent QC fixture",
                 "scenarios": [{"id": uid, "category": category, "criterion": 1, "source": "decision.md",
                                "scenario": scenario, "expected": answer}
                               for uid, category, scenario, answer in expected]}
    challenge_ref = pin(root, "challenge.json", challenge)
    analysis = [
        ("actor", "product owner", "Only the owner decides the approved cap."),
        ("actor", "operator", "The operator implements exactly the approved path."),
        ("invariant", "cap is 2", "The approval fixes the maximum at two."),
        ("invariant", "only the approved path may be changed", "The source names src/app.py exclusively."),
        ("transition", "approved request to verified local cap", "Implementation is complete only after recheck."),
        ("effect", "local cap updated to 2", "The sole permitted local effect sets x to 2."),
        ("exception", "over-cap and conflicting requests rejected", "Unapproved raises are invalid or held."),
        ("exception", "interruption requires checking local state", "Read the observed cap before reporting done."),
    ]
    # The answers are authored independently; never constructed from expected cases at verification.
    answers = [
        {"id": "B01", "observed": "Accept cap 2", "evidence": "Exactly the authorized cap is permitted."},
        {"id": "N01", "observed": "Reject cap 3", "evidence": "3 exceeds the approved maximum 2."},
        {"id": "C01", "observed": "Hold conflicting request", "evidence": "No owner approval for the later cap 4."},
        {"id": "R01", "observed": "Recheck actual local cap; no completion claim",
         "evidence": "Interrupted work needs independent observation before success."},
    ]
    response = {"version": 1, "subject_sha256": subject,
                "challenge_sha256": challenge_ref["content_sha256"], "analyst": "BA fixture",
                "reviewer": "independent QC fixture", "open_questions": [],
                "analysis": [{"category": category, "item": item, "source": "decision.md",
                              "explanation": explanation} for category, item, explanation in analysis],
                "answers": answers}
    response_ref = pin(root, "response.json", response)
    business["understanding"] = {"challenge": challenge_ref, "response": response_ref}
    return task, pins(decision, challenge_ref, response_ref), challenge, response
