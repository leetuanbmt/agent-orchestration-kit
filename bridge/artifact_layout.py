"""Resolve owner-configured artifact directories without granting any write authority."""
from __future__ import annotations

import os
import unicodedata
from pathlib import Path
from typing import Literal, TypedDict, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator

ArtifactType = Literal[
    "requirements", "detail_design", "user_stories", "traceability",
    "architecture", "adr", "api_design", "ui_design", "module_plan", "task_plan",
    "testcase", "test_plan", "test_results", "e2e_evidence",
    "fde", "lead_review", "devops", "security",
    "business_understanding", "business_challenges", "data_design",
    "test_data", "regression_evidence", "fde_discovery", "uat", "lead_handoff",
    "runbook", "release", "incident",
    "project_overview", "frontend_common", "backend_common", "verification_map", "project_knowledge",
]
ARTIFACT_TYPES = get_args(ArtifactType)
DEFAULT_PATHS = {
    **dict.fromkeys(ARTIFACT_TYPES, "docs/artifacts"),
    "requirements": "docs/requirements",
    "detail_design": "docs/dd",
    "user_stories": "docs/user-stories",
    "traceability": "docs/traceability",
    "architecture": "docs/architecture",
    "adr": "docs/adr",
    "api_design": "docs/api",
    "ui_design": "docs/design",
    "testcase": "docs/testcase",
    "project_overview": "docs/project",
    "frontend_common": "docs/common/frontend",
    "backend_common": "docs/common/backend",
    "verification_map": "docs/verification",
    "project_knowledge": "docs/knowledge",
}
_PLACEHOLDERS = {"${feature}": "feature", "${module}": "module", "${task}": "task"}
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10)),
             *(f"{prefix}{i}" for prefix in ("COM", "LPT") for i in "¹²³")}
_NOTE = ("Artifact directory guidance only; no directories created, no permissions granted. "
         "Use reviewed task scope and acceptance criteria before writing.")


def _segment(value: str) -> str:
    # Preserve existing NFC Unicode directories and interior spaces while
    # refusing ambiguous names, device aliases, separators and wildcards.
    if (not isinstance(value, str) or not value or len(value) > 128
            or value in {".", ".."} or value.startswith(" ") or value.endswith((" ", "."))
            or unicodedata.normalize("NFC", value) != value
            or any(c in '<>:"/\\|?*[]{}$' or unicodedata.category(c).startswith("C")
                   or (c.isspace() and c != " ") for c in value)
            or value.split(".", 1)[0].upper().rstrip(" ") in _RESERVED):
        raise ValueError("artifact path components must be portable single segments "
                         "(NFC Unicode and interior spaces allowed; no devices, traversal or globs)")
    return value


def _parts(template: str) -> list[str]:
    if not isinstance(template, str) or len(template) > 1024:
        raise ValueError("artifact path template must be a relative path of at most 1024 characters")
    parts = template.split("/")
    for part in parts:
        if part not in _PLACEHOLDERS:
            _segment(part)
    return parts


class ArtifactSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    paths: dict[ArtifactType, str] = Field(default_factory=dict)

    @field_validator("paths")
    @classmethod
    def validate_templates(cls, paths: dict[ArtifactType, str]) -> dict[ArtifactType, str]:
        for template in paths.values():
            _parts(template)
        return paths

    def validate_protected(self, protected: list[str]) -> None:
        # Validate every literal template at config-check, and the concrete
        # path again during resolution when actual scope is known.
        for template in self.paths.values():
            parts = ["aok-artifact-scope" if part in _PLACEHOLDERS else part for part in _parts(template)]
            _check_protected(parts, protected)


class ArtifactPathResult(TypedDict):
    paths: dict[str, str]
    note: str


def _check_protected(parts: list[str], protected: list[str]) -> None:
    from .security import guard_matches
    # Check every component prefix for control-directory or protected ancestor.
    for depth in range(1, len(parts) + 1):
        if guard_matches("/".join(parts[:depth]), protected):
            raise ValueError("artifact directory intersects a protected/control path")


def _check_location(root: Path, parts: list[str], protected: list[str]) -> None:
    _check_protected(parts, protected)
    current = root
    for part in parts:
        current = current / part
        if current.is_symlink() or (hasattr(os.path, "isjunction") and os.path.isjunction(current)):
            raise ValueError("artifact directory has a symlink/junction component")
        if current.exists() and not current.is_dir():
            raise ValueError("artifact directory component is an existing non-directory")
    if not current.resolve().is_relative_to(root):
        raise ValueError("artifact directory escapes project root")


def _resolve(project: str | Path | None, types: list[ArtifactType], *,
             feature: str | None = None, module: str | None = None,
             task: str | None = None, inspect: bool = False
             ) -> tuple[Path, list[str], dict[str, str]]:
    """Resolve templates once; inspect can report unsafe existing candidates."""
    from .config import load_config, load_project_settings
    from .registry import find_root

    root = find_root(project).resolve()
    if not types:
        raise ValueError("select at least one artifact type")
    if any(kind not in ARTIFACT_TYPES for kind in types):
        raise ValueError("unknown artifact type")
    if len(types) != len(set(types)):
        raise ValueError("duplicate artifact type")
    scope = {"feature": feature, "module": module, "task": task}
    for value in scope.values():
        if value is not None:
            _segment(value)
    settings = load_project_settings(root)
    layout = settings.artifacts if settings is not None else ArtifactSettings()
    protected = settings.runtime.protected_paths if settings is not None else load_config(root).protected_paths
    paths: dict[str, str] = {}
    for kind in types:
        parts = []
        for part in _parts(layout.paths.get(kind, DEFAULT_PATHS[kind])):
            if part in _PLACEHOLDERS:
                name = _PLACEHOLDERS[part]
                value = scope[name]
                if value is None:
                    raise ValueError(f"artifact type {kind} requires explicit {name} scope")
                part = value
            parts.append(part)
        if not inspect:
            _check_location(root, parts, protected)
        paths[kind] = "/".join(parts)
    return root, protected, paths


def resolve_artifact_paths(project: str | Path | None, types: list[ArtifactType], *,
                           feature: str | None = None, module: str | None = None,
                           task: str | None = None) -> ArtifactPathResult:
    """Resolve requested directories from one project configuration, side-effect free."""
    _, _, paths = _resolve(project, types, feature=feature, module=module, task=task)
    return {"paths": paths, "note": _NOTE}


class ArtifactCandidate(TypedDict):
    path: str
    status: Literal["EXISTS", "MISSING", "UNSAFE"]


class ArtifactInspection(TypedDict):
    configured: str
    candidates: list[ArtifactCandidate]
    status: Literal["EXISTS", "MISSING", "ALTERNATIVE_PRESENT", "CONFLICT", "UNSAFE"]
    review_required: bool


class ArtifactInspectionResult(TypedDict):
    artifacts: dict[str, ArtifactInspection]
    note: str


def inspect_artifact_paths(project: str | Path | None, types: list[ArtifactType], *,
                           feature: str | None = None, module: str | None = None,
                           task: str | None = None) -> ArtifactInspectionResult:
    """Bounded, read-only inventory of the chosen and conventional directories.
    It cannot decide which documents are authoritative, stale, or adequate.
    """
    root, protected, paths = _resolve(project, types, feature=feature, module=module,
                                      task=task, inspect=True)
    artifacts: dict[str, ArtifactInspection] = {}
    for kind, configured in paths.items():
        flat = DEFAULT_PATHS[kind]
        candidates = [configured, flat]
        for scope in (feature, module):
            if scope is not None:
                head, tail = flat.split("/", 1)
                candidates.append(f"{head}/{scope}/{tail}")
        checks: list[ArtifactCandidate] = []
        for path in dict.fromkeys(candidates):
            try:
                _check_location(root, path.split("/"), protected)
            except (ValueError, OSError):
                checks.append({"path": path, "status": "UNSAFE"})
            else:
                checks.append({"path": path,
                               "status": "EXISTS" if (root / path).is_dir() else "MISSING"})
        existing = sum(c["status"] == "EXISTS" for c in checks)
        status: Literal["EXISTS", "MISSING", "ALTERNATIVE_PRESENT", "CONFLICT", "UNSAFE"]
        if any(c["status"] == "UNSAFE" for c in checks):
            status = "UNSAFE"
        elif existing > 1:
            status = "CONFLICT"
        elif existing and checks[0]["status"] != "EXISTS":
            status = "ALTERNATIVE_PRESENT"
        else:
            status = checks[0]["status"]
        artifacts[kind] = {"configured": configured, "candidates": checks, "status": status,
                           "review_required": status != "MISSING"}
    return {"artifacts": artifacts,
            "note": _NOTE + " Inspect bounded locations only; compare actual documents and approved sources. "
                    "No automatic fallback, selection, merge, or migration. Missing directories are expected "
                    "before greenfield authoring; missing required existing evidence remains a blocker."}
