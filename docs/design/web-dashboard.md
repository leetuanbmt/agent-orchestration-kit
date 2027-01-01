# Web dashboard design

`aok web` is a localhost view of every project's bridge state. This page records
why it looks the way it does: the audit that started the redesign, the information architecture,
the design tokens and components, and the accessibility rules it follows. Change
the dashboard against this page, and change this page when a rule changes.

## Operator workspace update

The operator workspace added a visible local-action/read-only/offline authority indicator, scoped project/worktree navigation and next-action triage, an actual workflow view, provider/settings/artifact CLI handoffs, evidence-first task review and a fail-closed pending-action hold during uncertain network responses. The underlying local server and authorization are unchanged. See [acceptance contract](operator-workspace/acceptance.md), [OSS comparison](operator-workspace/web-oss-comparison.md) and [actual before/after screenshots, fixtures and QA evidence](../artifacts/operator-ui/web/README.md). The current [flat workbench design](operator-workspace/flat-web.md) replaces decorative cards with neutral rows and tables while preserving those behaviors. [Actual flat before/after captures](../artifacts/flat-ui/web/README.md) compare the same three-project fixture. The older comparison screenshots below are historical. See the [Senior design review](../artifacts/senior-design-review/README.md) for the earlier rejected proposal. The current implementation and actual fresh screenshots are indexed by [documentation backfill](../artifacts/documentation-backfill/README.md); [go-live QC](../artifacts/go-live-readiness/README.md) records scope and current status.

## Dashboard access

The printed `aok web` URL contains a one-time launch code (`/?code=...`).
It expires ten minutes after server start. The first valid GET consumes it and redirects
to `/`, setting an HttpOnly, SameSite=Strict `bridge_session` cookie with Path=/.
The cookie has no Max-Age or Expires; the server expires sessions after 12 idle hours. Secure is omitted for loopback HTTP.
The session id lives only in server memory and the cookie, never in page JavaScript or
browser storage. API requests require this cookie; token headers grant no access.
The page removes any remaining code query from its address. Invalid, expired or reused
links show the sign-in guidance: open the printed link again, restarting the server if
it has already been used. Restarting also invalidates the session.

## Who it is for

One engineer running several coding agents across a few projects and accounts. They glance at the
dashboard between other work and need to answer, in this order:

1. Is anything waiting on me, and what exactly do I run?
2. What is running right now, and is it near its time limit?
3. Do my accounts have quota and free slots, and will a quota pause move to another account?
4. Where is a given task, and what happened in it?

Routine decisions happen on the page: review, run, resume and cancel (see Task actions). Human
approval of high-risk tasks, reassignment, logins and account changes stay commands to copy into a
terminal, because they are human-only by design.

## Product review workbench

The default route is Inbox, not a metric dashboard. The operator's first job is to distinguish
intervention from review, identify the actual project and checkout (task IDs are not globally
unique), inspect checks and scope, and make an authorized decision. The queue preserves the
server's priority order and offers All / Intervention / Review filters. At 1200 px and above,
the inspector is a nonmodal region: select another row or use [ / ] without closing it.
On smaller screens the same task detail is a modal with focus containment and back/close.
Evidence, Activity and Decision are separate work areas of the same task inspector.
The Decision view presents the recorded check count and scope before the actual form;
switching tabs never submits or bypasses checks. A wide first launch selects the highest
priority waiting task once, without mutation or subsequent automatic switching.
A selected task that leaves the queue remains visible until explicitly closed or replaced,
so the author can read the recorded outcome. A workspace switch clears the selection.
Read-only/observer/offline rules are unchanged. Home remains available for active work,
capacity and overview; Tasks and Board remain available for broader navigation.
See [product design and local evidence](../artifacts/product-review-workbench/README.md) and the
[engineering-first visual candidate](../artifacts/engineering-workbench-visual/README.md).
The owner selected a combination of Zed/Orca workbench structure and Linear triage, prioritizing
the engineering workflow. After direct Orca renderer research, the owner required design thinking only, preserving AOK
functionality and workflows. The neutral graphite/light palette is consistent across views.
Wide Inbox uses a 54 px icon rail, a single task/project explorer, 48 px toolbar,
existing scope controls, and an unframed detail surface. Scope controls return to their
mobile sidebar locations when resizing. See [Orca-informed flat UI](../artifacts/orca-informed-flat-ui/README.md).
Visual approval remains pending. All 15 Linux baseline comparisons were verified on the reviewed UI candidate. The task drawer labels agent reports explicitly and shares the flat command component; overlay masks are scoped so verification evidence remains visible. macOS baselines are historical and not refreshed from Linux. The [Sonora-informed form components](../artifacts/sonora-informed-form-components/README.md) retain native radio semantics, required labels and actual AOK actions while replacing default widget styling with filled segmented controls, bounded input fields and a single clear primary CTA.

## Command center refresh

The desktop overview now puts the ranked attention queue beside active work at 1200 px and
above. The queue remains first in DOM order; phones keep a single sequential flow and a
two-by-two metric grid. The topbar identifies the view and its purpose; navigation uses
small text-labelled icons, and the selected project and view have a clear accent surface.
The wider inspector keeps Close reachable while scrolling, shows how many checks actually
ran, says explicitly when no checks were recorded, and presents recorded checks and scope
before a review decision. A quota-exhausted account's nonzero reported balance is labelled
as the last reported value, not as currently available capacity. No API or authorization
policy changes.

The terminal uses the same task-first hierarchy. At widths below 112 columns, 1 selects
Tasks, 2 Evidence and 3 Accounts (F1/F2/F3 remain optional) instead of squeezing three unreadable panes into one screen.
Wider terminals restore the three columns.

These screenshots use the same fictitious commerce project and controlled dummy agents,
captured from the running dashboard rather than rendered mockups.

**Before:** ![Before command-center refresh](../images/web-command-center-before.png)

**Current default Inbox:** ![Current Inbox](../artifacts/documentation-backfill/screens/web-inbox-review.png)

**Current Home:** ![Current overview](../artifacts/documentation-backfill/screens/web-overview-light.png)

**Current populated workflow:** ![Current workflow](../artifacts/documentation-backfill/screens/web-workflows-light.png)

## Historical audit (before the previous redesign)

Measured with the seeded sandbox used for the README screenshots (one project, eight tasks), at
1280x800 and 390x844, light and dark.

| # | Problem | Evidence | Severity |
|---|---|---|---|
| 1 | Capacity was invisible | A task said "out of quota", but nothing said which account, when it resets, how many slots were busy or whether quota fallback would move the work. `/api/overview` had no account data. | Critical |
| 2 | The same fact had different numbers | "Needs you 1" (tile, chip, lane) next to "Waiting on you (2)" (queue): the queue also counts reviews. | High |
| 3 | Controls before content | 13 controls (3 views, 2 languages, theme, search, 2 selects, group, clear, 8 chips) sat above the first task row; on a phone the header took three rows and the first task started near y = 880. | High |
| 4 | Columns without information | With one project and one agent, Location and Agent repeated one value on every row; Next step showed "–" in 6 of 8 rows; phone cards repeated six labels per task (about 200 px each). | Medium |
| 5 | No visual hierarchy | Navigation, filters, statuses and badges were all outlined pills of the same weight; the warm beige palette made panels and page blend. | Medium |

## Previous redesign comparison

The same seeded project (eight tasks, three accounts, one real quota failover) on `main` (left)
and on this redesign (right), at 1280 px unless noted.

![Landing page: the old task list and the new Home](../images/web-compare-home.png)

![Board in the dark theme](../images/web-compare-board.png)

![Task drawer for a task waiting for review](../images/web-compare-drawer.png)

![Phone, 390 px](../images/web-compare-phone.png)

## Benchmark

[OrchestratorInc/agent-orchestrator](https://github.com/OrchestratorInc/agent-orchestrator) (its
`DESIGN.md` and renderer source) was read for patterns, not copied. Taken as principles: truthful
state before polish; one status slot with a glyph, so color is never the only signal; borders as
structure rather than decoration; color only when it means something; sentence case; compact but
44 px touch targets; detail in an inspector instead of new pages. A sidebar with the project list
was added later, on evidence rather than from the reference: real use showed about 40 projects on
one machine, so the page needed a project scope that a select could not offer. Not taken: its
tokens, names and components. Its action buttons were not copied either; the drawer's actions were
added later, after the threat model below.

## Information architecture

| View | Answers | Contents |
|---|---|---|
| Inbox (default) | Question 1 | Ranked intervention/review queue, scoped list, persistent evidence inspector on wide screens; compact modal on phone |
| Home | Questions 1 to 3 | Single metric strip, "Waiting on you" queue with copyable commands (first six, then a toggle), In-progress rows with time used, account summary with the quota-fallback line, projects (first eight, then a toggle) |
| Tasks | Question 4 | Search, status tabs, the task table (phone: compact rows) |
| Board | Question 4 by stage | Lanes: Needs action, In review, Running, Queued, plus Finished |
| Accounts | Question 3 in detail | Fallback policy per project, one row per account (state, quota windows, slots, agents), recent automatic switches |
| Settings | - | Language, theme, the CLI name and the keyboard shortcuts |

The sidebar holds the product name, these views and the project list: All projects, then each
project with the number of tasks that need a person, a filter box once there are more than eight,
and "Show all". Choosing a project scopes every view and the page title. The desktop sidebar is 224 px wide. At 1200 px and above, the ranked review queue is the principal region; active work and account health share the adjacent rail, so a long queue does not hide either. Compact screens preserve the order summary, attention, active work, accounts and projects. Below 1024 px the sidebar
is off-canvas, opened from the menu button.

The task drawer opens from every view (`t=` in the URL) and holds status, the next step, the
lifecycle, the planner workflow it belongs to (its steps and progress), checks, changed files (grouped by directory above eight, cache folders closed), reviews and the live log. With more than one project in view, every task id carries its project name, because ids restart at T0001 in each project; Accounts then shows one fallback summary listing every project. Old links keep working: `view=projects`
opens Home at the projects section.

Progressive disclosure: project and worktree filters appear only with more than one project,
"Group by worktree" only when a project has worktrees, Location and Agent columns only when they
differ between rows, the technical record of a task only when expanded in the drawer, and language
and theme in the Settings view. From 1000 px the task table has a fixed layout: objective, location
and agent ellipsize (full value in the title), status and next step wrap; below 1280 px the
objective takes two lines and Next step shows only the copy button.

## Tokens

All colors live in three token blocks at the top of `bridge/static/app.css` (light, dark from the
system setting, dark chosen in the menu); the rest of the sheet uses only `var()`.

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | #F5F5F5 | #202020 | rail and quiet surfaces |
| `--surface` | #FFFFFF | #191919 | continuous work area, header, drawer |
| `--surface-2` | #F8F8F8 | #242424 | quiet controls and code |
| `--surface-3` | #E9E9EA | #303030 | hover |
| `--border` | #E2E3E5 | #353535 | structural separators |
| `--border-strong` | #777B82 | #83858A | inputs, pressed controls (3:1) |
| `--text` | #1C1D20 | #F1F1F2 | content |
| `--text-muted` | #5E626A | #A9A9AD | metadata, labels |
| `--accent` | #3C56A7 | #B5C2FF | focus, selection, progress |
| `--accent-soft` | #EDEDF2 | #303033 | selected navigation surface |
| `--st-needs` | #C2410C | #FB923C | needs action |
| `--st-review` | #935700 | #F0BD70 | awaiting review, quota above 80 % |
| `--st-running` | #2359A0 | #90B7F8 | running |
| `--st-done` | #116C44 | #83DFAB | done, account available |
| `--st-blocked` | #B91C1C | #F87171 | blocked, failed, login needed, quota at 100 % |
| `--st-paused`, `--st-queue` | #596170 | #A0A7B4 | paused, queued, cancelled |

Every text color reaches 4.5:1 on `--bg`, `--surface` and `--surface-2` of its theme; the browser
audit measures it again on the rendered page.

Type: system UI font; 12 / 13 / 14 (body) / 17 (section titles) / 24 (page title) / 26 px (stat values); weight 500
for controls, 650–700 for headings and selected items; tabular figures for counts and times. Spacing:
4, 8, 12, 16, 24, 32 px. Radius: restrained controls (5 px compact workspace chrome, 9–11 px filled form components); square panels and rows. No decorative form border; focus and state cues remain visible. Shadows only on the
drawer and the phone sidebar. Motion: color transitions under 150 ms, none with
`prefers-reduced-motion`.

## Components

- **Status badge**: a glyph (`!` needs, `◐` review, `▶` running, `○` queued, `✓` done, `✕` failed or
  blocked, `‖` paused, `–` cancelled) in the state color, then the label in the text color. The
  glyph is `aria-hidden`; the label carries the meaning.
- **Quiet button**: `--surface-2` fill, no border, 32 px (44 px on touch screens). Pressed state:
  surface fill, strong border, weight 600.
- **Sidebar navigation** for the views and the project scope; an off-canvas sheet with a menu button below 1024 px.
- **Tabs** for status filters: text with a 2 px accent underline on the selected one.
- **Section**: continuous neutral surface; structural row dividers, legible control outlines, and spacing provide hierarchy. No decorative panel chrome.
- **Command**: monospace on `--surface-2` with a copy button; copying falls back to selecting the text.
- **Meter** for quota windows: `role="meter"` with `aria-valuenow`, a label naming the window, and the
  percentage in text so color is never the only signal.
- **States**: skeleton rows (hidden from screen readers, with a "Loading…" text) before the first
  answer, an offline banner that keeps the last data visible, empty states that say what to run.

## Accessibility rules

- Contrast: text 4.5:1 (3:1 for large text), input borders 3:1.
- Every control has an accessible name in English and Vietnamese; icon-only controls use
  `aria-label`.
- Visible focus: a 2 px accent outline on every focusable element.
- Keyboard: `[` and `]` step through the queue, Escape closes the drawer and the phone sidebar and
  returns focus.
- Touch: 44 px targets on coarse pointers; no horizontal page scroll at 320 px.
- Live updates: one polite announcement when the number of tasks needing action changes.

## How it is checked

- `tests/qa/test_e2e_web.py` with `tests/qa/web/dashboard.cjs` (Playwright, `QA_E2E=1`): loading,
  session authentication, XSS, live updates, language, theme, search, offline, phone layout, drawer, queue,
  board, live region, the shell, the overview, the accounts view with a real quota failover,
  several projects sharing task ids, a planner workflow and the table fit. Of the rules above it
  enforces no horizontal scroll at 375 px, focus returning on Escape, the meter labels, the status
  symbols, 24 px targets in the sidebar and the drawer, the drawer's dialog element and the log
  role; focus rings are not checked by the suite.
- `test_web_axe` runs the axe scenario when `axe-core` is resolvable through Node: 28 audits
  covering all six views and the open task drawer in both themes at desktop and phone widths.
  Provide it with `npm install -g axe-core@4.10.3` and a `NODE_PATH` containing the global
  packages, or a `NODE_PATH` containing an existing axe-core installation; otherwise it skips.
- `test_web_visual` compares 15 screenshots (each view in both themes, the drawer, phone Home)
  with baselines in `tests/qa/web/visual/<platform>/`, on a fixed clock with timestamps and paths
  normalised. Current Linux baselines are provided; macOS baselines are historical and need fresh native verification. After an intended visual
  change, update them with `QA_E2E=1 QA_VISUAL_UPDATE=1 uv run --frozen pytest -q
  tests/qa/test_e2e_web.py::test_web_visual` and review the new images before committing.
- For this redesign, audits outside the repository were run on real data (37 projects) as well
  as on a seeded project: axe-core 4.10 (WCAG 2.0, 2.1 and 2.2 A and AA plus best practice) found
  no violation on any view in either theme at 1440 and 390 px after the fixes; a computed-style
  pass checked contrast, accessible names, duplicate ids, focus rings on a Tab walk, target sizes
  and overflow. Repeat them by hand after changing colors or layout.

## Task actions

The task drawer offers review (approve, rework or block, with notes) in REVIEW,
Run in READY, Resume in REWORK, FAILED or PAUSED (optional feedback), and a
two-step Cancel task form with a required reason for every non-terminal or BLOCKED task.
Read the diff with the copyable result command before reviewing. Each action
runs the aok CLI; execute and resume start detached. CLI failures are
returned with redacted stderr. Human approval of high-risk tasks, reassignment
and account commands stay in the terminal: these deliberately terminal-only
steps are not exposed by the endpoint. Start `aok web --read-only`
to hide all actions and reject POST with 405.

POST requires the session cookie, application/json, a JSON object, and a
Content-Length no larger than 16 KB. At least one of Origin or Sec-Fetch-Site
must be present. Every API request rejects an Origin different from its own
origin or a Sec-Fetch-Site other than same-origin or none. Sessions live only
in server memory and expire after 12 idle hours; the cookie has no Max-Age or Expires.

## Threat model

Actions were added only after checking who can reach the endpoint. Everything runs as one user, so
the question is whether the page gives anyone more than the CLI already does.

| Actor | Can it act through the page? | Evidence |
|---|---|---|
| Codex executor (`workspace-write`, network off) | No: cannot reach 127.0.0.1 | `curl` to the dashboard from inside the sandbox returned no connection; the same call with network on returned 200 |
| Claude executor with `allow_bash` | Reaches the port, but has no session: the launch code is printed only to the human's terminal and the cookie lives in that browser's memory | It can already run the CLI, which the bridge refuses under `AGENT_BRIDGE_AGENT`; without a cookie every `/api` call is 401 |
| agy (browser tools) | No session in its own browser | Same as above |
| Another web page in the user's browser | No | SameSite=Strict, plus Origin and Sec-Fetch-Site checks on every `/api` request; DNS rebinding gets 421 from the Host check |
| Script injected into the dashboard | No injection point found | CSP `default-src 'self'`, no inline script or style, text set through DOM APIs; the e2e suite renders a task named `<img onerror>` |
| Someone reading the disk or browser storage | Nothing to find | Probe with a persistent Chromium profile: the session id and launch code appear in no profile file (UTF-8 or UTF-16), `document.cookie` does not show the cookie, a reused link sets none. The old `?token=` was found in the profile's session storage |
| A local server on another 127.0.0.1 port the user visits | Receives the cookie (cookies are not port-scoped) | Residual risk. Such a process already runs as the user and can run the CLI itself; the page offers nothing the CLI does not |

Decisions:

- On the page: review, run, resume and cancel. Each runs the same CLI command with an argv list,
  is limited to the states where the CLI allows it, and a cancel or a review needs a written reason.
- Terminal only: `aok approve` for high-risk tasks (it requires an interactive terminal,
  which a browser request cannot prove), `reassign`, logins and every account command (they touch
  credentials).
- The patch is not served; the review form points to `aok result <id>`.
- `--read-only` keeps the original view-only dashboard for anyone who prefers it.

### Lost-provider-session recovery

The task action drawer offers an unchecked **Start a fresh provider session** option on Resume for eligible tasks. The action sends the exact boolean to the local `/actions` endpoint, which invokes the CLI `--fresh-session` flag; no new task, approval, or reset of the attempt budget. A recognized stale provider session is shown as `SESSION_LOST` and the next command includes `--fresh-session`. UNKNOWN/COMMITTED external effects remain held. The technical section distinguishes snapshot-only scope evidence and the linked-worktree/exclusive-writer policy; same-file overwritten concurrent edits cannot be attributed by snapshots.
