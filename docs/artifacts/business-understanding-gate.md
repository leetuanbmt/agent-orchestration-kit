# Business understanding and role artifact verification

## Scope

Started from develop `1e35b6e76801934b46617f13936bf06d3f742273` (prior E2E resilience merge), tree `519d5c67caecdfbbecbf8d5413684d91bfbf0a82`. The previous runtime proved task/source integrity and criterion-to-command traceability, not prior semantic understanding. Existing templates contained only integration configuration; role guides did not provide usable engineering artifact starters.

The change adds the Business Understanding Gate before business-impact design/edit execution and 19 canonical installed artifact files (16 role Markdown templates, one selection index, two separate version-1 JSON starters). No new per-role agent, persistent service or LLM review layer. The same runtime service is used through CLI, MCP and SDK. Owner-pinned challenge and reviewed analyst-response artifacts bind exact task subject, sources and challenge digest. Split expected and observed answers, check distinct analyst label, all analysis items, all criteria, boundary/negative/conflict/recovery, no unresolved questions. Revalidate at launch/resume, after provider and verification, and before acceptance; protect evidence from task writes. Declared plan kind cannot downgrade a material plan into routine edits or a read-only plan into writes.

## Local evidence

| Check | Observed outcome |
|---|---|
| Role templates, exporter, installer/package tests | 42/42 pass |
| Built non-editable wheel and actual init/Codex export | 19/19 file bytes matched source; uninstall preserved project-owned document |
| Focused business gate tests plus migrated existing contract test | 28/28 pass, including the previous external-effect timeout regression |
| Independent review: explicit declared feature planner downgrade | Focused test passed; all-routine and mixed unproved edits refused before insertion |
| Python inventory actual CLI on original Git snapshots | 6/6 expected fixture outcomes; 19+ negative probes; routine technical create→review→done |
| Inventory independent cancellation challenge execution | Four owner cases observed via separate real SQLite CLI invocations, including repeat/reopen |
| Node order actual CLI on original Git history | 9/9 expected fixture outcomes (6 positive, 3 negative); changed requirement and lost handoff evidence blocked |
| Migrated AOK FDE dogfood | 7/7 DONE on the prior source snapshot; planted startup defect independently recovered; committed-range review packet READY_FOR_REVIEW (12 files) |
| Prior Go recovery | Unchanged fixture code; exact candidate hosted rerun required |

A broad local selection initially reported 442 passes, 8 skips and two failures: missing CLI documentation index and unnecessary validation of a non-business short-timeout fixture. Both were corrected; the docs sync suite (3/3) and focused gate/timeout suite (28/28) passed. No test was weakened. Another prior selection observed unavailable automatic native verification confinement in this local cloud; hosted CI must verify native defaults.

Both product regressions are separate synthetic product repositories with actual product code, specs, test cases and archived Git histories recovered from verified original bundle blobs. Private pilot branches retain the filled User Stories, business Detail Design, Module/Task Plan, TestCase, RTM, source, challenge answers and sanitized trial evidence. Runtime validation rejects intentionally wrong, missing, duplicate, stale, unresolved, unapproved or scope-overlapping evidence; valid proof still does not override a planted failing product test. Fixture agents and scripted owner/QC are explicitly not genuine AI semantic assessment or customer approval. Local fixture verification uses trusted lab confinement configuration only; native sandbox tests are a separate gate.

## Safety and limitations

- The digest is an evidence integrity decision, not an LLM verdict or evaluation of natural-language reasoning. Approved owner expected cases and blind analyst review are a human process; labels are not authenticated identities. The gate cannot detect every deliberate semantic misclassification of arbitrary untyped tasks, so caller declaration and owner review matter.
- Existing unproved business tasks remain auditable but must be recreated with valid proof to execute/approve. Existing technical-only tasks retain the ordinary workflow.
- No live provider login, customer data or subscription has been used. Real authenticated multi-model dogfood with independent, held-out customer-like business scenarios, cross-model performance/token benchmarks and platform security remain **BLOCKED** until measured. CI and exact product candidate lab runs are separate from the working-candidate local results. Do not claim Production Ready.
