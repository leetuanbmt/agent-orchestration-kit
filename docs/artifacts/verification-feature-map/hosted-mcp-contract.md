# Hosted MCP surface correction, 2027-01-01

PR #96 first exact candidate `44698defe29c06117152b95a2409b6d706451824`
Linux E2E run 53083129207, job 164377297017: 115 passed / 1 failed.
The independent exact tool allowlist omitted the newly documented
`bridge_verification_map`; actual stdio server correctly advertised it.
This was a test contract omission, not a UI or product failure. Reproduced
locally on the original source with QA_E2E=1: one failed for the identical extra
tool.

Corrected only the independent expected tool list (16 -> 17) and its metadata;
the exact equality assertion and forbidden human/account tool name checks
remain unchanged. Added a distinct unit check that the documented MCP table
matches that independent contract before consuming hosted E2E quota. No
runtime, visual mask/tolerance, test scope, authorization or dependency change.
Actual focused re-run (QA_E2E=1, MCP surface, docs sync and real scoped MCP
verification plan) passed **6/6**. Only one new hosted candidate is needed,
and pilot repin waits for green applicable jobs.

Hosted original failure is retained in [run log](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53083129207/job/164377297017).
