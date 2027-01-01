# AOK Operator Workspace: acceptance and surface contract

Owner request: upgrade the Web, CLI/TUI and Desktop experience comprehensively. This continues the real product, not a mock redesign. Maintain Python, local-first execution, existing MCP/SDK, `.aok/settings.yaml` and project-specific artifact layouts. Stack from preceding #93 and integrate its exact final parent before publishing. No merge main or deployment, no new hosted CI until local preflight.

## Product jobs, not role theater

| User intent | Completion criterion |
|---|---|
| Start work (FDE, BA, DEV, QA, Lead, DevOps) | Find current project and capability; distinguish what the surface can run, what is view-only, and the existing exact CLI route. |
| Operate a task | Find its current state, expected next action, owner/account, evidence and blockers; navigate without losing selected project. |
| Review delivery | Identify acceptance/verification/review vs human approval; never present VERIFIED as DONE; show stale/unavailable evidence honestly. |
| Manage providers | Locate provider/runtime, login/quota/capacity and local account health; provide real documented commands, no browser-based auth or credential collection. |
| Configure project | Surface `.aok` and artifact layout guidance, scopes and conflict state; do not mutate settings silently or create a second source of truth. |
| Recover | Loading, no data, provider unavailable, network/offline, cancelled/rework/blocked, failed validation and retry state visibly differ; no unsafe automatic rerun. |
| Multi-surface | Web, CLI/TUI and Desktop have consistent state semantics, hierarchy, readable labels, actions and permission constraints. |

## Acceptance tests

- WEB: actual localhost dashboard, browser at desktop/tablet/mobile widths, dark/light, keyboard focus/selection, real project and task state, user attention, provider/account and settings navigation, error/empty/observer read-only states, actual allowed actions and rejected cross-origin/unauthorized operations. Capture before/after from identical controlled fixture. Browser cannot access host filesystem/terminal/provider authentication directly.
- CLI: installed command outputs (human readable and stable machine JSON); narrow terminal, no color dependency, clear errors, correct command examples, validation, provider commands and status transitions. Existing automation scripts remain compatible.
- TUI: actual PTY keyboard navigation through project/task/detail/provider/account and settings, modal cancel/confirm, failure/recovery, resizing, loading/refresh, read-only observer handling, safe human-only actions, no stale selected task.
- DESKTOP: explicitly distinguish actual native desktop shell vs local-browser mode. Launch/close, repeat launch/port failure, local-only server, one-time session, platform capability gating, no broadening of permissions or generic subprocess bridge. Native macOS/Windows claims require actual execution on each OS.
- QC: independent tests use actual product entrypoints; real controlled fixture stores plus dummy agents are valid for state/UI behavior, never native model or production claims. No browser/UI screenshot generated from a mock. Preserve original evidence on failed tests and fix causes rather than weakening assertions.
- DELIVERY: code, tests, actual prompts, decisions, run commands, failing/green results and fresh screenshots committed in Git. Local exact candidate preflight first, then one PR against verified develop or stacked parent. CI quota conservation; no redundant reruns.

## Status policy

IMPLEMENTED means source exists. VERIFIED means named actual checks passed. BLOCKED means a missing host/tool/capability prevented verification. Do not conflate responsive browser with native desktop. At least one actual runtime test for every claimed supported UI surface. No provider authentication, network secrets, live model cost or production deployment in this pilot.
