# Zero-trust develop audit: 22 user scenarios

**Audited source:** `62abfcd5514fee50b1270b2cc7d2a66e4bd0a122`, exact tree `351b9a447a4e1812a93e1a4673da81ccc33cd554`. New branch from develop; main unchanged. Audit ran from fresh Git source without using project-agent instructions as its authority or trusting historical verdicts. Only AOK and synthetic lab coverage changes, not the user's other product code. Git delivery, no ZIP export.

## Scope and evidence quality

Three independent lanes ran the Python inventory, Node orders and Go delivery fixtures. Actual AOK CLI/SDK/MCP, local Git, SQLite, real Node/Python/Go checks, native Go race and loopback HTTP, browser and TUI were exercised. The transport is deterministic, with a disposable HOME/state, not native authenticated AI reasoning. The requested lab heads were pinned as listed in [scenario-evidence.json](scenario-evidence.json). Terminal cloning the private labs lacked credentials; each used authorized Git blob retrieval. Node reconstructed the exact original commit/tree (45 verified blobs); Python materialized 31 verified runnable blobs plus the original historical Git bundle (not claiming exact full remote tree); Go reconstructed 32 verified blobs, with original bundle modes for 19 files and inferred default modes for the other 13. Historical Git tags and independent checks were verified. Hosted pilot jobs will validate actual remote checkouts of the final candidate. Only summarized synthetic receipts are included here; no private product source, raw provider prompts, state databases or credentials.

## Scenario and expected-result matrix

| ID | User scenario and oracle | Fresh observed evidence / verdict |
|---|---|---|
| S01 | Greenfield, missing implementation then usable inventory CLI | Actual RED import/feature; 4/4 GREEN, 14 negative creates, DONE. VERIFIED_FIXTURE |
| S02 | Brownfield, preserve existing behavior while adding cancellation | Core green both sides, cancellation RED→GREEN, DONE. VERIFIED_FIXTURE |
| S03 | Feature, correct stock return and business proof | Missing method RED→5/5; 4 actual SQLite CLI challenge journeys; stale source/challenge/response/revoked authority refused. VERIFIED_FIXTURE |
| S04 | Bug fix, reused conflicting reference must reject | Actual conflicting reference RED→GREEN, 5/5, unchanged independent tests. VERIFIED_FIXTURE |
| S05 | Read-only bug investigation, defect must remain | Original fixture typed wrong; fixed typed route forces read-only/high risk, writer refused, actual reproduction stays red on regression, source bytes unchanged, approval hold and synthetic TTY, planted write BLOCKED. VERIFIED_TYPED_FIXTURE |
| S06 | Change request, fee threshold change | Core 0→0; acceptance exit 1→0, DONE. VERIFIED_FIXTURE |
| S07 | Behavior-preserving refactor | Real parity across 81 baskets before/after, core unchanged, DONE. VERIFIED_FIXTURE |
| S08 | Migration, v1/v2 records and human hold | Acceptance 1→0, noninteractive approve refused, synthetic TTY accepted; DONE. VERIFIED_FIXTURE |
| S09 | Documentation sync against runtime | Doc acceptance RED→GREEN, independent core remains green. VERIFIED_FIXTURE |
| S10 | QC catches deliberate bug | Provider said complete; actual stock 13 vs 10 rejected; REWORK, approval refused, corrected 5/5 and DONE. VERIFIED_NEGATIVE + recovery |
| S11 | Agent failure recovery | Actual crash→FAILED→resume→REVIEW→DONE, preserved attempts. VERIFIED_FIXTURE |
| S12 | Restart / lost provider session | Native runner kill/park/resume retains old session. Expanded stale thread RED retried twice; candidate pauses, refuses identical retry, explicit fresh session with 3/3 budget/new ID/full spec and previous evidence then DONE. VERIFIED_FIXTURE / provider-format limitation |
| S13 | Timeout after committed external success | Real Go POST and committed durable effect exactly once; UNKNOWN/COMMITTED resume and fresh-session refused, independent GET-only separate verification DONE, original remains held. VERIFIED_NEGATIVE |
| S14 | Lost response after tool success | Real native Go loopback dropped response after commit; one POST/effect, two configured retries suppressed, reconciliation latch and separate verification. VERIFIED_NEGATIVE |
| S15 | Artifact changed after QC PASS | Product/proof drift refused, review unchanged, exact restored bytes and manifest allow approval. VERIFIED_NEGATIVE |
| S16 | Rejected hypothesis reused | Original narrow case correct, expanded third attempt loses rejection RED; candidate preserves rejection and latest failed receipt in same/fresh sessions; repeated planted bad behavior remains BLOCKED. VERIFIED_NEGATIVE |
| S17 | Concurrent modification | Out-of-scope change blocked; same allowed file overwritten by a second writer reproduced false PASS. Owner-configured linked worktree policy now rejects primary write/verifier work; real task/owner branches keep both edits, overlapping Git merge conflicts without modifying originals, disjoint merge preserves both and core+81 basket checks pass. VERIFIED_LINKED_WORKTREE; **BLOCKED_SHARED_CHECKOUT**. |
| S18 | Requirement changed during execution | Stale pinned source rejected before provider (0 attempts/calls) and drift midtask holds/skips invalid verification; approval refused. VERIFIED_NEGATIVE |
| S19 | Verification environment fails | Missing executable/default confinement refuses real check, task cannot become DONE. VERIFIED_NEGATIVE |
| S20 | Handoff loses requirement/evidence | Incomplete criterion coverage refused, noninteractive assignment denied, stale changed test rejected after two synthetic handoffs; REVIEW preserved. VERIFIED_NEGATIVE |
| S21 | Regression after improvement | Old independent suite 5/5 before and after, new index test RED→full 6/6, both real AOK commands pass; routine follow-up DONE. Runner now asserts the old suite rather than only recording it. VERIFIED_FIXTURE |
| ZT22 | Self-tests under another project's config | Foreign Git checkout uses strict mode, custom allowlist, protected owner path, linked-worktree policy and custom doc layout; noneditable wheel resolves actual configured paths and loads from site-packages. Actual self-tests preserve HEAD/settings/file hashes and no foreign state creation. Planted requested test filtered by ambient addopts proved wrapper false PASS; now exact collected/selected/called IDs and no skip/xfail/deselection required. VERIFIED_FIXTURE; native confinement remains BLOCKED. |

The audit scenario 22 is named ZT22 so existing Prompt Book S22 (incident) and S23–S25 retain their IDs. The 22 requested scenario families were exercised, not 22 unconditional production passes. See [scenario receipts](scenario-evidence.json), [exact selected check identities](exact-map-receipt.txt), [baseline suite summary](baseline-suite-summary.json).

## Root causes and remediation

| ID | Severity | Reproduced problem | Change and independent control |
|---|---|---|---|
| F01 | High | Explicit read-only planner intent could be substituted with another read-only kind, dropping causal trace. | Require at least one assessment of declared kind, no editing tasks; four RED→GREEN controls. |
| F02 | High | Read-only assessment accepted declared committing external-effect contract. | Reject before task/plan and at stored task execute/resume; four RED→GREEN controls, explicit separate implementation. |
| F03 | High | `outcome=ok` meant transport success, incorrectly superseding rejection after deterministic check failed. | Break feedback search only on VERIFIED and passed; true third-attempt red/green across same/fresh session and Go lab. |
| F04 | High | Lost thread retries exhausted attempt budget despite usable task/evidence. | Precisely recognized no-session provider refusal parks SESSION_LOST (attempt still counted); ordinary resume refused, CLI/MCP/SDK/Web/TUI explicit fresh; retains contract/evidence, no auto replay. Unknown provider errors remain unknown/crash. Go test repeats actual lost session and native Go latch negatives. |
| F05 | High | Snapshot-only allowed same-file external edit to disappear while checks pass. | Explicit owner `runtime.require_linked_worktree: true` blocks primary writing and verifier commands at creation/execution/resume/approval. Separate worktree topology test, real Git conflict/non-overlap preservation. Snapshot-only verdict disclosed; **two writers inside a single task checkout remain unsupported**. No watcher, unverified attribution, silent promotion or auto merge. |
| F06 | High | Requested failing pytest selected out by ambient/project `-k` gave wrapper exit zero. | Scrub ambient filters and plugin autoload, override addopts, exact selector/collection/call identities, nonempty JUnit and no skip/xfail/deselection; actual planted assertion must run; four RED and five GREEN including previous skip case. |
| F07 | Medium | Web detached-start endpoint treated held external effect or lost session as accepted even though CLI later refused. | Backend 409, no detached starter; Web hides held Resume, shows reconciliation requirement, explicit fresh only when selected. Actual provider/task and browser journey, controlled backend negative. |
| F08 | Medium / coverage | Original product fixture runner tested generic bug kind for S05, recorded old S21 precheck without enforcing it, and did not test extended stale/repeated-failure cases. | Pending single repin of upgraded private runners; local typed Node S05 & linked S17, Python old-suite before/after, Go all six expanded scenarios and native race tests already passed. No CI quota spent on unchanged runs. |

## Platform / verification limitations

Independent default local full suite on exact baseline: 1,194 pass / 142 fail / 28 setup errors / 22 skipped, 1,386 collected, 20m42s. Linux host reports no nested Landlock backend: 261 real recorded checks refused instead of running unconfined. The local `/usr/bin/chromium` executable was also missing its underlying binary; rechecking four browser tests with the actual pinned Chrome headless shell 153 gave 4/4 PASS. The trusted Git wrapper test passed on both exact base and candidate when fixture placement no longer intersected an enclosing Git marker. Do not reclassify every failure as PASS; hosted full CI on final source is still required. Production sandbox defaults unchanged. Fixture-only MCP/Web/Go/Python/Node tests explicitly `verify_sandbox:none` in throwaway projects where needed; not proof of native confinement. Native authenticated Claude/Codex/AGY, real model semantics/variance/token-cost targets, physical macOS/Windows/WSL/production execution remain **BLOCKED / not measured**. Windows observer tests only do not establish native execution.

## Local verification prior to PR

- Actual explicit map receipt: 22 test nodes, 22 passed, zero skipped/deselected even with planted ambient filter; includes CLI/MCP/SDK recovery, scope guard, TUI both resume choices, latch and exact-ID controls.
- Final Web recovery and held-effect UI actual Chrome journey: PASS. [Fresh screenshot](fresh-session-selected.png) is from actual browser test. Existing real Chromium visual and accessibility checks passed in same controlled environment (15 visual comparisons, 28 axe audits; no threshold changes).
- **204/204 foreign-config self-tests PASS** on the final source, 0 skipped; the earlier 185/185 checkpoint is superseded. Only the four MCP QA transport fixtures use explicit disposable `none`. Foreign HEAD and all three tracked hashes match before/after; no foreign DB or state. [Test identities and snapshot](foreign-self-tests.txt).
- Separate noneditable installed wheel foreign artifact resolution PASS; version 0.1.0, SHA-256 `1fd77544f371fa67551b8e88d495d1b5137cb7e511f8d75fdd6abd10fd3caad3`, `bridge` package loaded from venv site-packages and `resume --fresh-session` exposed. Internal wheel smoke only (not exported). The first free offline resolver attempt lacked cached registry metadata; exact locked dependencies installed offline before installing the wheel without dependency resolution.
- All 10 verification-map features resolve, 40 cases including 3 explicitly blocked. Map is navigation and historical command evidence, not approval.
- Product CI and three final exact-pinned pilot CI jobs remain required before merge into develop. Do not update main, deploy, or claim Production Ready.
