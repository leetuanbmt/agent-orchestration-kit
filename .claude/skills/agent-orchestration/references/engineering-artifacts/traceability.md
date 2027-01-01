# Requirements Traceability Matrix

- Initiative, revision, scope and responsible owner: [ ]
- Baseline source/version and current source/version: [ ]

| REQ ID / source and revision | US / AC ID | DD / API / component | Project TASK / AOK task | TC ID / executable check | Evidence revision / surface / current verdict | Gap / owner |
|---|---|---|---|---|---|---|
| REQ-001 / [ ] | US-001 / AC-001 | DD-001 / API-001 / [source] | TASK-001 / pending | TC-001 / [actual command] | EVIDENCE-001 / not run | [ ] |

Use one row per requirement/criterion-to-case link; repeat IDs as needed for many-to-many relationships. A requirement with no independent case/evidence is an explicit coverage gap. Link actual artifacts instead of pasting their contents. Keep RTM distinct from project overview/product map/feature list. Check implementation and executable cases, not only document hyperlinks. Split partial coverage by surface (e.g., API idempotency vs client lost-response recovery), and label NOT RUN or BLOCKED explicitly.

## Change impact / verification

| Change source and revision | Affected IDs / unchanged behavior | Invalidated evidence/approval | New checks / evidence | Owner / disposition |
|---|---|---|---|---|
| [ ] | | | | |

Check both directions: every in-scope requirement has acceptance evidence or a disclosed blocker, every task and test has an authorized requirement or documented technical rationale. A changed source, test oracle, implementation or environment invalidates affected evidence even when IDs and links still match. Keep the old result and its exact revision as historical; mark the affected row STALE / NEEDS REVIEW until the updated authority and fresh check are verified. Do not mark an independent row stale solely because unrelated prose changed; existing whole-source/task integrity gates still apply unchanged. Never treat missing/blocked/not-run/stale as PASS.
