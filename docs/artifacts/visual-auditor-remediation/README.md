# Independent visual audit remediation — local candidate

Baseline `6303ec6`. This candidate addresses VA-01–05 from
[the independent audit](../design-skill-research-2/visual-audit.md).
No API, review authority, workflow state transition or native app change.

## Executed evidence

Chromium browser, actual local AOK CLI and HTTP UI, scripted agent and fixture project;
not a live AI provider, not a native mobile app. Exact renderer under test produced
these new screenshots. Local nested sandbox unavailable; the disposable QA fixture
used `verify_sandbox="none"` for the regression run, then restored it. This does not
validate sandbox security. No hosted CI run or remote Git write.

- `test_web_inbox_workbench`, `test_web_many_projects`: 2 passed in 58.79s.
- `test_web_actions`, `test_web_browser[operator]`, `test_web_axe`: 3 passed in 100.30s.
- Checks include real recorded evidence, direct evidence navigation and draft retention,
  explicit choice terminology, stale decision refusal, blocked scope hierarchy,
  responsive checkout/lifecycle disclosure, queue continuation and project selection.

## Runtime captures

- [Review desktop](screens/inbox-review-desktop.png)
- [Decision desktop dark](screens/inbox-decision-dark.png)
- [Blocked](screens/inbox-blocked-desktop.png)
- [Activity](screens/inbox-activity-dark.png)
- [Review phone viewport](screens/inbox-review-phone.png)
- [Decision phone viewport](screens/inbox-decision-phone.png)
- [Nine-item queue](screens/flat-loaded-workbench.png)

Functional tests are not visual acceptance. Owner had rejected the previous design;
no owner acceptance or native mobile visual verification claimed.

## Independent re-review after execution

Read-only reviewer re-inspected all seven fresh runtime captures and renderer source.
Their findings: VA-01 and VA-03 RESOLVED; VA-02, VA-04, VA-05 PARTIAL.

- VA-01: evidence directly next to the choice; explicit action text and exact checkout access.
- VA-02: priority of scope violation and no verification fixed; redundant Blocked diagnosis and generic next-step copy remain.
- VA-03: compact command/copy, no resize grip, clearer Activity entries.
- VA-04: continuation cue present for 7/9 initially visible entries; Projects clipped at viewport bottom; keyboard/touch discoverability remains.
- VA-05: mobile browser checkout/lifecycle disclosures and command controls improved; move scope summary above agent report and verify narrow viewport, long titles and focus interaction.

Verdict: material improvement, not final visual acceptance. Remaining issues should receive targeted fixes, not wholesale redesign. Native Android/iOS visual approval remains unverified.
