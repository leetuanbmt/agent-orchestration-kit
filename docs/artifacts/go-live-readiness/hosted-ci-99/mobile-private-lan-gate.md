# Mobile companion: private-network release gate

**BLOCKED / NOT_RUN on a physical device.** Native Android emulator and iOS
simulator fixtures connect through HTTPS localhost (Android ADB reverse).
Even an installed-app E2E pass is not evidence of private Wi-Fi onboarding,
a release-signing identity, or owner visual acceptance.

Before a mobile release:

- Use a spare controlled physical phone and disposable AOK workspace on a
  trusted private network. Connect by the intended TLS hostname, with a
  certificate trusted by the normal app, without ADB reverse, test-CA APK,
  relaxed verification, or a public listener.
- iOS first-use Local Network permission Allow, Deny/revoke, Settings recovery,
  connection loss and scoped session recovery. Never imply disconnected stale
  data is live. The simulator cannot substitute for this privacy-policy test;
  see [Apple TN3179](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy).
- Android standard signed release trust path independently of the fixture-CA
  debug APK; prove expected hostname, rejection and recovery without bypass.
- On permission prompt/network loss, retry only the read-only host probe
  if appropriate; never automatically replay a one-time pairing POST.
- SDK 37 upgrade is a separate future gate for Android local-network
  permissions. At current target 36 do not add an unnecessary permission;
  [Android developer guidance](https://developer.android.com/privacy-and-security/local-network-permission).
- Record runtime screenshots, actual user path and receipt; obtain distinct
  release signing/provisioning and owner visual review. No hosted CI rerun
  is needed merely to prepare this physical-device check.

Current Mac local Android E2E uses the existing emulator, not a personal phone.
Do not alter physical user device settings, install apps, or open a network
listener without explicit scope and a controlled test device/network.
