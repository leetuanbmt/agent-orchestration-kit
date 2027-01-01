# Native companion user-path QC

Cases are device/simulator actions against actual app and actual AOK runtime, unless explicitly labelled static or build. Do not infer that an APK build or desktop Chromium mobile viewport passes native E2E.

| ID | Type | User scenario | Independent expected result |
|---|---|---|---|
| N01 | Install/build | Compile Android debug APK with SDK 36, inspect signature, install and launch via ADB; iOS build actual simulator project and launch with XCTest | App UI appears; package ID dev.aok.companion; normal debug signature only; exact source checksums |
| N02 | Packaging/security | Build release candidate; inject test CA in a separate debug APK then attempt it in release | Release unsigned, no debug privilege or user/test trust override; test-CA release exits nonzero; no publisher signing claim |
| N03 | Negative | Enter http://localhost or hostile path/query/credentials; connect | Native policy refuses; no network request initiated by accepted app origin |
| N04 | Negative external service | Connect regular APK to fixture CA; then use fixture-trusted debug APK and mismatch SAN hostname; iOS simulator uses CA installed only in disposable sim | Certificate validation rejects untrusted CA or mismatched hostname. No "proceed anyway" path |
| N05 | Business/access | Enter wrong one-use code | Actual host rejects and returns pairing form with error, code not echoed |
| N06 | Normal | Pair chosen host with actual one-use code | Real AOK dashboard for explicitly selected project only; notes/session authority read-only |
| N07 | User task journey | Open next task from native dashboard, inspect T0001 and objective | Independent expected fixture from `aok create`; native UI contains observer and actual details; no Run/Approve/Cancel actions |
| N08 | Recovery | Force stop app while paired, reopen, enter original HTTPS origin | No persisted host setup or app session restore; re-pair required; no POST retry, no old code replay |
| N09 | Cleanup | Uninstall from selected disposable emulator/simulator | Package removed; no changes to provider/account settings |
| N10 | Data/regression | Inspect task and source independently after native journey | AOK CLI T0001 READY, attempts 0; original Git HEAD and product source SHA match; actual server API scope/security tests mandatory |

Origin policy: 27 Java checks and matching 27 Swift Foundation checks; executable in respective CI. Android E2E exercises untrusted CA and hostname mismatch; iOS UI suite exercises hostname mismatch after OS-installed test CA, not independent untrusted-CA case. iOS physical phone, network changes/reconnect under real WAN, accessibility with TalkBack/VoiceOver, certificate rotation, device release signing, update, store distribution, local device privacy and multi-host/mobile notifications are separate acceptance gates still BLOCKED until verified.
