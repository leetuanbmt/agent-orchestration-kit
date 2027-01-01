# Android Kotlin native observer — local vertical-slice evidence

**IMPLEMENTED · VERIFIED_BUILD · VERIFIED_JVM_TRANSPORT; NATIVE_EMULATOR / VISUAL / RELEASE_SIGNING BLOCKED.** The Android screen tree contains framework Views, native inputs, native tab navigation/list/detail (tablet split) and no WebView. It consumes the existing explicitly paired read-only HTTPS JSON API. Attention is server-ranked; projects/worktrees use exact pid and task identity. Workflow detail uses the actual scoped requests route for complete membership, rather than claiming the bounded overview contains every step. Detail freshness is separate from overview freshness; current overview cannot relabel retained evidence current. Scope loss/404 clears the detail; all agent summaries are explicitly non-independent.

Framework Kotlin Views keep the existing direct SDK build without adding Compose/Gradle or an extra frontend. This is a pragmatic native vertical slice, not a benchmark proving Views are better than Compose. Android dark/light, large fonts, TalkBack, keyboard/rotation, tablet split, native TLS behavior and all screenshots remain native-device acceptance work.

## Exact local commands

Requirements: JDK 21, Google Android SDK API 36 and build-tools 36.0.0 (min SDK 26), Bash, Python 3.12+ for AOK, curl/unzip. From repository root:

```sh
uv sync --locked
export ANDROID_HOME=/path/to/sdk
# Optional: use a trusted local official Kotlin 2.2.21 compiler.
# Otherwise the scripts fetch and hash-verify the exact pinned archive in ignored build/toolchain.
export KOTLIN_HOME=/path/to/kotlinc
mobile/scripts/test-origin.sh
mobile/scripts/test-android-transport.sh
mobile/scripts/build-android.sh debug
mobile/scripts/build-android.sh release
```

The automatic compiler bootstrap with KOTLIN_HOME absent downloaded verified Kotlin 2.2.21 and executed 27/27 structural origin checks. Android native app code compiled with verified official Temurin JDK 21.0.13.1, SDK platform-36 revision 2 and build-tools 36.0.0. Kotlin compiler archive SHA-256 `a623871f1cd9c938946948b70ef9170879f0758043885bbd30c32f024e511714` matches the [JetBrains release](https://github.com/JetBrains/kotlin/releases/tag/v2.2.21). JVM-only JSON-java 20250517 SHA-256 `3ea61b2a06e31edf1c91134fe9106b0ebb16628be169f3db75bc7a2b06b45796`; this jar is not in the APK (Android uses its built-in org.json).

The final actual transport run compiled the same Origin/CompanionClient/ObserverModels Kotlin production files and TransportJourney.kt into a JVM test jar, then ran `android-native-transport-e2e.py` against the candidate's real CLI/TLS. The receipt and exact source hashes are in this directory. The desktop OpenJDK implementation suppresses the Origin header by default (observed initial wrong-origin failure; JDK source restricted list includes Origin). The isolated JVM test enables that header using the JDK-only flag. Android's [API 35 AOSP HttpURLConnection implementation](https://android.googlesource.com/platform/prebuilts/fullsdk/sources/+/refs/heads/androidx-constraintlayout-release/android-35/com/android/okhttp/internal/huc/HttpURLConnectionImpl.java) admits request headers; the actual APK performs an explicit Origin property check and does not set the desktop-JDK flag or bypass TLS. Android OS behavior still requires native emulator/device testing.

## Actual transport and dogfood

- Real AOK `init/create/execute/result` on alpha: planted fixture defect RED, one deterministic scripted provider repaired only sample.py, independent verifier GREEN, task remains REVIEW with one attempt and recorded checks/summary/changed-file evidence. No human approval fabricated.
- Real AOK `init/create/plan/workflow-status` on beta: T0001 READY and W0001 with T0002 READY / T0003 BACKLOG, two members returned by the actual scoped workflow detail endpoint. No workflow execution. A deliberately bounded in-memory overview excluding those members denies opening the extra task until exact validated workflow membership is supplied.
- Two selected projects, one unselected; duplicate T0001 identities distinguished by pid and checkout. Unknown project/task/workflow keys fail before network request. A real TLS GET verifies recorded details; read-only observer makes no task or source changes.
- Trusted fixture TLS works; untrusted CA and mismatched SAN fail with default JVM TLS checks. Wrong pairing code rejected, valid 303 consumed once, exact host-only cookie flags, refresh, disconnect, used-code rejection. Six cookie receipt controls passed.
- Actual companion expiry logic with a disposable one-second test TTL returns 401 and clears session. Temporarily absent **fixture-only** selected state DB returned 404 on the real task detail and disappeared from the next overview; DB restored and independent CLI task/workflow states, Git HEAD/status and source SHA unchanged.
- Two scripted calls total (repair and planner), zero native provider calls. The disposable verification fixture explicitly uses unconfined local verifier mode for its known Python assertion; no sandbox confinement claim.

## Remaining gates

No KVM device exists on the attached cloud host; no repeated software emulator attempt or workaround. Native ADB test script uses native accessibility buttons/rows (attention, two exact projects, workflow membership/task detail, connection, TLS failures and process restart), not DOM/WebView selectors; not run on-device. No screenshot generated or replaced from a browser viewport. Debug APK is a real package with disposable debug signing, not a release; unsigned release requires publisher identity. No hosted CI, remote push, physical device, app store or production readiness claim.

## Final exact package build receipt

The final native Kotlin source tree was hash-inventoried before and after both builds; unchanged. Both APKs contain native MainActivity, CompanionClient and WorkflowDetail DEX descriptors; neither contains android.webkit.WebView nor WebViewClient descriptors. Release compiled network policy is system-only, cleartext false, no debug privileges. The separate debug CA artifact path was compiled locally, and injecting the test CA into release was refused.

| Local artifact (not Git deliverable) | Bytes | SHA-256 |
|---|---:|---|
| Debug APK, disposable v2/v3 signature verified | 692,779 | `edc3c086c9b48a723c028cf2f7f773717d9005cc5ae0e03586a94134858382ee` |
| Release APK (unsigned) | 685,725 | `1dd3ea59f8d238573c05fb762ac5d587a0a33c4fe40ae448fbad5981200bcb39` |

See [build receipt](build-receipt.json), [exact source hashes](android-source-sha256.txt), [transport receipt](transport-receipt.json) and [transport checks](android-transport-checks.txt). Debug signatures and build metadata are specific to this local artifact; do not expect identical cross-machine signed hashes.
