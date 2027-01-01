# Senior product design review — rejected visual candidate, useful engineering findings

> Historical snapshot. Later [current release QC](../../qa/current-release-qc.md) includes installed Android and iOS evidence; earlier blocked gates below are retained as historical receipts.

**Visual release gate: BLOCKED.** The operator reviewed the actual screenshots at 17:56 ICT and said the UI still looked like a mockup, not a product. No publication or CI rerun. This is a local draft from PR #99's remote head abdf62ee9ae896428cd1335c4b23f1c15b6bc990, not the earlier unpublished Kotlin candidate. Do not substitute passing visual regression or accessibility for owner visual acceptance, replace current README screenshots with rejected captures, or mark native apps verified.

## What was wrong

- A screenshot comparison is not design critique: the previous UI was technically stable but visually generic, with weak relative weight and no product-specific point of view.
- The initial redesign separated the review queue from provider health; real 3-project / 9-review-task inspection showed running work could still be pushed below the fold. Revised wide layout keeps it and capacity beside the queue. Compact order and authority remain intact.
- Empty workflow recovery command was left-aligned below a centered message; now grouped, with a geometric assertion. Read-only is an ordinary availability boundary, not an error alert.
- Critically, prior code used "Review pending" for any attention state, even a stopped runner or blocked task; runner-dead tasks also appeared in active counts. Actual CLI + browser fault injection verified the corrected ranked state (blocked, then stopped runner), real running count 1 → 0, and distinct agent-reported completion vs task REVIEW. Reserved account slots remain reported until reconciliation; do not infer account capacity from runner liveness.
- TUI was boxed, bright and cramped. Draft flat headers and a wider task column improve scanability. The actual Pilot found a task identity switch when resizing/F1; preserving the selected ID fixes the evidence handoff. CLI human tables use flat header separators; JSON remains unchanged.

## Evidence and scope

- [Actual before](screens/web-before.png) / [after](screens/web-after.png), matched one-project scenario; [loaded queue](screens/web-loaded.png), [phone Web](screens/web-phone.png).
- [TUI wide](screens/tui-wide.svg), [compact](screens/tui-compact.svg), [evidence](screens/tui-evidence.svg). These are Textual Pilot output, not native app screenshots.
- [Actual mixed states while runner alive](screens/mixed-live.png), [after intentional stop](screens/mixed-stopped.png), [review result](screens/mixed-review.png). Read-only browser uses actual AOK server with disposable projects and scripted provider; actual runner PID killed and reaped, real CLI recovery cleanup. No user data, no hosted CI.
- Baseline 2/2 actual browser journeys; candidate overview, drawer, mobile, table fit, shell, target size, capacity and loaded multi-project checks passed after adjusting the intentionally changed layout contract. Final layout 2/2 including above-the-fold run/account headings; accessibility 28 audits and 15 pixel comparisons passed on the cosmetic candidate before the semantic correction using Playwright 1.63.0 and Chrome for Testing 153.0.8010.12. Do not transfer those comparisons to changed semantic text or user-rejected design. Canonical screenshots/baselines remain unchanged; new visual direction and final rerun required before publication.
- TUI/role-template/PTY suite 20/20; CLI render/provider suite 18/18 after making the table-width test match actual flat rows. Android/iOS installed screen, Windows/macOS real desktop, human design review = BLOCKED. Disposable test fixtures opted out of unavailable nested verification confinement locally only; no sandbox/security certification implied and no production config modified.

## Next decision

Do not continue CSS-only polishing. The design must be shaped around actual FDE/lead/BA/dev/QC jobs with task, repository, evidence, interaction, permission and failure cases. Compare genuine engineering applications, establish a product visual direction, run critical operator journeys with realistic data and perform independent design critique. The user's negative visual judgment overrides automated green tests. See [skill research](design-skill-research.md).

The progress/map sweep initially found three older test fixtures with no live runner identity that nevertheless expected active execution (60 other tests passed). Updated the live fixtures to identify the current test process; the legacy no-identity fixture now requires stopped-runner attention while leaving stored state intact. Focused replay: 5/5 PASS. The mixed-state read-only test first timed out because the killed disposable runner was not reaped; explicit reaper fixed the test, 1/1 PASS. Previous exact cosmetic visual comparison was 15/15 before semantic copy changed and was rejected by owner. No canonical visual baseline update is approved.
