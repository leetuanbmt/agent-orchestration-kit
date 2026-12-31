# Model-agnostic harness optimization

Baseline: `4caebe8175b7366c70810cc5612a59a895862344`. All modifications are isolated to the harness branch. The existing configured review workflow remains the default.

## Findings addressed and boundaries

| Area | Candidate changes | Verification boundary |
| --- | --- | --- |
| Verification and evidence | Nonempty checks for test-only workflows; explicit review-only human gate; bind complete worktree, index, criterion contract, and watched inputs | A passing command is evidence, not proof of arbitrary business semantics |
| Git and worktree | Raw inventory and content/mode fingerprints; reject hidden index state and unsupported transforms; private temporary patch object store | Clean review checkout required for unsupported Git configurations |
| Business requirements | Typed task classification, approved source SHA/authority, decision coverage and risk floors | Owner must establish source authority and semantic correctness |
| Review and context | Complete acceptance criteria and check outcomes; author verdict omitted; thin portable instructions and references | No native cross-provider quality inference |
| Routing | Optional low-risk deterministic route with exact owner-trusted checks; explicit quota unknown state | Default stages unchanged; owner must opt in |
| Installation | Managed portable AGENTS.md and safely replace unchanged installed files | Preserve user-owned instructions; modified managed files require resolution |

## Mechanical benchmark

Five independent synthetic fixture runs per arm, same initial task and exact assertion. Both baseline (15/15) and candidate (20/20) reached the expected state and file contents. Full per-run observations are in [the benchmark JSON](model-agnostic-benchmark.json). Reproduce with each checkout's installed Python: `python scripts/benchmark-harness.py --checkout /path/to/checkout --repeats 5`; invoke this same script with the baseline environment and `--baseline` for the old version.

| Arm | Baseline prompt bytes | Candidate prompt bytes | Baseline fake calls | Candidate fake calls | Baseline Git calls | Candidate Git calls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Execute + test | 1,422 | 1,469 | 1 | 1 | 41 | 37 |
| Execute + test + review | 3,012 | 3,193 | 2 | 2 | 43 | 39 |
| Plan + execute + test + review | 3,837 | 4,379 | 3 | 3 | 45 | 41 |
| Opt-in risk-based low-risk route | — | 1,469 | — | 1 | — | 37 |

Compared with the baseline full workflow, the eligible low-risk route uses 61.7% fewer prompt UTF-8 bytes, 66.7% fewer fake CLI calls, 17.8% fewer Git subprocesses and 42.7% lower median local elapsed time (0.2657s vs 0.1522s). Within a fixed arm, prompt bytes increased to preserve the full evidence contract. Auto-loaded instruction bundle size decreased from 32,545 to 9,195 bytes (71.7%). These are mechanical measurements, not billed token savings.

## Migration

- Existing review-enabled configurations keep their review stage. Opt in to `workflow.review_policy: risk_based` only after the owner pins exact `trusted_verification` commands.
- Test-only tasks require real verification commands. Review-only tasks cannot automatically reach DONE; human approval is explicitly required.
- Resume/reverify legacy approvals lacking a bound manifest or changed task contracts.
- For business-impact tasks, configure `business_sources` with approved SHA-256 and authority, then supply the business contract. Unresolved decisions require an authoritative owner decision.
- Quota status without current telemetry is `unknown`; owners may opt into blocking unknown quota.

## Release gates

Independent synthetic challenge suite: 16/16. Product regression and CI evidence are reported in the PR; local native Codex sandbox probe fails before model execution on this host (also fails on baseline). Native Claude Code, agy and OpenCode were unavailable. Browser tests could not launch the required Chromium binary locally. No real-project multi-model pilot was completed. Therefore **BLOCKED for rollout**: the ≥30% billed-token-per-success target, ≤5 percentage-point model gap, native compatibility and real-project pilot remain unverified. Do not treat the mock runs or the instruction-size measurements as native model performance.
