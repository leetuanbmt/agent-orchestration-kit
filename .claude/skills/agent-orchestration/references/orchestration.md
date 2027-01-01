# Orchestration: roles, routing and task lifecycle

Roles map to agents in `.aok/orchestrator.yaml` (legacy without it: `client` plans and reviews,
one Codex agent per legacy-config account executes). Each agent has one adapter and one account;
an account is declared in `.aok/accounts.yaml` with its own auth home (or `login:` naming a
machine registry login), `max_concurrency` and `limits`. Each setting has one owner:
`accounts.yaml` for accounts, `orchestrator.yaml` for agents, roles, routing and workflow,
`.aok/settings.yaml` runtime section for safety and runtime (including `verify_sandbox`). Older placements still load
and `config-check` lists them under `deprecated`; a name declared in two places is an error.

- **Routing.** A task pinned with `agent` (or `account`) runs there. An unpinned task gets the
  role's `default`, else the first eligible executor in role order, when it first starts: enabled, CLI installed, can write,
  account available and under its concurrency limit. It then keeps that agent and session.
  `strategy: explicit` requires every task to name its agent.
- **Stages.** `plan` (planner agent), `execute`, `test` (the bridge re-runs the verification
  commands), `review` (reviewer). Without `review`, a nonempty passing deterministic verification is mandatory. Without tests, review-only work requires a human. The optional risk-based route skips an LLM review only for low-risk work with owner-approved verification commands.
- **Reviewer.** A `client` reviewer is you (`bridge_review_task`). A reviewer agent runs
  read-only after verification and its decision is applied as actor `agent`; if it fails, the
  task stays in REVIEW and you decide.

States: `BACKLOG → READY → RUNNING → VERIFYING → REVIEW → APPROVED → DONE`, plus `REWORK`,
`FAILED`, `PAUSED`, `BLOCKED`, `CANCELLED`. Terminal: `DONE`, `CANCELLED`, `BLOCKED`;
only `cancel` leaves `BLOCKED`, to close a task whose work was finished by hand.

| Move | Who | Trigger |
|---|---|---|
| BACKLOG → READY | bridge | every `depends_on` task is DONE |
| READY / REWORK / FAILED / PAUSED → RUNNING | client (or the workflow driver) | `bridge_execute_task` / `bridge_resume_task` / `bridge_run_workflow` |
| RUNNING → VERIFYING | bridge | the agent exited cleanly |
| RUNNING → FAILED | bridge | timeout or crash (BLOCKED when the attempt budget is spent) |
| RUNNING / VERIFYING → PAUSED | bridge | quota, auth, network, missing CLI, interrupted runner (stop signal or dead runner) |
| VERIFYING → REVIEW | bridge | scope clean, every verification command passed, agent status `completed` |
| VERIFYING → REWORK | bridge | any check failed (BLOCKED when the budget is spent); agent `blocked` with no changes skips the checks; an out-of-scope change an earlier attempt left counts until restored |
| REVIEW → APPROVED / REWORK / BLOCKED | client or reviewer agent | `bridge_review_task` / reviewer run |
| REVIEW → APPROVED | bridge | no review stage and every gate passed |
| APPROVED → DONE | bridge, or human for high risk | quality gates re-checked |
| any non-terminal or BLOCKED → CANCELLED | client | `bridge_cancel_task`; the owning runner, in any process, kills its agent or check and frees the account within ~1 s |

- The bridge, not any agent, decides REVIEW vs REWORK: it re-runs the verification commands.
- `risk_level: high`, or a change under a sensitive path (migrations, auth, deploy, CI, secrets),
  stops at APPROVED until a human runs `aok approve <id>` in a terminal.
- Environment failures (PAUSED) do not consume the attempt budget; code failures do.
- A runner that dies mid-run is detected on the next bridge start: the task becomes PAUSED
  (`INTERRUPTED`) and keeps its session id, so ordinary `bridge_resume_task` continues it. A recognized lost provider session parks `SESSION_LOST`; explicitly use `fresh_session=true` / `aok resume ID --fresh-session` without resetting the task or attempt budget. Unknown errors remain ordinary failures; do not blindly retry. An external-effect task is different: UNKNOWN or COMMITTED holds execution; only an authoritative human NOT_APPLIED reconciliation permits an explicit resume in a fresh session. What the
  interrupted attempt changed is recorded, and a sensitive file it wrote forces human approval.
  Recovery also kills an orphaned reviewer agent of a REVIEW task (the task stays in REVIEW) and
  an orphaned planner before its PLANNING workflow becomes FAILED.
- Approval binds to the exact task contract, verified HEAD and complete input manifest (including index, modes and dependencies). New or changed inputs require re-verification. Known ephemeral cache noise is not source. Unbound legacy attempts cannot close.
- One writer per git worktree; an account runs at most `max_concurrency` agents at once.
  Parallel writes need separate worktrees, each with its own bridge state. Set `runtime.require_linked_worktree: true` for collaborative projects; primary checkout refuses write or verifier tasks. Direct IDE writes are not covered by the Bridge lock; transient same-file edits cannot be attributed by snapshots. Never edit an active AOK task worktree directly. Use explicit range review and Git integration; no automatic promotion.
- Workflows (`bridge_plan`): PLANNING → READY (or FAILED, with nothing created) →
  RUNNING → DONE, INCOMPLETE (some task BLOCKED or CANCELLED) or WAITING (a review, a human
  approval or an account needs attention). Run `bridge_run_workflow` again after resolving.
