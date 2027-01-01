# Native companion design decision and acceptance contract

## Purpose and scope

Mobile users can inspect AOK project/task status and verification evidence while away from their execution host. The existing project authorization, provider authentication, workflow transitions and task gates remain server-side. This is an observer shell rather than a mobile execution host. No agent/terminal/Git/file mutation, push gateway, cloud relay, mobile storage of provider credentials, discovery/auto-trust, or remote approval is introduced.

## Research and decision

| Option | Smallest coherent integration | Trade-off |
|---|---|---|
| Android WebView / iOS WKWebView | Native app shell opens the same authenticated mobile-responsive dashboard; native connect/reload/disconnect, OS TLS/session policy | Two small platform shells, but one business UI, no new UI framework/runtime |
| Flutter or React Native | Use existing Web UI in a plugin WebView, or rewrite common screens | New mobile dependency graph; no native business rendering requirement yet; duplicated UI/state if rewritten |
| Browser only / PWA | Existing remote Web route | Does not deliver installable Android/iOS app and separate native origin/session policy |

Decision: native platform shell plus shared Web application first. Consider Flutter/React Native only if user journeys require native-first screens, background/push, richer offline capabilities or measured parity/maintenance deficits. Orca is reference, not direct port. Its native and cloud architectures are broader than this read-only companion, and no source was copied.

Official sources: [Android WebViewClient TLS errors and navigation](https://developer.android.com/reference/android/webkit/WebViewClient), [Android network security config](https://developer.android.com/privacy-and-security/security-config), [Android SDK command tools](https://developer.android.com/tools/sdkmanager), [Apple WKWebView](https://developer.apple.com/documentation/webkit/wkwebview), [non-persistent data store](https://developer.apple.com/documentation/webkit/wkwebsitedatastore/nonpersistent()), [Apple ATS](https://developer.apple.com/documentation/security/preventing-insecure-network-connections), [Orca source architecture at reviewed revision](https://github.com/stablyai/orca/blob/752660d73be1bc9be5a3b3d4dc7d5410056e1f3b/docs/ARCHITECTURE.md).

## Origin, credential and lifecycle contract

- User manually enters an HTTPS origin only. Structural parse rejects credentials in URLs, arbitrary paths/queries/fragments, invalid ports and all other schemes. Navigation must stay on the chosen host and effective port. Android initially blocks cross-origin subresource requests; iOS delegates native navigation, not arbitrary Web subresources. Neither client exposes native JavaScript methods, new windows, file access, downloads or provider credentials.
- Normal OS certificate/hostname validation; no TLS-error override. Android release trusts system CA roots only. iOS uses default trust and ATS. The existing server CSP (form-action, base-uri, frame-src, object-src restricted, no external dependencies) is essential because native navigation callbacks alone cannot form a comprehensive browser security boundary, especially for form POST or redirects. Use only an independently trusted AOK host.
- Server owns one-time pairing code, session cookie and scope. App opens `/`, server sends `/pair`; user enters code into HTTPS form POST. Code is not a launch argument, deep link, URI query, native credential, or permanent setting. Cookie stays in platform WebView. Android cookie storage is app-private potentially on disk; remove all cookies before loading any host and on disconnect/destroy, disable WebView form and local storage, do not restore back stack. iOS uses a non-persistent data store per connection. Force-stop can defer Android cookie deletion until next start; host expiry/revocation is authoritative. No OS screenshot-snapshot secrecy claim; observe only approved project data on a trusted device.
- Server denies all mutation. Native shell's observer label is not the security boundary. Independent API security/regression tests remain necessary.
- Offline is not a cached task view. Native reload always opens origin (no automatic repeat of a POST). Untrusted TLS/connection errors are explicit; web session expiry is enforced by host. A new device or app restart requires a new code; stopping the host revokes every session.

## Stories and acceptance

- **MOB-01** As an engineering lead, I install/open the native companion without Python or provider CLIs on my phone. Given a supported OS and signed test artifact, app shows native connect screen.
- **MOB-02** As a lead, I connect only to my authorized AOK host via HTTPS and one-use pairing. Wrong code, invalid scheme, untrusted certificate and hostname mismatch fail. No auto-fallback.
- **MOB-03** As QC, I inspect the exact CLI-created task, current state and recorded evidence. I cannot execute or approve it from the mobile app. Peer project data and raw attempt logs are not in the companion contract.
- **MOB-04** As a user, I recover from invalid host/connection loss with clear feedback and safe reload. On app process restart, old endpoint/session is not restored; new pair is required.
- **MOB-05** As owner, I disconnect/uninstall without altering source, task state, accounts or provider sessions. Test APK certificates cannot ship in a release build; iOS simulator signatures cannot be confused with device distribution.

## RTM

| Requirement | Cases |
|---|---|
| MOB-01 | N01, N02, N09 |
| MOB-02 | N03, N04, N05, N06 |
| MOB-03 | N07, N10 |
| MOB-04 | N03, N04, N08 |
| MOB-05 | N02, N08, N09, N10 |
