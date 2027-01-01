# PR #99 — one approved hosted verification wave

**Verdict: BLOCKED (9/11 jobs succeeded; 2 failed).** No rerun, merge,
deployment or subsequent ref update.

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
