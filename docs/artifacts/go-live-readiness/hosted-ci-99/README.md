# PR #99 — hosted verification history

**Latest candidate: VERIFIED 11/11 hosted jobs; merged to `develop` for QC.**
Production release remains BLOCKED. The initial wave below is preserved as historical evidence.

## Initial wave (historical: 9/11 jobs)

PR head `ac027e5fb609871e07d99e90bdac00bec56dd1b1`, tested merge
`5e8225fbf792cbb0a20931f247e053c3259de6e7`. Fetched merge tree
`bbb745ee89243867d9831ea5e13963001b93f20a` matches local preflight
`f556e640855233a960b1ab1a3a5497097d6134c1` exactly.

| Workflow | Jobs | Result |
| --- | --- | --- |
| [Runtime Native](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53146895982) | Linux, macOS | 2/2 PASS; native provider inference NOT_RUN |
| [Desktop QC](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53146896053) | Windows x64, macOS arm64, macOS x64 | 3/3 PASS; installed payload 6,219 / 4,075 / 4,075 files; physical GUI and signed release NOT_RUN/BLOCKED |
| [Core and QA](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53146896026) | macOS 1,283 passed, 132 skipped; Linux 1,279 passed, 136 skipped; Windows 75 passed, 6 skipped; E2E 119 passed | 3/4 PASS; E2E job fails separately at browser companion |
| [Mobile Native](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53146896027) | iOS native simulator 9 actual checks; Android APK built, installed E2E failed | 1/2 PASS |

## Findings and local candidate

- [Ubuntu E2E failure](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53146896026/job/164577071478):
  all 119 tests succeeded (425.59 s), then Playwright could not locate the installed
  Chromium because companion dogfood changes HOME to isolate its TLS trust store.
  The remediation preserves an explicit/derived original browser cache and runs an
  actual isolated-HOME launch before the slow suite. Local source
  `e7d9a83f94a3285b5c92c70b603ee71f88735426` verified browser 153.0.8010.12
  via explicit cache and actual TLS user journey without certificate bypass.
  Separate default-cache fallback preflight and actual dogfood also passed locally.
  [Receipt](browser-local-remediation.json); fixture-only provider and local
  unsupported sandbox explicitly recorded.
- [Android E2E failure](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53146896027/job/164577071216):
  debug/release build and signature/origin/trust policy succeeded; emulator test
  failed before host entry (UIAutomator cannot locate "Host HTTPS origin").
  The previous success-only artifact policy discarded the pre-input screenshot.
  Exact cause of missing field remains **UNVERIFIED**. Local candidate adds stable
  IDs without removing accessibility labels, confirms foreground activity,
  requires fresh hierarchy/package, captures sanitized failure metadata and
  uploads only pre-input screenshot + safe JSON on failure. No raw hierarchy,
  token-bearing logs or post-credential screenshot are included.
  Debug and unsigned release APK builds succeeded; both stable resource IDs
  present, release trust system-only/cleartext false. Local 5 regression tests
  PASS, YAML/Bash/JS/Python syntax checks PASS. No KVM here; installed Android
  user journey remains BLOCKED, not a solved product verdict.
- [iOS simulator artifact](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53146896027/artifacts/18404929394):
  actual native XCTest against TLS AOK host, cleartext and hostname mismatch
  denied, wrong code denied, scoped review and blocked task evidence with
  duplicate IDs, observer-only controls, disconnect/replay denial, uninstall,
  independent CLI/Git unchanged. Three actual simulator screenshots available;
  not physical-device, owner visual acceptance, or production signing evidence.

Local scope only; no additional hosted CI until explicit authorization. Native
Android must be reverified, and physical/native visual and signing, authorized
live provider usage and release-specific gates remain separate.

## Subsequent isolated Mac Android evidence (not hosted CI)

The original hosted missing-field cause cannot be established from its discarded screenshot. A later actual API 36 emulator reproduced a startup insets NPE, corrected in cloud source; setup and negative TLS/code paths then executed. The [first run](mac-android-qc-first/android-local-qc.md) and [revised warm run](mac-android-qc-revised/warm-avd-report.md) preserve the distinction: direct Pair submission no longer returns to HOST, but valid pairing remains BLOCKED on CODE. Safe credential-free diagnostics in 2c81269 passed seven focused tests, not a further installed run. See [current release QC](../../../qa/current-release-qc.md).

### Later verified installed run

The [diagnostic candidate 22a90eb](mac-android-qc-final/android-diagnostic-qc.md)
passed all 10 actual installed emulator checks and fresh physical Android
API33 normal debug install/launch. Earlier failures remain historical; the
exact earlier transient cause is not proven. Physical LAN, hosted API35 x64
and store-signed release remain separate.

## Final authorized wave (2027-01-02, ICT)

- PR head: `188cd2f8fd97d3905ad0a9db5bed64ad352cf619`; candidate tree: `de8bb56fdfaffcd47ef1f330b2bb3e54607e5275` (local candidate `460b3fa`). Tested synthetic merge: `a6a9aa608845d55a79f0add90295c34c705d6be4`.
- All four workflows and eleven expected jobs completed successfully. GitHub recorded merged PR #99 into `develop` at 00:18 ICT, merge SHA `82d83b06e82bb85795a48171e5192370b4df3081`. No production release or main merge.

| Workflow | Observed result | Evidence |
|---|---|---|
| [Core / QA](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53169559071) | 4/4; Linux 1,289 passed / 136 skipped; macOS 1,293 passed / 132 skipped; Windows 76 passed / 6 skipped; QA 119 passed; isolated-HOME Chromium preflight and real TLS dogfood succeeded | [Browser artifact](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53169559071/artifacts/18413749153) |
| [Runtime native](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53169559048) | 2/2, Linux and macOS package acquisition | No live auth/model calls claimed |
| [Desktop QC](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53169559025) | 3/3, macOS ARM64/x64 and Windows x64 | Installed QC packages, not signed production distribution or physical GUI acceptance |
| [Mobile native](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53169559088) | 2/2; Android 10 checks, iOS 9 checks | [Android artifact](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53169559088/artifacts/18414186340) · [iOS artifact](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53169559088/artifacts/18414201425) |

The previously failing Ubuntu browser companion and Android installed-native jobs both passed on the corrected candidate. Android checked actual CLI fixture execution, cleartext, certificate/hostname and wrong-code denial, valid scoped native UI, restart, uninstall and unchanged Git state (two scripted provider calls; zero native model calls). iOS checked actual HTTPS, cleartext/hostname/wrong-code denial, scoped native evidence, observer-only controls, disconnect/replay refusal and uninstall, with three actual captures. The initial missing-field failure's exact cause is still unproven. Physical LAN, owner visual acceptance, release signing/update and authorized live-provider/cross-model pilots remain separate. CircleCI opt-in is configured but no hosted parity run was triggered.
