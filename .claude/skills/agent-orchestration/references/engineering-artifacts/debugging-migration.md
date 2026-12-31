# Debugging report / Migration plan

Select the applicable section; investigation may be read-only.

## Bug investigation / fix

- Defect ID / task / source or reproduction / impact / baseline revision/platform: [ ]
- Reproducible setup, steps, expected behavior source, actual behavior/logs: [ ]

| Hypothesis | Experiment/control | Observation and evidence | Supported/rejected |
|---|---|---|---|
| [ ] | | | |

- Root cause (distinct from symptom), affected paths/flows, why previous checks missed it: [ ]
- Minimal fix proposal and scope; negative/edge case and regression TC IDs: [ ]
- Verify defect first on original snapshot, then same scenario on candidate; record both results/evidence: [not run]
- Remaining limitations / ownership: [ ]

## Migration

- Current and target state, approved scope and authoritative behavior reference: [ ]
- Inventory / version compatibility, data mappings, invariants, dependencies: [ ]
- Dry run, backup/restore, migration phases, reconciliation/cutover ownership: [ ]
- Idempotency and partial failure; retry only with reconciliation; rollback criteria and procedure: [ ]
- Test before/after behavioral parity, boundary/negative data, performance and recovery: [ ]
- Reconciliation evidence (counts/checksums/samples), revisions and environment: [not run]
- Approval and readiness decision: [pending]

A migration plan is not authority to modify production or data. Evidence of a successful dry run is not evidence of an actual rollout.
