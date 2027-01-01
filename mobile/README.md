# AOK Companion — Android and iOS

A native read-only observer for an AOK execution host. Android uses Kotlin platform Views; iOS uses SwiftUI native navigation and lists. Both use the existing scoped HTTPS companion contract, not a WebView or a port of the Desktop/Web dashboard. Attention is the default, Projects provides exact checkout context, and Connection manages the local session. Recorded checks, scope violations and the agent's report are distinct. There is no second task engine, provider login, shell, cloud relay, remote approval or execution.

## Current QC status (unreleased candidate)

The final PR #99 hosted native wave completed Android 10/10 and iOS 9/9 installed-emulator/simulator checks. Earlier Android debug/unsigned release builds and actual Mac API36 native setup,
cleartext denial, certificate/hostname negatives and invalid pairing code
denial were observed after the cold-launch crash fix. The final actual Mac
API36 ARM emulator run **PASS 10/10**, including valid pairing, scoped observer,
restart/uninstall and no-mutation checks. Separate physical API33 ARM64 normal
debug install and launch PASS. No production signing, physical private Wi-Fi
pairing, or owner visual PASS. [Current QA](../docs/qa/current-release-qc.md)
and [Mac native evidence](../docs/artifacts/go-live-readiness/hosted-ci-99/mac-android-qc-final/android-diagnostic-qc.md).

## Install and connect

1. On macOS/Linux (or supported execution host), initialize the project in AOK and create a task. Start Companion with the exact project, a TLS certificate valid for the selected host, and its private key:

   ```sh
   aok companion --project /absolute/path/to/repo --bind 127.0.0.1 \
     --host localhost --port 8766 --cert /private/path/tls-chain.pem --key /private/path/tls.key
   ```

2. For a phone on the same trusted private network, the owner deliberately selects the host's private IPv4 bind address and the certificate's trusted hostname. A trusted private DNS/VPN path or owner-managed secure tunnel is required; do **not** expose the local dashboard or companion to the public Internet. `localhost` on a physical phone normally means that phone, not the computer.
3. Open AOK Companion and enter the exact **HTTPS origin** printed by the host. Do not paste a complete pairing URL, password or token. The native pairing screen asks for the one-use code only after probing the exact HTTPS host. Restart the host session to obtain a fresh code; never reuse a denied/expired one.
4. Inspect the project/task, run status and recorded evidence. The UI is observer-only. All execution/approval, provider installation, auth and logs remain on the trusted host.
5. Use **Refresh** to load the latest scoped evidence without repeating a pairing POST. **Disconnect** clears in-memory credentials and observed data; stopping the companion host revokes the server session. Closing and reopening the native app requires a new one-use pairing code.

### Android

Requirements: JDK 21 (hosted baseline; JBR17 was also verified for the Mac QC build), official Android SDK `platforms;android-36`, `build-tools;36.0.0`, platform tools for install/testing, Python 3, Bash, curl and unzip. The direct build obtains the pinned Kotlin 2.2.21 compiler archive from JetBrains and checks its SHA-256 before extraction into the ignored local build cache (or use an explicitly configured matching KOTLIN_HOME). No Gradle/Compose graph, WebView UI, or embedded Python/Node runtime; the Kotlin standard library is packaged into the APK. From repository root:

```sh
export ANDROID_HOME=/path/to/android-sdk
sdkmanager 'platforms;android-36' 'build-tools;36.0.0' 'platform-tools'
mobile/scripts/test-origin.sh
# Optional local real-TLS transport preflight; requires uv sync --locked
mobile/scripts/test-android-transport.sh
mobile/scripts/build-android.sh debug
adb -s emulator-<dedicated-port> install mobile/android/build/aok-companion-debug.apk
```

The regular debug-signed APK may be installed on an explicitly selected disposable test emulator/device (minimum Android 8/API 26; target Android 16/API 36). A public release is a different operation:

```sh
mobile/scripts/build-android.sh release
# aok-companion-release-unsigned.apk — not installable until you sign it as publisher
```

Release trusts the OS system CA store only. Debug builds optionally trust a device-owner installed user CA, still enforcing TLS and hostname verification. The E2E script creates a separate debug artifact with its disposable CA, **never** for distribution; release builds reject this option. On a disposable Android emulator with a certificate for localhost, use `adb reverse tcp:8766 tcp:8766` and `https://localhost:8766`. Remove the mapping after testing. An untrusted certificate or hostname mismatch is rejected; do not bypass the check.

### iOS

Open `mobile/ios/AOKCompanion.xcodeproj` in Xcode on macOS. The app uses a native SwiftUI interface hosted by UIKit, an ephemeral URLSession with an explicit memory-only session cookie, same-origin requests, redirect refusal, and OS-default App Transport Security. Minimum target iOS 15, phone/tablet. For simulator:

```sh
# Native Foundation policy; does not require a simulator
python mobile/scripts/native_transport_checks.py ios-policy
mobile/scripts/build-ios.sh
xcrun simctl install booted mobile/ios/build/Build/Products/Debug-iphonesimulator/AOKCompanion.app
xcrun simctl launch booted dev.aok.companion
```

A physical-device IPA/App Store build needs a publisher-controlled signing team/profile and actual device validation. These are not provided by the simulator build. For an isolated simulator with the disposable fixture CA, the native QC script uses `simctl keychain add-root-cert`; it does not modify the macOS system trust store. No ATS exceptions or TLS acceptance delegate bypass are provided.

## Native QC

The path-filtered workflow [mobile-native](../.github/workflows/mobile-native.yml) compiles actual Android and iOS sources and drives installed native apps with Android UIAutomator/ADB and iOS XCTest respectively against real AOK CLI-created project tasks, a TLS server, one-use code and independent state checks. Scripted provider fixtures never certify live model inference. It deliberately requires native platforms; a missing emulator/simulator or failed test fails the job. It uploads normal debug APK, unsigned release artifact and success evidence only after all Android checks pass; never the test-CA APK or keystore. On failure it uploads only the pre-input setup screenshot and sanitized hierarchy/pairing diagnostics (allowlisted error code, masked length/equality, elapsed time and tap acknowledgement, no token or raw hierarchy). iOS artifact is a simulator app, not a signed device IPA.

Local E2E must use a dedicated simulator/emulator and a disposable checkout/evidence directory
under the project's ignored `.workspace/`, without changing the active source tree. Use the
[local QC runbook](../docs/qa/local-e2e.md). Older candidate evidence: [native companion vertical slice](../docs/artifacts/native-companion-vertical-slice/README.md). The older WebView baseline [verification](../docs/artifacts/mobile-companion/README.md) does not establish native rendering. A compiled APK, Swift transport harness, or browser screenshot is not proof of a usable native screen or production mobile release. Installed Android/iOS journeys and independent visual review require actual emulator/simulator or physical-device runs. Localhost or ADB reverse is not phone Wi-Fi onboarding: physical private-network trust, iOS Local Network permission and Android normal release trust remain a [separate release gate](../docs/artifacts/go-live-readiness/hosted-ci-99/mobile-private-lan-gate.md).
