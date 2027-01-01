# Engineering artifact templates

Use only the relevant templates after establishing the task kind, business impact and risk. These are human/agent authoring aids, not runtime task types, required roles or completion certificates. They are installed with the orchestration skill by `aok init` and included in host integration exports and the wheel. Resolve selected semantic artifact types through `bridge_artifact_paths` (or controller CLI `aok artifacts inspect/resolve`), with actual feature/module/task scope. Reuse existing project docs, report competing candidates and ask the owner to confirm authority; do not force a layout or create duplicate docs. Copy only required templates into the confirmed location with approved write scope. Never edit managed originals. Follow any established project template that provides equivalent evidence.

## Choose artifacts by responsibility

| Responsibility | Templates (select sections as needed) |
|---|---|
| FDE / Lead | [Project overview](project-overview.md), [Discovery, customer problem, solution options, KPI and UAT](fde-discovery.md) |
| BA | [BRD/SRS](requirements.md), [User Stories](user-stories.md), [Detail Design (business)](detail-design.md), [Requirement Traceability Matrix](traceability.md) |
| Architect / SA | [Architecture, ADR, data contracts, NFR, impact](architecture.md), [API contract and error catalog](api-contract.md) |
| UI/UX | [User flow, wireframe, design specification and parity](ui-ux-design.md) |
| DEV | [Frontend common](frontend-common.md), [Backend common](backend-common.md), [Module Plan](module-plan.md), [Task Implementation Plan / Process](task-plan.md), [Debugging and Migration](debugging-migration.md) |
| QC / QA | [Test Plan](test-plan.md), [TestCase](testcase.md), [Defects, E2E evidence and regression](qa-evidence.md) |
| Engineering Lead | [Assignment, handoff, review, debt, release gate](lead-review.md), [reviewed project lessons](project-knowledge.md) |
| DevOps / SRE | [Deployment, runbook, rollback, incident/postmortem](operations.md) |
| Security | [Threat model, findings and remediation](security.md) |

## Select by workflow, not by role count

| Task kind / workflow | Minimum artifacts (combine in one short document if suitable) | Add when warranted |
|---|---|---|
| Routine technical fix, docs, small refactor | Task Plan/Process, observable criterion and linked check evidence | Debugging report, TestCase for changed behavior |
| Bug investigation (`bug_investigation`, read-only) | Reproduction, hypotheses, evidence and recommended next task | Impact analysis, defect report; no product edits |
| Bug fix | Reproduction, Task Plan, regression TestCase and evidence | Business Detail Design and understanding evidence if behavior is disputed |
| Greenfield / substantial brownfield | Project overview, Requirements, User Stories, Business Detail Design, RTM, Module/Task Plan, Test Plan/TestCase; actual evidence | Architecture and common FE/BE standards for relevant components; full API/error contract for API-bearing projects; security, FDE/UAT, release |
| Feature / change request | Changed requirements/stories, affected Business Detail Design, Task Plan, impacted TestCases and RTM/evidence | Review existing common standards and API contract if affected; Module Plan, architecture, UI/UX, data migration |
| Migration | Existing vs target behavior, migration and rollback plan, TestCases and evidence | Data reconciliation, security, deployment runbook |
| UI/UX | User flow, states, requirement-linked design, Task Plan, parity and user-scenario evidence | Accessibility, localization, platform coverage |
| Testing / code review / security | Scoped test or review plan, findings and evidence | Threat model, remediation plan as separate task |
| Release readiness / incident (read-only) | Evidence, readiness or incident report, rollback / recovery recommendation | Handoff and owner decisions; no deployment or production edits |

Before dependent design of an unfamiliar or material capability, compare the existing project patterns and relevant OSS implementations (pinned source, license, security constraints, actual trade-offs). Reuse when justified; record a rejected alternative with its concrete reason, a falsifiable local check, and any verification blocker. Do not recode a proven solution or force a dependency. For substantial projects, record the chosen artifact set and justified N/A or blockers in the Lead review. An API-bearing product needs a full operation/error contract; FE and BE standards must be covered by existing or new authoritative artifacts for present components. Do not infer support or PASS merely from documentation or file existence. Routine tasks should not load this full set.

If business rules change or are unknown, establish authoritative requirements and independent understanding evidence before dependent design/implementation. Technical-only tasks do not need a full BRD. Risk, impact and blast radius determine depth; privacy, payments, authorization, irreversible operations and migrations require explicit negative and recovery evidence. No template can grant new permissions.

## Business understanding evidence starters

The [challenge JSON](business-challenge.json) and [response JSON](business-response.json) are **incomplete examples, not accepted evidence**. Copy them to project-owned files and follow the runtime business-understanding contract documented for AOK:

- The independent challenge author derives expected observable outcomes from approved business sources before assessment. Cover each numbered criterion and the boundary, negative, conflict and recovery classes. The owner approves the exact challenge file.
- Give the analyst approved business sources and challenge scenarios **without expected answers**. Record independently reasoned answers and source-backed explanations for every declared actor, invariant, transition, effect and exception. The analyst must be distinct from the author/reviewer.
- After independent assessment, the reviewer compares answers to the approved oracle and resolves discrepancies before owner approval. The exact challenge and response files must be separately owner-pinned; do not copy expected results into the response or remove open questions just to pass a check.
- Remove placeholder analysis rows only for categories absent from the actual contract; include every existing item and every challenge answer. Calculate the exact digests using the runtime contract. Do not include secrets or personal customer data in these files. Structured matching proves contract/evidence integrity but cannot prove the independence or semantic ability of a model on its own.

## Evidence and traceability contract

- Use stable project-scoped IDs: `REQ-001 → US-001 → DD-001 → TASK-001 → TC-001 → EVIDENCE-001`. IDs are examples, not AOK runtime task IDs; retain existing IDs and record the returned AOK task ID in the relevant row. Link multiple IDs when needed; never invent a requirement to fill a cell.
- Every behavioral expectation cites an owner-approved source (repo-relative path or decision record, exact version/digest, section, authority). Conflicts, unknown outcomes, unapproved changes and unanswered material questions are BLOCKED, not assumptions to implement.
- BA describes observable business behavior before technical solution design. QC independently derives test expectations from authoritative behavior, not the implementation under test. Keep expected results separate from observed results. For business-impact work requiring the runtime business understanding gate, include boundary, negative, conflict and recovery challenges and every criterion.
- Declare acceptance, applicable checks, dependencies, allowed/excluded paths and risk on the task; map numbered acceptance criteria to independently approved verification commands. A completed Markdown template does not substitute for a runtime contract, valid source evidence or human approval.
- Evidence records exact source/test/code/build revisions, inputs, commands, exit/output and environment. Changes invalidate affected approvals/results; reevaluate linked artifacts in the traceability matrix, including expected results if business requirements changed. Never claim PASS solely from self-review, mocks, screenshots, a template or an unrun test.
- Keep project documents concise and reference existing canonical sources instead of copying them. Protect credentials, customer data and production access. Use redacted, synthetic test data where appropriate. Omit nonapplicable sections with a reason where consequential.

## Copy a template (after configured path resolution)

After installing, use your file manager or equivalent shell copy operation. For example from the project root:

```sh
aok artifacts resolve user_stories --feature feature-x --json
# Example only: if owner-confirmed result is docs/feature-x/user-stories, and write is authorized:
mkdir -p docs/feature-x/user-stories
cp -n .claude/skills/agent-orchestration/references/engineering-artifacts/user-stories.md docs/feature-x/user-stories/user-stories.md
```

Replace placeholders in the project copy, not the installed template. Host exports put the same directory under the exported skill location. Review before adopting existing project instructions or running any commands.
