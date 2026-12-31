# DevOps / SRE operations and recovery

- Release/incident ID, scope, environment, exact artifact/source revision, responsible owner: [ ]
- Dependencies, infrastructure, secrets references (never secret values), permissions and constraints: [ ]

## Deployment plan / runbook

- Readiness gates, approved change window, human owner, prerequisites/backup, staged rollout and exact procedure: [pending]
- Monitoring (health, metrics/traces/alerts, baseline thresholds), smoke and E2E checks, operational impact: [ ]
- Failure triggers, rollback/restore steps, state/data/external effect reconciliation and verification: [ ]
- Escalation and recovery ownership, test results and rollback drill evidence: [not run]

## Incident report / postmortem

- Symptoms, timestamps with timezone, affected users/services, current state and impact: [ ]
- Evidence-backed timeline, mitigation/restoration and verification: [ ]
- Root cause and contributing factors; rejected hypotheses and evidence: [ ]
- Corrective/preventive actions, owners, deadlines and validation: [ ]
- Follow-up monitoring and unresolved risks: [ ]

A runbook prepares bounded procedures; it does not authorize production access or execution. An incident assessment/release readiness task remains read-only; any repair or real deployment requires separately authorized scope and safeguards.
