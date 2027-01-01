# AOK native mobile companion — verification evidence

> Historical snapshot. Later [current release QC](../../qa/current-release-qc.md) includes installed Android and iOS evidence; earlier blocked gates below are retained as historical receipts.

Source baseline: AOK develop `1266b04baa8f6d52b3142095af15c89ec634eecb` (PR #98). This work changes mobile clients, build/test scripts and documentation only. The integrated companion TLS server is built by the parallel runtime work; native E2E must run against that integrated candidate.

- [Detail design, stories and RTM](design.md)
- [Test cases](testcases.md)
- [Dogfood prompt book](prompt-book.md)
- [Install and operate](../../../mobile/README.md)

## Local evidence

| Gate | Actual result |
|---|---|
| Android host-origin structural policy | VERIFIED: 27/27 JVM checks; valid same-origin, invalid schemes/credentials/ports/authority, IPv6/default port |
| Android debug application | VERIFIED_BUILD: signed APK created by official aapt2/d8/zipalign/apksigner; actual verification v2 + v3; package id dev.aok.companion; min SDK 26 target 36; 21,035 B; SHA-256 `2b62f4cca5e9d5801fb4359f82810bfacf8a0c40313459024e0eedc9bc5dfe39` |
| Android unsigned release | VERIFIED_BUILD: 12,596 B; SHA-256 `3179a3d5c093f3a4b314b6d3ad29f3fb86101668fd9c1a005a14cb9c81e4af10`; zipalign verified, not publisher-signed/installable |
| Android trust policy | VERIFIED_BUILD: *compiled* release network config cleartext false, system CA only; manifest not debuggable. Generated separate test-CA debug APK; release attempt using test CA explicitly rejected. No keystore/release CA committed. |
| Android native app install and journey | BLOCKED_LOCAL_NATIVE: cloud has no KVM/CPU virtualization, standard emulator rejects unaccelerated mode. Explicit TCG software attempt reached ADB device state but never reported `sys.boot_completed=1` during approximately 8 minutes; stopped the disposable session at 16:34 ICT (exit 130, cleanup trap). No install, interaction or screenshot observed. Do not infer from APK creation. |
| Mobile fixture TLS/CLI integration (not native UI) | VERIFIED_PROTOCOL: actual AOK CLI task `T0001` READY attempts=0 and runtime revision `9063e1e16086ba096eae635e15b61f3d400050b9`; fixture CA and hostname checks rejected untrusted/mismatched clients; wrong code 403, one-use form pair 303, real overview contains exact task and actions=false. |
| iOS Xcode project and Swift client | IMPLEMENTED, BLOCKED_LOCAL: Linux host has no Xcode or iOS runtime. Actual hosted simulator build/XCTest workflow added, not locally executed. |
| iOS physical device/archive signing | BLOCKED: publisher signing / Xcode device and physical verification required. |
| Native cloud/mobile release | BLOCKED: no public release, relay/push service, remote mutation or live provider execution. |

The local Android binary hashes include the disposable debug signing identity and build metadata; they are evidence of a specific build, not a bit-for-bit guarantee across machines. Normal debug and unsigned release are build artifacts, not Git source files. Dedicated native CI can publish them after its own exact integrated candidate verification. Android test-CA APK, debug keystore, temporary certificate keys and code are never delivery artifacts.

## Verified toolchain inputs

Google Android repository XML supplied package names and SHA-1 digests. Eclipse Adoptium API supplied JDK package SHA-256. Archives downloaded and verified before extraction/execution.

| Official archive | Registry checksum |
|---|---|
| commandlinetools-linux-14742923_latest.zip (cmdline-tools 20.0) | SHA-1 48833c34b761c10cb20bcd16582129395d121b27 |
| platform-36_r02.zip | SHA-1 2c1a80dd4d9f7d0e6dd336ec603d9b5c55a6f576 |
| build-tools_r36_linux.zip | SHA-1 b0b6376977657e8ad9b969bacf4093601da2c6fb |
| platform-tools_r37.0.4-linux.zip | SHA-1 ea47cb02c83c6194957d618fe62c3d68bccd7f38 |
| OpenJDK21U-jdk_x64_linux_hotspot_21.0.13.1_2.tar.gz | SHA-256 bb8a93f9ae6e7a693b2b721e85dbeff26ae1a77447985a8d7afcdd9c7cf6222e |
| emulator-linux_x64-16970787.zip | SHA-1 5f7314368fc6c05c937f6991bb4106214dc389e7 |
| AOSP API 30 x86_64-30_r11.zip | SHA-1 5e4de3946d46f88856c35efcc4d797b381456347 |

## Lessons from dogfood

1. Native app creation does not require another large UI stack, but trust and session handling are separate from renderer integration. Pairing is a real TLS form flow. The shared runtime's browser dogfood independently identified and resolved a POST Origin-null pairing failure; native clients must keep exact origin enforcement.
2. Cloud preflight initially reported Java runtime only (no compiler), SDK manager could not download repository metadata through the Java proxy environment, and tmpfs filled while extracting toolchains. Using the official JDK and direct checksum-verified SDK archives in a disposable writable workspace unblocked the real build without asking the user to install tools.
3. Hardware virtualization remains a separate dependency for practical Android native E2E. A package can compile without an emulator; that cannot count as a native journey. The bounded software attempt reached ADB online but not a completed guest boot and was stopped without repeating it. Hosted workflow requires actual guest boot, installed UI actions, real TLS and independently unchanged AOK state.
4. Physical mobile production readiness needs real device compatibility, distribution signing, upgrades and operational tests. An iOS simulator app does not fulfill a signed App Store/IPA delivery. No native model completion or token savings claim is made by this implementation.

### Hosted Android CI bootstrap remediation (PR #99)

Run [53120774598](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53120774598), Android job 164495298304 on source head `561cf1fcb9dee5ab2e0f3ad3d32fe4d7e22312d1`, reported `sdkmanager: command not found` (127) on Ubuntu 26.04. Build, emulator and app dogfood steps were skipped, not failed product behavior. The runner's SDK environment/PATH assumption was invalid. Use supported Ubuntu 24.04 for emulator dependencies, require writable/readable KVM before SDK download, install Google's version-pinned command-line tools in a disposable SDK root with pinned SHA-256 `04453066b540409d975c676d781da1477479dde3761310f1a7eb92a1dfb15af7`, explicitly export SDK/AVD environment and absolute binary paths. Check accelerator result 0, and launch with `-accel on`; missing hardware or native guest boot is a hard failure, not a fallback. Local preflight extracted the exact verified archive with **no sdkmanager in PATH**, observed sdkmanager 20.0 and avdmanager Pixel 6 device, refused existing tool overwrite and altered archive; workflow YAML/Bash syntax and mandatory acceleration gate checked. No local KVM or native UI result claimed; new hosted run must establish package installation and native journey.

### Hosted iOS native simulator — VERIFIED (PR #99)

Exact source head `561cf1fcb9dee5ab2e0f3ad3d32fe4d7e22312d1`, PR merge checkout `309bd71e8f3556179ff63da8deeff8065b4594db`. The GitHub Actions [iOS job 164495298532](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53120774598/job/164495298532) completed successfully on hosted macOS arm64 at 2027-01-01 09:52 UTC:

- Swift Foundation HTTPS-origin checks: **27/27 PASS**.
- Disposable iOS Simulator completed boot (01:44), XCTest built and operated the native UIKit/WKWebView app against an actual AOK HTTPS server and actual CLI-created task.
- Runtime receipt **PASS**, 8 checks: native XCTest actual HTTPS host; cleartext rejected; hostname mismatch rejected; wrong code denied; actual paired task and observer controls; relaunch unpaired; uninstall; independent CLI/Git unchanged.
- Fixture Git HEAD `645b1d002c9e43e32afb3ebf097100ce51405f03`; source SHA-256 `11c84b7d8ab8ef85c787c2bcb30d6495f4409d8ca6d735beefd0f47261db9a55`. Verified independent READY task, zero execution attempts and unchanged source.
- [GitHub Actions native simulator app + receipt + 3 actual screenshots](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53120774598/artifacts/18394926157) (artifact `aok-ios-simulator`, 12 files, 646,159 bytes; archive SHA-256 `0627b389a1ba0be4b99377b9660c95edee0e103462767736f2bceef11db0656d`). Screenshots `ios-native-setup`, `ios-observer-workspace`, `ios-task-detail`; the artifact expires 2027-04-01.

This establishes the exact iOS **simulator** native install/user journey, not a signed IPA, physical phone or App Store release. The local Linux iOS gate remains unavailable; Android hosted native gate was separately blocked before SDK bootstrap and requires the remediation run.
