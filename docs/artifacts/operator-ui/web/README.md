# Operator Web preflight and visual evidence

Scope: Web-only upgrade on stacked local AOK checkout `d2836183357f3977a52b9c19c2b971e3cbed7a93`. No remote deployment, real provider credentials, native provider inference, or new HTTP permissions. Desktop reuses this UI but has separate host/runtime evidence.

## Actual assignment

Audit previous Web design against real runtime and capture baseline. Redesign a cohesive operator workspace across projects, task board/detail/evidence, real workflow directory, providers/accounts/quota/health and configuration/artifact guidance. Make the next action and permission visible, separate loading, empty, error, read-only and recovery states; support keyboard, light/dark, widths 390/768/1440. Preserve AOK Host/session/CSRF guards and server state/scope gates; do not fake features or add remote authority. Run actual local E2E and fresh visual evidence prior to Git delivery.

Following the user's OSS research instruction, pinned actual upstream source comparison is in [web-oss-comparison.md](../../../design/operator-workspace/web-oss-comparison.md).

## Findings and implementation

| Baseline observation | Implemented behavior |
|---|---|
| Permission visible only low on page, no prominent next action | Front-and-center authority mode and refresh; real ranked attention/READY action, scope selector |
| READY detail had no command; same task id could be ambiguous across projects | Explicit open/run inspection and named checkout in task drawer; CLI handoff where required |
| Approval controls appeared before changed-file/summary evidence | Evidence and scope/files/summary precede review actions; typed terminal-only approval stays terminal-only |
| Only task-level workflow context | Real planner-request directory, project-scoped workflow filtering, recorded progress and task navigation; data is capped by existing overview API |
| Provider/account page implied health; project scope did not actually filter account association | Real saved routing/usage, shared-account totals disclaimer, account and switch lists filtered by association; actual provider CLI discovery/health handoffs |
| Outdated `.ai` routing hint; Settings just theme/language | Canonical `.aok` project, local account/routing/log paths, config-check/migration preview and read-only role artifact inspection commands; explicit scoped example |
| Offline kept stale actionable forms; uncertain start response could be repeated | Browser authority latch while offline/pending; no mutation from stale state, retained ephemeral review draft during reconnect, lost-response-after-success verified without duplicate POST |
| Mobile worktree data hidden in overflow table | Stacked worktree cards, width-aware navigation, toolbar and action layout |

## Screenshot provenance

- `before/`: actual baseline from real local AOK HTTP server, existing isolated QA fixture; Chromium 151.0.7922.34, light/dark. The fixture includes intentionally adversarial XSS task text to validate literal rendering.
- `after/`: actual rebuilt Web entry point with real registered test tasks in SQLite through AOK CLI using controlled fake provider transport only. Chrome for Testing 153.0.8010.12; screenshots at 1440, 768 and 390 pixels. No screenshot compositing. The Workflow screenshots come from the real two-step planner fixture, with actual REVIEW/BACKLOG persisted steps. `qa/operator-offline.png` records the browser transport-fault state.
- `tests/qa/web/visual/linux/`: deterministic actual browser snapshots from Playwright 1.63.0 / Chrome 153, maintained separately from the user-facing screenshots. Historical macOS baselines remain unchanged; no macOS visual PASS.

Browser provenance: npm `playwright@1.63.0`, `axe-core@4.10.3`; Playwright's browsers manifest pins Chrome 153.0.8010.12 (revision 1243). [Official Chrome for Testing archive](https://storage.googleapis.com/chrome-for-testing-public/153.0.8010.12/linux64/chrome-headless-shell-linux64.zip), SHA-256 `a9da028861a0cf789ff25c2fed45f5f1aaf969ed9247835b6a7821a4f7af9d1d`; Google response MD5 `mo62E1sc2lbej1R3dikeNQ==` verified. No upstream app runtime imported.

## Reproduction

Repository tests: `QA_E2E=1 uv run --frozen pytest -q tests/qa/test_e2e_web.py`. Install the CI-pinned Playwright and axe-core separately; use the optional `AOK_CHROMIUM_EXECUTABLE` for an explicitly verified binary if Playwright's usual package download is unavailable. Default CI browser selection is unchanged. Linux visual baselines may be refreshed only intentionally using `QA_VISUAL_UPDATE=1`.

Local preflight fixture limitation: the nested sandbox of this disposable Linux cloud machine does not support AOK's actual Landlock verification backend. For Web-only fixture runs an **external local pytest plugin** sets `verify_sandbox=none` only on freshly generated fixture projects, after sandbox setup; it does not alter tracked tests, configuration defaults, authorization, the installed project or CI. Results therefore verify the actual browser/HTTP/CLI paths using controlled isolated fixture providers, not native confinement or real inference. All native platform security guarantees remain outside this Web evidence.


## Local verification

| Actual test group | Result |
|---|---|
| 32 browser and HTTP scenarios (excluding performance) | 29 passed initially; all three failed cases passed focused rerun (3 passed in 55.61 s), resulting in 32/32 evidence. |
| Existing visual regression comparisons | 15/15 on actual pinned Linux browser, light/dark plus phone; not a macOS result. |
| Axe accessibility matrix | 28/28 audited combinations in the tested states/viewport set. |
| New operator scenarios | Review draft retained during outage, stale authority disabled, real committed review with lost response reconciles to DONE; no duplicate mutation. Multi-project account associations and actual persisted workflow steps verified. |

Initial shard outputs: 8/8, 7/8, 7/8, 7/8. The three initial failures were: the old five-tab expectation (updated to include Workflows); actual 1024 px inspection-button clipping (fixed at 1000–1279 px, rechecked with long EN/VI data); and a second fixture project's unavailable nested Landlock backend (the same untracked local fixture-only override was extended to its generated settings). Original test acceptance was retained for clipping, group/project IDs, data association, security and actions. No product sandbox default was weakened. Final rerun: **3 passed**.

Isolated 300-task performance test: **1 passed (17.43 s test duration)**; the actual HTTP overview met its `<1 s` gate and the browser met its `<3 s` gate. This duration is the pytest scenario duration including data setup; it is not page latency. Total local Web suite: **33/33** (32 non-performance + isolated performance). Native macOS/Windows visual verification, native provider sign-in/inference and remote Web deployment remain unverified.

## Representative README captures

`representative/` contains six additional actual Chrome 153 screenshots, captured from **one coherent multi-project fixture** through real CLI and HTTP after all 33 Web scenarios passed. Neither response substitution nor DOM content injection was used. The capture asserted the actual selected theme and three registered project cards. The reset year 2286 in the account views is the existing fake Claude transport's deliberately far-future quota timestamp, not a real subscription claim. Data, task text and provider reports are fixture inputs, not production product outcomes.

| Git project | Actual CLI operations and fixture prompts |
|---|---|
| `proj` | `aok init`; `aok plan "Inventory service release readiness"` with the controlled two-step planner result: "Verify inventory reservation invariants" → "Review release checklist and regression scope"; `aok run-workflow W0001` persisted first step in REVIEW and second in BACKLOG; `aok create` stored "Inspect migration rollback boundaries". |
| `orders-service` | `aok init`; `aok create` "Check order validation and retry behaviour"; actual `aok execute` received a controlled QUOTA failure, then `aok resume` switched from cl1 to cl2; `aok create` and execute "Verify checkout contract" with 40% controlled usage; create "Investigate payment timeout without source changes". |
| `design-system` | `aok init`; create and execute "Verify component spacing and keyboard navigation", approve after fixture verification; create and execute "Review responsive settings layout" to REVIEW; create "Document supported interaction patterns". |

The fixture uses existing `tests.qa.conftest` Sandbox/make_project, `tests.qa.test_e2e_accounts.claude_accounts`, and `tests.qa.test_e2e_workflows.AGENTS`/`TWO_STEPS`. All task IDs, states, logs and account data come from the real AOK stores. The only backend verification commands in this representative fixture check the synthetic fixture source; labels are realistic scenario names, not evidence that actual inventory, order or UI business implementations were tested. Use the dedicated E2E suites for that distinction. UI runtime is not mocked. The raw earlier single-project after captures and original baseline remain preserved separately.

Final integrated packaging compatibility correction preserved the explicit one-use link restart guidance in EN/VI and Desktop reopen guidance. The exact packaging unit assertion passed (1/1); actual browser `no_token` and `operator` recovery were re-run on that final text and both passed (2 passed in 31.65 s). Node syntax and Git whitespace preflight are clean.
