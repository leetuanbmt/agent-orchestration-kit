# CLI/TUI operator UX audit and local evidence

## Actual task / method

User requested comprehensive Web, CLI/TUI and Desktop improvements and explicitly said earlier
CLI/TUI was difficult and unreliable. This lane owns the terminal surface. Actual instructions:
zero-trust inspect runtime before edits, implement discoverability, keyboard, narrow terminal,
error/recovery and evidence workflow while preserving task state, human approval and JSON;
run a real PTY with a disposable fixture, independent evidence tests and fresh screenshots.
No hosted CI or real provider authentication was requested for this lane.

## Baseline and findings

Baseline is the preceding stacked candidate, not main. Before changing terminal code:
`QA_E2E=1 .venv/bin/python -m pytest -q --basetemp=/tmp/aok-tui-baseline tests/qa/test_e2e_tui_pty.py`:
**2 passed** (real terminal run→patch and configuration journey).
The runtime was already functional for those paths; this is not evidence of full usability.

Fresh rendering at 80×24 and 160×45 on the same isolated fixture showed:
- Terminal footer actions clipped at 80 columns; F1/F2/F3 were the only navigation affordance.
- Empty Needs you table consumed space; selected row's action was hidden in the menu.
- No persistent success/stale indication after a task/account discovery error notification.
- Unbounded selection of all attention rows on every poll, despite a bounded task history.
- TTY status/result used raw JSON rather than a readable next action and verification evidence.
- No project/worktree catalog or provider onboarding view in the terminal.
- State-only resume and REVIEW buttons did not reflect unresolved external effects and active reviewer status.
- Human-only operations must not be bypassed to make the UI convenient.

## Implementation

See [terminal design](../../design/operator-workspace/terminal.md). One state owner; no additional
runtime dependency, broker, thread pool or process ownership model. CLI human views preserve
raw data with `--json` and piped output. A provider detected on disk is not treated as verified
authentication. Project navigation is deliberately read-only in this dashboard: opening another
project in a new terminal does not reassign ownership of running tasks.

## Evidence and reproduction

- [Before 80 columns](tui-before-compact.svg), [After 80 columns](tui-after-compact.svg)
- [Before 160 columns](tui-before-wide.svg), [After 160 columns](tui-after-wide.svg)
- Current README screenshots from real disposable AOK fixture: [wide](../../images/dashboard.svg),
  [compact](../../images/dashboard-compact.svg), [evidence](../../images/dashboard-evidence.svg),
  [projects](../../images/dashboard-projects.svg), [providers](../../images/dashboard-providers.svg),
  [CLI status](../../images/cli-status.svg), [CLI result](../../images/cli-result.svg).

Before/after pair: actual Textual screen rendering, same three READY objectives, terminal
size and HOME isolation; visual capture helper in `tui-capture-fixture.py`. The terminal
rendering pair uses the host's NO_COLOR mode consistently; README captures use the color-capable
fixture from `scripts/screenshots.py`.

`python scripts/screenshots.py <output-dir>` uses actual isolated AOK commands and its real demo
task state. It writes fresh SVGs, not fabricated product responses; CLI screenshots render the
same output as the CLI's human view, from actual machine JSON. The new real PTY test additionally
checks that human output differs from piped JSON and that the operator dialogs leave task history
unchanged.

This host does not provide an available nested Landlock backend. Only disposable test fixtures
that need a verified task explicitly select unconfined verification when no backend exists.
No project defaults or sandbox trust boundaries are weakened. Native provider login/inference,
remote desktop/web operation and production security are not verified by these screenshots.

## OSS source comparison (reviewed 2027-01-01, before finalizing)

Read the upstream source and licenses at exact Git commits using the GitHub connector and
cross-checked official public docs. No external code copied or dependencies imported.

| Reference | Observed design | AOK decision |
|---|---|---|
| [Lazygit keybindings implementation](https://github.com/jesseduffield/lazygit/blob/2a736d528042221b74f27ffd9530989a245bbb1f/pkg/gui/keybindings.go), [operator keybindings](https://github.com/jesseduffield/lazygit/blob/2a736d528042221b74f27ffd9530989a245bbb1f/docs/keybindings/Keybindings_en.md), [MIT license](https://github.com/jesseduffield/lazygit/blob/2a736d528042221b74f27ffd9530989a245bbb1f/LICENSE) | Work focuses on selected panes and context-specific commands; popup and filter-mode guards prevent shortcuts firing in another context. | Keep native Textual/Rich instead of adopting gocui. Preserve existing keymap, add always-visible navigation and context actions, block global workspace navigation/actions inside a modal. Do not silently switch worktree while this dashboard owns runs. |
| [GitHub CLI PR status implementation](https://github.com/cli/cli/blob/fea3a83c6647560cbab9245ac8c3056a7c78e646/pkg/cmd/pr/status/status.go), [command development conventions](https://github.com/cli/cli/blob/fea3a83c6647560cbab9245ac8c3056a7c78e646/docs/command-development.md), [MIT license](https://github.com/cli/cli/blob/fea3a83c6647560cbab9245ac8c3056a7c78e646/LICENSE) | Structured exporter and interactive attention summary are separate; script-facing fields/exit behavior remain stable across human formatting. | Rich status/result for actual terminal; no change to machine contract. Short explicit next steps, bounded list evidence and no fake PASS. No external CLI runtime required. |

Additional [GitHub CLI terminal-output safety reference](https://cli.github.com/manual/gh_repo_read-file)
prompted a direct local negative probe: Rich Text retains raw ESC/OSC from plain values. AOK now
replaces control characters in human display data, preserving the raw original JSON separately.
The local negative test includes an ESC/OSC-shaped objective and checks that rendered output does
not contain the escape byte. This is terminal display hygiene, not a guarantee about external
terminal emulators or the integrity of untrusted source content.

## Actual test results and detected regressions

- Initial baseline: 2/2 real PTY journeys passed.
- The first redesigned fixture run exposed a filtered-attention count/title mismatch, corrected
  without losing the actual total in the summary. Twenty-five existing TUI tests passed.
- After persistent navigation was added, two old PTY tests sent keys on the initial word "Tasks"
  before the real task row had loaded. The test waits for the contextual Run action instead.
  A new resize refresh also exposed an actual startup crash before DataTable columns were
  initialized, corrected with an explicit mount-complete guard. Assertions for run, patch,
  settings, state and process exit remain.
- Final actual PTY: **3/3 PASS** (38.72 s), including the new keyboard F4/F5 read-only journeys,
  actual human result output, unchanged JSON and task state.
- Final terminal/CLI integration suite: **41/41 PASS** (114.50 s):
  `tests/integration/test_tui.py test_tui_real_journeys.py test_tui_settings.py
  test_operator_workspace_tui.py test_cli_views.py` (all under tests/integration/).
- Subsequent visual QC observed compact objectives incorrectly truncated to 8 characters after a
  wide Accounts → narrow Tasks switch. Fixed width provenance from last Resize event, with a
  separate actual Pilot regression **1/1 PASS** (5.32 s), requiring >40 readable characters.
- Existing CLI view fixture originally failed because the restricted host lacks confinement;
  only the test fixture that needs an example REVIEW state now explicitly uses
  verify_sandbox=none if the backend is unavailable, as the pre-existing TUI fixtures do.
  The same runtime security defaults and platform CI gates are retained.
- The newest real provider/network or native IDE behavior has not been run. No hosted CI from
  this terminal lane. No production-ready claim.
