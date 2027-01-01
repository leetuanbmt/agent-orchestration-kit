# AOK project settings and IDE coexistence

## Baseline and problem

Baseline develop `469ba0f00cb040e58226f8536c62e64a05839d02` (PR #91). An actual disposable
`aok init` on a repo with an existing AGENTS.md produced CLAUDE.md without importing
it. Per the current Claude Code instructions discovery contract, that can shadow the
original project rules. All three host exports had the same canonical skill SHA but
no host rule files; Codex and Antigravity share .agents/skills. Actual scope validation
accepted nine harness/host-control paths, including AGENTS.md, CLAUDE.md, .codex/config.toml,
and .agents/mcp_config.json. Runtime rules also lagged external-effect reconciliation and
stacked-branch policy. Native IDE coexistence was not verified.

## BA and Design Engineer review

User objective: predictable installation and operation with one clear project-owned namespace,
not extra host-specific source-of-truth or duplicated settings.

| Acceptance ID | Journey and required observable behavior |
|---|---|
| A01 | Fresh project: one .aok/settings.yaml, chosen host artifacts only, distinguish host integration from executor provider/account, no automatic login or native readiness claim. |
| A02 | Existing repository: preserve user instructions, unrelated MCP settings and skills; report conflict with exact path; staged repair never overwrites. |
| A03 | Migration: preview explicit actions, preserve effective runtime/role/account configuration, private backup, remove only known legacy active files, refuse ambiguous mixed state; no task history loss. |
| A04 | Team/clone: track owner policy and host intent, ignore local account references/routes/logs, no shared credentials, confirm the chosen executor/provider. |
| A05 | Worktree: root-bound MCP and independent AOK state; no parallel writer on one worktree; external IDE writes not covered by AOK lock. |
| A06 | Handoff/evidence: preserve task IDs/result/approved source, explicit human export of logs only; no raw-state duplication or credential exposure. |
| A07 | Upgrade/uninstall: retain project-owned settings and user edits by default, migrate old namespace explicitly, never delete unrelated files. |

Design sequence: Project → IDE integration → Provider → Health → Dogfood. Differentiate
legacy migration, invalid/conflicting config, missing adapter, workspace checked, and actual
native verification. Setup and settings views should show relevant paths, exact blocker,
and next valid command. Avoid a wizard or expanded privileges; larger Web/TUI navigation
and visual redesign are separate work with actual user-path screenshot evidence.

## Chosen architecture

- `.aok/settings.yaml`: versioned owner-managed runtime + integration intent. No parallel active JSON.
- `.aok/accounts.yaml` and `.aok/orchestrator.yaml`: ignored local identity references and routing;
  not copies of runtime policy. `.aok/.gitignore` shares only settings and the ignore rule.
- `.aok/logs/`: explicit local export, not the authoritative live store. Raw attempt logs,
  SQLite task state, account credentials, machine-wide quota/registry and recovery remain
  in the pre-existing private machine storage. A branding-only change must not reset history.
- Legacy .ai configuration is a migration input only; explicit owner apply with private backup,
  no silent override or broad deletion. Config drift is included in the runtime evidence gate.
- Canonical skill + thin host adapter; protect control files and user-owned rules; one writer
  per AOK-managed worktree. Direct external IDE edits remain outside AOK's enforcement boundary.

## Native platform boundary

Static packaging, CLI/schema, workspace conflict checks and deterministic fixture tests do not
establish that Claude, Codex or Antigravity IDE extensions have actually discovered these files,
loaded the right instruction chain, interoperated with host plugins, or performed authenticated
inference. Test existing project + clean project, three host versions, stale/duplicate skills,
unrelated settings, conflicting root, upgrade/uninstall, concurrent edit, exact product checks
and human approvals on real authorized hosts before native rollout. No Production Ready claim.

## Local verification on the remediation working candidate

- 84/84 configuration, migration, edit, reload and account-owner regression tests.
  Actual CLI PTY migration: legacy JSON → canonical YAML, backup retained, legacy active
  file removed, configuration edit previews and applies correctly. Customized embedded
  legacy routing refuses before writes when a safe owner-reviewed conversion is needed.
- 46/46 focused installer/package tests; canonical settings survive default uninstall.
- 28/28 integration preflight/export tests; exact AOK self-host portable Claude config
  accepted as present/unverified, unrelated or wrongly bound config refused. Missing
  executor profile and selected-but-not-installed workspace adapters get actionable warnings.
- 52/52 focused immutable control-path/scope tests; nested paths, staged protected bytes,
  alias risk and stale approvals tested. Direct IDE mutation outside AOK remains out of scope.
- 7/7 project log export tests, including actual human CLI PTY, active/review hold, Git
  ignore/spoof negative control and private bounded snapshot.
- 11/11 TUI and rendering checks, actual PTY 80×24, disposable 120×30
  [actual TUI capture](../images/tui-project-settings.svg).
- 100 selected unit checks passed (7 native-only skips); 7 selected QA fixture cases
  passed. Broad local tests had unavailable native confinement failures; do not mark
  native safety verified. Hosted CI remains a separate gate.
- Prior actual synthetic product labs using canonical .aok/settings.yaml: Python 6/6,
  Node 9/9 expected fixture outcomes, with original independent product assertions.
  Go hosted native race/fixture rerun pending. All pilot CI must pin the exact published
  candidate. Real authenticated model/IDE capability remains unverified.

The counts are focused, partly overlapping selections, not a single additive full-suite
pass count. No live model authentication, production action or external service effect used.

## Hosted first-pass findings and correction

The first hosted candidate revision passed all three product fixture jobs and both native
package smoke jobs. Two product CI failures were actionable:
- Windows installed-wheel smoke requested Generic export while fresh settings explicitly
  selected only Claude workspace. The corrected fixture verifies rejection first, then
  enables Generic through owner settings and checks actual export and owner-settings preservation.
- Linux corrupt Git index test raised prelaunch EvidenceError after added scope inventory,
  instead of safely pausing. The runtime now keeps static scope refusal before dispatch and
  rechecks Git/alias evidence inside the runner's fail-closed window. Invalid evidence
  durably pauses without launching a provider or consuming an attempt budget.
  The original failing test and expanded scope/evidence selection passed (56/56).

The corrected candidate still requires exact-head hosted CI and pilot reruns.
