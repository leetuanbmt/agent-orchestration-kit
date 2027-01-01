"""Task runner: start a task's agent run, verify the result and hand it to review."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import time
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError

from .accounts import AccountLock, account_key
from .business import business_evidence_paths
from .orchestrator import account_owner
from .executor import REVIEW_SCHEMA, RunRequest, RunResult, build_review_prompt, describe_event
from .models import ACTIVE, READ_ONLY_INTENTS, Actor, ReviewDecision, State, leftover_failure, run_failure_state, \
    verdict
from .review import EvidenceError, content_hashes, current_head, diff, protected_after, recheck, \
    run_verification, scope_violations, touches_sensitive, verification_read_denies
from .security import PathError, guard_matches, matches, process_started, redact, redact_obj
from .state import LimitExceeded

if TYPE_CHECKING:
    from .service import Bridge
    from .state import Store


def _write_attempt_log_line(log: Any, stream: str, line: str) -> None:
    log.write(json.dumps({"ts": time.time(), "stream": stream,
                          "line": redact(line, 100000)}, ensure_ascii=False) + "\n")
    log.flush()


class TaskRunner:
    """One task run: the start gate, the agent run, verification and the review stage.

    Everything else comes from the Bridge. The account gate is reached through the Bridge's
    delegates where it has one (`_reserve`, `_record_account`, `_settle_open`, `_pick`,
    `_limit_report`), so a method replaced on the Bridge instance applies to runs too."""

    def __init__(self, bridge: Bridge):
        self.bridge = bridge

    @property
    def store(self) -> Store:
        return self.bridge.store

    def _business_error(self, spec: dict[str, Any]) -> str | None:
        if not spec.get("business"):
            return None
        try:
            self.bridge._validate_business_sources(spec)
        except (ValueError, OSError) as exc:
            return "BUSINESS_UNDERSTANDING: " + redact(str(exc), 500)
        return None

    async def _start(self, task_id: str, kind: str, prompt: str, session: str | None,
                     expect: set[State], wait: bool, actor: Actor) -> dict[str, Any]:
        b = self.bridge
        row = self.store.get(task_id)
        b._validate_business_sources(row["spec"])
        b._require_write_worktree(row["spec"].get("kind"), row["spec"].get("verification_commands", ()))
        if row["attempts"] >= b._max_attempts(row):
            row = self.store.transition(task_id, State.BLOCKED, Actor.BRIDGE,
                                        {"reason": "attempt budget exhausted"}, expect,
                                        failure="BLOCKED: attempt budget exhausted")
            return b._summary(row)
        agent = b.orch.agent(b._agent_of(row) or "")
        need = "read" if row["spec"].get("kind") in READ_ONLY_INTENTS else "write"
        if not agent.enabled or agent.adapter == "client" or not agent.can(need):
            raise ValueError(f"agent cannot execute tasks requiring {need}; reassign to an eligible agent")
        account = b._account(agent.account or "")
        availability = b.gate._refresh_account_marks(account.name, key=account_key(account))
        if availability["state"] != "available":
            raise ValueError(
                f"account {account.name} unavailable ({availability['state']}: "
                f"{availability['last_error']}). Ask the user; once they confirm it is resolved "
                f"run: aok account-clear {account.name}"
            )
        if bad := b.gate._unscopable(agent, row["spec"]):
            raise ValueError(
                f"claude-cli cannot scope writes to {bad}: Claude permission rules cannot hold "
                "',', '(', ')', quotes or whitespace. Rename the paths, or ask the user to "
                f"run: aok reassign {task_id} <codex agent>")
        if row["spec"].get("kind") not in READ_ONLY_INTENTS:
            b._hook_settings(agent)
        used = row["attempts"] + 1  # budget counter; environment failures give it back
        seq = len(self.store.attempts(task_id)) + 1  # attempt row number, never reused
        slots = b._slots(account.name)
        lock = AccountLock(account, b.cfg.lock_dir, slots)
        lock.acquire()
        try:
            usage_id = b._reserve(account.name, task_id)
        except LimitExceeded as e:
            try:
                self.store.log(task_id, Actor.BRIDGE, "limit_blocked",
                               {"account": account.name, "reason": str(e)})
            finally:
                lock.release()
            raise LimitExceeded(
                f"account {account.name} over its configured limit: {e}. It takes work again "
                "after the reset; with routing.quota_fallback enabled the bridge moves the task "
                "to another eligible agent; a human can change the limit in "
                f"{account_owner(b.orch, account.name)}") from None
        except BaseException:
            lock.release()
            raise
        try:
            # Commit the session reset together with claiming the attempt, not before
            # the lock/state gate. A crash before a new thread starts cannot revive an old ID.
            restart = kind == "resume" and session is None
            row = self.store.transition(task_id, State.RUNNING, actor,
                                        {"attempt": seq, **({"fresh_session": True} if restart else {})},
                                        expect, account_limit=slots, attempts=used,
                                        runner_pid=os.getpid(), runner_started=self.store._started,
                                        failure=None, **({"session_id": None} if restart else {}))
            self.store.start_attempt(task_id, seq, kind)
            coro = self._run(task_id, seq, used, prompt, session, lock, usage_id)
        except BaseException:
            b._settle_open(usage_id, 0.0, "actual")  # the run never started
            lock.release()
            raise
        if wait:
            await coro
        else:
            b._runs[task_id] = asyncio.create_task(coro)
        return b._summary(self.store.get(task_id))

    async def _run(self, task_id: str, n: int, used: int, prompt: str,
                   session: str | None, lock: AccountLock, usage_id: int | None = None) -> None:
        b = self.bridge
        try:
            try:
                await self._run_inner(task_id, n, used, prompt, session, lock, usage_id)
            except EvidenceError as e:  # no evidence, no verdict: pause, never pass or fail
                self._park_without_evidence(task_id, n, used, e)
            except Exception as e:  # never leave a task stuck in RUNNING/VERIFYING
                with contextlib.suppress(Exception):
                    self.store.log(task_id, Actor.BRIDGE, "error",
                                   {"error": redact(repr(e), 2000)})
                await self._rescue(task_id, e)
            finally:
                # A bridge error before the cost was known: fail closed (unknown cost). A run
                # that never reached the agent was already settled 0.0 by _run_inner.
                b._settle_open(usage_id, None, "unavailable")
                lock.release()
                # Tells a cancel_task in another process that this run let go of the account.
                with contextlib.suppress(Exception):
                    self.store.update(task_id, runner_pid=None, runner_started=None)
            if self.store.get(task_id)["state"] == State.REVIEW and not b._stopping:
                await self._review_stage(task_id)
        finally:
            b._runs.pop(task_id, None)

    async def _run_inner(self, task_id: str, n: int, used: int, prompt: str,
                         session: str | None, lock: AccountLock,
                         usage_id: int | None = None) -> None:
        b = self.bridge
        try:
            row = self.store.get(task_id)
            spec, max_att = row["spec"], b._max_attempts(row)
            agent = b.orch.agent(b._agent_of(row) or "")
            account = b._account(agent.account or "")
            adapter = b._adapter(agent.adapter)
            sandbox = ((spec.get("sandbox") or b.cfg.sandbox)
                       if agent.writes and spec.get("kind") not in READ_ONLY_INTENTS else "read-only")
            # Git-derived scope proof belongs in the same durable evidence window
            # as the baseline: a failed inventory or newly unsafe link must never
            # launch the provider, and pauses without spending the attempt budget.
            try:
                b._validate_current_allowed_paths(spec["allowed_paths"])
            except PathError as exc:
                raise EvidenceError(f"prelaunch write scope rejected: {exc}") from exc
            before = b._snapshot([*spec.get("allowed_paths", []), *spec.get("excluded_paths", [])])
            self.store.set_baseline(task_id, n, {k: before[k] for k in ("version", "head", "tree", "files", "index", "ignored", "watch", "strict_ignored")})
            log_path = b._attempt_log(task_id, n)
            log_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.chmod(log_path.parent, 0o700)
            if b.progress:
                with contextlib.suppress(Exception):
                    b.progress(f"[{task_id} #{n}] log: {log_path}")
            fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            os.chmod(log_path, 0o600)
            log_file = os.fdopen(fd, "a", encoding="utf-8")
        except BaseException:
            b._settle_open(usage_id, 0.0, "actual")  # the agent never started
            raise

        def cancelled() -> bool:
            return b._stopping or self.store.get(task_id)["state"] == State.CANCELLED

        retries = 0
        business_error = self._business_error(spec)
        if business_error:
            log_file.close()
            b._settle_open(usage_id, 0.0, "actual")
            verification = {"passed": False, "status": "BUSINESS_UNDERSTANDING_HOLD",
                            "checks": [], "scope_violations": [], "reason": business_error}
            self.store.finish_attempt(task_id, n, outcome="business_gate", verification=verification)
            if self.store.get(task_id)["state"] in ACTIVE:
                self.store.transition(task_id, State.BLOCKED, Actor.BRIDGE, verification, failure=business_error)
            return
        with log_file as log:
            def on_line(stream: str, line: str) -> None:
                _write_attempt_log_line(log, stream, line)
                if stream == "stdout" and b.progress:
                    try:
                        ev = json.loads(line)
                    except ValueError:
                        return
                    if isinstance(ev, dict) and (summary := describe_event(ev)):
                        with contextlib.suppress(Exception):
                            b.progress(f"[{task_id} #{n}] {summary}")

            recorded = False  # the last attempt already has its own ledger row
            while True:
                res: RunResult = await adapter.run(
                    RunRequest(prompt, account, sandbox, b._timeout(agent, spec.get("timeout_s")),
                               session_id=session, model=agent.model, allow_bash=agent.allow_bash and spec.get("kind") not in READ_ONLY_INTENTS,
                               hook_settings=b.cfg.claude_hook_settings
                               if agent.adapter == "claude-cli" and spec.get("kind") not in READ_ONLY_INTENTS else None,
                               write_paths=spec["allowed_paths"],
                               deny_paths=[*spec.get("excluded_paths", []),
                                           *b.cfg.protected_paths, *business_evidence_paths(spec)],
                               read_deny=b._account_homes(),
                               keep_fds=() if (lock_fd := lock.fileno()) is None else (lock_fd,)),
                    on_start=lambda pid: self.store.update(task_id, codex_pid=pid,
                                                            codex_started=process_started(pid)),
                    on_session=lambda sid: self.store.update(task_id, session_id=sid),
                    should_cancel=cancelled, on_line=on_line,
                )
                # Recognize only a precise provider refusal of a requested thread,
                # before any new session ID was established. Unknown errors remain crashes.
                if (session and res.outcome == "crash" and not res.session_id
                        and res.error.strip().casefold() in {"thread not found", "session not found"}):
                    res.outcome = "session_lost"
                if res.session_id:
                    session = res.session_id
                    self.store.update(task_id, session_id=session, codex_pid=None,
                                      codex_started=None)
                if res.outcome == "network" and not spec.get("external_effect") and retries < b.cfg.network_retries:
                    # A failed attempt still costs: charge it on its own row, then retry only
                    # while the account stays within its limits.
                    charged = b._record_account(account.name, res, None, task_id)
                    report = b._limit_report(account.name)
                    if report["status"] == "limited":
                        self.store.log(task_id, Actor.BRIDGE, "limit_blocked",
                                       {"account": account.name, "reason": report["reason"],
                                        "retry": True})
                        recorded = charged
                        break
                    retries += 1
                    self.store.log(task_id, Actor.BRIDGE, "retry", {"error": res.error,
                                                                     "n": retries})
                    await asyncio.sleep(b.cfg.retry_backoff_s)
                    if business_error := self._business_error(spec):
                        recorded = charged
                        break
                    continue
                break

        if recorded:
            # Charged above on its own row: release the reservation instead of charging twice.
            b._settle_open(usage_id, 0.0, "actual")
        else:
            b._record_account(account.name, res, usage_id, task_id)
        changes = diff(b.root, before, b.cfg.protected_paths)
        record = dict(exit_code=res.exit_code, outcome=res.outcome, session_id=res.session_id,
                      # The executor writes its report: stored and shown, so redacted like its text.
                      final=redact_obj(res.final) if res.final else {"raw": res.final_text[-3000:]},
                      usage=res.usage,
                      stderr_tail=res.stderr_tail, changes=changes)

        # An authority revocation or evidence change must stop the task before any checks,
        # regardless of the executor's success report or failure/retry outcome.
        business_error = business_error or self._business_error(spec)
        if business_error:
            violations = self._scope(task_id, n, spec, changes)
            record["verification"] = {"passed": False, "status": "BUSINESS_UNDERSTANDING_HOLD",
                                      "checks": [], "scope_violations": violations,
                                      "reason": business_error, **protected_after(b.root, violations)}
            self.store.finish_attempt(task_id, n, **record)
            if self.store.get(task_id)["state"] in ACTIVE:
                self.store.transition(task_id, State.BLOCKED, Actor.BRIDGE, record["verification"],
                                      failure=business_error, needs_human=1)
            return

        if res.outcome != "ok":
            # An attempt that ends early is never verified, and whatever it changed becomes the
            # next attempt's baseline: changes out of scope must stop the task now.
            leftover = self._scope(task_id, n, spec, changes)
            if leftover:
                record["verification"] = {"passed": False, "scope_violations": leftover,
                                          "checks": [], "interrupted": True,
                                          **protected_after(b.root, leftover)}
            self.store.finish_attempt(task_id, n, **record)
            if touches_sensitive(self._all_touched(task_id, n, changes["files"]), b.cfg):
                self.store.update(task_id, needs_human=1)  # latched for the final approval
            if leftover and self.store.get(task_id)["state"] in ACTIVE:
                self.store.transition(task_id, State.BLOCKED, Actor.BRIDGE,
                                      {"outcome": res.outcome, "scope_violations": leftover},
                                      failure=leftover_failure(leftover))
                return
        if res.outcome == "cancelled":
            self._park_if_stopping(task_id, used)
            return
        if res.outcome != "ok":
            if spec.get("external_effect") and self.store.get(task_id)["state"] in ACTIVE:
                self.store.transition(task_id, State.PAUSED, Actor.BRIDGE,
                                      {"outcome": res.outcome, "external_effect_status": "UNKNOWN"},
                                      failure="EXTERNAL_EFFECT: outcome uncertain; human reconciliation required")
                return
            dst = run_failure_state(res.outcome, used, max_att)
            failure = f"{res.outcome.upper()}: {res.error}"[:1000]
            if res.outcome == "session_lost":
                failure = f"SESSION_LOST: {res.error}; use explicit fresh-session recovery if attempts remain"
            if dst == State.PAUSED and res.outcome != "session_lost":
                # The attempt did not consume work budget when the environment failed.
                self.store.transition(task_id, dst, Actor.BRIDGE, {"error": res.error},
                                      failure=failure, attempts=used - 1)
            else:  # timeout / crash
                self.store.transition(task_id, dst, Actor.BRIDGE, {"outcome": res.outcome},
                                      failure=failure)
            return

        await self._verify_completed(task_id, n, used, row, before, changes, record, cancelled)

    async def _verify_completed(self, task_id: str, n: int, used: int, row: dict,
                                before: dict, changes: dict, record: dict, cancelled) -> None:
        """Shared verification pipeline for a completed executor step."""
        b = self.bridge
        spec, max_att = row["spec"], b._max_attempts(row)
        enforce = "review" not in b.orch.workflow.stages
        self.store.transition(task_id, State.VERIFYING, Actor.BRIDGE, {"attempt": n})
        violations = self._scope(task_id, n, spec, changes)
        agent_status = (record.get("final") or {}).get("status", "unknown")
        if spec.get("external_effect"):
            # A supposedly local acceptance command can itself cause the operation again.
            # Never automatically execute checks/review/rework for a declared effect task.
            # Keep scope evidence and the unverified provider report for separate assessment.
            record["verification"] = {"passed": False, "status": "EXTERNAL_EFFECT_HOLD",
                                      "scope_violations": violations, "checks": [],
                                      "agent_status": agent_status,
                                      "skipped": "separate independent verification required",
                                      **protected_after(b.root, violations)}
            self.store.finish_attempt(task_id, n, **record)
            if self.store.get(task_id)["state"] == State.VERIFYING:
                self.store.transition(task_id, State.BLOCKED if violations else State.PAUSED,
                                      Actor.BRIDGE, record["verification"],
                                      failure=leftover_failure(violations) if violations else
                                      "EXTERNAL_EFFECT: independently reconcile; separate verification required",
                                      needs_human=1)
            return
        # Checks cannot change the outcome of a run that gave up without touching anything, and
        # can take many minutes.
        skipped = ("agent reported blocked and changed nothing"
                   if agent_status == "blocked" and not changes["files"]
                   and not changes["head_changed"] else None)
        if violations:
            skipped = "scope violated before verification"
        commands = ([] if skipped or "test" not in b.orch.workflow.stages
                    else spec.get("verification_commands", []))
        if b.progress and commands:
            with contextlib.suppress(Exception):
                b.progress(f"[{task_id} #{n}] verifying ({len(commands)} commands)")
        def check_started(pid: int | None) -> None:  # recover() kills it if this runner dies
            self.store.update(task_id, codex_pid=pid,
                              codex_started=process_started(pid) if pid else None)

        flow = b.orch.workflow
        checks = (await run_verification(commands, b.root, b.cfg, should_cancel=cancelled,
                                         on_start=check_started, confine=flow.verify_sandbox,
                                         writable=flow.verify_writable,
                                         read_deny=verification_read_denies(
                                             b.root, b._account_homes(),
                                             b.cfg.credential_paths)) if commands else [])
        stopped = cancelled()  # checks cut short (or never started) prove nothing
        touched, later = changes["files"], []
        verified_manifest = changes.get("manifest")
        if commands:  # the checks ran code in the worktree: judge what they changed too
            final = recheck(b.root, before, changes, b.cfg)
            touched, later = final["files"], final["changed_by_verification"]
            verified_manifest = final["manifest"]
            violations = self._scope(task_id, n, spec, final, files=touched,
                                     enforce_ignored=enforce,
                                     verification_ignored=[f for f in final["ignored_files"]
                                                           if f not in changes["ignored_files"]])
            violations += [f"verification changed tested input: {f}" for f in final["invalidated"]
                           if not any(f in v for v in violations)]
        if commands and final.get("index_changed") and not any("git index changed" in v for v in violations):
            violations.append("git index changed during task; restore staged content and reverify")
        business_error = self._business_error(spec)
        if business_error:
            violations.append(business_error)
        # A deliberate review-only route is not a passing deterministic test; it waits for the client.
        review_only = not commands and "review" in b.orch.workflow.stages and not violations and not skipped
        passed, dst, failure = verdict(violations, checks, agent_status, stopped, used, max_att,
                                       require_checks=not review_only)
        if business_error:
            passed, dst, failure = False, State.BLOCKED, business_error
        record["verification"] = {"passed": passed and bool(checks),
                                  "contract_sha256": hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest(),
                                  "status": ("BUSINESS_UNDERSTANDING_HOLD" if business_error else
                                             "REVIEW_ONLY" if passed and review_only else
                                             "VERIFIED" if passed else "FAILED"),
                                  "scope_violations": violations,
                                  "scope_assurance": "SNAPSHOT_ONLY",
                                  "workspace_policy": ("LINKED_WORKTREE_REQUIRED" if b.cfg.require_linked_worktree
                                                       else "EXCLUSIVE_WRITER_REQUIRED"),
                                  "checks": checks, "agent_status": agent_status,
                                  **({"changed_by_verification": later} if later else {}),
                                  **({"skipped": skipped} if skipped else {}),
                                  **({"interrupted": True} if stopped else {}),
                                  **protected_after(b.root, violations)}
        # What a later approval is bound to: the verified content of every file the attempt touched.
        # Earlier attempts' files stay part of the evidence, and their out-of-scope leftovers
        # stay violations: `_scope` judges them against the task's first baseline.
        touched_all = self._all_touched(task_id, n, touched)
        if verified_manifest is not None and not violations:
            changes["after_hashes"] = content_hashes(b.root, touched_all)
            changes["verified_manifest"] = verified_manifest
            changes["verified_head"] = current_head(b.root)
        # Do not retain redundant manifest data in the public patch/evidence output.
        changes.pop("manifest", None)
        self.store.finish_attempt(task_id, n, **record)
        needs_human = bool(row["needs_human"]) or review_only or touches_sensitive(touched_all, b.cfg)
        if self._park_if_stopping(task_id, used):
            return  # stopped while verifying: the checks were cut short, not failed
        if self.store.get(task_id)["state"] != State.VERIFYING:
            return  # cancelled while verifying
        self.store.transition(task_id, dst, Actor.BRIDGE, record["verification"],
                              failure=failure, needs_human=int(needs_human))

    async def resume_prompt_verification(self, task_id: str, mode: str, *, wait: bool = False) -> dict:
        """Continue an interrupted check of the exact completed literal edit, never its provider.

        A completed durable attempt and unchanged whole-manifest proof are mandatory. An
        abrupt crash before that receipt is written has no proof and cannot use this path.
        """
        from .prompt_session import PromptSession

        b = self.bridge
        session = PromptSession(b, mode)
        if session.pending is not None or session.mode != mode:
            raise ValueError("resolve the pending decision and restore the exact run mode before resuming")
        row = self.store.get(task_id)
        if row["state"] != State.PAUSED or row["runner_pid"] or row["codex_pid"] or task_id in b._runs:
            raise ValueError("verification resume requires a parked, quiescent task")
        b._assert_current_config()
        b._refuse_tampered_git()
        session._require_verifier()
        binding = session._binding(task_id)
        spec = row["spec"]
        path = binding["path"]
        if (spec.get("kind") != "routine" or spec.get("risk_level") != "low"
                or spec.get("business") or spec.get("external_effect")
                or spec.get("allowed_paths") != [path] or not spec.get("verification_commands")
                or "test" not in b.orch.workflow.stages
                or "review" not in b.orch.workflow.stages):
            raise ValueError("verification resume is limited to confirmed low-risk literal edits with review")
        b._require_write_worktree(spec.get("kind"), spec["verification_commands"])
        b._validate_current_allowed_paths(spec["allowed_paths"])
        # No arbitrary verification command may acquire new execution authority from a resume.
        import shlex
        expected = binding["expected"]
        code = ("import hashlib,pathlib; "
                f"assert hashlib.sha256(pathlib.Path({path!r}).read_bytes()).hexdigest() == {expected!r}")
        if spec["verification_commands"] != [shlex.join(["python3", "-c", code])]:
            raise ValueError("verification command is not the exact literal-edit digest check")
        atts = self.store.attempts(task_id)
        if not atts:
            raise ValueError("no completed provider receipt")
        att = atts[-1]
        saved = att.get("changes") or {}
        verification = att.get("verification") or {}
        before = att.get("baseline")
        n = att["n"]
        if (not att["ended_at"] or att.get("outcome") != "ok" or not isinstance(att.get("final"), dict)
                or att["final"].get("status") != "completed" or not before or before.get("version") != 2
                or verification.get("interrupted") is not True or verification.get("passed")
                or verification.get("scope_violations") != []
                or verification.get("contract_sha256") != binding["spec_hash"]
                or not saved.get("verified_manifest") or saved.get("files") != [path]
                or saved.get("verified_head") != binding["head"]):
            raise ValueError("no complete, clean interrupted-verification receipt; do not replay")

        def current_changes() -> dict:
            b._assert_current_config()
            session._binding(task_id)
            session._require_verifier()
            if hashlib.sha256(session._file(path)).hexdigest() != expected:
                raise ValueError("expected literal edit is not present; no verification replay")
            actual = diff(b.root, before, b.cfg.protected_paths)
            if (actual.get("manifest") != saved["verified_manifest"]
                    or actual.get("files") != [path] or actual.get("head_changed")
                    or actual.get("index_changed") or self._scope(task_id, n, spec, actual)):
                raise ValueError("project inputs changed since the parked receipt")
            return actual

        current_changes()
        # The interrupted executor attempt was refunded on park; re-claim that budget without
        # creating a second provider attempt or account reservation.
        used = row["attempts"] + 1
        if used > b._max_attempts(row):
            raise ValueError("attempt budget exhausted")
        claimed = self.store.transition(task_id, State.RUNNING, Actor.CLIENT,
                                        {"attempt": n, "verification_only": True}, {State.PAUSED},
                                        attempts=used, runner_pid=os.getpid(),
                                        runner_started=self.store._started, failure=None)

        async def run():
            try:
                # Recheck after the durable claim, before actually starting a check process.
                actual = current_changes()
                record = {k: att[k] for k in ("exit_code", "outcome", "session_id", "final", "usage", "stderr_tail")}
                record["changes"] = actual
                await self._verify_completed(task_id, n, used, claimed, before, actual, record,
                                             lambda: b._stopping or self.store.get(task_id)["state"] == State.CANCELLED)
                # Leave the normal REVIEW gate intact; no new provider calls are made here.
            except Exception as exc:
                # The old interrupted receipt remains intact. A failed new check does
                # not establish that the executor failed or consume another provider attempt.
                message = redact(str(exc), 500)
                self.store.log(task_id, Actor.BRIDGE, "verification_resume_error", {"error": message})
                if self.store.get(task_id)["state"] in ACTIVE:
                    self.store.transition(task_id, State.PAUSED, Actor.BRIDGE, {"error": message},
                                          failure=f"EVIDENCE_ERROR: {message}", attempts=used - 1)
            finally:
                self.store.update(task_id, runner_pid=None, runner_started=None)
                b._runs.pop(task_id, None)

        if wait:
            await run()
        else:
            b._runs[task_id] = asyncio.create_task(run())
        return b._summary(self.store.get(task_id))

    def _scope(self, task_id: str, n: int, spec: dict[str, Any], changes: dict[str, Any], *,
               files: list[str] | None = None, enforce_ignored: bool = False,
               verification_ignored: list[str] | None = None) -> list[str]:
        """Scope violations of attempt `n`, with earlier attempts taken into account: what they
        left out of scope still counts (this attempt's baseline already contains it), and what
        they changed but is back to its task-start state no longer does."""
        b = self.bridge
        files = changes["files"] if files is None else files
        ignored = changes["ignored_files"]
        head_changed = changes["head_changed"]

        def judge(f: list[str], ig: list[str], head: bool) -> list[str]:
            violations = scope_violations(f, spec, b.cfg, head, ig, enforce_ignored=enforce_ignored,
                                          root=b.root, verification_ignored=verification_ignored)
            if changes.get("index_changed"):
                violations.append("git index changed during task")
            return violations

        earlier_atts = sorted((a for a in self.store.attempts(task_id) if a.get("n", n) < n),
                              key=lambda a: a["n"])
        if not earlier_atts or not earlier_atts[0].get("baseline"):
            return judge(files, ignored, head_changed)
        if earlier_atts[0]["baseline"].get("version") != 2:
            raise EvidenceError("legacy attempt has no complete baseline; create a new verified task")
        since_start = diff(b.root, earlier_atts[0]["baseline"], b.cfg.protected_paths)
        earlier: set[str] = set()
        earlier_ignored: set[str] = set()
        for att in earlier_atts:
            earlier.update((att.get("changes") or {}).get("files") or [])
            earlier.update((att.get("verification") or {}).get("changed_by_verification") or [])
            earlier_ignored.update((att.get("changes") or {}).get("ignored_files") or [])
        earlier = {f for f in earlier if not f.startswith(".git/")}
        start_files = set(since_start["files"])

        def never_suppressed(f: str) -> bool:
            return bool(guard_matches(f, b.cfg.protected_paths) or
                        ((b.root / f).is_symlink()
                         and not (b.root / f).resolve().is_relative_to(b.root.resolve())))

        # Back to the task-start state: the current attempt's change is the restoration.
        restored = {f for f in earlier - start_files if not never_suppressed(f)}
        # ponytail: an ignored file has no stored baseline, so "restored" means "gone from disk";
        # a pre-existing ignored file an earlier attempt modified cannot be recognised as restored.
        gone = {f for f in earlier_ignored
                if not ((b.root / f).exists() or (b.root / f).is_symlink())
                and not never_suppressed(f)}
        violations = judge([f for f in files if f not in restored],
                           [f for f in ignored if f not in gone], head_changed)
        kept = [f for f in sorted(earlier & start_files)]
        kept_ig = [f for f in sorted(earlier_ignored)
                   if (b.root / f).exists() or (b.root / f).is_symlink()]
        leftover = scope_violations(kept, spec, b.cfg, since_start["head_changed"], kept_ig,
                                    root=b.root)
        for v in leftover:
            if v not in violations:
                violations.append(f"left by an earlier attempt: {v}")
        return violations

    def _all_touched(self, task_id: str, n: int, current: list[str]) -> list[str]:
        """`current` plus every other attempt's changed files and files changed by its checks."""
        files = set(current)
        for att in self.store.attempts(task_id):
            if att.get("n") == n:
                continue
            files.update((att.get("changes") or {}).get("files") or [])
            files.update((att.get("verification") or {}).get("changed_by_verification") or [])
        return sorted(f for f in files if not f.startswith(".git/"))

    async def _rescue(self, task_id: str, error: Exception) -> None:
        """Take a task out of RUNNING/VERIFYING after a bridge error. The database may be the
        thing failing (busy, locked): retry with backoff rather than leave the task active."""
        for delay in (0, 0.2, 0.5, 1, 2):
            await asyncio.sleep(delay)
            try:
                row = self.store.get(task_id)
                if row["state"] in ACTIVE:
                    self.store.transition(
                        task_id, State.FAILED if row["state"] == State.RUNNING else State.PAUSED,
                        Actor.BRIDGE, {"error": repr(error)},
                        failure=f"BRIDGE_ERROR: {redact(repr(error), 500)}")
                return
            except Exception:  # noqa: BLE001 - every failure here is retried, then given up
                continue

    def _park_without_evidence(self, task_id: str, n: int, used: int, error: EvidenceError) -> None:
        """Git could not show what the run changed. The attempt proves nothing either way, so the
        task pauses (an environment failure, attempt given back) instead of being judged."""
        message = redact(str(error), 500)
        self.store.log(task_id, Actor.BRIDGE, "error", {"error": message})
        with contextlib.suppress(Exception):
            self.store.finish_attempt(task_id, n, outcome="evidence_error")
        with contextlib.suppress(Exception):
            if self.store.get(task_id)["state"] in ACTIVE:
                self.store.transition(task_id, State.PAUSED, Actor.BRIDGE, {"error": message},
                                      failure=f"EVIDENCE_ERROR: {message}", attempts=used - 1)

    def _park_if_stopping(self, task_id: str, used: int) -> bool:
        """PAUSE a run this bridge stopped (shutdown or a stop signal). An interrupted run is an
        environment failure, so it gives its attempt back."""
        if not self.bridge._stopping or self.store.get(task_id)["state"] not in ACTIVE:
            return False
        self.store.transition(task_id, State.PAUSED, Actor.BRIDGE, {"reason": "bridge shutdown"},
                              failure="INTERRUPTED: bridge shut down during execution",
                              attempts=used - 1)
        return True

    def _lean_review(self, task_id: str) -> bool:
        """A low-risk task can omit LLM review only under an owner-approved gate policy."""
        b = self.bridge
        row = self.store.get(task_id)
        ver = self.store.attempts(task_id)[-1].get("verification") or {}
        checks = ver.get("checks") or []
        return bool(b.orch.workflow.review_policy == "risk_based"
                    and row["spec"].get("risk_level") == "low" and not row["needs_human"]
                    and not row["spec"].get("business") and ver.get("status") == "VERIFIED"
                    and checks and all(c.get("passed") and c.get("command") in b.cfg.trusted_verification
                                       for c in checks))

    async def _review_stage(self, task_id: str) -> None:
        b = self.bridge
        try:
            if "review" not in b.orch.workflow.stages or self._lean_review(task_id):
                reason = ("owner-approved low-risk deterministic route" if "review" in b.orch.workflow.stages
                          else "configured test-only workflow")
                b._apply_review(task_id, "approve", f"Deterministic gates passed: {reason}.", Actor.BRIDGE, "bridge")
                return
            try:
                name = b._pick("reviewer", "read")
            except ValueError as e:
                self.store.log(task_id, Actor.BRIDGE, "agent_review_skipped", {"reason": str(e)})
                return
            if b.orch.agents[name].adapter == "client":
                return  # the MCP client reviews through bridge_review_task
            row = self.store.get(task_id)
            if (self.store.attempts(task_id)[-1].get("verification") or {}).get("status") == "REVIEW_ONLY":
                self.store.log(task_id, Actor.BRIDGE, "agent_review_skipped", {"reason": "no deterministic verification; client evidence decision required"})
                return
            prompt = build_review_prompt(task_id, row["spec"], self.store.attempts(task_id)[-1])
            try:
                res = await b._consult(
                    name, prompt, REVIEW_SCHEMA, task_id,
                    lambda: b._stopping or self.store.get(task_id)["state"] != State.REVIEW,
                    on_start=lambda pid: self.store.update(
                        task_id, codex_pid=pid, codex_started=process_started(pid),
                        runner_pid=os.getpid(), runner_started=self.store._started))
            finally:
                with contextlib.suppress(Exception):
                    self.store.update(task_id, codex_pid=None, codex_started=None,
                                      runner_pid=None, runner_started=None)
            if res is None:
                return
            try:
                if res.outcome != "ok":
                    raise ValueError(f"{res.outcome}: {res.error}")
                final = res.final or {}
                d = ReviewDecision(decision=final.get("decision"), notes=final.get("notes") or "")
            except (ValueError, ValidationError) as e:
                self.store.log(task_id, Actor.BRIDGE, "agent_review_failed",
                               {"agent": name, "error": redact(str(e), 1000)})
                return
            if self.store.get(task_id)["state"] == State.REVIEW:
                b._apply_review(task_id, d.decision, d.notes, Actor.AGENT, name)
        except Exception as e:  # the task stays in REVIEW; the client can still decide
            self.store.log(task_id, Actor.BRIDGE, "error", {"error": redact(repr(e), 2000)})
