# Targeted residual visual audit remediation

Parent: b51c0fe. No backend, permission, or workflow changes.
Fixes are limited to VA-02/04/05 plus the closely related decision help copy.

- Blocked scope: one primary security diagnosis, raw diagnostic still expandable,
  no invented check failure, scope-specific host next step.
- Loaded queue: preserve visible project rows with nine tasks, continue to signal
  the actual queue overflow, keyboard focus scrolls the last item into view.
- Evidence hierarchy: scope violations directly after recorded checks, before
  the agent's account. 360px browser viewport with a long real task title,
  keyboard checkout disclosure, and return focus on modal close.

Actual local Chromium test fixture with AOK CLI and HTTP UI:
`test_web_inbox_workbench`, `test_web_many_projects` **2 passed in 60.74s**.
Includes independent product verification commands, review rejection and approval,
and accessibility checks when available. Scripted provider; no live inference.
Local confinement unavailable: existing tests use verify_sandbox=none for fixtures.
No hosted CI run; no native app or physical device verification.

Fresh screenshots: [blocked](screens/inbox-blocked-desktop.png),
[loaded queue](screens/flat-loaded-workbench.png),
[phone evidence](screens/inbox-review-phone.png),
[phone decision](screens/inbox-decision-phone.png),
[desktop decision](screens/inbox-decision-dark.png).

## Independent re-review

Fresh read-only reviewer compared four runtime captures against the three named
residuals. VA-02 RESOLVED (scope-specific primary risk and collapsed raw
diagnosis); VA-04 RESOLVED (all three project rows visible, truthful queue
continuation); VA-05 RESOLVED (360px long title, compact stages and scope before
agent report). No new material issue observed in the four captures.
Combining the prior review, all five defined findings are addressed. This is
not owner aesthetic approval, native mobile verification, or production readiness.
