# Orchestration kernel

For explicitly AOK-orchestrated work, the Bridge is the only task-state owner. Direct IDE edits do not acquire the AOK lock or share its gate; do not write an active AOK worktree directly. Roles are mapped to configurable agents and accounts; no provider is the quality authority. Default to one executor. Plan only when decomposition is useful. Respect configured stages; the optional `risk_based` route skips LLM review only for low-risk tasks with owner-approved passing commands. One writer per worktree; independent tasks need isolated worktrees. Do not manually switch accounts, use configured quota fallback only.

`READY → RUNNING → VERIFYING → REVIEW → APPROVED → DONE`. Scope or evidence failures go to REWORK/BLOCKED; interrupted/environment failures pause. Empty or missing tests never count as deterministic PASS; review-only tasks need a human. High risk requires human approval. Approval binds the exact contract, HEAD, worktree/index and relevant inputs; changed inputs require re-verification.

Use `bridge_task_status(wait_s=55)`; do not poll faster. Load [orchestration details](../skills/agent-orchestration/references/orchestration.md) only for routing, lifecycle, recovery or configuration debugging.
