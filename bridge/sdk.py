"""Trusted local, asynchronous Python client for the same service as CLI/MCP.

No network listener, account mutations, or human-approval methods are exposed.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from threading import Lock
from typing import Any, NotRequired, TypedDict, cast

from .artifact_layout import (resolve_artifact_paths, inspect_artifact_paths, ArtifactType,
                              ArtifactPathResult, ArtifactInspectionResult)
from .verification_map import list_features, plan_feature, recorded_coverage
from .models import BusinessContract, BusinessEvidencePin, BusinessUnderstanding, ExternalEffect, ReviewDecision, State, TaskKind, TaskSpec
from .business import business_subject_sha256
from .platforms import execution_block_reason, require_execution_host
from .registry import find_root
from .service import Bridge

__all__ = ["list_features", "plan_feature", "recorded_coverage", "resolve_artifact_paths", "inspect_artifact_paths", "ArtifactInspectionResult", "ArtifactType", "ArtifactPathResult", "BridgeClient", "TaskSpec", "ReviewDecision", "BusinessContract", "BusinessEvidencePin", "BusinessUnderstanding", "business_subject_sha256", "ExternalEffect", "State",
           "TaskSummary", "TaskStatus", "CreatedTask", "TaskResult", "WorkflowStatus", "WorkflowBrief"]


class TaskIdentity(TypedDict):
    task_id: str
    agent: str | None
    account: str | None
    workflow_id: str | None
    member: NotRequired[str | None]
    kind: NotRequired[str]
    external_effect: NotRequired[dict[str, str]]
    state: str
    runner_alive: bool | None
    objective: str
    max_attempts: int
    session_id: str | None
    failure: str | None
    needs_human_approval: bool
    review_pending: bool
    updated_at: float


class TaskSummary(TaskIdentity):
    attempts: int


class TaskStatus(TaskSummary):
    last_attempt: NotRequired[dict[str, Any]]


class CreatedTask(TaskSummary):
    duplicate: bool


class TaskResult(TaskIdentity):
    spec: dict[str, Any]
    attempts: list[dict[str, Any]]
    reviews: list[dict[str, Any]]
    handoffs: NotRequired[list[dict[str, Any]]]


class WorkflowBrief(TypedDict):
    workflow_id: str
    state: str
    planner: str
    objective: str
    counts: dict[str, int]
    tasks: list[dict[str, Any]]
    omitted: int
    workflow_reason: str
    note: str


class WorkflowStatus(TypedDict):
    workflow_id: str
    objective: str
    state: str
    planner: str
    detail: dict[str, Any] | None
    tasks: list[dict[str, Any]]


_OWNED: set[Path] = set()
_OWNED_LOCK = Lock()


class BridgeClient:
    """One owning client per project and process, tied to an async context/event loop.

    Observer clients will not mutate task state or call recovery. Native Windows and
    unsupported hosts are always observers. Background executions are stopped and
    parked by the existing Bridge shutdown before its database handles close.
    """

    def __init__(self, project: str | Path, *, observer: bool = False):
        if not str(project):
            raise ValueError("explicit project required")
        self._project = Path(project)
        self._observer = observer
        self._owned: Path | None = None
        self._bridge: Bridge | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._pending: set[asyncio.Task[Any]] = set()
        self._closing: asyncio.Task[None] | None = None

    @property
    def observer(self) -> bool:
        return self._observer or execution_block_reason() is not None

    async def __aenter__(self) -> BridgeClient:
        if self._loop is not None:
            raise RuntimeError("BridgeClient cannot be entered more than once")
        self._loop = asyncio.get_running_loop()
        self._observer = self.observer
        root = find_root(self._project)
        if not self._observer:
            with _OWNED_LOCK:
                if root in _OWNED:
                    raise RuntimeError("an SDK execution owner already exists for this project")
                _OWNED.add(root)
                self._owned = root
        try:
            self._bridge = Bridge(root, create=not self._observer)
            if not self._observer:
                self._bridge.recover()
        except BaseException:
            try:
                self._close_store()
            finally:
                self._release_owner()
            raise
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.aclose()

    def _release_owner(self) -> None:
        if self._owned is not None:
            with _OWNED_LOCK:
                _OWNED.discard(self._owned)
            self._owned = None

    def _close_store(self) -> None:
        bridge, self._bridge = self._bridge, None
        if bridge is not None:
            try:
                if bridge.store.shared is not None:
                    bridge.store.shared.close()
            finally:
                bridge.store.db.close()

    async def _close(self) -> None:
        bridge = self._bridge
        try:
            if bridge is not None:
                bridge.stop()
                # Wait for active SDK invocations, not for unrelated work of their caller tasks.
                await asyncio.gather(*self._pending, return_exceptions=True)
                await bridge.shutdown()
        finally:
            try:
                self._close_store()
            finally:
                self._release_owner()

    async def aclose(self) -> None:
        if self._loop is None:
            return
        if asyncio.get_running_loop() is not self._loop:
            raise RuntimeError("BridgeClient must close on its owning event loop")
        if self._closing is None:
            self._closing = asyncio.create_task(self._close())
        await asyncio.shield(self._closing)

    async def _invoke(self, fn: str, *args: Any, mutation: bool = False, **kwargs: Any) -> Any:
        bridge = self._bridge
        if bridge is None or self._closing is not None:
            raise RuntimeError("use BridgeClient within an active async with context")
        loop = asyncio.get_running_loop()
        if loop is not self._loop:
            raise RuntimeError("BridgeClient must be used on its owning event loop")
        if mutation:
            require_execution_host()
            if self.observer:
                raise ValueError("observer client cannot mutate tasks or workflows")
        async def operation() -> Any:
            if self._closing is not None:
                raise RuntimeError("BridgeClient is closing")
            if not self.observer:
                bridge.reload_config()
            method = getattr(bridge, fn)
            if asyncio.iscoroutinefunction(method):
                return await method(*args, **kwargs)
            return await asyncio.to_thread(method, *args, **kwargs)

        job = asyncio.create_task(operation())
        self._pending.add(job)

        def finished(task: asyncio.Task[Any]) -> None:
            self._pending.discard(task)
            if not task.cancelled():
                task.exception()  # observe exceptions even when the caller stopped waiting

        job.add_done_callback(finished)
        # Caller timeout/cancellation must not cancel a provider launch or abandon a
        # worker still using the store. Explicitly cancel_task for intentional cancellation.
        return await asyncio.shield(job)

    async def health(self) -> dict[str, Any]:
        return await self._invoke("health")

    async def list_agents(self) -> dict[str, Any]:
        return await self._invoke("list_agents")

    async def list_accounts(self) -> dict[str, Any]:
        return await self._invoke("list_accounts")

    async def usage_report(self, account: str | None = None) -> dict[str, Any]:
        return await self._invoke("usage_report", account)

    async def create_task(self, spec: TaskSpec) -> CreatedTask:
        return cast(CreatedTask, await self._invoke("create_task", spec.model_dump(mode="json", exclude_none=True),
                                                   mutation=True))

    async def execute_task(self, task_id: str) -> TaskSummary:
        return cast(TaskSummary, await self._invoke("execute_task", task_id, mutation=True))

    async def resume_task(self, task_id: str, feedback: str = "", *, fresh_session: bool = False) -> TaskSummary:
        return cast(TaskSummary, await self._invoke("resume_task", task_id, feedback,
                                                    fresh_session=fresh_session, mutation=True))

    async def task_status(self, task_id: str, *, wait_s: float = 0) -> TaskStatus:
        return cast(TaskStatus, await self._invoke("task_status", task_id, wait_s))

    async def task_result(self, task_id: str) -> TaskResult:
        return cast(TaskResult, await self._invoke("task_result", task_id))

    async def list_tasks(self, state: State | None = None, limit: int = 50) -> list[TaskSummary]:
        return cast(list[TaskSummary], await self._invoke("list_tasks", str(state) if state else None, limit))

    async def review_task(self, task_id: str, review: ReviewDecision) -> TaskSummary:
        return cast(TaskSummary, await self._invoke("review_task", task_id, review.decision,
                                                    review.notes, mutation=True))

    async def cancel_task(self, task_id: str, reason: str) -> TaskSummary:
        return cast(TaskSummary, await self._invoke("cancel_task", task_id, reason, mutation=True))

    async def plan(self, objective: str, context: str = "", *, external_effect: ExternalEffect | None = None,
                   kind: TaskKind | None = None, source_paths: list[str] | None = None) -> WorkflowStatus:
        return cast(WorkflowStatus, await self._invoke("plan", objective, context, external_effect=external_effect,
                                                        kind=kind, source_paths=source_paths, mutation=True))

    async def workflow_status(self, workflow_id: str, *, wait_s: float = 0,
                              brief: bool = False) -> WorkflowStatus | WorkflowBrief:
        return cast(WorkflowStatus | WorkflowBrief, await self._invoke("workflow_status", workflow_id, wait_s, brief=brief))

    async def run_workflow(self, workflow_id: str) -> WorkflowStatus:
        return cast(WorkflowStatus, await self._invoke("run_workflow", workflow_id, mutation=True))
