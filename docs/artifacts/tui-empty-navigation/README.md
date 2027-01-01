# TUI incident: empty row and portable navigation (2027-01-02)

## Evidence and root cause

The owner observed `AttributeError: 'NoneType' object has no attribute 'value'` at `BridgeApp.task_highlighted` after installing the previously verified product snapshot. Textual 8.2.8 can emit RowHighlighted with cursor_row=-1 and row_key=None for an empty table. The previous tests did not assert that exact queued message in a focused empty table. The installed CLI preflight also did not execute an interactive empty workspace. The earlier hosted 11/11 result is valid for its checks only, not proof that this user journey passed.

The fix ignores null highlight/selection events, preserves a valid selection across queued updates, and provides ordinary 1–5 navigation as primary shortcuts with F1–F5 retained. Search input and Settings modal keep their existing meanings. No workflow, authorization or provider execution logic is weakened.

## Verification (macOS ARM64, Python 3.12.11, installed Textual 8.2.8)

All work executed within a disposable QC checkout and isolated fixture homes. No live provider calls or hosted CI. Initial fixture source blob (extra trailing newline): `524e3f0aca9d5b7aa72d9ce236f05e576b604554`. After synchronizing byte-exact published source and tests, published `bridge/tui.py` blob `4ff56af503523808fba0292e9a41fdb08d594c15` was reverified.

| Check | Observed result |
|---|---|
| Baseline new Pilot regressions | RED: 2 failed in 4.90 s (NoneType and missing 2 key) |
| Corrected new Pilot regressions | GREEN: 2 passed in 8.65 s |
| Actual CLI PTY baseline | RED: ordinary 2 did not display Evidence |
| Corrected actual CLI PTY empty project, 1–5, numeric search, quit | GREEN: 1 passed in 4.15 s; two intermediate driver waits corrected using actual terminal paint evidence |
| Related TUI integration and PTY suite | 42 passed in 107.79 s; one outdated F-key label assertion failed. Updated assertion then passed in targeted run. Do not claim 43 in one invocation. |
| Updated navigation assertion and verification-map suite | 23 passed in 22.43 s on isolated Git root |
| Exact published source gate | 5 passed in 13.48 s, no skips, via `scripts/verify_project_checks.py`: both new Pilot cases, updated navigation label, actual empty-project PTY and repository verification-map resolution. |

See [current verification map](../../verification/terminal-workspace.json) for commands. [Actual compact terminal capture](tui-compact.svg) from Textual Pilot of the corrected source, synthetic fixture only; not the user's workspace. SHA-256 `ae1d00d268ce62f684af4fa23d51ae0b18d59304601ee0e29fd1ce53c4c19a48`.

## Remaining gates

New-project initialization currently uses a bare terminal prompt, and routing/account configuration still spans multiple YAML files. The owner requested guided TUI onboarding and unified settings. Those are separate work, not claimed by this hotfix. No production-ready verdict.
