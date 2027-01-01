# CLI and MCP reference

[README](../README.md) · [Configuration guide](configuration-guide.md) · [Configuration reference](configuration.md) · CLI and MCP reference

## Operator surfaces

| Entrypoint | Capability |
|---|---|
| `aok [--mode auto\|hybrid\|safe]` | Prompt-first interactive terminal, guided setup when needed |
| `aok tui` | Explicit terminal task dashboard |
| `aok web --open [--port N] [--read-only]` | Local authenticated browser workspace |
| `desktop [--port N] [--read-only] [--engine gtk\|qt]` | Optional native local window; same authorization, requires a supported renderer ([setup](design/desktop.md)) |
| `aok ... --json` | Machine-readable output on supported commands; no renderer dependency |

Native Windows remains observer-only. No Web/Desktop surface can bypass terminal-only approval or provider authentication. Remote multi-tenant Web is not implemented.

### Prompt-first terminal

Type a question or goal at the composer. The bounded PILOT0 candidate answers source-backed read-only inquiries or proposes an exact single-file literal change; unsupported or material prompts are held. `/help`, `/mode`, `/config`, `/tasks`, `/status`, `/resume`, `/stop`, `/diff`, `/evidence`, `/doctor`, `/exit` expose operations as needed. `/diff` shows recorded paths/revisions, not unreviewed raw patches. An owned write needs an explicit project-bound decision; headless or noninteractive input cannot authorize it. Verification success leads to recorded evidence and review, not automatic approval. For the full task dashboard use `aok tui`.

### Explicit task dashboard keys

| Key | Purpose |
|---|---|
| 1 / 2 / 3 (F1 / F2 / F3) | Tasks, recorded evidence, accounts |
| 4 (F4) | Registered project/worktree catalog; read only, open another project in its own terminal |
| 5 (F5) | Trusted local provider discovery and onboarding commands (no authentication attempt) |
| / | Search visible recent tasks by ID, state, objective, account, agent, member or workflow |
| Enter | List actions valid for the selected row; direct shortcuts are shown in context |
| r / s / ? / q | Refresh, project settings, help, quit (owned runs are paused after confirmation) |

Use ordinary number keys on Mac/laptop keyboards; function keys remain optional. While the search input or a modal has focus, its own typing and shortcuts take precedence.
A terminal below 112 columns shows the active pane rather than compressing all columns.
A failed account refresh leaves cached evidence marked stale and holds account actions.
An unresolved external effect never enables Resume; reconcile independently in the human CLI.
See [terminal UX and boundaries](design/operator-workspace/terminal.md).


## MCP tools

The `aok` MCP server (`aok serve`, local stdio in a compatible host)
exposes these tools.

| Tool | Parameters | Description |
|---|---|---|
| `bridge_verification_map` | `action` (list/plan/evidence), optional `feature_id`, `task_id`, `scope_feature`, `module` | Read a selected project feature map or historical command record. Never executes, authorizes or approves. |
| `bridge_artifact_paths` | `types`, optional `feature`, `module`, `task`, `inspect` | Read-only semantic artifact path resolution/bounded inspection; no source approval or write permission |
| `bridge_health` | — | Adapters (path, version), Codex login, active tasks, remaining quota per account |
| `bridge_list_agents` | — | Agents, roles, capabilities, availability, stages, quota fallback |
| `bridge_list_accounts` | — | Accounts, login state, quota snapshot (5h / 7d windows), codex-switch homes and profiles; no credentials |
| `bridge_account_usage` | `account` (optional) | Read-only: per account its state, each configured limit (used, threshold, remaining, reset time, source, status), spend per day / week / month and quota. Limits cannot be changed through MCP |
| `bridge_create_task` | `objective`, `allowed_paths`, `acceptance_criteria`, optional `context`, `scope`, `excluded_paths`, `depends_on`, `verification_commands`, `risk_level` (`low` / `medium` / `high`), `kind`, `business`, `external_effect`, `timeout_s`, `max_attempts`, `sandbox`, `agent`, `account` | Validates and stores a task; identical live specs are deduplicated. `agent` pins an executor agent, `account` the first executor on that account |
| `bridge_execute_task` | `task_id` | Starts the executor agent in the background |
| `bridge_task_status` | `task_id`, `wait_s` | Compact state; `wait_s` (≤ 55) blocks until the task leaves `RUNNING` / `VERIFYING` |
| `bridge_task_result` | `task_id` | Spec, attempts, the agent's final JSON, diff stat and patch, the bridge's checks, reviews |
| `bridge_review_task` | `task_id`, `decision`, `notes` | `approve`, `rework` or `block` by the client; also overrides a failed reviewer agent |
| `bridge_resume_task` | `task_id`, `feedback`, `fresh_session` (optional) | Rework or recover; explicitly set `fresh_session=true` for a lost provider session. Same task, contract, evidence and remaining attempts; declared effects require NOT_APPLIED. |
| `bridge_cancel_task` | `task_id`, `reason` | Kills the run's process group and cancels the task (any state except DONE and CANCELLED) |
| `bridge_list_tasks` | `state`, `limit` (50) | Tasks, newest first |
| `bridge_plan` | `objective`, `context`, optional `external_effect`, `kind`, `source_paths` | Runs the read-only planner and creates a workflow; declared material/read-only kind cannot be downgraded, and one declared external effect must match the caller-supplied key/description exactly; optional source_paths bounds the explicit approved-source catalog |
| `bridge_workflow_status` | `workflow_id`, `wait_s`, optional `brief` | Workflow state and tasks; `brief=true` returns bounded current state, not permission; `wait_s` (≤ 55) blocks while `PLANNING` or `RUNNING` |
| `bridge_run_workflow` | `workflow_id` | Drives a workflow until `DONE`, `INCOMPLETE` or `WAITING` |

## CLI

`aok <command>`. Every command refuses to run inside an agent the bridge started
(`AGENT_BRIDGE_AGENT=1`).

### Setup and configuration

| Command | Description |
|---|---|
| `verification list / plan FEATURE / evidence FEATURE --task-id ID` | [Project verification map](verification/README.md); read-only selection and recorded evidence. |
| `artifacts resolve TYPES... [--feature NAME] [--module NAME] [--task ID] [--json]` | Resolve selected owner-configured artifact directories |
| `artifacts inspect TYPES... [--feature NAME] [--module NAME] [--task ID] [--json]` | Inspect configured and conventional locations without choosing or creating files |
| `doctor` | Project-independent platform capability preflight; no provider login or execution is attempted |
| `integrations list` | Describe AI host export formats, installed binary paths and unverified native-install status |
| `integrations check [--project PATH]` | Read-only workspace preflight for `.aok/settings.yaml`, selected host formats, stale/duplicate skill or conflicting MCP root; no native IDE or global scan |
| `integrations export HOST OUTPUT --project PATH [--format FORMAT]` | Stage canonical skills, agent and MCP config in a new directory; see [integrations](integrations.md) |
| `init [dir] [--force]` | Install the kit into a project (default: current directory) |
| `uninstall [dir] [--purge]` | Remove what `init` added, keeping files you edited; `--purge` also deletes `.aok/` |
| `config-init [example]` | Human only: write an orchestration profile into `.aok/settings.yaml` from a shipped example (refuses an existing profile or legacy sidecars); without an argument, list the examples and the settings template |
| `config-check [--json]` | Validate `.aok/settings.yaml` (or legacy migration inputs); `deprecated` lists settings in an older location; `warnings` lists budgets that fail closed and accounts that still use `token_env` (`ok` stays true) |
| `config-migrate [--apply] [--json]` | Human only: preview migration of known legacy `.ai/` settings, account and orchestration files to `.aok/`; `--apply` backs up originals, writes canonical YAML and removes the legacy active files; refuses ambiguity or effective configuration changes |
| `serve` | MCP stdio server (what `.mcp.json` runs) |

### Monitoring

| Command | Description |
|---|---|
| *(none)* | Prompt-first terminal for the current project; prints help without a terminal |
| `tui` | Explicit task dashboard; needs a terminal |
| `web [--port N] [--open] [--read-only]` | Localhost dashboard; observer hosts and explicit read-only mode prohibit actions. For for every known project and worktree, on `127.0.0.1` (default port 8765; `0` picks a free port) |
| `companion --project PATH --host HOST --cert PEM --key PEM [--bind IPv4] [--port N]` | Private-network, read-only HTTPS dashboard for a paired browser/mobile viewer. Explicit worktree required (repeatable); bind defaults to `127.0.0.1`, port 8766 (`0` picks a free port). Certificate must match `HOST`; one-time pairing; no execution or approval. [Setup and trust boundary](platforms.md#private-https-companion-web-and-native-mobile-client) |
| `health [--json]` | OK / NOT OK, adapters, quota, task counts and what to fix; exits 1 when not OK |
| `agents [--json]` | Roles mapped to agents, then agents with capabilities and availability |
| `usage [account] [--json]` | Per-account limits: used, threshold, remaining, reset time, source (`actual` / `estimated` / `unavailable`) and status; accounts without limits show today's spend. See [Per-account limits](configuration.md#per-account-limits-opt-in) |
| `account-list [--all] [--json]` | Usable accounts and the command to add more; `--all` adds codex-switch / claude-switch profiles, homes not added yet and CLIs without an account |
| `list [--state S] [--limit N] [--json]` | Tasks of this project (default limit 50); tasks that need you are marked `●` with the next command |
| `tasks [--state S] [--limit N] [--json]` | Tasks of every project and worktree on this machine, grouped by project (default 10 per project) |

The monitoring views above, plus `config-check`, `config-migrate`, `config-set`, `config-unset` and
`project-account-add`, `project-agent-add` and `project-agent-remove`, print
a readable view in a terminal, and the same JSON the MCP tools return with `--json` or when the
output is piped. (`config-migrate`, `config-set`, `config-unset`, `project-account-add` and the `project-agent-*` commands still need a terminal to
run.)

`project-account-add`, `project-account-limits`, `project-account-remove`, `project-agent-add`
and `project-agent-remove` require an explicit orchestration profile. Guided setup or `config-init <example>` creates it.

### Tasks and workflows

| Command | Description |
|---|---|
| `prompt "<text>"` | Headless source-backed inquiry or bounded proposal. A write proposal returns `NEEDS_INPUT` without product writes, and preserves the pending decision. Optional `--mode` precedes `prompt`. |
| `answer <question_id>` | Human-only interactive decision; type the exact question ID and choice, defer or cancel. Bound to the project, configuration, mode, scope, source bytes and expiry; stale or foreign questions are refused. Optional `--mode` precedes `answer`. |
| `create <spec.json>` | Create a task from a JSON spec file |
| `business-digest <draft-spec.json>` | Compute the unapproved subject digest for owner-pinned business evidence (read-only) |
| `reconcile-effect <task_id> --outcome <unknown/not_applied/committed> --evidence <reference>` | Human-only CLI attestation for a declared effect; required before any safe resume. COMMITTED stays held for separate verification. |
| `execute <id>` | Run a task |
| `status <id> [--wait S] [--json]` | Task state, operator next action, optional wait; machine JSON unchanged |
| `result <id> [--json]` | Task result with readable verification/review summary in a terminal; full patch, checks and handoff data via JSON |
| `logs <id> [--export]` | List actual attempt log metadata; human-only export of bounded redacted completed logs into ignored `.aok/logs/` (no move of central history) |
| `branch-review --base REF --head REF [--expect-digest SHA256]` | Read-only committed diff evidence; explicit branch base, exact commit IDs, redacted patch, deterministic Git whitespace findings; no agent, checks of business logic, merge or approval. BLOCKED exits 1. |
| `assign-member <id> (--member LABEL \| --clear) --reason TEXT` | Human only, type task ID in an interactive terminal; local responsibility label and audit reason, separate from AI route/account. Not authentication or team RBAC. |
| `review <id> --decision approve\|rework\|block --notes TEXT` | Review a task in `REVIEW` |
| `resume <id> [--feedback TEXT] [--fresh-session]` | Continue a task, or explicitly start a new provider session after `SESSION_LOST`; same contract, evidence and attempt budget. External effects require NOT_APPLIED and a fresh session. |
| `cancel <id> --reason TEXT` | Cancel a task in any state except DONE and CANCELLED (BLOCKED included) |
| `plan "<objective>" [--context TEXT] [--kind KIND] [--business-source PATH ...] [--external-effect DECLARATION.json]` | Run the read-only planner; declared material/read-only kind cannot be downgraded, and operation declaration must match exactly one planned task. Repeated business-source selects exact owner-approved paths; out-of-selection references refuse the plan. |
| `run-workflow <W…>` / `workflow-status <W…> [--brief]` | Drive a workflow / read full or bounded current status (no action authority) |

For FDE and lead workflows see [FDE and engineering leadership](fde-leadership.md).
`kind: bug_investigation`, `kind: review`, `kind: incident` and `kind: release_readiness` request read-only provider assessments; source writes from
any stage are rejected by scope gates. Run build/test outputs and fixes as separate
scoped tasks; `release_readiness` is local evidence, not deployment. Risk cannot be downgraded
by placing material impact only in context/scope/criteria. The explicit branch-review command
never modifies the checkout or invokes a provider and is not a final verdict.

### Accounts

| Command | Description |
|---|---|
| `account-use <name> [--shell]` | Print `export` / function lines for `eval "$(…)"`, or open a subshell, so your own CLI uses that account |
| `account-show <name>` | One account: its listing row (login, quota), the credential reference (never the value), the agents that use it and the roles it is default for. Prints JSON |
| `account-verify <name>` | Check the account's login and credential reference; prints JSON with `ok` and exits 1 when the account cannot run |
| `account-clear <name>` | Clear an account's unavailable mark (run after the user confirms) |

`account-login`, `account-use`, `account-clear`, `account-set-token` and `account-remove` accept
`--provider` when one name is used by several providers.

### Storage

See [State and storage](configuration.md#state-and-storage). Every command previews unless
`--apply` (or `--yes`) is given.

| Command | Description |
|---|---|
| `storage status` | Where this worktree's state lives and the migration plan |
| `storage migrate [--apply]` | Copy legacy git-dir state to `$AGENT_BRIDGE_HOME` |
| `storage relink <old-root> <new-root> [--apply]` | Reattach history after moving a repository (human) |
| `storage rollback <root> [--yes]` | Move a migrated central store aside (human) |
| `storage cleanup-legacy [--apply]` | Back up verified legacy files (human) |
| `storage prune [--apply]` | Remove registry entries for missing folders |
| `storage gc --logs-older-than DAYS [--apply]` | Delete old logs of finished tasks |

### Human-only commands

These need an interactive terminal and a typed confirmation (or the TUI). The
`.claude/settings.json` that `aok init` installs denies them to Claude Code.

| Command | Description |
|---|---|
| `approve <id>` | Close a high-risk or sensitive-path task waiting at `APPROVED` |
| `reassign <id> <agent\|account>` | Move a task to another agent; starts a new session |
| `account-login <name> [--device-auth]` | Fresh login into the account's own home (`codex login`, `claude auth login`, agy sign-in, `opencode auth login`) |
| `account-add <name> --provider openai\|anthropic\|google\|opencode [--home DIR] [--device-auth]` | Create a machine-wide account under `~/.agent-bridge/homes/` (or register `--home`), then log in |
| `account-set-token <name> [--delete]` | Store a setup-token or API key for an account with `credential: file` or `credential: keychain`. `file`: reads the secret from a no-echo prompt, or one line on stdin when it is a pipe, refuses a value without the account's prefix, and writes `~/.agent-bridge/credentials/<name>` atomically with mode `0600` in a `0700` directory. `keychain` (macOS only): `security` prompts for the secret on the terminal. The secret never passes through argv. `--delete` removes the stored secret. Refuses other accounts. Needs a terminal on stdout |
| `account-remove <name>` | Forget a machine-wide account; deletes its home only if `account-add` created it |
| `project-account-add <name> (--provider P \| --login L) [--home DIR] [--credential file\|keychain \| --token-env VAR] [--credential-kind oauth_token\|api_key] [--agent NAME] [--model M] [--executor] [--json]` | Declare an account under `orchestration.accounts` using a machine registry login; prints the agent line to add under `orchestration.agents`. `--credential file` (any OS, the one for Linux), `--credential keychain` (macOS) and `--token-env` (any OS; `config-check` warns about it) are alternatives; `--credential-kind` says whether that secret is a `claude setup-token` token (default) or a Console API key. Needs an orchestration profile |
| `project-account-limits <name> [--five-hour-pct N] [--weekly-pct N] [--clear]` | Set or clear an account's window limits under `orchestration.accounts` |
| `project-agent-add <agent> (--account A \| --adapter client) [--model M] [--allow-bash] [--role R] [--default] [--apply] [--json]` | Add an agent under `orchestration.agents` (adapter from the account's provider) and, with `--role`, to that role (`--default` makes it first). Previews unless `--apply`, which backs the file up to `.aok/backup-<stamp>/`; comments are not kept |
| `project-agent-remove <agent> [--apply] [--json]` | Remove an agent and its role entries; refuses a role it would empty; lists unfinished tasks pinned to it. Same preview and backup |
| `project-account-remove <name>` | Remove a project-owned account reference and its Keychain token or credential file; keeps the home. Refuses while an agent uses it, naming the agents and `project-agent-remove` |
| `config-set <key> <value> [--apply] [--json]` | Set one setting in the owner file that owns it, after validating the whole configuration. Previews unless `--apply`, which backs the file up to `.aok/backup-<stamp>/` and writes it atomically |
| `config-unset <key> [--apply] [--json]` | Remove one setting the same way (it falls back to its default) |

 `config-set` and `config-unset` take a dotted key. For v2, `accounts`, `agents`, `roles`,
`routing`, `workflow` and `security` address the orchestration section of
`.aok/settings.yaml`; `runtime`, `integrations`, and `artifacts` address their own sections.
The value is parsed as YAML, so `5`,
`true`, `null`, `[a, b]`, `{five_hour_pct: 80}` and plain text all work. Examples:

```bash
aok config-set roles.executor.default codex-b --apply
aok config-set roles.executor.agents "[codex-a, codex-b]" --apply
aok config-set agents.codex-a.model gpt-5 --apply
aok config-set accounts.cx.limits.weekly_pct 90 --apply
aok config-set accounts.cx.max_concurrency 2 --apply
aok config-set routing.quota_fallback.enabled true --apply
aok config-set workflow.max_rework 1 --apply
aok config-set artifacts.paths.detail_design 'docs/${feature}/dd'
aok config-set verify_sandbox strict --apply     # .aok/settings.yaml: flagged as a security setting
aok config-unset accounts.cx.limits --apply
```

Refused, with nothing written: an invalid result (the message names the problem), a change that
would create an outdated layout (for example `workflow.verify_sandbox`, which belongs in
`.aok/settings.yaml`), legacy conflicting account ownership (resolve it and run `config-migrate`), and any key ending in `token`, `secret` or `password` (`token_env` is allowed;
no secrets in `.aok` files). A value equal to the current one writes nothing. Comments in a YAML
file are not kept; the original is in the backup. `.aok/settings.yaml` keys marked as security settings
(`sandbox`, `verify_*`, `protected_paths`, `sensitive_paths`, `env_deny`, `env_allow`,
`claude_hook_settings`, `ignore_user_config`) print "security setting: .aok/settings.yaml is tracked,
so this applies to every clone".

### Evidence contracts and review-only tasks

The `create` JSON (also `bridge_create_task`) accepts `kind` and `business`. The latter contains owner-pinned decisions (`source`, `content_sha256`, `authority`, `status`, `capture_scope`, `supersedes`), `flow`, `actors`, `invariants`, `transitions`, `effects`, `open_questions`, and `coverage` rows (`criterion` is one-based, `commands` are zero-based). The owner configures `business_sources`. Business-impact design or editing also needs the independently owner-approved challenge/response evidence and explicit exceptions. Use `aok business-digest draft-task.json` to bind the subject before owner approval. A missing/changed source, evidence, subject, or unresolved decision refuses dependent work. For workflow plans, supply `aok plan '<objective>' --kind feature` (or another actual kind) to prevent the planner downgrading declared material or read-only intent. See [Business Understanding Gate](harness/business-understanding.md) for schema, escape boundaries and legacy task migration. `result` exposes a compact verified manifest digest; `REVIEW_ONLY` is not a test PASS and requires a human to close. Old unbound reviews must be reverified.

## Provider runtime lifecycle

`provider` manages provider executable discovery and explicit installation/activation.

`aok provider list` is local discovery, without provider subprocesses, authentication or network downloads.
`aok provider guide <provider>` shows supported official setup, login and workflow choices.
`aok provider plan <provider> --version <tag|latest>` resolves the official release and digest.
`aok provider install <provider> --version <tag|latest>` explicitly acquires, verifies and activates
an immutable native package on a supported execution host. `aok provider use <provider> <tag>`
switches back to a previously installed version without downloading or deleting.
`aok provider adopt <provider> <absolute-executable>` explicitly pins an external user-owned
runtime, including executables installed by vendor tools. `aok provider forget <provider>`
removes only the pin, not the binary. Modified or missing pins fail closed. Runtime
installation is separate from authentication, billing and successful live model execution.

Public provider names: `claude`, `codex`, `agy`, `opencode`. Existing config provider IDs
remain unchanged. `aok provider auth <provider> [--account <existing-account>]` is interactive
only. It uses the project's named <provider>-work account if configured, otherwise the matching
machine registry account (creates an isolated one if needed; OpenCode uses its global login).
Configure the selected account for tasks separately. `aok provider health [provider]` probes
trusted installed providers' selected/default account or global status without model calls or
credential-backed probes. `aok provider update [provider]` upgrades existing AOK-managed packages
only; missing or externally managed packages are not installed or updated implicitly. Claude Code
and AGY still require the official vendor installer; the install command reports its URL if
missing, not a fake success. `aok doctor` renders the component summary; `--json` is the structured
contract, and `--no-auth` skips login-status probes. Detected is not verified; optional provider
absence does not make the core unavailable. No Gemini API or MCP registry readiness is inferred
from CLI detection; only actual local MCP stdio capability is shown.

Tasks with possible external side effects can declare a stable non-secret `external_effect.operation_key` and `description` in their spec. AOK holds ambiguous outcomes instead of retrying them and never treats the original operation as DONE merely because its effect committed. See [external-effect reconciliation](artifacts/external-effect-reconciliation.md).
