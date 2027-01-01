# Orca-informed flat AOK interface — 2027-01-01

## Owner's constraint and visual reference

At 18:29 ICT the owner reattached the prior Decision screenshot and rejected its visual; at
18:29:54 asked for direct Orca comparison. At 18:31:43 clarified:
**Use Orca only for design thinking; functionality and workflow must remain AOK.**

Read actual upstream screenshot [readme-hero.jpg](https://github.com/stablyai/orca/blob/main/docs/assets/readme-hero.jpg) (Git blob 51a4589fb3d2b2721ad5f7ea172a7ff4462f7780) and its README. Inspected the renderer at upstream main commit
[95121dd70ba46ed2c8abfe6da41f8f3a105c8773](https://github.com/stablyai/orca/tree/95121dd70ba46ed2c8abfe6da41f8f3a105c8773) through read-only API, and shallow clone checkout 5b6e71059da34c1d946c14700606a94dccad3fe4 (older snapshot, no external code execution).

| Upstream primary source | Design principle observed | AOK implementation |
|---|---|---|
| [AppRailFrame](https://github.com/stablyai/orca/blob/95121dd70ba46ed2c8abfe6da41f8f3a105c8773/src/renderer/src/components/app-rail/AppRailFrame.tsx), blob 1aff447fc800955eaa26884840c647b9fac457c8 | Narrow, stable navigation rail; meaningful accessible labels; minimal dividers | Icon navigation on wide Inbox, existing nav controls and destinations unchanged |
| [AppShellLeftColumn](https://github.com/stablyai/orca/blob/95121dd70ba46ed2c8abfe6da41f8f3a105c8773/src/renderer/src/app-shell/chrome/AppShellLeftColumn.tsx), blob 8fc34e45db2eb1bfb9407cf80f965378e6e2ef9c | One left workspace list, stable keyed elements below compact titlebar | AOK's existing project scope list moves into the actual attention explorer on wide Inbox; same DOM controls and scope actions; returns to mobile sidebar |
| [SidebarSectionHeader](https://github.com/stablyai/orca/blob/95121dd70ba46ed2c8abfe6da41f8f3a105c8773/src/renderer/src/components/sidebar/SidebarSectionHeader.tsx), blob 38d460767f313a2eeb22c6dddd1c3301b60b9192 | Quiet section titles with short utility controls; compact information density | Neutral list hierarchy and selector, no giant cards or decorative borders |
| [RightSidebar](https://github.com/stablyai/orca/blob/95121dd70ba46ed2c8abfe6da41f8f3a105c8773/src/renderer/src/components/right-sidebar/RightSidebar.tsx), blob 9c29f08b2d18f043d140de7b5ef38c0bf2a26afa | Treat supporting metadata as a distinct, aligned region, not primary content | Existing AOK verification/scope/files and decision evidence placed in compact supporting regions; no new diff/chat/terminal UI |
| [main.css](https://github.com/stablyai/orca/blob/95121dd70ba46ed2c8abfe6da41f8f3a105c8773/src/renderer/src/assets/main.css), blob 9eeea9fefd5a6113e2ab0e38a8de19d0042d6207 | Neutral theme layers, typography and meaningful state colors; restrained motion | Original AOK light/dark graphite neutral tokens; system typography, selection contrast, no external font/dependency |

Orca's actual screenshot is a visual reference, not a claim that AOK supports Orca's agent chat,
diff review, remote commands, tool integration or bots. No upstream code, screenshot, icons, fonts,
mascots or user flows are vendored. AOK is still a task/evidence/operator workflow and retains
its own provider, project scope and review state/security decisions. This patch changes
only presentation HTML/CSS/JavaScript DOM placement and tests/docs from local parent 81ea1cd;
no backend, CLI, native provider, API, authorization, runtime or state machine changes.

## Acceptance and evidence

- Flat canvas: no decorative rectangular borders or panel cards in Inbox; meaningful focus/input
  cue retained. Minimal monochrome selection; status color only where semantic.
- One explorer: tasks and projects are integrated in a single wide left region; exact workspace
  selector moved into top toolbar. Existing scope/app commands intact.
- Existing AOK Evidence/Activity/Decision tabs and review workflow are retained. Actual runtime
  files/checks are grouped in supporting region; form width is bounded, not a full-window form.
- Mobile uses same AOK navigation and accessible task dialog, not a squeezed desktop.
- Real disposable Git fixture tests: inventory valid/overdraw/zero business checks, delivery
  duplicate refund check, protected file stale review rejection, exact same-ID isolation,
  real review succeeds only for clean checkout, scope selection and resize.
- [Light Evidence](screens/inbox-review-desktop.png), [Dark Evidence](screens/inbox-review-dark.png),
  [Decision](screens/inbox-decision-dark.png), [Activity](screens/inbox-activity-dark.png),
  [Blocked](screens/inbox-blocked-desktop.png), [Mobile list](screens/inbox-phone.png),
  [Mobile Evidence](screens/inbox-review-phone.png), [Mobile Decision](screens/inbox-decision-phone.png).
- Screenshots are from actual AOK browser render with scripted provider, not live model inference or
  native installed application. Neither taste judgment nor independent visual approval is inferred
  from tests. Owner visual review remains pending; no canonical screenshot update or hosted CI.

Previous source/flow checks and unresolved native verification remain documented in
[engineering-workbench-visual](../engineering-workbench-visual/README.md). Hosted CI spending hold remains active.

## Local verification outcome

- Real two-project Browser E2E: 1/1 PASS, including stale approval refusal, actual valid
  approval, per-task draft isolation, keyboard, two widths, active scope reparenting, and
  recorded inspector axe checks.
- Browser compatibility: 3/3 PASS (full light/dark wide/phone axe audit, Sidebar, Shell).
- Loaded actual fixture: 1/1 PASS with 3 repositories and 9 review tasks; all nine are present in the explorer, project controls remain reachable, changed files are grouped. [Loaded capture](screens/flat-loaded-workbench.png).
- Prior exact engineering candidate 5/5 browser and 70/70 desktop/server/progress tests;
  TUI 74/74 on prior unchanged implementation. No unique-count aggregation.
- No hosted CI. Cloud lacks nested sandbox: disposable fixture setting only, restored; no
  production policy changes. Physical native GUI/device visual verification not performed.
- Visual gate: pending owner review; prior candidates explicitly rejected. Do not roll out or
  replace README visual baselines until accepted.
