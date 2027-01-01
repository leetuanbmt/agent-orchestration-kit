# Native companion vertical slice — local candidate

> Historical vertical-slice snapshot. See [current native evidence and unresolved gates](../../qa/current-release-qc.md) for subsequent installed iOS and Android runs.

Parent local Web UI candidate: `d057926`. Native app information architecture
is independent from Web; current product capabilities and HTTPS authority are
unchanged. See [native companion product design](../../design/native-companion-product-design.md).
Android: Kotlin platform Views. iOS: SwiftUI native navigation hosted by UIKit.
No WebView/WKWebView product screens, no extra provider controls, no remote
execution/approval, no certificate bypass, no server changes.

## Evidence status — separate gates

| Gate | Android | iOS |
|---|---|---|
| Native source implementation | Implemented | Implemented |
| HTTPS transport on local host | [Kotlin/JVM evidence](android/transport-receipt.json) | Swift Foundation Linux evidence below |
| Native app package | [Verified APK build](android/build-receipt.json) | BLOCKED: macOS/Xcode not connected |
| Installed E2E, platform accessibility, real native screenshots | BLOCKED: no accessible KVM/emulator | BLOCKED: no Xcode/simulator |
| Independent source review | Targeted findings resolved at source | Targeted findings resolved at source |
| Independent native visual review | BLOCKED — no screenshots | BLOCKED — no screenshots |
| Signed store release / physical device | Not verified | Not verified |

## Swift verification (Linux, not iOS runtime)

Verified release Swift 6.2.3 Debian 12 x86_64 toolchain locally using
[official release listing](https://www.swift.org/install/linux/debian/12/) and
[signing key fingerprint](https://www.swift.org/keys/active/):
`52BB7E3DE28A71BE22EC05FFEF80A866B47A981F`.
Archive SHA-256 `d47b7416f68e75b3b8ed538c939dc6e5a9e9a8de2d605389661d2ef31e75b772`.
The compiler used Swift 5 language mode for the transport, matching the project.
Native App.swift and UI tests were syntactically parsed; this is not SwiftUI
SDK type checking or a simulator build.

- Origin admission: 27 checks PASS.
- Transport policy: 31 checks PASS, including exact session cookie policy,
  malformed scope/IDs, withheld account inventory and exact read-only result
  command. Approve/resume, different task and injected command rejected.
- Real Swift Foundation TLS journey: trusted pairing, wrong code rejection,
  two explicitly selected CLI-created tasks with duplicate T0001 across two
  checkouts, independent readiness check passed in REVIEW, protected .env
  change blocked with no checks, task/request detail, unauthorized project,
  actual server expiry, disconnect and one-use replay refusal.
- Untrusted CA: independently observed UNKNOWN_CA server TLS alert and no HTTP
  dispatch. Trusted fixture CA with wrong SAN hostname: Swift rejected before
  HTTP dispatch. Linux FoundationNetworking ignored ordinary CA env overrides;
  the successful run used bubblewrap read-only mount namespace with only the
  fixture CA file at its normal trust path. Global system certificate bundle
  SHA-256 unchanged. No application trust exceptions or certificate bypass.
- Real AOK host companion integration tests: 3 passed (4.33s) on this candidate.

The real TLS harness and setup are `mobile/ios/tests/TransportTests.swift` and
`mobile/scripts/ios-e2e.py --transport-test <compiled binary>`. CLI fixture
independent verification uses the scripted Codex protocol only to produce
a deterministic product change; no native inference proven.

## Android verification (Kotlin/JVM plus APK build; not installed UI)

The production Kotlin sources and pinned Kotlin 2.2.21 / JDK 21 / SDK 36 direct
build were verified. The exact debug APK is 692,779 bytes, SHA-256
`edc3c086c9b48a723c028cf2f7f773717d9005cc5ae0e03586a94134858382ee`;
v2/v3 debug signatures and zipalign verified. The release artifact is unsigned,
685,725 bytes, SHA-256
`1dd3ea59f8d238573c05fb762ac5d587a0a33c4fe40ae448fbad5981200bcb39`;
zipalign and system-CA-only release policy verified, no debug or cleartext,
test-CA release refused. Both compiled DEX contain native client/activity/workflow
descriptors and no WebView product descriptor. Exact source manifest rechecked.

- Kotlin origin: 27 checks PASS.
- Real JVM Kotlin TLS integration: two selected projects, one unselected;
  actual CLI RED/GREEN alpha REVIEW with recorded check; beta actual scripted
  planner W0001 with two complete workflow members, bounded-overview member
  authorization, scoped task identity and real 404 after temporarily absent
  fixture state; restored and independent CLI, workflow, source and Git checks.
- Explicit wrong CA/SAN, wrong/used code, actual one-second fixture expiry,
  disconnect and memory-only cookie controls passed. Two scripted provider
  calls, zero live provider calls.

See [Android implementation and verification](android/README.md),
[build receipt](android/build-receipt.json), [transport receipt](android/transport-receipt.json)
and [source manifest](android/android-source-sha256.txt).

## Independent native source audit

Read-only independent reviewer reported high/medium concrete findings:
unsafe iOS raw approve/resume command, stale detail despite fresh overview,
ambiguous duplicate checkout identity, missing iOS scope/account validation,
Android stale detail, Android evidence hierarchy and incomplete workflow
membership. iOS remediation source recheck confirmed exact read-only result
allowlist, per-detail observed revision, 404 clear, exact checkout identities
and observer contract validation; no remaining important iOS source finding
in this requested scope. Android targeted recheck confirmed separate detail
freshness and scoped 404 clear, scope/no-checks-first evidence, agent report
attribution, full scoped workflow endpoint and observed step membership.
No material unresolved finding in the requested source audit on either app.
This is **not** native device or visual acceptance.

## Deployment boundaries

No hosted CI triggered; no remote branch update. The existing mobile-native
workflow is updated to compile and exercise the native sources/tests when
authorized. Physical devices and native visual review require platform
execution; do not reuse old WebView or responsive web screenshots.
