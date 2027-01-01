"""Task contract and the task state machine (states, transitions, who may make them)."""

from __future__ import annotations

from enum import StrEnum
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class State(StrEnum):
    BACKLOG = "BACKLOG"
    READY = "READY"
    RUNNING = "RUNNING"
    VERIFYING = "VERIFYING"
    REVIEW = "REVIEW"
    APPROVED = "APPROVED"
    DONE = "DONE"
    BLOCKED = "BLOCKED"
    REWORK = "REWORK"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    PAUSED = "PAUSED"


class Actor(StrEnum):
    BRIDGE = "bridge"  # automatic, driven by execution/verification outcomes and workflows
    CLIENT = "client"  # whoever calls the MCP tools or the CLI (often an interactive agent)
    AGENT = "agent"  # a configured agent's structured decision (planner, reviewer)
    HUMAN = "human"  # interactive TTY confirmation only


S, A = State, Actor
TERMINAL = frozenset({S.DONE, S.CANCELLED, S.BLOCKED})
ACTIVE = frozenset({S.RUNNING, S.VERIFYING})

# (from, to) -> actors allowed to make the move. Anything absent is illegal.
TRANSITIONS: dict[tuple[State, State], frozenset[Actor]] = {
    (S.BACKLOG, S.READY): frozenset({A.BRIDGE}),
    # The bridge starts runs itself only inside a workflow it is driving.
    (S.READY, S.RUNNING): frozenset({A.CLIENT, A.BRIDGE}),
    (S.REWORK, S.RUNNING): frozenset({A.CLIENT, A.BRIDGE}),
    (S.FAILED, S.RUNNING): frozenset({A.CLIENT, A.BRIDGE}),
    (S.PAUSED, S.RUNNING): frozenset({A.CLIENT, A.BRIDGE}),
    (S.RUNNING, S.VERIFYING): frozenset({A.BRIDGE}),
    (S.RUNNING, S.FAILED): frozenset({A.BRIDGE}),
    (S.RUNNING, S.PAUSED): frozenset({A.BRIDGE}),
    (S.RUNNING, S.BLOCKED): frozenset({A.BRIDGE}),
    (S.VERIFYING, S.REVIEW): frozenset({A.BRIDGE}),
    (S.VERIFYING, S.REWORK): frozenset({A.BRIDGE}),
    (S.VERIFYING, S.BLOCKED): frozenset({A.BRIDGE}),
    (S.VERIFYING, S.PAUSED): frozenset({A.BRIDGE}),
    # BRIDGE approves only when the workflow has no review stage (deterministic gates).
    (S.REVIEW, S.APPROVED): frozenset({A.CLIENT, A.AGENT, A.BRIDGE}),
    (S.REVIEW, S.REWORK): frozenset({A.CLIENT, A.AGENT}),
    (S.REVIEW, S.BLOCKED): frozenset({A.CLIENT, A.AGENT}),
    (S.REWORK, S.BLOCKED): frozenset({A.CLIENT, A.BRIDGE}),
    (S.FAILED, S.BLOCKED): frozenset({A.CLIENT, A.BRIDGE}),
    (S.PAUSED, S.BLOCKED): frozenset({A.CLIENT, A.BRIDGE}),
    # Low/medium risk: the bridge closes the task once its quality gates hold.
    # High risk / sensitive change: only a human closes it.
    (S.APPROVED, S.DONE): frozenset({A.BRIDGE, A.HUMAN}),
    # BLOCKED never runs again, but its work may be finished by hand: cancel closes it.
    (S.BLOCKED, S.CANCELLED): frozenset({A.CLIENT, A.HUMAN}),
}
for _s in State:
    if _s not in TERMINAL:
        TRANSITIONS[(_s, S.CANCELLED)] = frozenset({A.CLIENT, A.HUMAN})
    if _s in ACTIVE:
        # Interrupted runs (process died) are parked for a manual resume.
        TRANSITIONS.setdefault((_s, S.PAUSED), frozenset({A.BRIDGE}))


class TransitionError(ValueError):
    pass


def check_transition(src: State, dst: State, actor: Actor) -> None:
    allowed = TRANSITIONS.get((src, dst))
    if allowed is None:
        raise TransitionError(f"illegal transition {src} -> {dst}")
    if actor not in allowed:
        raise TransitionError(f"{actor} may not move a task {src} -> {dst}")


# Outcomes that mean "the environment, not the code": park the task, never auto-retry.
PAUSE_OUTCOMES = frozenset({"quota", "auth", "network", "missing_binary"})


def run_failure_state(outcome: str, used: int, max_attempts: int) -> State:
    """Where a run that ended neither "ok" nor "cancelled" goes. An environment failure pauses
    (the attempt is given back); a timeout or crash spends it, BLOCKED once the budget is gone."""
    if outcome in PAUSE_OUTCOMES:
        return S.PAUSED
    if outcome == "session_lost" and used < max_attempts:
        return S.PAUSED  # explicit new session required; this failed attempt still spends budget
    return S.BLOCKED if used >= max_attempts else S.FAILED


PROTECTED_VIOLATION = "protected file changed: "


def leftover_failure(violations: list[str]) -> str:
    """Why a task whose attempt ended early (quota, crash, timeout, shutdown) is BLOCKED: what
    it left out of scope would become the next attempt's baseline and never be checked."""
    return ("SCOPE: an interrupted attempt left changes outside the task: " + "; ".join(violations)
            + "; inspect and restore them, then create a new task")[:1000]


def verdict(violations: list[str], checks: list[dict], agent_status: str, stopped: bool,
            used: int, max_attempts: int, *, require_checks: bool = True) -> tuple[bool, State, str | None]:
    """The bridge's gate on a verified attempt: (passed, next state, failure text).

    Only a clean scope, every check passed, checks not cut short and the agent reporting
    `completed` reach REVIEW. A changed protected file (config, secrets, .git) BLOCKS: the
    worktree may now hold tampered settings, so a human looks before anything runs again.
    Anything else is REWORK, BLOCKED once the budget is gone."""
    passed = (not violations and not stopped and (bool(checks) or not require_checks)
              and all(c["passed"] for c in checks)
              and agent_status == "completed")
    if passed:
        return True, S.REVIEW, None
    failure = "; ".join(violations + (["verification required but no checks ran"] if require_checks and not checks else []) + [f"check failed: {c['command']}" for c in checks
                                      if not c["passed"]]
                        + ([f"agent status: {agent_status}"]
                           if agent_status != "completed" else []))[:1000]
    protected = [v.split(": ", 1)[1] for v in violations if v.startswith(PROTECTED_VIOLATION)]
    if protected:
        return False, S.BLOCKED, (f"PROTECTED: {', '.join(protected)}: inspect and restore "
                                  f"them, then create a new task; {failure}")[:1000]
    return False, S.REWORK if used < max_attempts else S.BLOCKED, failure


Text = Annotated[str, Field(min_length=1, max_length=1000)]
TaskKind = Literal["routine", "greenfield", "brownfield", "feature", "change_request", "bug", "bug_investigation", "refactor", "migration", "review", "security", "ui", "testing", "docs", "incident", "release_readiness"]
READ_ONLY_INTENTS = frozenset({"review", "incident", "release_readiness", "bug_investigation"})
BUSINESS_IMPACT_INTENTS = frozenset({"greenfield", "brownfield", "feature", "change_request", "ui", "security", "migration"})


def validate_read_only_effect(kind: str | None, external_effect: object | None) -> None:
    """A read-only assessment must not declare an operation that may commit externally."""
    if kind in READ_ONLY_INTENTS and external_effect is not None:
        raise ValueError(f"{kind} is read-only; declare an external effect on a separate implementation task")


class BusinessDecision(BaseModel):
    """Declared decision evidence. The source digest must be verified independently."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source: Text
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    authority: Text
    status: Literal["approved", "provisional", "unknown", "superseded"]
    capture_scope: Text
    supersedes: list[Text] = Field(default_factory=list, max_length=20)


class CriterionBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    criterion: int = Field(ge=1)
    commands: list[int] = Field(min_length=1, max_length=10)


class BusinessEvidencePin(BaseModel):
    """Reference to immutable owner-approved local evidence, not an agent assertion."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source: Text
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    authority: Text


class BusinessUnderstanding(BaseModel):
    """Independent expected scenarios and reviewed analyst response; two source pins."""
    model_config = ConfigDict(extra="forbid")
    challenge: BusinessEvidencePin
    response: BusinessEvidencePin


class BusinessContract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    flow: Text
    actors: list[Text] = Field(min_length=1, max_length=20)
    invariants: list[Text] = Field(min_length=1, max_length=30)
    transitions: list[Text] = Field(min_length=1, max_length=30)
    effects: list[Text] = Field(default_factory=list, max_length=30)
    exceptions: list[Text] = Field(default_factory=list, max_length=30)
    # Legacy records remain readable but execution requires a new, approved evidence pair.
    understanding: BusinessUnderstanding | None = Field(default=None, exclude_if=lambda value: value is None)
    decisions: list[BusinessDecision] = Field(min_length=1, max_length=30)
    open_questions: list[Text] = Field(default_factory=list, max_length=30)
    # Each numbered acceptance criterion (1-based) maps to command indexes (0-based).
    coverage: list[CriterionBinding] = Field(min_length=1, max_length=30)

    @field_validator("coverage", mode="before")
    @classmethod
    def support_mapping(cls, value):
        if isinstance(value, dict):
            return [{"criterion": int(k), "commands": v} for k, v in value.items()]
        return value


class ExternalEffect(BaseModel):
    """Opt-in risk declaration, not permission to execute outside the existing sandbox."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    operation_key: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")
    description: str = Field(min_length=1, max_length=1000)


class TaskSpec(BaseModel):
    """What the planner hands to an executor agent. The bridge assigns the task id."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    # agent pins the task to one configured agent; account is the legacy way to pin by account.
    agent: str | None = None
    account: str | None = None
    objective: str = Field(min_length=1, max_length=4000)
    context: str = Field("", max_length=20000)
    scope: str = Field("", max_length=4000)
    allowed_paths: list[str] = Field(min_length=1, max_length=50)
    excluded_paths: list[str] = Field(default_factory=list, max_length=50)
    depends_on: list[str] = Field(default_factory=list, max_length=20)
    acceptance_criteria: list[Text] = Field(min_length=1, max_length=30)
    verification_commands: list[str] = Field(default_factory=list, max_length=10)
    risk_level: Literal["low", "medium", "high"] = "low"
    kind: TaskKind = "routine"
    business: BusinessContract | None = None
    external_effect: ExternalEffect | None = Field(default=None, exclude_if=lambda value: value is None)
    timeout_s: int | None = Field(None, ge=30)
    max_attempts: int | None = Field(None, ge=1, le=5)
    sandbox: Literal["read-only", "workspace-write"] | None = None


    def apply_risk_floor(self) -> None:
        """Never downgrade material impact just because a planner declared low risk."""
        material = re.compile(r"(?<![a-z0-9])(?:auth(?:entication|orization)?|permissions?|tenants?|payments?|financial|credentials?|migration|production|deploy(?:ment)?|privacy|security|trade|trading|incident|rollback)(?![a-z0-9])", re.I)
        impact = " ".join([self.objective, self.context, self.scope, *self.allowed_paths,
                           *self.acceptance_criteria, *self.excluded_paths])
        if self.external_effect is not None or self.kind in {"security", "migration", "incident", "release_readiness", "review", "bug_investigation"} or material.search(impact):
            self.risk_level = "high"
        elif self.business is not None and self.risk_level == "low":
            self.risk_level = "medium"

    @model_validator(mode="after")
    def validate_business(self) -> "TaskSpec":
        validate_read_only_effect(self.kind, self.external_effect)
        if self.kind in BUSINESS_IMPACT_INTENTS and self.business is None:
            raise ValueError("business-impact task requires a source-backed business contract")
        if self.business is not None:
            b = self.business
            if b.open_questions or any(d.status != "approved" for d in b.decisions):
                raise ValueError("unresolved or provisional business decisions; hold dependent work")
            if (len(b.coverage) != len(self.acceptance_criteria) or {r.criterion for r in b.coverage} != set(range(1, len(self.acceptance_criteria) + 1)) or any(
                    len(set(r.commands)) != len(r.commands) or any(i < 0 or i >= len(self.verification_commands) for i in r.commands)
                    for r in b.coverage)):
                raise ValueError("each acceptance criterion must map to real verification commands")
        return self


class ReviewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: Literal["approve", "rework", "block"]
    notes: str = Field(min_length=1, max_length=8000)
