# Practical adoption: Noodle, Brainmaxxing and How

Research 2027-01-01, after the verification feature map implementation.
Primary source was inspected from the already pinned, read-only checkouts,
not run or copied. See the earlier ecosystem comparison for license and
scope: [Poteto ecosystem](../poteto-ecosystem/review.md).

| Upstream evidence / license | Current AOK gap versus existing controls | Decision |
|---|---|---|
| [Noodle](https://github.com/poteto/noodle/tree/82d2921c52370f23f29086de81ccfb600939c037), MIT, `mise/builder.go`, `mise/types.go`: bounded active/backlog/event brief, only writes changed content; `internal/reducer/reducer.go` and `loop/control_review.go` support state/review transitions. | AOK already owns transaction/state, per-worktree writer locks, account concurrency, recovery and manual high-risk holds. Its workflow status returned every task spec summary and every command; planner provided every approved source pin even for a caller-selected feature. No evidence a new scheduler/cached durable brief is needed. | Implement a bounded read-only workflow status brief from current state; counts include all, list at most 10 attention tasks, external effect holds first, no hidden authorization or new data store. Add explicit source-path selection for planner (CLI/MCP/SDK), reject unknown/unselected pins before task insert; legacy callers unchanged. Reject auto-merge, Go rewrite, extra scheduler or arbitrary backlog adapter. |
| [Brainmaxxing](https://github.com/poteto/brainmaxxing/tree/ec4d8e43dee639d6f5d94aed3ca16af7b298ecfc), MIT, `.agents/skills/reflect/SKILL.md`: route a lesson to a structural check first, otherwise concise project notes and reviewed skill change. | AOK already records task/attempt/review receipts. Raw rework prompt was sliced at 6,000 characters; when a provider session disappeared the prior verification was omitted. Actual failure path loses decisive evidence. | Reuse compact existing receipt fields, bound diagnostic tails (not check identities), pass in resumed or fresh sessions; retain history. Add optional owner-configured `project_knowledge` artifact template, local proposed K-001 lesson and independent regression in the feature map. Prefer structural check. Reject automatic transcript mining, always-on hooks, memory search/index service or unreviewed automatic context injection. |
| [How](https://github.com/poteto/how/tree/b1ef42969ea7a2bb50aa26c2480274828a0385e7), MIT, `skills/how/SKILL.md` and `references/explorer-prompt.md`: trace actual trigger/calls/data/state/effect; parallel specialist exploration only for substantial cross-cutting questions. | AOK documented bug investigation as read-only `review`, but no explicit typed bug investigation intent: `bug` was writable. Existing read-only assessor, scope and gate semantics already work. | Add typed `bug_investigation` to existing read-only intents, including planner downgrade refusal and causal trace/rejected-hypothesis guidance only in that intent. Separate `bug` fix. Extend existing debugging artifact rather than add duplicate agent or hardcode upstream models. |

## Measurable hypotheses and actual targeted tests

8/8 first focused tests passed including actual fake-provider transport,
real verification subprocess, actual CLI/MCP and SDK brief, planted mutation
rejected in read-only investigation, changed/unknown source selection refused,
zero execution/insert for rejected plan, and exact record preservation.

| Controlled workload | Before | After | Measured reduction |
|---|---:|---:|---:|
| Planner text, identical task, 100 unrelated plus 3 relevant approved pins | 17,226 bytes | 3,609 bytes | 79.0% |
| Workflow status JSON, same 31 actual task rows with external effect UNKNOWN | 12,992 bytes | 2,205 bytes | 83.0% |
| Historical verification JSON, same 3 checks, two long output tails | 6,661 bytes | 2,307 bytes recovery packet | 65.4% |

Before rework, the old 6,000-character prefix lost the last failing step;
the new packet preserves all command identities/outcomes and exact prior
verification history in both same-session and fresh attempts. This is
byte/behavior evidence, not token, model quality, CPU or RAM benchmark.
No native provider inference or production readiness declared.

Source selection is opt-in; no auto-detection of semantic relevance or new
business authority. Workflow brief is orientation only; inspect full task
and receipt before action. Knowledge template is an author-reviewed document,
not an autonomous memory engine. These constraints avoid over-engineering.

### Broader local comparison (no false PASS)

The full changed-area selection executed 195 tests: 173 passed, 22 failed.
All 22 failing node IDs were then independently rerun on the preceding #96
source (including its documented MCP-only test fix) and reproduced the same
failures. Actual candidate SQLite verification receipts report 47 checks
refused with “verify_sandbox auto: requested confinement is unavailable;
the check was not run.” The unrelated trusted-Git-wrapper fixture also failed
identically on the baseline in this environment. A narrowly isolated retry
configuration made two SDK cases green but did not resolve the other fixture
failures; no further unchanged attempt. This is an environment-limited
broader preflight, not 195/195 PASS. The new eight targeted checks pass with
actual fixtures, and all unblocked broader regressions pass. Native platform
and normal sandbox verification still require hosted CI. No production
sandbox default, trust rule or existing gate was relaxed.

### Final focused preflight on corrected #96 parent

After stacking the source changes on the corrected #96 MCP test-contract
candidate (which adds independent exact docs/QA list parity), the actual
changed-area focused run passed **79/79**: the new context adaptation tests,
artifact layout, engineering templates, verification map and actual stdio
MCP surface including the documented tool. See `rebased-preflight.log`.
No new failing test caused by the adaptation was observed; broader baseline
environment limitations remain recorded above, and hosted CI is required.

### Complete scoped business-source quality control

Added a separate approved maintenance-policy exception to the existing
synthetic story fixture, plus an unrelated source as the omission control.
The normal cap of 2 and maintenance cap of 1 were both required by the
independent executable check. Full catalogue vs explicitly complete selected
story + policy + proof produced byte-identical verified product output, and
both retained the high-risk human approval hold (no simulated human).
The planner referencing the omitted policy was refused before task insertion;
silently removing that decision while reusing the previous approved proof
was also refused. Actual focused test PASS. Initial control had unavailable
native sandbox; explicit fixture-only config corrected that, then the test
asserted the intended high-risk hold rather than automatic review-state
assumption. The controlled fixture does not prove a model discovers unknown
omitted dependencies; explicit owner review/selection remains necessary.
