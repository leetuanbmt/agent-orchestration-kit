# Terminal operator workspace

## Design decisions

The terminal is the primary human execution and approval surface, not a second orchestration
engine. The workspace observes the same project/worktree, task store, task state machine and
human authority as the existing CLI. No new dependencies or secondary state store are needed. Wide terminals favor the task list (4:3:2 list/evidence/accounts); flat section headers, active focus and selected rows replace decorative framed panes. CLI human tables use aligned columns and one header separator; JSON is unchanged.

| User intent | Terminal behavior |
|---|---|
| Orient and triage | Project identity, total tasks, attention, active and done counts; current pane and visible next action |
| Inspect | 2 (or F2) opens evidence: objective, criteria, dependencies, attempts, verification status, scope violations and recorded review |
| Work | Enter opens only currently applicable actions; human approval remains an explicit confirmation |
| Recover | Failed/stale refresh is visible even after notifications disappear; re-run with r. Unresolved external effects hold resume; inspect and use human reconcile-effect |
| Navigate | 1 Tasks, 2 Evidence, 3 Accounts, 4 registered Projects (read-only; open another terminal), 5 provider setup; F1–F5 remain optional |
| Configure | s opens the unified owner-reviewed `.aok/settings.yaml`; official provider commands remain explicit human terminal actions |
| Onboard | Bare `aok` in a fresh Git project presents a flat guided menu: inspect or learn without writes, choose the provider/account source, review and explicitly apply or cancel |
| Small terminal | Single active pane below 112 columns, bounded objective text, empty states instead of empty panels; resizing/1 (F1) retains the selected task when still present |
| Automation | `aok status/result --json` and piped output retain the prior structured contract; the human TTY presents evidence and next action |

An empty or filtered table may emit `row_key=None`; ignore that queued event without redirecting a valid selection. Search may reach zero rows, then restore results without crashing. Numeric keys remain literal input while typing, and settings modal shortcuts retain their meaning.

The workspace does not automatically sign in, install providers, initialize a project without explicit Apply, edit credentials, or reconcile external effects. Native Windows is an execution observer; existing
project setup uses the same configuration contract; installed Windows behavior remains unverified. Cached account evidence is marked stale and
account actions are held if refresh fails. Account discovery uses the existing worker, no
parallel repeated login probes or new network requests; provider discovery is local and is
not authentication or proof of inference.

The attention list uses the same exception priority as the Web Inbox: explicit human approval,
stopped runner, blocked, failed, paused, review and rework. Automatic approval is not a human
decision. Running/Verifying rows with no observed live runner are shown as STOPPED, without
changing the underlying persisted task or offering an unsupported resume transition. Active
counts are based on observed live execution. Older attention windows are shown as a lower
bound (≥) rather than an exact number. No recovery or cancellation runs automatically from the
display itself. The terminal shows at most 200 recent task rows and 200 attention rows, preserving exact-ID lookup
for earlier tasks. Use `aok list --state STATE --limit N` or an exact task ID for older history.
No status is presented as a proof of correct behavior; the independent recorded checks and
review are separate. For a complete evidence payload (patch, all attempts, commands and hashes),
use `aok result ID --json`. A REVIEW with a running reviewer does not advertise competing review.

## Current runtime evidence

[Fresh Textual and CLI captures](../../artifacts/documentation-backfill/README.md) use the actual
earlier candidate and disposable scripted fixtures; those screenshots show the earlier F-key labels. Number keys 1–5 are the default navigation on all keyboards. F1/F2/F3 remain optional and preserve task identity across resizing;
recorded account routing is not live provider authentication. No owner visual approval is inferred.

[Corrected compact TUI capture and regression receipt](../../artifacts/tui-empty-navigation/README.md).

[Guided setup captures, before/after scenarios and PTY receipts](../../artifacts/onboarding-unified-settings/README.md).
