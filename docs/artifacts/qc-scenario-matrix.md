# QC Lead / QA Architect — stacked release scenario matrix

## Scope and evidence rules

Initial platform baseline: PR #84 commit `ff85ec678fdb35b15b4b7a611a2bd9cab0b8f7cf`, tree `ad7467797d0ee2c13180a4d8ad8970295634c306`. The TUI candidate is stacked on corrected PR #84 head `25d9d977f4e5a578f8d8a4949997dd25b697ee83`; inherited #82 model-agnostic and #83 UI changes are in scope. Final hosted CI must identify its exact head. Fixture provider is **not a live model**. Real Git repositories, SQLite, provider subprocesses, MCP stdio, CLI, OS process termination, HTTP, browser, assertions and wheel package may be genuine while the AI response is scripted.

Result meanings:
- **VERIFIED-FIXTURE**: scenario observed on Linux exact candidate with deterministic provider or test fixture.
- **VERIFIED-PACKAGE**: built non-editable wheel and used it outside the source checkout.
- **PENDING-CURRENT-RUN**: existing regression scenario found; prior evidence or static coverage is not a claim it passed on this candidate. Replace with actual exact-tree run results.
- **BLOCKED**: actual required environment/credentials/security backend absent; do not infer PASS from simulation or configuration.
- A policy denial is a successful *negative assertion* only if explicitly tested; it does not qualify the denied execution as supported.

The discriminating gaps were cross-process SDK/MCP/CLI hand-off and live-run cancellation. New QA tests use the installed wheel, not a direct service mock (see two scenarios at the end). Existing cases below should be reused rather than rewritten. The historical generated `docs/qa/e2e-test-cases.md` is an inventory, NOT current results.

| ID | Risk / realistic user scenario | Expected observable evidence | Existing test / required execution | Status |
|---|---|---|---|---|
| B01 | Engineer creates a task, implements a specific code change, then reviews; exact test in actual Git tree | READY→REVIEW→DONE, one attempt, actual file and patch/check/record | QA-E2E-001, -061; `test_master_contract.py` | PENDING-CURRENT-RUN |
| B02 | Reviewer rejects change, sends actionable notes, resumes | REWORK then same session and notes; failed check cannot be approved; bounded attempts; terminal BLOCKED rejects retries | QA-E2E-002,-003,-006,-010 | PENDING-CURRENT-RUN |
| B03 | Brownfield dependencies / planned workflow and continuation after review | Second stays BACKLOG until first DONE; planner invalid plan creates no partial work; workflow WAITING until reviewed | QA-E2E-005,-090,-091,-092 | PENDING-CURRENT-RUN |
| B04 | Duplicate submission/retry, changed business criteria | Same spec deduped; changed criterion distinct identity; sources/acceptance criterion traceable | QA-E2E-004; `test_master_contract.py::test_business_sources_and_criterion_mapping` | PENDING-CURRENT-RUN |
| B05 | Agent claims PASS but no checks or zero tests, edits inputs after check, changes approval HEAD | Rejected or REWORK; check evidence bound to exact tested snapshot; no DONE | `test_master_contract.py`, `test_approval_binding.py`, `test_fail_closed_evidence.py`, `test_evidence_window.py` | PENDING-CURRENT-RUN |
| B06 | Escalate sensitive migration or high-risk work | APPROVED, human still required; non-interactive approve denied; file/HEAD drift invalidates approval | QA-E2E-007,-008,-062; `test_approval_binding.py` | PENDING-CURRENT-RUN |
| D01 | Vietnamese objective, min/max thresholds, unknown task, bad/missing JSON, shell separators | Correct validation, no partial task, no traceback, Unicode round trip | QA-E2E-030,-031,-032,-033,-035 | PENDING-CURRENT-RUN |
| D02 | Repo path with spaces, # and literal %20; unicode/case alias | Correct existing DB, no stray DB; protected aliases denied | `test_runtime_capability.py::test_sqlite_uris_escape_literal_path_characters`, `test_restrictive_paths_match_case_and_unicode_aliases`; wheel smoke actual project | VERIFIED-PACKAGE (path); native filesystem aliases BLOCKED |
| D03 | Symlink escapes root, ignored/untracked paths, Git config/hook tamper and agent commit | Scope errors / BLOCKED, no execution of tampered Git hook, no hidden protected blob persisted | QA-E2E-027,-028; `test_symlink_scope.py`, `test_ignored_files.py`, `test_git_config_tamper.py`, `test_protected_tamper.py`, `test_snapshot_objects.py` | PENDING-CURRENT-RUN |
| D04 | Worktrees / projects share host but not source or task state | Separate project IDs/results; read views no unintended recovery | QA-E2E-055; `test_state_location.py`, `test_readonly_cli.py` | PENDING-CURRENT-RUN |
| S01 | Provider secret env vars/log output and private local storage | No synthetic tokens in output/DB; sanitized verification env; 0700/0600 Linux state | QA-E2E-045,-080,-081,-082; `test_secret_hygiene.py` | PENDING-CURRENT-RUN |
| S02 | Provider request sandboxing / recursion / human-only APIs | Correct CLI flags and permission allow/deny patterns, no agent recursion; no automatic human approval | QA-E2E-064,-083,-084,-085,-087 | PENDING-CURRENT-RUN (actual vendor enforcement BLOCKED) |
| S03 | Verification attempts write outside root or network; huge/no-test output | Fails closed; oversized check cannot PASS; sandbox probe must succeed before use | QA-E2E-086; `test_verify_sandbox.py`; `test_runtime_capability.py` | BLOCKED for default native verification in current host; fixture regression only |
| S04 | Browser without launch cookie, foreign Host/Origin, unsafe route/action, injection string | 401/421/403/405 as applicable; data rendered as text; no arbitrary terminal/process action exposed | QA-E2E-070,-073,-100; `test_webactions.py`, `test_webui.py` | PENDING-CURRENT-RUN; wheel observer API VERIFIED-PACKAGE |
| S05 | Native Windows observer policy, SDK observer, no mutating agent operation | list/status available, execute/create/review/cancel/plan/recover refused; no provider marked available | `test_runtime_capability.py`, `test_sdk.py`, platform smoke on Windows | BLOCKED actual Windows; Linux simulation not native proof |
| C01 | Two terminals start same task simultaneously | One winning runner, one rejection, exactly one attempt | QA-E2E-050 | PENDING-CURRENT-RUN |
| C02 | Two worktrees share one account; pinned vs unpinned routing | Account and single-writer limits held, other free account routed | QA-E2E-051; `test_accounts_concurrency.py`, `test_slot_wait.py`, `test_shared_accounts.py` | PENDING-CURRENT-RUN |
| C03 | 20 simultaneous creates and growing history | Unique task IDs, no DB-locked crash; limit/filter respected; old active task still recovered | QA-E2E-052,-034; `test_runtime_capability.py::test_recovery_finds_old_active_task_beyond_history_limit` | PENDING-CURRENT-RUN |
| C04 | Account usage/budget/quota and fallback | Correct quota marker; available account selected only when policy permits; unknown usage not silently zero; no secret mixing | QA-E2E-020,-040..046; `test_quota_routing.py`, `test_quota_reporting.py` | PENDING-CURRENT-RUN; actual billed cost BLOCKED |
| F01 | Provider expired login, rate limit, missing binary | PAUSED or explicit refusal, actionable recovery, attempt budget preserved where appropriate | QA-E2E-020,-021,-026 | PENDING-CURRENT-RUN; live provider login BLOCKED |
| F02 | Transient network drop, malformed response, model crash | One bounded retry, no false success, accurate failure state, resume only after safe recovery | QA-E2E-022,-023,-025 | PENDING-CURRENT-RUN; live provider network behavior BLOCKED |
| R01 | Agent hangs incl. child, timeout, stop during verification | Parent and child killed, runner final state, account/writer released; no pass on cancellation | QA-E2E-009,-024,-054 | PENDING-CURRENT-RUN |
| R02 | SIGKILL runner, MCP client disconnect, interrupted scope changes | Read-only observes without recovery; mutator parks and kills orphan; resume same session or BLOCKED when tampered | QA-E2E-053,-093; `test_recover_verification.py`, `test_interrupted_scope.py`, `test_recovery_details.py` | PENDING-CURRENT-RUN |
| R03 | Disk/history cleanup and migration; old active beyond latest 10k | Preview not destructive, applies only explicitly; active runner protected; old active not silently skipped | QA-E2E-094; `test_storage_gc.py`, `test_storage_migrate.py`, `test_runtime_capability.py` | PENDING-CURRENT-RUN |
| I01 | Fresh wheel, init, old→new wheel update, repeat init, preserve owner content, uninstall | Actual external checkout CLI, repeat init says up to date, owner bytes preserved, managed files removed | `scripts/platform_smoke.py`, evidence platform-wheel-final-linux.json | VERIFIED-PACKAGE Linux only |
| I02 | Install interrupted partway, manifest write failure, user edits before recovery | Atomic replacement, old manifest remains, backup private, abrupt process crash recovered, independent edit not overwritten | `test_platform_installer.py` (5 scenarios) | PENDING-CURRENT-RUN; prior verified Linux implementation |
| I03 | Provider workspace/plugin exports with project pin and payload digest | Manifest parses, checksums, no overwrite/symlink output; no raw secrets or global config | `test_integration_exports.py`, `scripts/platform_smoke.py` | VERIFIED-PACKAGE generic export; vendor plugin loading BLOCKED |
| X01 | MCP + CLI coexist; SDK client owns one loop, observer cannot mutate, context exit parks | Single state, no dead owner recovered while live, SDK limitations; MCP tools exactly documented | QA-E2E-060..064; `test_sdk.py`; installed observer smoke | VERIFIED-PACKAGE observation; mixed workflow below |
| W01 | Real browser load, detail drawer, bilingual search, mobile, offline/reconnect, keyboard and visual usability | Real Chromium, no JS errors, accessibility and responsive behavior, live state reflected | QA-E2E-073,-098,-099,-100; actual package browser observer smoke | VERIFIED-PACKAGE observer; current full UI run pending |
| W02 | 300 tasks, many projects, workflow and log pagination, busy port | Responsive API/list, isolated task data, useful error state | QA-E2E-071,-072,-074,-075,-096,-097 | PENDING-CURRENT-RUN |
| T01 | Interactive terminal dashboard, resize, keyboard, task/account actions, no TTY | Real terminal usable, compact layout, no false human confirmation, piped CLI remains readable | QA-E2E-095; `test_tui.py`, `test_tui_real_journeys.py`, `test_e2e_tui_pty.py` | VERIFIED-FIXTURE / PACKAGE (Linux; native terminal platforms pending) |
| P01 | macOS installer/upgrade/runtime/recovery + native provider auth, actual sandbox | Installed wheel, real process identity and containment, independent logs | Native CI and real operator E2E | BLOCKED until actual results |
| P02 | Native Windows observer setup/update/recovery (installer only) + real NTFS aliases/ACL | Actual PowerShell/terminal/Edge or Chromium observer, no agent execution, preserve owner config | Actual Windows runner platform smoke, manual ACL/reparse checks | BLOCKED until actual results |
| P03 | WSL2 installed distro executes local Git and providers, Windows user crosses filesystem boundary | Linux wheel inside distro, process-group recovery and auth, no direct native writer | Real WSL2 environment required | BLOCKED |
| P04 | Browser on remote device/cloud | No unrestricted native FS/terminal/Git/provider, remote auth/TLS not currently implemented | Hosted deployment explicitly unsupported; local host browser observed | BLOCKED for hosted remote execution |
| P05 | Real providers (Codex/Claude/AGY/OpenCode), real user projects, two-model pilot | Actual CLI discovery/auth, tasks and independent test evidence; compare tokens/cost/success on same snapshot; unknown usage not zero | Separate authorized pilots, provider model telemetry | BLOCKED |

### New mixed-surface scenarios

1. MCP creates high-risk task and an independent installed SDK process executes it. CLI duplicate writer rejected, MCP observes running state and exact patch/check, MCP review remains APPROVED, SDK observer sees it but cannot cancel, noninteractive CLI cannot human-approve; worktree file independently verified.
2. CLI creates task, separate SDK process starts a hanging provider with child, MCP starts while owner is live and observes RUNNING (no recovery), cancels, SDK reports CANCELLED and both OS processes gone; MCP starts a second task without restarting to prove released writer/account; count starts via actual provider counter, not atexit log.

These explicitly set verify_sandbox=none only in synthetic, throwaway fixtures to isolate state/ownership behavior on a restricted Linux runner. This is **not** evidence of default sandbox security or real provider execution.

### QC release gate

Production-ready status remains BLOCKED unless all required platform, authenticated provider, default sandbox, recovery and performance evidence is available for this exact tree. Existing prior-run PASS, mere code inspection, mocks, export files and generated docs are insufficient. A Linux host may independently pass packaging/observation while execution remains blocked by default verification. Maintain traceable test results with exact tree, environment class, scenario and observed outcome; no secret values or repository absolute paths belong in committed artifacts.

Observed Linux result: **VERIFIED-PACKAGE / fixture: 2 passed in 13.61s**. Built exact candidate wheel, synchronized locked dev dependencies in a separate environment, installed wheel non-editably. Independent SDK subprocess used Python isolated mode (`-I`), CLI and stdio MCP used the installed entrypoint. First run caught fixture instrumentation mismatch (killed process does not run atexit logger); corrected assertion to read actual startup counter and verified both scenarios.

### TUI candidate evidence (Linux)

- Independent pre-fix reproduction: 8 failures, 4 passes. Correct target identity, availability of valid actions, read-only access to evidence, visible state and resilience are acceptance gates.
- Post-fix regression on corrected platform parent: **20 passed in 29.70s** (Textual Pilot keyboard and pointer at 80×24 and 160×40, real project Git/SQLite state and controlled provider processes).
- Installed-wheel real POSIX PTY plus mixed-surface QA: **3 passed in 19.90s**. TUI launch from CLI, keyboard Run, independently read CLI state and Git file, verified attempt result, open patch, quit; MCP/SDK/CLI high-risk approval and process-tree cancel/recovery. Tests ran in separate pytest temporary roots; an earlier concurrent execution shared the configured basetemp and gave an invalid result. No live provider credential was used.
- TUI review rejects missing explicit decision; resume creates a second verified attempt. Declining quit leaves the run active; confirming quit parks the run. Observer mode retains patch inspection while mutations are denied.

| Finding | Pre-fix behavior | Corrected user-visible behavior |
|---|---|---|
| TUI-01 | Empty search retained an actionable hidden task | No visible row means no task action or stale detail |
| TUI-02 | Account refresh changed selection | Selection preserved by account key |
| TUI-03 | Menu could act on a different refreshed account | Menu action bound to its original row identity |
| TUI-04 | Account discovery exception killed dashboard | Last known data retained; probe failure surfaced |
| TUI-05 | Missing attempt looked like an empty verified diff | Distinguishes absent or truncated evidence |
| TUI-06 | READY/PAUSED users couldn't run/resume from TUI | Explicit Run and Resume available only in correct states |
| TUI-07 | Move appeared in invalid states | Actions follow service state constraints |
| TUI-08 | Observer couldn't inspect existing patch | Read access preserved; execution and mutation denied |

**Release verdict: BLOCKED** pending current hosted full regression and platform evidence, actual WSL2 and authenticated provider/model pilot. This document does not imply that every historical scenario was re-executed or that a fixture provider validates model quality. The existing CI suite and these added tests form the automated check; the final PR must report the measured outcome and remaining gaps.
