# PILOT0 prompt-first — engineering candidate evidence

**Status: IMPLEMENTED IN PART / QUALIFICATION PENDING.** Not a production release or authorization for R1/R2. Design baseline: published onboarding commit `49b97203afbd302deb146dfa2422c36b19f94c38` (source tree `47cb099aa9bfcf7d49bf73bfb5683763bf175241`). Cloud local base has equal tree, distinct commit history. Changes are stacked on the published candidate when delivered. No hosted CI or real model inference.

## Foundation decisions

- macOS preflight reproduced all four reported timeout scenarios (five processes), sampled kernel write blockage, then drained 6,271–9,607 bytes without keys; child exit 0 within 0.051–0.107 s. Same installed old candidate, external drain-only replay 11/11. Fix harness to read continuously and preserve bounded deadline, transcript, exit code and process-group cleanup. Do not attribute a harness backpressure artifact to the presenter framework.
- Intentional config status: missing settings with no legacy sidecar → MISSING; legacy sidecar without settings → MIGRATION_REQUIRED; canonical v2 → VALID. Old warning test expected MISSING/false for a sidecar. Update those assertions only. Initial independent Linux foundational suite 14/14 including two deterministic PTY controls.
- External adoption remains owner-controlled machine-wide path/hash pinning. A copied synthetic pin can resolve outside its initial fixture root; do not equate same-UID pin copying with product compromise or claim root-bound receipt. Owner-selected qualification boundary revised to external isolated fixture guard/OS confinement, not product runtime-trust rewrite. Linux disposable distinct UID and network-none lab denied other UID, wrong root/home/class denied effect, loopback passed, reserved-address connect denied. Mac nested Seatbelt blocks strict verifier, correctly REWORK; split sibling Seatbelt on inert fixture executable and native strict verifier on exact installed onboarding candidate: one synthetic provider invocation, x=1→2, strict receipt VERIFIED/REVIEW, wrong scope no execution effect, tampered pin no fallback. Same-UID hostile owner isolation and real provider not qualified. This is mechanism evidence on the onboarding base, not final wheel qualification.

## Implemented candidate slices

- Bare CLI inline transcript; separate explicit `aok tui` dashboard retained. Guided setup only on request, draft survives cancel; deterministic slash options and bounded settings preview/confirm CAS.
- Read-only consultation with verifiable tracked source references; explicit single-file literal change only, confirmation and exact full-file digest, unsupported/material inputs hold. Durable scoped questions, atomic one-time decision, revision/expiry/mode checks, headless NEEDS_INPUT and human-only answer.
- Owned stop, safe park, exact verification-only resume of durably completed provider edit, no duplicate provider call; missing evidence or drift is held. Recorded state/evidence/diff summary without raw secret-bearing payloads.
- Prompt surface remains intentionally bounded; no batch/Viewer/team sharing or independent `/plan` (R2). Existing automation subcommands remain. Mode labels/authority preserved; broader autonomous plan confirmation cadence, semantic understanding and supported native provider behavior require their own tests.

## Gate discipline

Cloud fixture and unit/integration tests are not equivalent to official native provider E2E, actual macOS Terminal visual/latency sign-off, or overall PILOT0 PASS. The final candidate requires a pinned release artifact, strict Mac fixture/user-path checks, independent visual evidence, exact numeric latency, install/update/recovery and all required PILOT0 acceptance receipts. Do not count a blocked test as pass. No R1 user research/benchmark run or release readiness claim.
