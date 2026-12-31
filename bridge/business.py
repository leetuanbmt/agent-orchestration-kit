"""Owner-approved business understanding evidence checked before design/edit execution.

A deterministic evidence/traceability gate, not a claim of model comprehension.
The owner approves two separate artifacts: independent expected scenarios, and a
reviewed assessment with observed answers. The agent cannot grant that authority.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .config import BridgeConfig
from .models import (BUSINESS_IMPACT_INTENTS, READ_ONLY_INTENTS, BusinessContract,
                     BusinessEvidencePin, TaskSpec, Text)
from .security import guard_matches, validate_pattern

_CATEGORY = Literal["boundary", "negative", "conflict", "recovery"]
_ANALYSIS = {"actor": "actors", "invariant": "invariants", "transition": "transitions",
             "effect": "effects", "exception": "exceptions"}
_CATEGORIES = {"boundary", "negative", "conflict", "recovery"}
_MAX_BYTES = 2 * 1024 * 1024
_SUBJECT_FIELDS = ("objective", "context", "scope", "kind", "allowed_paths",
                   "excluded_paths", "acceptance_criteria", "verification_commands",
                   "external_effect")


class _Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class ChallengeScenario(_Evidence):
    id: Text
    category: _CATEGORY
    criterion: int = Field(ge=1)
    source: Text
    scenario: Text
    expected: Text


class ChallengeSuite(_Evidence):
    version: Literal[1]
    subject_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    author: Text
    scenarios: list[ChallengeScenario] = Field(min_length=4, max_length=60)


class SourcedAnalysis(_Evidence):
    category: Literal["actor", "invariant", "transition", "effect", "exception"]
    item: Text
    source: Text
    explanation: Text


class ChallengeAnswer(_Evidence):
    id: Text
    observed: Text
    evidence: Text


class UnderstandingResponse(_Evidence):
    version: Literal[1]
    subject_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    challenge_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    analyst: Text
    reviewer: Text
    open_questions: list[Text] = Field(max_length=30)
    analysis: list[SourcedAnalysis] = Field(min_length=1, max_length=140)
    answers: list[ChallengeAnswer] = Field(min_length=4, max_length=60)


def _spec(value: TaskSpec | dict[str, Any]) -> TaskSpec:
    return value if isinstance(value, TaskSpec) else TaskSpec.model_validate(value)


def needs_understanding(spec: TaskSpec) -> bool:
    """Typed material changes, and other editing tasks explicitly carrying business rules."""
    return spec.kind in BUSINESS_IMPACT_INTENTS or (
        spec.business is not None and spec.kind not in READ_ONLY_INTENTS)


def business_subject_sha256(spec: TaskSpec | dict[str, Any]) -> str:
    """Stable business subject digest excluding its evidence pointer and runtime routing.

    Digest the same normalized TaskSpec at authoring and execution. Exclude task/workflow
    IDs, dependencies and risk (runtime routing/risk floor), not objective/rules/scope.
    """
    task = _spec(spec)
    if task.business is None:
        raise ValueError("business subject requires a business contract")
    subject = {key: getattr(task, key) for key in _SUBJECT_FIELDS}
    for key in ("allowed_paths", "excluded_paths"):
        subject[key] = [str(PurePosixPath(path.strip())) for path in subject[key]]
    if task.external_effect is not None:
        subject["external_effect"] = task.external_effect.model_dump()
    subject["business"] = task.business.model_dump(exclude={"understanding"})
    encoded = json.dumps(subject, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _approved_bytes(root: Path, cfg: BridgeConfig, pin: BusinessEvidencePin,
                    current_cfg: BridgeConfig | None = None) -> bytes:
    """Check owner pin, canonical path and actual bytes, not task-reported SHA alone."""
    for config in (cfg, current_cfg) if current_cfg is not None else (cfg,):
        approved = config.business_sources.get(pin.source)
        if (approved is None or approved.sha256 != pin.content_sha256
                or approved.authority != pin.authority):
            raise ValueError(f"business source is not owner-approved: {pin.source}")
    source = pin.source
    try:
        canonical = validate_pattern(source, root, [*cfg.protected_paths,
                                    *(current_cfg.protected_paths if current_cfg is not None else [])])
    except ValueError as exc:
        raise ValueError("business source must be an approved non-protected project file") from exc
    if canonical != source or any(c in source for c in "*?[]"):
        raise ValueError("business source must be a canonical literal project-relative path")
    path = root / source
    # A symlinked parent can alias a file outside its declared protection/scope.
    paths = (path, *path.parents)
    try:
        if (any(part.is_symlink() for part in paths if part != root and part.is_relative_to(root))
                or not path.resolve(strict=True).is_relative_to(root.resolve())
                or not path.is_file()):
            raise ValueError(f"business source unavailable: {source}")
        with path.open("rb") as stream:
            data = stream.read(_MAX_BYTES + 1)
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"business source unavailable: {source}") from exc
    if len(data) > _MAX_BYTES:
        raise ValueError(f"business source unavailable: {source}")
    if hashlib.sha256(data).hexdigest() != pin.content_sha256:
        raise ValueError(f"business source content changed: {source}; refresh approval")
    return data


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _parse_evidence(data: bytes, cls: type[ChallengeSuite] | type[UnderstandingResponse]) -> Any:
    try:
        return cls.model_validate(json.loads(data, object_pairs_hook=_unique_pairs))
    except (ValueError, UnicodeError, ValidationError) as exc:
        # Do not echo source/answer contents through job or MCP error logs.
        raise ValueError(f"malformed business understanding evidence: {cls.__name__}") from exc


def business_evidence_paths(spec: dict[str, Any]) -> list[str]:
    """Exact read-only business evidence files for executor scope and prompt."""
    contract = spec.get("business")
    if not contract:
        return []
    paths = [decision["source"] for decision in contract.get("decisions", [])]
    refs = contract.get("understanding")
    if refs:
        paths.extend(refs[key]["source"] for key in ("challenge", "response"))
    return paths


def validate_business(root: Path, cfg: BridgeConfig, spec: TaskSpec | dict[str, Any],
                      current_cfg: BridgeConfig | None = None) -> None:
    """Fail closed at submission, before execution/resume and at acceptance.

    Legacy technical tasks without a business contract are unaffected. A read-only
    assessment can collect evidence before approval, but cannot authorize a design
    or implementation. A material or other business editing task needs both pins.
    """
    # Preserve technical/legacy task runtime behavior: a proof-free non-business
    # task does not need revalidation as a new submission on every boundary.
    if isinstance(spec, dict):
        if spec.get("business") is None and spec.get("kind", "routine") not in BUSINESS_IMPACT_INTENTS:
            return
    task = _spec(spec)
    contract: BusinessContract | None = task.business
    if contract is None:
        return
    sources = {d.source: BusinessEvidencePin(source=d.source,
                content_sha256=d.content_sha256, authority=d.authority) for d in contract.decisions}
    if len(sources) != len(contract.decisions):
        raise ValueError("duplicate business decision source")
    for pin in sources.values():
        _approved_bytes(root, cfg, pin, current_cfg)
    if not needs_understanding(task) and contract.understanding is None:
        return
    refs = contract.understanding
    if refs is None or not contract.exceptions:
        raise ValueError("business understanding gate requires owner-approved challenge and response "
                         "evidence and explicit exceptions; legacy contract must be resubmitted")
    artifact_paths = [*sources, refs.challenge.source, refs.response.source]
    # Reject path aliases conservatively, including case and Unicode variants.
    for index, source in enumerate(artifact_paths):
        if any(guard_matches(source, [other]) or guard_matches(other, [source])
               for other in artifact_paths[:index]):
            raise ValueError("business understanding requires distinct decision, challenge and response files")
    if task.kind not in READ_ONLY_INTENTS and any(
            guard_matches(source, task.allowed_paths) for source in artifact_paths):
        raise ValueError("business evidence paths must be outside the task's allowed write scope")
    challenge = _parse_evidence(_approved_bytes(root, cfg, refs.challenge, current_cfg), ChallengeSuite)
    response = _parse_evidence(_approved_bytes(root, cfg, refs.response, current_cfg), UnderstandingResponse)
    subject = business_subject_sha256(task)
    if challenge.subject_sha256 != subject or response.subject_sha256 != subject:
        raise ValueError("business understanding subject changed; reassess and obtain new owner approval")
    if response.challenge_sha256 != refs.challenge.content_sha256:
        raise ValueError("business understanding response references a different challenge snapshot")
    if response.open_questions:
        raise ValueError("business understanding unresolved questions; hold design/implementation")
    if response.analyst.casefold() in {challenge.author.casefold(), response.reviewer.casefold()}:
        raise ValueError("business understanding requires independent author/reviewer and analyst labels")
    required = {(category, item) for category, field in _ANALYSIS.items()
                for item in getattr(contract, field)}
    actual = [(item.category, item.item) for item in response.analysis]
    if set(actual) != required or len(set(actual)) != len(actual):
        raise ValueError("business understanding analysis must cover every actor, invariant, "
                         "transition, effect and exception exactly once")
    if any(item.source not in sources for item in response.analysis):
        raise ValueError("business understanding analysis must reference pinned decision sources")
    cases = {case.id: case for case in challenge.scenarios}
    answers = {answer.id: answer for answer in response.answers}
    if len(cases) != len(challenge.scenarios) or len(answers) != len(response.answers) or cases.keys() != answers.keys():
        raise ValueError("business understanding requires unique challenges and exactly one answer per challenge")
    if {case.category for case in cases.values()} != _CATEGORIES:
        raise ValueError("business understanding challenges require boundary, negative, conflict and recovery")
    if {case.criterion for case in cases.values()} != set(range(1, len(task.acceptance_criteria) + 1)):
        raise ValueError("business understanding challenges must cover every acceptance criterion")
    if any(case.source not in sources for case in cases.values()):
        raise ValueError("business understanding challenges must reference pinned decision sources")
    if any(case.expected != answers[key].observed for key, case in cases.items()):
        raise ValueError("business understanding challenge mismatch; hold design/implementation")
