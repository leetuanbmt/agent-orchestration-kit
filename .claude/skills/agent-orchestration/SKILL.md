---
name: agent-orchestration
description: Execute or review project work through the local aok MCP runtime using source-backed scope, verification evidence and configurable providers. Use for tasks that need the bridge; skip for simple read-only questions.
---

# Agent orchestration

1. **Understand.** Read the changed flow and its primary requirement; state observable acceptance. For business-impact work set accurate `kind`, supply a BusinessContract with owner-approved source snapshots, actors, invariants, transitions, effects, exceptions, decisions and criterion-to-command mapping. Before dependent design/edit execution, require owner-pinned independent challenge and response evidence for the exact task via the [business understanding starters](references/engineering-artifacts/README.md#business-understanding-evidence-starters). Keep expected answers separate from the assessor. Missing, stale, mismatched or unknown evidence blocks dependent work. Use existing project policies and ask only when material authority or expected behavior is unresolved.
2. **Route.** `bridge_health`/`bridge_list_agents` when a needed capability is unknown; one executor default. No planning agent for straightforward tasks. Use `bridge_create_task` with narrow scope, real project checks and risk. Use `bridge_plan` only for justified decomposition; inspect commands and decisions before executing. Do not select models/accounts outside approved configuration.
3. **Execute.** `bridge_execute_task` or `bridge_run_workflow`, then wait with `bridge_task_status(wait_s=55)` / `bridge_workflow_status(wait_s=55)`. Reuse evidence; no parallel writer. Pause on auth/missing CLI; configured quota fallback only. Retry network/interruption once with evidence; no repeated identical failure.
4. **Verify.** `bridge_task_result`: exact contract and snapshot, changed files, omissions, checks and scope. The bridge runs checks, so do not repeat the whole suite by hand. Missing checks are `REVIEW_ONLY`, not test PASS; review and human completion required. Never approve stale evidence or changed tested inputs. Risk-routed low-risk auto-close requires owner-approved deterministic commands. Human-only high-risk and account actions remain unchanged.
5. **Review/close.** Reviewer independently derives acceptance from approved requirements and real source. Approve only with complete, current evidence; use rework for a repairable gap, block when objective/authority/capability is unresolved. Preserve human hold and do not run approval yourself. On completion report task, state, exact evidence, remaining gaps. No false PASS.

For role-specific requirements, design, planning, test cases and operational evidence, copy only the needed [engineering artifact templates](references/engineering-artifacts/README.md) into project-owned documentation.

Read just the applicable detailed reference: [routing/recovery](references/orchestration.md), [task/review](references/delegation.md), [security/provider boundaries](references/security.md). The rules kernel and runtime gates take precedence over obsolete examples; do not copy an entire reference into agent prompts.

## Host setup and integration

For initial setup or a host change, run `aok doctor`. Native Windows is observer-only; run the execution engine and native provider CLIs inside WSL2. Use `aok integrations list` and `integrations export` for portable adapter packs. Inspect the host's real capability and authentication before claiming execution readiness.
