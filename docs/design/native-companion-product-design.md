# AOK native mobile companion: independent product design brief

Status: **native source implemented; final hosted iOS simulator 9/9 and Android installed emulator 10/10 PASS at PR #99; earlier Android local candidate 10/10 PASS; physical Android fresh normal debug install/launch PASS. Physical LAN pairing and visual acceptance are not verified.** See [current release QC](../qa/current-release-qc.md). Owner at 18:43 ICT
explicitly asked not to port Web UI to app; prior request: Android Kotlin, iOS Swift. AOK
business workflow and existing authorization are the source of truth; visual references supply
design thinking, never external product functionality.

## 1. Zero-trust current state

Original published candidate: Android MainActivity.java wrapped WebView; iOS
App.swift wrapped WKWebView. That older implementation was a native shell, not a native product experience. Current candidate replaces both with Kotlin platform Views and SwiftUI native screens; the mobile guide now documents native clients only. The pre-native WebView evidence belongs to an older snapshot and cannot verify this design. The final hosted Android/iOS and local Mac Android evidence are separately linked above.
An earlier Kotlin-only conversion was insufficient because it retained the shell. The native source candidate now uses pinned Kotlin and deliberately avoids adding a new Gradle/Compose dependency graph. iOS uses SwiftUI for the new native screens while keeping the existing UIKit app lifecycle; no Web product screen is reused. Local CLI and transport checks are separate from native rendering, signing, device and visual evidence.

The companion is explicit selected-project, private-network TLS, read-only. Actual server source
is bridge/companion.py, bridge/webui.py and bridge/progress.py. Verified existing real TLS
integration contracts: 3/3 local PASS (scope, wrong origin/host/TLS, one-use code, expiry/attempt
limit, mutation refusal and no account inventory or logs).

## 2. Product strategy and users

Primary persona: engineering lead/FDE away from the execution workstation, checking if an agent
needs attention, deciding what to investigate later, and checking whether work is still running.
Not a full coding IDE on a phone. Secondary: DEV/QC member reading assigned work and recorded
verification evidence. Do not invent remote execution controls, role capabilities or notifications.

Alternatives:
- **Attention-first (chosen):** on opening, read actionable state, exceptions and a brief observed
  status of active work. Project browsing is secondary. Optimizes fast interruption triage.
- **Project-first:** good for deliberately browsing one repo, slower when multiple projects have
  a pending issue. Retain as second tab, not default.
- Web dashboard port / full IDE / chat: reject. Dense multi-pane design and desktop actions
  don't fit a phone; current remote capabilities do not authorize executing/approving/chatting.

Creative tension: **calm and flat, but urgency unmistakable**. Reserve accent for genuinely
actionable status and aligned semantic marks. Typography, grouping and native selection provide
hierarchy without cards. Content leads, no hero art, filler CTA, synthetic metric or decorative
gradient. Use existing AOK domain vocabulary. Keep user-meaningful state labels and exact
project/task identity; do not label an agent-reported completion as approved. Respect platform
conventions separately: same AOK workflows, not identical screen trees.

## 3. Independent mobile information architecture

| Surface | User job | Native behavior |
|---|---|---|
| Connect / reconnect | Safely identify an authorized host | Native HTTPS origin input; explicit pair code entry after TLS/host reachability check; no URL query credentials; clear failure/restart guidance |
| Attention (default) | See what needs a human and why | Ranked real attention list, badge/count from server, intervention/review distinctions, project label, age/status; select opens native detail, no auto-select when phone launch |
| Projects | Find work by exact repository / worktree | Native project list; selected project tasks, workflows and current runner state; filtered list and exact task ID even across duplicate IDs |
| Connection | Know what host is connected and whether state is fresh | Read-only mode, observed host, last refresh, connection/expiry error, disconnect and re-pair controls; no false remote provider management |
| Task detail | Read recorded evidence, then continue on host | Native navigation push; objective, exact project/checkout, risk, state, recorded checks, scope, changed files, final summary, attempts, review history; copy existing safe CLI command with checkout context if available; no fake approval/run/resume action |
| Workflow detail | Understand dependencies and recorded progress | Native list of existing workflow steps; selecting a member opens exact scoped task; no extra orchestration behavior |
| Empty/offline/expired | Understand what can be done now | Empty is different from disconnected or token invalid; show last successful timestamp and retained visible state only during current session, clearly stale. Re-pair on 401, do not replay a pairing POST |

Phone uses three native tab destinations, full-screen detail push and natural Back behavior.
No desktop sidebar, drawer, horizontal task matrix, terminal or HTML layout as native content.
On tablet/foldable a wider window reveals a contextual list/detail split; never just stretches
the compact list. Dynamic type / font scaling, screen reader labels, native back, safe areas,
keyboard insets and touch targets are acceptance, not polish. No fake notifications or push
delivery until separate authenticated event capability exists.

Platform design:
- **iOS SwiftUI + UIKit app lifecycle** for current iOS 15 target: native NavigationView, TabView, list and adaptive controls, Dynamic Type and accessible labels, native system appearance. The previous UIKit app had only WebView content, so there is no product UIKit screen hierarchy to preserve; SwiftUI uses system frameworks without a new dependency or custom navigation engine. No WKWebView for product screens. Use version-available system chrome; newer iOS effects stay proportional and native.
  Reference: https://developer.apple.com/design/human-interface-guidelines/tab-bars
  and https://developer.apple.com/design/human-interface-guidelines/toolbars.
- **Android Kotlin**: choose native Material 3 design and standard Android navigation. Evaluate
  stable Jetpack Compose + Material 3 for native screens versus framework Views (existing app
  build is direct SDK, no Gradle). Selected for this slice: native framework Views with a pinned Kotlin build, preserving the direct SDK pipeline. Compose would introduce a new build/plugin graph without measured value yet. Preserve min API 26; evaluate Compose only with reproducible performance, accessibility and maintenance evidence. Reference:
  https://developer.android.com/develop/adaptive-apps/guides/canonical-layouts.
- Desktop is a different workstation UX (keyboard, mouse, dense evidence and worktree context);
  do not port that composition to phone. The renderer platform capability and actual native
  packaging remain a separate verification matter.

## 4. Existing API capability matrix (do not invent endpoints)

| Capability | Mobile current boundary | Proposed UI |
|---|---|---|
| Start pair | GET /pair 200; POST form code with exact same-origin Origin; 303 + Secure HttpOnly SameSite=Strict cookie | Native user input; accept only explicit origin/TLS; no replay, no automatic approval |
| Session | 10-minute code validity, 8 attempts; session absolute 3600 s; host restart invalidates | Memory-only cookie, 401 re-pair; disconnect clears memory, not a server revoke endpoint |
| Overview | GET /api/overview: selected projects, tasks, attention, observed running, requests; actions=false; accounts withheld | Attention, Projects |
| Task detail | GET /api/projects/{pid}/tasks/{tid}: checks, scope, files, recorded summary, attempts, reviews, state | Evidence detail; task key (pid, task_id), not task ID alone |
| Workflow detail | GET /api/projects/{pid}/requests/{id} | Native workflow step list |
| Execute/review/cancel/provider/auth/logs | Server denies mutations and log route, account inventory withheld | No such controls, explain work continues on trusted host |
| Notifications/background | No push/stream route here | Foreground refresh + visible stale timestamp; no push claim |
| Connection boundary | Exact HTTPS origin; private bind, system TLS validation, fixed project scope | No certificate bypass, no cross-origin redirects, no public relay |

Implemented transport: native iOS ephemeral URLSession with redirect validation; Android
HttpsURLConnection with redirects disabled and memory-only session handling.
POST same-origin form to existing pair endpoint and inspect 303 + cookie; don't render its
HTML. Use GET JSON only for observer data. All redirects and URLs must stay exact-origin, validate
PID/TID from actual allowlisted response, no credential or payload logging, no global/persisted
cookies; cancellation on background and ignore stale responses for previous host/task. Confirm
the native cookie policy and TLS using native tests, not by inference from Python. Do not modify
the server's authorization to make native integration easier.

## 5. QC acceptance matrix

| TC | Scenario | Expected observable behavior |
|---|---|---|
| NM-01 | Correct pairing, trusted certificate | Native list loads exact authorized projects and real tasks; code cleared from UI and not persisted |
| NM-02 | Invalid/expired/used code, unknown origin, invalid TLS | Clear recovery and no unauthorized data or blind retry; wrong Host, foreign redirect rejected |
| NM-03 | Duplicate task IDs across 2 projects | Detail and copy command always refer to correct pid/checkout |
| NM-04 | Live/blocked/review/interrupted cases | Real observed state, no false active runner or completed approval label |
| NM-05 | Read-only scope | UI doesn't show mutation/provider/log controls; server independently refuses all mutation requests |
| NM-06 | Foreground refresh/network loss | Loading/stale/error differ and timestamp visible; no concurrent polling flood; reconnect on correct origin |
| NM-07 | Session expires / restart / user disconnect | Stop requests, clear sensitive memory, re-pair required, no automatic resend |
| NM-08 | Native navigation, rotation, tablet/foldable | Native Back and tab selection; scope/detail preserved; no duplicated/overlapping controls; wide reveals detail |
| NM-09 | Accessibility and long EN/VI data | Large text, screen reader, native focus, wrapping and touch targets; light/dark real native renders |
| NM-10 | Install, upgrade, restart | Real signed debug install and app process restart on simulator/emulator; physical device/release signing separately verified |
| NM-11 | Physical private-LAN access and release trust | On a spare real Android/iOS device, trusted private Wi-Fi exact hostname, system CA, iOS Local Network Allow/Deny/recovery; no ADB reverse or test CA. |

Actual Android macOS API36 screenshots demonstrate setup, certificate refusal, successful
pairing, scoped Attention and Connection. The startup NPE was reproduced and fixed;
[final installed evidence](../artifacts/go-live-readiness/hosted-ci-99/mac-android-qc-final/android-diagnostic-qc.md)
records 10/10 emulator checks and separate fresh physical Android launch (not LAN pairing).
No native product visual PASS until independent review of all critical real platform paths.
One hosted CI wave was authorized and completed; no automatic rerun.
[Physical LAN gate](../artifacts/go-live-readiness/hosted-ci-99/mobile-private-lan-gate.md).
