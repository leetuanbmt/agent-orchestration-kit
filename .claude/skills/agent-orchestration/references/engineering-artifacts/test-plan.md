# QC / QA Test Plan

- Initiative / module / QA owner / version / scope and exclusions: [ ]
- Test basis (approved REQ, US, DD, design and changed flows + exact versions/digests): [ ]
- Baseline and candidate builds/commits, platforms, environments, tools and dependencies: [ ]
- Independent oracle owner/source and test data strategy (synthetic/redacted, setup/isolation/reset): [ ]
- Risk assessment, priority, entry and exit criteria, blocked/unverified coverage: [ ]

| Scenario/case class | Applicable flows and risks | Level (UT/IT/E2E/UAT or manual) | TC IDs / priority | Coverage gap or rationale |
|---|---|---|---|---|
| Normal / alternate business flow | [ ] | | | |
| Boundary / validation / equivalence | | | | |
| Negative, authorization, tenant, privacy | | | | |
| Data integrity, dependencies, external effects | | | | |
| State transition, conflict, duplicate and concurrency | | | | |
| Timeout, failure, restart and recovery | | | | |
| Compatibility, usability, performance, regression | | | | |

Add environment failure, invalidated evidence, handoff loss and requirement drift when applicable. Test as a real user with independent expected results; avoid using the implementation as the oracle. Do not equate more test cases with better coverage.

- Planned execution order, rollback/reset, cleanup, evidence and defect linkage: [ ]
- Exit report: planned/executed/PASS/FAIL/BLOCKED/NOT_RUN and unresolved high-risk defects or deviations: [not run]
- Reviewer and owner release decision: [pending]
