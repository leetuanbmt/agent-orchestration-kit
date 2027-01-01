# Agent Orchestration Kit

@AGENTS.md

The portable project policy is in AGENTS.md. The same requirements and evidence apply to Claude, Codex and all adapters. For explicitly orchestrated tasks, the `aok` MCP server owns task state; load the host-specific agent-orchestration skill. Direct work follows project policy and must not claim AOK verification. Do not delegate trivial review-only questions. For kit repairs that cannot safely run through the bridge, the user may authorize direct edits; retain the same scope, evidence and independent review.

Human-only operations include approvals, reassignment, account login/add/remove, migration of account configuration and irreversible remote operations. Never access or expose credentials or weaken `.aok/settings.yaml` or local `.aok/` security settings. No direct pushes or merges to main; new branch and PR only. Before claiming readiness run `scripts/check.sh` and `scripts/check-linux.sh` on supported hosts; record blocked platform/native checks instead of claiming PASS. Avoid re-running identical failures without a change.
