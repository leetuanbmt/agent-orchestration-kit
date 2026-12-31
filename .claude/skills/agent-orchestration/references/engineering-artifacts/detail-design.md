# Detail Design — business behavior

- DD ID, module/function, REQ/US/AC links, owner, version: [ ]
- Authoritative source sections and exact revision/digest; approval status: [ ]
- Objective, trigger, preconditions, actors and permission boundaries: [ ]
- Business entities, lifecycle, invariants and observable postconditions: [ ]

## Business flows and states

| Step / transition | Actor/event + prior state | Preconditions / validation | New state / output / external effect | Source / AC |
|---|---|---|---|---|
| [ ] | | | | |

Describe normal and alternate flows, including rejected transitions and side effects that must not occur. Reference a decision table, state diagram or sequence diagram when it makes complex behavior easier to verify.

| Exception / boundary / conflict / recovery | Trigger / rule | Expected observable behavior and persistent state | Source / AC |
|---|---|---|---|
| [ ] | | | |

## Independent understanding evidence (before dependent design)

- Assessor: [ ] | Independent reviewer and requirement owner: [ ]
- Scope, exact source revision/digest and evidence references: [ ]
- Explain each actor, invariant, transition, external effect and exception using an authoritative source; do not simply echo the requirement.
- Obtain independent expected outcomes from the approved source. Resolve missing or conflicting outcomes before comparing the assessor's answers to those expectations.

| Challenge ID / class (boundary, negative, conflict, recovery) | Linked AC / source | Initial state + input/event | Owner-approved expected outcome | Assessor's observed/predicted answer | Evidence / discrepancy |
|---|---|---|---|---|---|
| [ ] | | | | [pending] | |

For the runtime business understanding gate, cover all four challenge classes and every criterion with observable result, durable state and effects or their absence. If behavior or appropriate cases cannot be established, record a blocker and seek an authoritative decision; do not invent challenges merely to satisfy the schema. Use the [challenge](business-challenge.json) and [response](business-response.json) starters as separate owner-pinned evidence records where the runtime contract is required. The comparison table above is for the reviewer **after** independent assessment; never reveal expected answers to the blind analyst. Hold if any material question or discrepancy remains.

## Downstream design handoff

- Open questions / contradictory rules / blocker and owner: [ ]
- Traceability: DD → TASK/TC IDs, approved expected behavior revision and evidence: [ ]
- Business owner decision/status (pending unless independently authorized): [ ]

Technical implementation, schema, API and infrastructure design belong in the architecture/module plan; do not commit to them before validating business behavior.
