# Prompt Book — AOK dogfoods its own native companion

These prompts describe the actual implementation/QC tasks executed on a disposable checkout. The implementation used the engineering assistant with shell and deterministic tools, not authenticated external provider inference. AOK's actual CLI creates the test task and serves real TLS; it is not claimed that an AOK-managed Claude/Codex agent autonomously implemented the app.

## Discovery and implementation

> From AOK develop 1266b04, compare Orca's runtime/client separation and release model with official Android and Apple WebView security contracts. Preserve Python core and one shared business UI. Implement native Android/iOS observer shells, secure manual origin selection, same-origin navigation, default OS TLS, no JS bridge and no remote task mutation. Build actual native package(s); do not claim iOS test results without macOS. Partition ownership of new mobile files and path-filtered workflow; avoid modifying shared server/frontend in this task.

## Real build and adversarial QC

> Pull official SDK archives; check official tool metadata digests, compile actual app, verify signature and compiled network security policy. Reject test CA in release mode. Start selected disposable Android emulator (no user device), install normal debug APK, drive the native connect UI. Against actual AOK companion TLS server, exercise cleartext, untrusted certificate, hostname mismatch, rejected code, valid pair, inspect CLI-created T0001, read-only controls, process restart requiring pair, uninstall. Independently query AOK and Git for unchanged state. Screenshot only observed safe milestones. If no native platform starts, record BLOCKED and exact tool error rather than emulate results.

## Follow-up platform test

> On disposable macOS/Xcode simulator, compile Swift UIKit app and independent origin tests, install the native app, trust only the disposable test CA inside simulator, drive XCTest pairing/observer/restart journey with real AOK host, uninstall, verify task and source unchanged. Publish only sanitized named screenshots; no signing keys, one-use credentials, XCTest replay/log bundle or test-CA APK. Require publisher signing and physical device verification before claiming distribution-ready.

## Commands and results

- Toolchain retrieval from official Google Android SDK repository XML, archived SDK packages verified using their SHA-1 checksums; Eclipse Adoptium JDK 21.0.13.1+2 verified using published SHA-256.
- `mobile/scripts/test-origin.sh`; `mobile/scripts/build-android.sh debug`; `mobile/scripts/build-android.sh release`; `AOK_ANDROID_TEST_CA=<fixture-ca> mobile/scripts/build-android.sh release` (expected denial).
- Local emulator check: `emulator -accel-check` reported missing supported KVM CPU. Standard `-accel off` explicitly refused. Official emulator emitted a TCG opt-in mode; attempted CPU software execution without claiming KVM/native hardware acceleration. Record observed native outcome in evidence, not assumed PASS.
- Cross-platform CI workflow has actual mobile entrypoint tests, no fake runtime UI. Scope of standalone native app and mobile test infrastructure only; root owns shared remote runtime proof and integrates the exact candidate.
