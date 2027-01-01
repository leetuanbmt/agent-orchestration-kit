# Go-live readiness — AOK release candidate
**Decision: BLOCKED for production/public release (2027-01-01).**
The single authorized hosted wave for [PR #99](https://github.com/leetuanbmt/agent-orchestration-kit/pull/99)
finished 9/11 jobs. Actual tested merge tree exactly matched published head
`ac027e5fb609871e07d99e90bdac00bec56dd1b1`. Later fixes are local cloud
commits and Mac native E2E candidates; no subsequent ref update, CI, merge,
public release or deployment occurred. [Hosted CI report](hosted-ci-99/README.md)
and [current QA status](../../qa/current-release-qc.md).
Android local installed emulator E2E is **VERIFIED 10/10** on later candidate
22a90eb, including valid pairing and unchanged project state. A separate
physical Android API33 normal-debug install and launch passed. iOS installed
simulator passed on the hosted tree; physical private LAN, owner visual
acceptance, signed distribution, real provider usage and release upgrade
remain separate gates. See [final Mac evidence](hosted-ci-99/mac-android-qc-final/android-diagnostic-qc.md)
and [private LAN release gate](hosted-ci-99/mobile-private-lan-gate.md).

## Historical local-preflight snapshots

Product baseline 5aec19c9164706a0a86db7f53465e19f896c6de0, tree
2bd5ed5b4225293cae4bdaed75d8e4f778aa09eb. Release preflight commit
14b8ef2d61318a488c73d6f046c44caaa06a3eff extends it with project verification
maps, fixed test drivers, CI scope and state-preserving recovery instructions;
no production Python, frontend, Android/iOS source, dependency lock or
security-policy change. Build and test receipts explicitly name their tested
commit. The follow-up UI candidate is 919d361ae7145d60d2fc57579483c4d6cc586af2,
tree cac4aebc7f7f4cef9c4586243b725507f089650c. It harmonizes all
drawer command surfaces and agent report labels, fixes the regression
screenshot mask, and refreshes verified Linux visual evidence.
Evidence-only commits appended later are not a claim of new native
or hosted verification.

## Current release capability matrix

| Distribution or surface | Verified on named prior/current test snapshot | Remaining gate |
|---|---|---|
| Linux/macOS CLI/MCP/SDK | Hosted core Linux 1,279 PASS / 136 skipped, macOS 1,283 PASS / 132 skipped; local installed wheel Linux 11/11, stateful fallback 8/8 | Real authenticated provider inference, distinct release provenance; rerun on any changed relevant source |
| Local Web/TUI | Hosted 119/119 QA (before separate browser dogfood failed); local 15/15 pixel comparisons, actual browser/CLI/TUI captures, local dogfood remediation PASS; independent Web reviewer findings closed | Owner visual acceptance; no standalone public execution or remote provider auth |
| Linux portable Desktop | Local package 11/11, 10,915 matching files; QtWebEngine offscreen authenticated open/task/close | Physical GUI; signed release verification and supported dependencies |
| macOS Desktop | Hosted arm64 and x64 installed QC packages PASS (4,075 matching files each) | Actual physical GUI/accessibility; publisher Developer ID/notarization and release update |
| Windows Desktop | Hosted x64 QC installed package PASS (6,219 files), native core 75 PASS / 6 skipped, observer-only | Physical WebView2 GUI, signed install/update/uninstall; execution remains blocked |
| Android Companion | Hosted build/trust PASS, old native E2E FAIL; later actual Mac API36 ARM emulator 10/10 PASS including pairing and scoped observer; physical API33 ARM64 normal debug fresh install/launch PASS; unsigned release build PASS | Exact hosted API35 x64 candidate, independent native visual/accessibility, physical private LAN trusted pairing, signing/store |
| iOS Companion | Hosted simulator native XCTest 9/9 checks on published tree, actual screenshots; native Swift Foundation transport verified | Final candidate revalidation where relevant, physical iPhone local network permission/visual and provisioning/signing |
| Provider runtime | Linux/macOS native package acquisition QC PASS; no native inference in receipts | Official authorized live provider auth/inference, real sandbox, model-quality/cost evaluation |
| Deployment and team operations | Local-only workflow; private TLS read-only companion using localhost/ADB reverse fixtures | Physical private Wi-Fi onboarding; public TLS/RBAC/remote execution not implemented or authorized |

## Historical local preflight evidence

- [Installed wheels](linux-wheel-smoke.json): predecessor and exact product
  baseline build, wheel upgrade and idempotent init, CLI/MCP/SDK, integration
  export authority, loopback HTTP, uninstall. 11/11. Execution capability
  explicitly **BLOCKED_DEFAULT_VERIFICATION** on this Linux host.
- [Two-version recovery](stateful-upgrade/README.md): **8/8, 62 actual CLI
  commands**. Old DONE, human hold APPROVED, external effect PAUSED/UNKNOWN.
  Candidate adds exactly one event (26→27). Old fallback on cloned state
  preserves evidence and refuses replay/tampered approval. Forward reconciliation
  remains PAUSED/COMMITTED, one durable request and effect; original untouched.
  Both tested wheel versions are 0.1.0 but exact trees/artifact hashes differ;
  choose a unique release version/tag before public distribution.
- [Linux QC archive](linux-package-smoke.json): 306,991,054-byte portable
  Linux package on exact product baseline, verified SHA and 10,915/10,915
  payload files, relocated entrypoints, SDK/MCP/Web/cleanup, 11/11.
  QC tarball is not a signed public installer. A second exact build after
  committing the release preflight (14b8ef2) is [11/11 installed package PASS](linux-package-final-smoke.json),
  306,992,668 bytes, SHA-256 e6a44e00541bae82b0425a3ba9bda342589c8f58a042a3ce428c0f94b0698988,
  10,915/10,915 matching payload entries, no missing/extra/changed file.
  After the UI correction, the final product tree 919d361 was built again and
  [actual extracted package smoke](linux-package-919d361-smoke.json) passed
  **11/11**, all 10,915 installed files exactly matching, archive 306,993,800
  bytes, SHA-256 f8cd1e08c051e94af3aa8569c1e743aea40437bbedb5a24f805608d4e34cd13a.
  All three are internal QC, no public signing or physical GUI claim.
- [Actual offscreen desktop](linux-offscreen/desktop-offscreen-result.json):
  extracted exact Linux package, native QtWebEngine authenticated local app,
  read-only action HTTP 405, real task opens, both distinct actual rendered
  frames, listener closed and port reusable. [Overview](linux-offscreen/desktop-offscreen-overview.png)
  and [task detail](linux-offscreen/desktop-offscreen-task-detail.png).
  Test-only display-availability override, offscreen software renderer;
  no production source/CSP change or physical GUI claim.
- [Browser companion dogfood](companion-browser-dogfood.json): actual product
  source clone with planted pairing regression; scripted executor restored
  exact bytes, independent RED/GREEN, review held; real Chromium trusted TLS,
  wrong code/replay 403, remote mutation 405, no JS errors. Not a native app
  screenshot, provider benchmark or human approval.
- [Android/iOS implementation and transport](../native-companion-vertical-slice/README.md):
  independent source recheck closed the concrete findings on both apps.
  Android signed debug build; unsigned release; iOS Foundation Linux transport
  compiled, tested real host TLS on that snapshot. The subsequent iOS installed simulator and partial Android Mac journey are recorded above; no owner/native visual PASS.
- [Native provider runtime acquisition](native-runtime-smoke.json): exact 5aec19c Linux Codex 0.180.0 and OpenCode 2.7.0 verified release archives, extraction, version/help, selection and reactivation. No login or native inference. Claude/Agy and real subscriptions still need separate verification.
- [Feature-map plan receipts](verification-map-plans.json) and
  [mobile](mobile-map-final.json), [distribution](distribution-map-final.json):
  removed Java source path was broken in the prior map; corrected to actual
  Kotlin/Swift sources and fixed executable Python drivers. All 13 map plans
  resolve read-only; PLAN_ONLY is not a test verdict. Actual map regression
  asserts source/driver existence and non-PASS case statuses. The stateful
  rehearsal is a new explicit verification case.
- Mobile CI scope: native clients no longer render Web CSS/JS, so Web-only
  stylesheet or dashboard JS changes do not trigger the native mobile matrix;
  companion pairing HTML, host progress/API source, native files and workflow
  changes still do. Six local static path checks at that point; see the later hosted wave separately.

## Regression strategy and limitations

- Unchanged actual unit/platform/verification/health tests: **512 passed,
  14 skipped** in 63.73s. Skipped platform/provider-specific conditions are
  not pass evidence.
- Default full suite on this cloud host was interrupted after repeated
  confirmed verification refusals. In a real CLI/MCP fixture the task went
  to REWORK and verification recorded "requested confinement is unavailable;
  the check was not run" instead of executing unconfined. Do not change
  production defaults to hide this blocker.
- Functional diagnostic used a **separate disposable source clone** and
  opt-out only on known scripted fixture configurations
  ([fixture-only diff](fixture-only-diagnostic.patch), apply with
  git apply --unidiff-zero). Core integration/e2e: 725 passed, 38 failed,
  6 skipped in 677.09s. Failure follow-up:
  - Direct test fixtures still defaulted to auto when bypassing the fixture
    helpers. [Targeted fixture diff](targeted-fixture-only-diagnostic.patch)
    exercised post-verification scope, agent/verification process cleanup,
    review persistence, recover/cancel and risk routing; **37 passed**.
    SDK targeted scripted fixture verification: **2 passed**.
  - FDE test selected system Git because the cloud adds a synthetic ancestor
    /tmp/.git, excluding the fixture executable beneath it. Exact unchanged
    test passed with its trusted temporary executable outside that artificial
    checkout boundary. No product trust rule relaxed.
  - Native Codex sandbox test remains **BLOCKED**. Dot's installed
    codex-cli 0.172.0-alpha.2 failed in the baseline probe *before* any AOK
    policy was passed, reporting an app-server socket ownership/mode error.
    Private runtime directory retry gave the same result. Do not relabel this
    as provider-sandbox PASS.
- Full functional QA diagnostic: **116 passed, 3 failed** (22m18s).
  Failures were the many-task latency threshold (2.037s vs 2s during parallel
  work), explicit opt-out of sandbox in the diagnostic security fixture, and
  fifteen obsolete pre-redesign Linux visual baselines. These are recorded
  as failures, not silently removed or counted as production passes.
  The exact unchanged many-task test subsequently passed in isolation
  (150 real task creates, 119.02s total, original per-create/list
  limits intact). The earlier concurrent latency failure remains recorded;
  the isolated result is not a general performance benchmark.
- Independent visual review inspected all fifteen current unmasked captures
  ([actual Chromium screenshots](web-visual/)). Two issues were found:
  non-Inbox drawer command/agent-report inconsistency and a background-table
  screenshot mask obscuring verification evidence. Both fixed and independently
  rechecked in light/dark without any functional data removed. The Linux
  baseline refresh uses actual Chromium 153.0.8010.12 with pinned test fonts,
  unchanged 0.1% tolerance and no mask over the evidence. Re-running with
  baseline update disabled passed all 15 comparisons; exact focused real
  browser rerun **4/4** (visual, drawer layout, Inbox workbench, task actions)
  in 95.97s in the explicitly opted-out scripted fixture. macOS reference
  images remain unverified and are not copied from Linux. No owner
  visual approval is inferred from the automated or independent review.
- QA security test now explicitly requests auto, even under opt-in functional
  fixture mode, and asserts either real write denial or refusal before any
  execution on an unsupported host. Exact unsupported-host fail-closed test
  passed. Native write confinement itself still needs a capable host.
- Reusable Kotlin/Swift native transport Python drivers passed against real
  TLS fixture and existing check contracts. They call the fixed production
  Kotlin/Foundation transport, not WebView, not an arbitrary shell command
  and not a native installed-UI claim.

## Controlled next release gates

1. Local Android valid pairing and scoped observer, no mutation, restart and
   cleanup are verified on 22a90eb; physical normal debug launch also passed.
   Revalidate the updated candidate on the exact hosted API35 x64 matrix.
   Preserve the local QC-only workflow and credential-free diagnostics.
2. Keep current PR #99 draft (head ac027e5). The one authorized hosted wave is
   complete; do not automatically rerun or push subsequent changes. Local
   fixes and named receipts are not a hosted PASS.
3. Independently review real native screens, physical desktop and private
   LAN phone acceptance; do not infer these from simulated views or test CA.
4. Choose release version and channel, obtain authorized publisher signing/
   notarization/provisioning, rehearse upgrade and fallback on actual signed
   releases, verify live providers on supported hosts, and only release/deploy/
   merge after all applicable gates pass and the owner authorizes the action.
