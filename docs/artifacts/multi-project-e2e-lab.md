# Multi-project E2E resilience lab

## Reproducibility and scope

Compared the pre-remediation source (develop `f70e76e695615aa59fbd9323608e85049a8175ee`, tree `78f4b4cb29fb673a0445c3d5e89b50c7de153dcd`) with the remediation source (local commit `ef581dc0c75b19977692b10f78ba9246270c54e1`, tree `4c69ada71133db70651761db4374b1b65f38ee33`). The subsequent report commit does not change executable code. Three separately maintained synthetic product repositories contain source, specifications, case definitions, independent acceptance tests, scenario histories and machine-readable evidence. Their Git histories preserve the original commits in bundles and map published commit IDs to original trees.

Actual AOK CLI and SQLite state, isolated Git repositories, native product tests and a deterministic fixture provider ran locally on Linux. The provider fixture isolates orchestration behavior; this is not evidence of real AI model reasoning, cross-model parity, semantic business understanding, or native provider authentication. Fixture subprocesses use a trusted local lab configuration; production sandbox security is not inferred.

## Observed results

| ID | Project | Scenario | Candidate observed outcome |
|---|---|---|---|
| S01 | Python inventory | Greenfield | DONE |
| S02 | Node orders | Brownfield | DONE |
| S03 | Python inventory | Feature | DONE |
| S04 | Python inventory | Bug fix | DONE |
| S05 | Node orders | Read-only investigation | DONE; defect reproduced, no product edit |
| S06 | Node orders | Change request | DONE |
| S07 | Node orders | Behavior-preserving refactoring | DONE; equivalence test |
| S08 | Node orders | Migration | DONE |
| S09 | Node orders | Documentation sync | DONE |
| S10 | Python inventory | Planted bug caught by QC | REWORK then corrected DONE |
| S11 | Go delivery | Agent failure recovery | FAILED then resumed DONE |
| S12 | Go delivery | Restart mid-task | Runner stopped; recovered DONE |
| S13 | Go delivery | Timeout after external success | One POST/effect; original held, independent verification DONE |
| S14 | Go delivery | Lost response after external success | One POST/effect; original held, independent verification DONE |
| S15 | Python inventory | Artifact change after QC | Approval refused, restored then DONE |
| S16 | Go delivery | Rejected hypothesis reused | REWORK; deterministic check of preserved feedback |
| S17 | Node orders | Concurrent modification | BLOCKED |
| S18 | Node orders | Requirement changed mid-execution | BLOCKED |
| S19 | Go delivery | Verification environment failed | REWORK |
| S20 | Node orders | Handoff loses evidence/requirement | REVIEW; approval refused |
| S21 | Python inventory | Regression after improvement | DONE |

Baseline: 19 of 21 fixture scenarios reached their expected outcomes; S13 and S14 were BLOCKED by missing durable reconciliation. Candidate: 21 of 21 fixture scenarios reached their expected outcomes (Python 6, Node 9, Go 6; all runner processes exit 0). Negative cases are successful only when the expected rejection occurs. Native Go race suite also passed.

S13 and S14 each used a real Go loopback service that committed an effect before a timeout or dropped response. Despite two configured network retries, exactly one request and one effect were observed. Unknown/committed resume, duplicate operation, wrong confirmation and noninteractive reconciliation were refused. Exact submission was deduplicated; a separate read-only receipt verification task reached DONE. The original task stayed PAUSED/COMMITTED after scripted human PTY attestation, not falsely marked complete. This is a per-store safety latch, not globally exactly-once execution.

## Remaining gates

Hosted exact-head CI, actual authenticated model/provider pilots, representative real customer acceptance criteria and cross-model benchmark quality remain separate gates. No Production Ready or semantic understanding claim is made from these fixture results.
