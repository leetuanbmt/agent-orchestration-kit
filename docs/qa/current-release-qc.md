# Current release QC status (2027-01-01)

**BLOCKED — one hosted CI wave: 9/11 jobs passed.** Current source is a local
unreleased candidate; the published exact PR #99 test merge
`5e8225fbf792cbb0a20931f247e053c3259de6e7` has tree
`bbb745ee89243867d9831ea5e13963001b93f20a`; later changes were not pushed.
See [release capability matrix](../artifacts/go-live-readiness/README.md),
[hosted run evidence](../artifacts/go-live-readiness/hosted-ci-99/README.md)
and the [project-local verification feature map](../verification/README.md).
Older generated reports from 2026-11-05 remain historical, not live verdicts.

## Current test scenarios and traceability

| QC ID | Scope / observable acceptance | Exact evidence and status |
|---|---|---|
| QC-CORE-01 | Full platform core and QA; no missing check or fabricated pass | Hosted Linux 1,279 PASS / 136 skipped; macOS 1,283 PASS / 132 skipped; Windows 75 PASS / 6 skipped; QA 119/119 PASS. Separate dogfood job FAIL. |
| QC-WEB-01 | Actual current task, Inbox review, scope/identity, workflow and mobile viewport | [Visual and action evidence](../artifacts/go-live-readiness/web-visual/) 15/15 Linux baseline and 4 focused browser tests on prior product tree; current source 2c81269 fresh Inbox and populated workflow real browser tests 2/2 PASS, [25 current screenshots](../artifacts/documentation-backfill/README.md). Owner visual acceptance separate. |
| QC-WEB-02 | Isolated TLS HOME, real browser and wrong/replay denial, no mutation | Hosted dogfood cache path failure; [local remediation](../artifacts/go-live-readiness/hosted-ci-99/browser-local-remediation.json) actual Chromium PASS. Not second hosted PASS. |
| QC-DESK-01 | Extract/install and relocate exact QC packages; clean uninstall | Hosted Desktop distributions 3/3 jobs PASS; Linux local 11/11, 10,915 files exact. Physical GUI and signing NOT_RUN/BLOCKED. |
| QC-STATE-01 | Upgrade, fallback, preserve state and external-effect latch | [8/8, 62 CLI commands](../artifacts/go-live-readiness/stateful-upgrade/README.md), one effect, no unsafe replay. Not signed release upgrade. |
| QC-CLAUDE-01 | Managed permission upgrade, canonical scope and denies, preserve owner rules | Cloud 66/66 tests PASS, including actual installer lifecycle and scripted Write fixture. Official Claude rule semantics; native startup warning not independently replayed. |
| QC-AND-01 | Cold launch, valid native host input, cleartext/untrusted CA/hostname/invalid code denial | [Actual Mac first run](../artifacts/go-live-readiness/hosted-ci-99/mac-android-qc-first/android-local-qc.md): NPE reproduced and fixed; post-fix native launch and negative cases observed. |
| QC-AND-02 | Actual valid pairing, scoped observer, restart, exact task/workflow IDs and no mutation | [Final actual Mac diagnostic run](../artifacts/go-live-readiness/hosted-ci-99/mac-android-qc-final/android-diagnostic-qc.md): 10/10 installed emulator checks PASS on 22a90eb, exact scoped workflow and no-mutation receipt; one successful run, not proof of the earlier transient cause. Fresh physical API33 ARM64 normal-debug install+launch PASS separately; physical LAN pairing NOT_RUN. |
| QC-IOS-01 | Installed iOS SwiftUI user journey with real TLS, scope, invalid/one-use code and uninstall | Hosted native simulator test 9/9, [artifact and 3 captures](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53146896027/artifacts/18404929394) on published candidate. |
| QC-LAN-01 | Real phone private Wi-Fi, platform network permission/trust/recovery, no public listener | [Physical release gate](../artifacts/go-live-readiness/hosted-ci-99/mobile-private-lan-gate.md): NOT_RUN/BLOCKED. Localhost/ADB reverse does not establish LAN behavior. |
| QC-RELEASE-01 | Signed/approved native builds, actual installation/update/rollback, provider live auth and inference | BLOCKED; separate release identity, real device and provider pilot needed. |

Historical per-feature fixture lab and test contracts are in the [Prompt Book](../prompt-book/04-practice-and-verification.md). Plan selection is read-only and does not run tests or assign a PASS. Test cases must be reconciled with source changes and independent actual outcomes before acceptance. Do not add success marks to cases without a receipt on the relevant candidate.
