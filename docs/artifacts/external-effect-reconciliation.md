# ADR / acceptance evidence: uncertain external effects

**Scope:** AOK task-runtime orchestration only; no new network permission, integration connector, provider credential, distributed transaction, or external-effect execution interface. Default agent restrictions remain unchanged. This addresses AOK's handling of a declared risk when an existing authorized operation may already have happened (e.g. an external CI request or a durable idempotent service write).

## Decision

A task may declare a non-secret, stable external operation identity:

```json
{
  "external_effect": {
    "operation_key": "ci-request-project-ticket-001",
    "description": "One authorized operation against the specified external system"
  }
}
```

This optional TaskSpec field is accepted by JSON CLI, MCP and the typed SDK; it is not authorization to perform the operation. The operation key should be bound to the system's actual idempotency key if such a contract exists. The contract raises risk to high and preserves the former serialization/hash for tasks without the field. For planning, supply a separate declaration JSON object containing the same operation_key and description (CLI: aok plan "<objective>" --external-effect DECLARATION.json; MCP/SDK: external_effect parameter). The strict planner output schema requires a nullable external_effect field on each task. Exactly one planned task must equal the explicit caller declaration; invented, altered, omitted or repeated declarations fail the plan before task insertion. This permits only one declared operation per plan by design; use separate plans for multiple operations. Callers still need real-world approval independently, and a model that fails to declare a semantic risk cannot be guaranteed safe by this field.

1. Persist UNKNOWN and an audit event in the same SQLite transaction as RUNNING, before dispatch. Even a crash before an attempt row or response remains unknown. Transport error or agent assertion is not proof of non-application.
2. No transport retry within a declared attempt, no workflow-auto retry, no resumed provider session. Explicit manual resume requires an affirmative NOT_APPLIED reconciliation. The transition checks the latch again under the write transaction, so concurrent requests cannot reuse a cleared decision.
3. UNKNOWN or COMMITTED remains held. Local success does not prove the external operation; do not dispatch arbitrary verification commands, auto-review or mark the original task DONE. Any captured scope violations retain their blocked disposition. Perform independent read-only verification in a separately scoped task without repeating the operation. Dependants of the original do not auto-promote. The original may be canceled; cancellation neither erases effect status nor enables recreating the operation key in the same store.
4. Record independently obtained, durable, non-secret evidence through a human-only interactive CLI. No MCP, Web or SDK reconciliation mutator. CLI/MCP/SDK expose status/result, and Web resume uses the same service transition boundary; no new native UI flow is claimed. Refuse reconciliation while a tracked runner/provider process is live.
5. Operator evidence must establish authoritative remote outcome and absence of in-flight requests before NOT_APPLIED. Timeout, missing response, retryable HTTP status, missing local receipt or a guess is not proof. COMMITTED is irreversible in the local record; cannot downgrade to NOT_APPLIED.

Examples (interactive local terminal):

```sh
aok status T0001
aok result T0001
aok reconcile-effect T0001 --outcome unknown --evidence "Remote system unavailable; outcome unresolved"
aok reconcile-effect T0001 --outcome not_applied --evidence "Authoritative query proves operation absent and no pending request"
aok resume T0001  # only after NOT_APPLIED; fresh provider session and latch reset
# OR, if already applied:
aok reconcile-effect T0001 --outcome committed --evidence "Authoritative receipt verifies operation identity and committed status"
# Keep original held; create a separate read-only verification task without an effect declaration.
```

AOK records operator attestation, not a machine-verified external receipt. CLI TTY and task-ID confirmation follow the existing local human approval convention; they are not an authentication boundary against malicious same-user processes. The latch is per declared task and operation key uniqueness is within its local task store only. Undeclared effects, different keys, other worktrees/stores, direct tooling, remote delivery after process termination, and compromised same-user execution cannot be guaranteed exactly-once by AOK. A real integration must implement provider-side idempotency, authoritative reconciliation and access controls. These remain **BLOCKED** for production external side-effect execution. Normal internal task behavior and network retry are unchanged. All owners of a project store must use the new runtime; an older binary that does not understand this risk field cannot enforce the new latch.

## Acceptance scenarios

All tests use isolated Git repositories, isolated fake Codex binaries and a localhost HTTP service whose separate SQLite database stores requests and committed effects. The fixture loses the response after committing, or drops it without applying. Real CLI and runner drive the test; no external system, model or credential.

| Scenario | Expected result |
|---|---|
| S13 commit + lost response | One HTTP request, one committed row; no repeat while UNKNOWN. PTY COMMITTED keeps PAUSED; downgrade and same-key replacement refused. |
| S14 non-apply + lost response | One request, zero effects; wrong TTY confirmation cannot clear latch; NOT_APPLIED followed by explicit resume makes exactly one effect, resets UNKNOWN, prevents third request. |
| Actual timeout after durable apply | Real watchdog stops provider, outcome timeout and UNKNOWN; one request/effect. Test-only shortened timeout follows existing fixture pattern. |
| SIGKILL/SIGTERM after durable apply | Active reconciliation refused; recovery or graceful shutdown parks UNKNOWN, committed remains held, no repeat. |
| Early runner crash before attempt row | Latch survives missing attempt record; recovery parks; public and transaction-level replay denied; workflow remains non-actionable after NOT_APPLIED until explicit resume. |
| Local success with declared effect | No automatic checks/review; verification EXTERNAL_EFFECT_HOLD, not PASS; commit reconciliation does not reach DONE. |
| Unlabelled local TaskSpec | Optional field absent in serialization, no change to old spec/verification hashes. |
| Actual CLI plan + workflow pilot | Matching declared key yields a high-risk task; planner launches no external request. Workflow remains WAITING before and after NOT_APPLIED; only an explicit resume dispatches one new request. |
| Negative planner results | Invented, altered, omitted or repeated operation declarations fail the plan with zero created tasks/requests. |

Evidence is confined to the actual local CLI protocol and simulated effect service, not native provider execution or production external reconciliation.

Local evidence:
```text
python -m pytest -q tests/integration/test_external_effect.py
.......                                                                  [100%]
7 passed in 12.74s
```

Platform: Linux, Python 3.12, fake provider CLI; no claim of real provider or Windows execution.

Existing focused regression: 25 passed, two verification-dependent tests blocked by unavailable default confinement. Both tests failed identically on unmodified base 9af3454; candidate/base call counts and network retry event counts matched (2 calls, one network retry). The existing strict default was not changed.

Planner follow-up verification: 12 new external-effect scenarios plus four existing planner regression cases (dedup per workflow, invalid plans and client-only planner) completed on Linux: **16 passed in 18.79s**. Actual plan and run-workflow are real CLI subprocesses backed by the local effect ledger; no production service is accessed.
