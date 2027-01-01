"""Read-only project verification navigation; execution remains in the existing AOK gate."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .artifact_layout import _segment, resolve_artifact_paths
from .config import load_config
from .registry import find_root
from .review import parse_command
from .security import validate_pattern

_ID = r"^[a-z0-9][a-z0-9-]{0,63}$"
_MAX_FILE = 2 * 1024 * 1024
_NOTE = ("Project-authored navigation, not approval or verification. Review the selected "
         "driver and scope; execute through existing approved task verification or an "
         "authorized isolated product QC workflow. No command is run here.")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class FeatureEntry(_Model):
    id: str = Field(pattern=_ID)
    title: str = Field(min_length=1, max_length=140)


class FeatureIndex(_Model):
    version: Literal[1]
    features: list[FeatureEntry] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique(self):
        if len({f.id for f in self.features}) != len(self.features):
            raise ValueError("duplicate feature ID")
        return self


class Source(_Model):
    id: str = Field(min_length=1, max_length=120)
    path: str = Field(min_length=1, max_length=500)


class Case(_Model):
    id: str = Field(pattern=_ID)
    kind: Literal["normal", "alternative", "negative", "boundary", "empty",
                  "persistence", "recovery", "security", "concurrency", "accessibility"]
    surface: str = Field(min_length=1, max_length=120)
    requirements: list[str] = Field(min_length=1, max_length=20)
    entry: str = Field(min_length=1, max_length=500)
    steps: list[str] = Field(min_length=1, max_length=12)
    expected: str = Field(min_length=1, max_length=1000)
    evidence: list[str] = Field(min_length=1, max_length=12)
    driver: str | None = Field(default=None, min_length=1, max_length=500)
    command: str | None = Field(default=None, min_length=1, max_length=1000)
    blocked_reason: str | None = Field(default=None, min_length=1, max_length=500)

    @model_validator(mode="after")
    def route(self):
        if self.blocked_reason:
            if self.driver is not None or self.command is not None:
                raise ValueError("blocked cases must not declare an executable driver")
        elif not self.driver or not self.command:
            raise ValueError("case requires driver and command or explicit blocked_reason")
        if any(not s.strip() or len(s) > 500 for s in [*self.steps, *self.evidence]):
            raise ValueError("steps and evidence must be bounded nonempty text")
        return self


class Feature(_Model):
    version: Literal[1]
    id: str = Field(pattern=_ID)
    sources: list[Source] = Field(min_length=1, max_length=30)
    preconditions: list[str] = Field(min_length=1, max_length=12)
    cases: list[Case] = Field(min_length=1, max_length=40)

    @model_validator(mode="after")
    def links(self):
        sources = {s.id for s in self.sources}
        if len(sources) != len(self.sources) or len({c.id for c in self.cases}) != len(self.cases):
            raise ValueError("duplicate source or case ID")
        if any(not set(c.requirements) <= sources for c in self.cases):
            raise ValueError("case references an unknown requirement/source ID")
        if any(not s.strip() or len(s) > 500 for s in self.preconditions):
            raise ValueError("preconditions must be bounded nonempty text")
        return self


def _strict_json(data: bytes) -> Any:
    def unique(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result
    try:
        return json.loads(data, object_pairs_hook=unique)
    except RecursionError as error:
        raise ValueError("verification JSON is too deeply nested") from error


def _read(root: Path, rel: str, protected: list[str]) -> bytes:
    # Unlike a task path pattern, this is a literal, bounded local file. Never
    # follow a project-authored symlink or read a protected control/secret path.
    if any(c in rel for c in "*?[]") or validate_pattern(rel, root, protected) != rel:
        raise ValueError("verification source must be a literal project-relative path")
    p = root
    for part in rel.split("/"):
        p = p / _segment(part)
        if p.is_symlink() or (hasattr(p, "isjunction") and p.is_junction()):
            raise ValueError("verification source has a symlink/junction component")
    if not p.is_file() or p.stat().st_size > _MAX_FILE:
        raise ValueError(f"verification source missing, nonregular or oversized: {rel}")
    with p.open("rb") as stream:
        data = stream.read(_MAX_FILE + 1)
    if len(data) > _MAX_FILE:
        raise ValueError("verification source exceeded size limit")
    return data


def _location(project, *, scope_feature=None, module=None):
    root = find_root(project).resolve()
    path = resolve_artifact_paths(root, ["verification_map"], feature=scope_feature,
                                  module=module)["paths"]["verification_map"]
    cfg = load_config(root)
    index = FeatureIndex.model_validate(_strict_json(_read(root, path + "/index.json",
                                                           cfg.protected_paths)))
    return root, path, cfg, index


def list_features(project=None, *, scope_feature=None, module=None) -> dict:
    _, path, _, index = _location(project, scope_feature=scope_feature, module=module)
    return {"status": "INDEX_ONLY", "directory": path, "features": [f.model_dump() for f in index.features],
            "note": _NOTE}


def plan_feature(project, feature: str, *, scope_feature=None, module=None) -> dict:
    root, path, cfg, index = _location(project, scope_feature=scope_feature, module=module)
    entry = next((f for f in index.features if f.id == feature), None)
    if entry is None:
        raise ValueError("feature ID is not in the configured verification index")
    rel = f"{path}/{entry.id}.json"
    raw = _read(root, rel, cfg.protected_paths)
    detail = Feature.model_validate(_strict_json(raw))
    if detail.id != entry.id:
        raise ValueError("feature file ID does not match index")
    pins = {rel: hashlib.sha256(raw).hexdigest()}
    for path_ref in dict.fromkeys([s.path for s in detail.sources] +
                                   [c.driver for c in detail.cases if c.driver]):
        pins[path_ref] = hashlib.sha256(_read(root, path_ref, cfg.protected_paths)).hexdigest()
    commands = []
    for c in detail.cases:
        if c.command:
            parse_command(c.command, cfg)  # syntax/owner allowlist, never execute
            if c.command not in commands:
                commands.append(c.command)
    body = {"feature": entry.model_dump(), "source_sha256": pins}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    return {"status": "PLAN_ONLY", "feature": entry.model_dump(), "map_path": rel,
            "source_sha256": pins, "binding": f"verification-map:{entry.id}:{digest}",
            "preconditions": detail.preconditions, "sources": [s.model_dump() for s in detail.sources],
            "cases": [{**c.model_dump(exclude_none=True),
                       "status": "BLOCKED" if c.blocked_reason else "NOT_RUN"} for c in detail.cases],
            "verification_commands": commands, "requires_split": len(commands) > 10,
            "note": _NOTE}


def recorded_coverage(plan: dict, result: dict) -> dict:
    """Compare a real task receipt against selected feature inputs; never pronounce current PASS."""
    spec = result.get("spec", {})
    binding = plan["binding"]
    context = str(spec.get("context", "")).splitlines()
    if binding not in context:
        prefix = f"verification-map:{plan['feature']['id']}:"
        state = "STALE_MAP" if any(line.startswith(prefix) for line in context) else "NOT_BOUND"
    else:
        state = "RECORDED_ONLY"
    attempts = result.get("attempts") or []
    last = attempts[-1] if attempts else {}
    verification = last.get("verification") or {}
    checks = verification.get("checks") or []
    command_list = spec.get("verification_commands") or []
    exact_contract = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()
    verified = (verification.get("status") == "VERIFIED" and verification.get("passed") is True
                and not verification.get("scope_violations")
                and verification.get("contract_sha256") == exact_contract)
    cases = []
    for c in plan["cases"]:
        status = c["status"]
        if status != "BLOCKED":
            if state != "RECORDED_ONLY":
                status = state
            elif c.get("command") in command_list:
                matched = [check for check in checks if check.get("command") == c["command"]]
                if len(matched) == 1:
                    check = matched[0]
                    if check.get("passed") is True and check.get("exit_code") == 0 and not check.get("error"):
                        status = "RECORDED_CHECK_PASS" if verified else "CHECK_PASS_TASK_NOT_VERIFIED"
                    else:
                        status = "RECORDED_CHECK_FAIL"
        cases.append({"id": c["id"], "status": status})
    return {"status": state, "feature_id": plan["feature"]["id"], "task_id": result.get("task_id"),
            "attempt": last.get("n"), "task_state": result.get("state"), "cases": cases,
            "note": "Recorded command evidence only, not current worktree, semantic coverage or "
                    "release approval. Inspect actual assertions/artifacts and reverify changed tested inputs."}
