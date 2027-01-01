# Stateful two-wheel upgrade, fallback and recovery

**VERIFIED_FIXTURE: 8/8 gates, 62 actual installed AOK CLI invocations.** This is a local Linux wheel/runtime state compatibility rehearsal, not a hosted native installer, signing, physical GUI, production rollout, general rollback guarantee or authenticated provider benchmark. The two pinned revisions share the same task/storage schema. Both wheel metadata versions are 0.1.0, so exact Git tree and wheel SHA-256 distinguish the versions.

## Reproduce

Run [the actual driver](../../../../scripts/stateful_upgrade_smoke.py) in a trusted disposable local POSIX environment. No real provider credentials or production state. A new external lab directory is required; keep it outside the checkout being audited. Offline mode uses the existing locked dependency cache, not a claim of cold offline installation.

    UV_CACHE_DIR=/tmp/aok-native-uv-cache python scripts/stateful_upgrade_smoke.py \
      --repo . \
      --previous-ref abdf62ee9ae896428cd1335c4b23f1c15b6bc990 \
      --candidate-ref 5aec19c9164706a0a86db7f53465e19f896c6de0 \
      --work /tmp/aok-stateful-qc-new \
      --evidence /tmp/aok-stateful-qc-receipt.json --offline

The executed driver materializes each committed source independently with Git archive and builds each wheel with uv build --wheel --offline, installs locked dependencies in separate environments via uv sync --locked --offline --no-dev --no-install-project and installs the exact wheel with uv pip install --offline --no-deps. Both entrypoints are the installed aok executables, never source import via PYTHONPATH. [Exact wheel hashes, source trees, task specs and command receipts](receipt.json).

| Gate | Actual observed result |
|---|---|
| Separate wheels | Python 3.12.16; old wheel SHA d0bacca0458addc2c58f974d7daca37fe7712942b2f6d5498265ec1702368606, new wheel SHA 3e3d0de5dc31d9230b78b278dc2c124a46dd1cf0e8df2e9b502c7b040dcc61f1 |
| Old-state seed | T0001 DONE with deterministic verification and client review; T0002 APPROVED waiting for human, not auto-closed; T0003 PAUSED UNKNOWN, one actual local POST durably applied with response lost |
| Settle and backup | No live fixture runner/provider PIDs or reserved usage rows. Coherent SQLite backup API of bridge.db and accounts.db; integrity check, schema/logical digests, all 14 non-SQLite evidence files; copy exact project and settings |
| Candidate read of predecessor state | Exact old task specs, attempts, review records, handoffs, log references and effect reconciliations; logical/evidence fingerprint unchanged |
| Candidate controlled event | T0004 READY added; events 26 → 27, three old task rows and three attempts logically unchanged, previous event prefix retained; accounts DB and all 14 evidence file hashes unchanged |
| Clone and fallback | Post-upgrade backup cloned into the same disposable state path to preserve worktree and absolute evidence identity. Original state directory moved aside intact. Old wheel reads all four tasks and exact historical results on clone |
| Failure/authority guards | Old wheel refuses normal and fresh-session resume of UNKNOWN, deduplicates original effect spec, rejects altered request with same operation key, denies noninteractive approval; a synthetic typed PTY attempting approval after tampering with hold's verified file is refused. Original file bytes restored; DB and evidence unchanged. |
| Forward recovery | New wheel reopens clone, refuses UNKNOWN replay; synthetic PTY reconciliation using actual durable GET records COMMITTED, task stays PAUSED; resume still refused. DONE and APPROVED preserved. Original remains UNKNOWN with 27 events; clone has 28 events, exactly one reconciliation. External ledger remains requests=1/applied=1. |

## Evidence and boundaries

- [Machine-readable result](receipt.json): 8/8, each task spec, 62 command records, exit codes, structured state, SHA-256, coherent backup logical/file fingerprints and negative-case reasons. Fixture-only verification uses explicit verify_sandbox=none on an isolated synthetic repo because local host confinement is not being certified by this rehearsal. Agent adapter is scripted from the predecessor's tracked test protocol; the HTTP fault service performs real durable SQLite writes and loses the network response, not mocked status.
- [Independent final database read](final-verification.json): both state DBs pass integrity check; current clone COMMITTED, preserved post-upgrade source UNKNOWN; external ledger one request/effect; account ledger and evidence files unchanged during upgrade. No destructive restore of live data.
- First disposable run correctly produced the three target states and durable effect but the driver wrongly expected a verification object on a transport failure (actual verification null, no checks dispatched). Adjusted the fixture assertion to accept no verification and independently check that no command dispatched. A PAUSED row may retain a dead recorded provider PID; backup conservatively checks the PID is absent and refuses if present rather than erasing historical identity. Second clean run passed all gates. This was a test-driver correction, not an application state-safety fix.
- Fallback is proven for this pinned predecessor/candidate pair and this synthetic state, not all historical/schema-incompatible versions. Production operators must quiesce writers, retain the original coherent DB/evidence/settings backup and verify actual compatibility on a clone before any rollback; never replay an unresolved external effect or hide new history.
- POSIX PTY and Linux local test only. Windows native remains observer-only; macOS/native installers, provider sign-in, notarization, certificate rotation and live provider compatibility require their own gates. No ZIP, binaries, real customer data or provider credentials published.
