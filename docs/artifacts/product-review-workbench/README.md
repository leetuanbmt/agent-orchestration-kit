# Product review workbench — local dogfood, 2027-01-01

## Product design discovery

Owner feedback: previous interface resembled a mockup, despite visual regression and accessibility tests. Quality approval is separate from runtime verification. Primary job: an engineering lead checks several projects for agent work requiring a decision, inspects the exact task, confirms evidence, and makes the appropriate human decision with minimal context switching.

Existing flow: Home presents summary/triage, then a drawer obscures the queue. Next/previous keyboard shortcuts do not work while the modal is open. Review commands, state, checkout and actual checks are crucial; provider summaries and decorative KPI elements are secondary to this job. On a phone the modal is appropriate; on a workbench the list and evidence should be simultaneously usable.

### Research (primary sources reviewed for patterns, not code or visuals copied)
- [Linear Triage](https://linear.app/docs/triage) and [Inbox](https://linear.app/docs/inbox): ranked attention list and quick transition from queue to item decisions.
- [GitHub PR review](https://docs.github.com/en/pull-requests/how-tos/review-pull-requests/reviewing-proposed-changes-in-a-pull-request): review actual changed artifacts and submit the explicit decision, not the agent's self-report.
- [VS Code layout](https://code.visualstudio.com/docs/configure/custom-layout): persistent context alongside a focused editing/inspection area; distinct workspace panels, not a dashboard composition.
- [Prior skill research](../senior-design-review/design-skill-research.md): Cuellar strategy/interaction/critique + Impeccable shaping and real visual evaluation. Adopt methods in existing task-scoped rubric, not external hooks or duplicated agent passes.

Decision: new default Inbox (real ranked server data; separate intervention and review filters), persistent inspector at >=1200 CSS px, normal modal on smaller devices, Home kept for active work/capacity. Visible project and checkout identity even when task IDs repeat. The existing review form remains authoritative. Decision jump navigates to that form, never submits. No new API, provider, or permission path. TUI shares exception priority and displays observed runner liveness truthfully. No new dependency.

## User journey and evidence

Controlled disposable projects use actual AOK CLI/store, a scripted agent fixture and actual Chromium. No live provider subscription or independent semantic agent quality claim.

| ID | Scenario | Observed |
|---|---|---|
| RW-01 | First launch and ranked queue | Inbox opens with real review and blocked tasks; READY excluded. |
| RW-02 | Two projects, both T0001 | Project/checkout labels identify target, keyboard next item retains list and inspector, notes isolated by project/task. |
| RW-03 | Human review on stale evidence | First fixture run produced real worktree-changed refusal when .env was changed later. Added explicit negative case; server refuses stale approval, task stays REVIEW. |
| RW-04 | Human approval on independent valid checkout | Exact clean review becomes DONE; only that item leaves queue. Other task remains REVIEW. |
| RW-05 | Phone width and resize | Same selected task shown in modal, background inert, close returns to filtered queue, no horizontal scroll. |
| RW-06 | TUI exception truth | Actual Textual Pilot on planted persisted states: STOPPED first, then BLOCKED, REVIEW; automatic APPROVED not human attention; one observed active task, resize retains selected row; no runtime state mutation. |

### Captures (real runtime, not generated concept)
- [Wide review workspace](screens/inbox-review-desktop.png), [blocked workspace](screens/inbox-blocked-desktop.png)
- [Mobile queue](screens/inbox-phone.png), [mobile detail](screens/inbox-review-phone.png) (browser viewport, not physical mobile/native app)
- [TUI wide](screens/tui-inbox-wide.svg), [TUI compact](screens/tui-inbox-compact.svg) (Textual render; planted fixture states, not an authenticated provider)

Visual critique: first captured proposal had globally centered grid row contents, oversized command banner and review decision below the visible fold. Repaired row alignment, removed decorative banner in docked view, gave the review form a navigation affordance. Queue list and evidence remain aligned; decision requires reviewing authoritative evidence. Current captures do not establish owner approval. No actual external users, measured human task time, independently blinded product design review, or native app interaction. Existing canonical baselines remain unchanged pending approved visual direction. The shared renderer is implemented locally; actual desktop packages, mobile clients and full platform regression are not verified in this change. No hosted CI, push, new PR or merge on the credit hold.

**Owner visual decision (18:21 ICT): REJECTED.** The owner judged the new render still mockup-like and unsuitable for 2027. Keep verified interaction improvements as an unapproved local candidate, not a released product visual. No canonical screenshot baseline update. Consider a genuinely different visual direction:
- [Zed Agent Panel](https://zed.dev/docs/ai/agent-panel) + [Orca](https://github.com/stablyai/orca): engineering workspace, compact shell, project/agent context and task/evidence navigation.
- [Linear's 2026 UI refresh](https://linear.app/now/behind-the-latest-design-refresh): predictable action placement, toned-down navigation and more focused work surface.

Next direction should be agreed against actual product references rather than another cosmetic pass; the existing runtime behavior must survive. No visual PASS until acceptance.

Local regression before the next visual direction: 74/74 TUI/operator/progress tests passed.
Web: 23/24 passed, including actual Inbox, mixed task identity/stale review, and all extended
axe audits; one sidebar assertion still expected the pre-Inbox Vietnamese navigation labels
and will be corrected in the next candidate. The temporary disposable QA fixture used
`verify_sandbox=none` because the cloud process has no nested sandbox backend; the fixture
change was reverted, not a production policy change. No hosted checks ran.
