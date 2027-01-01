# Engineering-first workbench visual candidate — 2027-01-01

## Scope and decision

The owner rejected the previous visual twice, including the first functional Inbox at 18:21 ICT.
At 18:22 ICT the owner explicitly selected **combined Zed/Orca and Linear, prioritizing the engineering workbench**. This is a visual direction decision, not final screenshot approval.

Reference patterns (original products, no copied layout assets):
- [Zed Agent Panel](https://zed.dev/docs/ai/agent-panel): task/agent thread switching with contextual worktree and changes.
- [Orca](https://github.com/stablyai/orca): agent workspace management and desktop/remote operator orientation.
- [Linear 2026 design refresh](https://linear.app/now/behind-the-latest-design-refresh): toned-down navigation, predictable action placement and compact view tabs.
- [Cuellar + Impeccable skill research](../senior-design-review/design-skill-research.md): apply product strategy, real workflow, visual critique; do not import wholesale hooks or execute third-party agent orchestration.

AOK is not an issue tracker clone or a decorative metric dashboard. Preserve AOK's real permission/evidence system and use an engineering tool shell: compact navigation and scope chrome, continuous workspace, high-frequency attention queue, exact checkout and task identity, separate Evidence / Activity / Decision working views, restrained semantic status and one common light/dark palette. On desktop the selected task stays alongside the queue, with scrolling inside each region. On the phone the queue leads to an accessible detail modal rather than squeezing the desktop into three columns. Evidence summary is repeated in Decision as a recorded fact, never a quality verdict. First launch on wide display selects the highest-priority actual item once; later polls and actions do not redirect the user.

## Dogfood and visual review

The new disposable Git fixtures have real code: inventory reservation rejects overdraw/zero quantity and delivery cancellation prevents duplicate refunds. Actual independent Python verification commands exercise both positive and negative behavior. The scripted provider summary is explicitly labeled. It is not live inference, real customer research, or a claim of production product readiness.

The first new dark capture caught a transient color transition; snapshot collection now waits for color settling and captures real runtime only. The final layout has compact header, aligned list rows and distinct evidence/decision navigation. The recorded evidence and the final agent summary are separated. A real protected-file change causes the server to refuse stale approval; a different valid checkout with the same task ID can be approved. No API or authority was added.

| Evidence | Capture |
|---|---|
| Light engineering workspace | [review](screens/inbox-review-desktop.png) |
| Dark engineering workspace | [review](screens/inbox-review-dark.png) |
| Agent attempts/log and technical evidence | [activity](screens/inbox-activity-dark.png) |
| Human decision with recorded check/scope summary | [decision](screens/inbox-decision-dark.png) |
| Blocked task | [blocked](screens/inbox-blocked-desktop.png) |
| Compact browser queue and evidence | [queue](screens/inbox-phone.png), [evidence](screens/inbox-review-phone.png), [decision](screens/inbox-decision-phone.png) |

One material limitation: changes are implemented in the shared renderer, not a native Kotlin/Swift UI rewrite. Actual installed macOS/Windows desktop applications, Android/iOS devices and provider-backed tasks remain not run here. Linux desktop dependencies/display are unavailable in this session. No unsupported host installation or authentication was attempted. Earlier TUI semantic/priority fixes are retained from the verified local interaction candidate; these are separate from visual acceptance. No canonical image replacement until the owner approves. No new hosted CI, remote push or merge.

## Verification result

- Exact candidate: 5/5 targeted actual browser/axe checks, including the prior Vietnamese navigation assertion, shell, operator failure path and two-project Inbox; extended axe checks cover eight views/detail states in light/dark and phone/wide viewports (32 audits, plus new docked/mobile actual inspector audits).
- 70/70 desktop boundary, web server and progress unit/integration tests; no graphical installed desktop claim.
- Previous interaction candidate: 74/74 TUI/operator/progress tests and 23/24 browser tests, prior translation assertion corrected and retested above. Tests overlap; do not sum as unique tests.
- The cloud host has no nested execution sandbox; disposable test fixture used `verify_sandbox=none` and was reverted. Product security policy remains unchanged.

**Owner visual decision (18:29 ICT): REJECTED.** The owner reattached the Decision screenshot
and requested a genuinely flat interface and direct Orca reference. This candidate is not
visual-approved. Preserve interaction/evidence changes locally while researching Orca's actual
renderer and comparing the flat visual structure; do not replace canonical screenshots or publish.
