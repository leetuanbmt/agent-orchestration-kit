<h1 align="center">agent-orchestration-kit</h1>

<p align="center">
  <b>Multi-agent orchestration for Claude Code and Codex CLI, with evidence instead of trust.</b><br>
  A local MCP server routes planner, executor and reviewer roles to agents on isolated accounts,<br>
  confines what they may change and re-runs your tests itself before anything is approved.
</p>

<p align="center">
  <a href="https://github.com/leetuanbmt/agent-orchestration-kit/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/leetuanbmt/agent-orchestration-kit/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="platform: macOS | Linux" src="https://img.shields.io/badge/platform-macOS%20%7C%20Linux-lightgrey">
  <img alt="python: &gt;=3.12" src="https://img.shields.io/badge/python-%E2%89%A53.12-blue">
  <img alt="dependencies: mcp | pyyaml | textual" src="https://img.shields.io/static/v1?label=dependencies&message=mcp%20%7C%20pyyaml%20%7C%20textual&color=brightgreen">
  <a href="LICENSE"><img alt="license: MIT" src="https://img.shields.io/badge/license-MIT-green"></a>
  <img alt="version: 0.1.0 + unreleased" src="https://img.shields.io/badge/version-0.1.0%20%2B%20unreleased-blue">
</p>

<p align="center">
  <a href="#quick-start"><b>Quick start</b></a> ·
  <a href="docs/configuration.md">Configuration</a> ·
  <a href="docs/cli-reference.md">CLI and MCP reference</a> ·
  <a href="CONTRIBUTING.md">Contributing</a> ·
  <b>English</b> · <a href="README.vi.md">Tiếng Việt</a>
</p>

<p align="center">
  <img alt="aok terminal dashboard with tasks, accounts and a task detail panel" src="docs/artifacts/documentation-backfill/screens/dashboard.svg" width="900">
</p>

When one AI agent both writes the code and judges it, nobody checks the work: "done" means
whatever the agent says, even if the tests never ran or it edited files outside its assignment.
Spread that over several CLIs and subscription accounts and you also juggle logins, quota
windows and which agent is doing what.

`agent-orchestration-kit` separates those jobs. A small MCP server, `aok`, runs inside
your repository. It hands each task to an executor agent (Codex CLI or Claude Code), confines
the files that agent may change, re-runs the verification commands itself and only then lets a
reviewer approve. Each agent runs on its own account with its own concurrency and quota limits,
and irreversible steps stay with a human.

It is for developers who already use Claude Code and Codex CLI with subscription logins and want
a repeatable, auditable delegation loop in one repository, without a hosted service.

> **Unreleased QC candidate, not production-ready.** See the [current release evidence and capability matrix](docs/artifacts/go-live-readiness/README.md) and [current QA status](docs/qa/current-release-qc.md). PR #99's single authorized CI wave completed 9/11 jobs; local follow-up fixes and Mac Android testing are not a second hosted PASS. The [Android installed emulator journey](docs/artifacts/go-live-readiness/hosted-ci-99/mac-android-qc-final/android-diagnostic-qc.md) passed 10/10 on the later local candidate, and a fresh physical Android debug install/launch passed. Signing, physical private-LAN pairing and authorized live-provider tests remain separate gates.

## Contents

- [Key features](#key-features)
- [How it compares](#how-it-compares)
- [Architecture](#architecture)
- [Requirements](#requirements)
- [Installation](#installation)
- [Quick start](#quick-start)
- [AOK Prompt Book (Vietnamese)](docs/prompt-book/README.md)
- [Project artifact layout](docs/artifact-layout.md)
- [Project-local verification skill and feature map](docs/verification/README.md)
- [Configuration](#configuration)
- [Roles, adapters and providers](#roles-adapters-and-providers)
- [Workflow lifecycle](#workflow-lifecycle)
- [Security model and limitations](#security-model-and-limitations)
- [Monitoring](#monitoring)
- [Troubleshooting](#troubleshooting)
- [FAQ](#faq)
- [Roadmap](#roadmap)
- [Development and testing](#development-and-testing)
- [Further documentation](#further-documentation)
- [Contributing and license](#contributing-and-license)

## Key features

**Orchestration**

- **Roles, agents and accounts are separate.** `planner`, `executor` and `reviewer` map to
  agents; each agent uses one adapter (`codex-cli`, `claude-cli`, `client`, or the read-only
  `opencode-cli` / `agy-cli`) and one isolated account.
- **Planner workflows.** A planner agent can split an objective into validated tasks that run in
  dependency order.
- **Reviewer of your choice.** You review in the Claude Code session, a reviewer agent reviews
  read-only, or deterministic gates alone decide.
- **Bounded work.** Each task has an attempt budget; failures go to `REWORK` and then
  `BLOCKED` with a diagnosis.

**Accounts, concurrency and quota**

- **Isolated accounts.** Each account has its own auth home (`CODEX_HOME`, `CLAUDE_CONFIG_DIR`,
  or a whole `HOME` for agy) and a `max_concurrency` enforced across every bridge process on the
  machine.
- **Per-account limits.** Optional 5-hour, weekly and USD budget limits per account, enforced
  before every run and reserved atomically across bridges; `aok usage` shows what is
  used and when it resets.
- **Quota failover.** A quota pause does not spend an attempt. With `routing.quota_fallback`
  enabled, the bridge moves the task to the next eligible agent (never on an AUTH failure).
- **Quota-aware routing.** `strategy: quota` on a role sends each new task to the eligible agent
  whose account has the most quota left; an account with unknown quota ranks last.
- **Waiting for a busy slot.** When a workflow's next task finds its account slots held by
  another bridge process, the workflow retries with backoff for up to `routing.slot_wait_s`
  (default 30 minutes) instead of stopping.

**Verification and safety**

- **The bridge decides pass or fail.** After every run it checks every changed file against the
  task's `allowed_paths`, confirms `HEAD` did not move and re-runs the verification commands.
- **Human gates.** High-risk tasks and changes to sensitive paths (migrations, auth, deploy, CI,
  secrets) wait for `aok approve` in an interactive terminal.
- **Audit trail.** Every transition, attempt, routing decision and review is an event in SQLite.

**Monitoring and setup**

- **Operator workspace.** Interactive terminal dashboard, readable CLI/JSON, localhost Web and an optional native Desktop window. A private HTTPS companion exposes a scoped read-only dashboard to paired Web/mobile clients. Every surface uses the same local task state and authorization; clients are not separate execution engines.
- **Project-scoped setup.** `aok init` writes only project files; it never edits
  `~/.claude`, `~/.codex` or global MCP configuration.

## How it compares

| | One agent that writes and reports on its own work | agent-orchestration-kit |
|---|---|---|
| Who says the work is done | The agent's own summary | The bridge re-runs your verification commands |
| Which files may change | Whatever the agent touches | Every changed file is checked against `allowed_paths`; `HEAD` must not move |
| Accounts | One login per CLI | One isolated auth home per agent, with concurrency slots and limits |
| Quota runs out | The session stops | The task is `PAUSED` without spending an attempt; optional failover to another account |
| Irreversible steps | Up to the agent | A human runs `aok approve` in a terminal |
| History | Chat scrollback | Every state change is an event in `bridge.db` |

What it is not: a hosted service or a general sandbox for untrusted code. The optional native Desktop window hosts the authenticated local dashboard without a new execution engine. Parallel writing tasks need separate worktrees (see [Roadmap](#roadmap)).

**Typical uses**

- Claude Code plans and reviews, Codex implements: the default when no
  `.aok/orchestrator.yaml` exists.
- Spread work over several Codex or Claude subscriptions, each with its own limits and failover
  order.
- A gates-only pipeline where tests and the scope check decide, with no LLM reviewer.
- A second model (opencode or agy) as a read-only planner or reviewer.

## Architecture

Claude Code talks to the bridge only through MCP tools. The bridge starts every other agent in
its own account home, gates the result and records everything.

```mermaid
flowchart LR
    you(["You"]) --> cc["Claude Code session<br/>(MCP client)"]
    cc -- "MCP tools over stdio" --> bridge["aok serve"]
    human(["Human in a terminal"]) -- "approve · reassign · account-login" --> cli["aok CLI / TUI"]
    bridge --> router["Router<br/>role → agent → account"]
    router --> adapters["Adapters<br/>codex-cli · claude-cli · opencode-cli · agy-cli"]
    adapters --> agents["Agent CLIs<br/>one auth home per account"]
    agents -- "edit the worktree" --> repo[("Git worktree")]
    bridge --> gates["Gates<br/>scope check · re-run verification"]
    gates --> repo
    bridge --> db[("bridge.db<br/>tasks · attempts · events")]
    router --> acct[("~/.agent-bridge<br/>accounts · slots · usage ledger")]
    cli --> db
    web["aok web"] --> db
    web -- "review · run · resume · cancel" --> cli
```

| Component | Where it lives |
|---|---|
| MCP server and CLI (`aok`) | Installed tool; `.mcp.json` runs `aok serve` |
| Project setup | `.mcp.json`, `.claude/settings.json`, `.claude/rules/`, `.claude/skills/agent-orchestration/`, a block in `CLAUDE.md`, `.aok/` |
| Task state, logs, audit events | `~/.agent-bridge/projects/<project>/worktrees/<worktree>/bridge.db` (`AGENT_BRIDGE_HOME` overrides), outside the worktree so agents cannot write it |
| Machine-wide accounts and locks | `~/.agent-bridge/` (`accounts.json`, `accounts.db`, `homes/`, `locks/`) |

Without `.aok/orchestrator.yaml` the kit uses the **legacy setup**: the Claude Code session plans
and reviews, and Codex executes.

## Requirements

- macOS or Linux for execution; Windows native observer mode, or WSL2 for Linux execution after its host gates are verified. See [platform setup and capability matrix](docs/platforms.md).
- `git`, and [uv](https://docs.astral.sh/uv/) (uv fetches Python 3.12 or newer).
- The target project must be a git repository.
- Optional: compatible AI-tool/MCP client (CLI and Python SDK also work independently). See [integration exports](docs/integrations.md).
- For execution, at least one supported agent CLI must be logged in with its own subscription; an API key is optional. Observation and project setup do not require all providers (see [Set up on a Mac and a VM](docs/setup-mac-and-vm.md)):
  - Codex CLI (historical live probe 0.163.0; current native package QC includes 0.180.0, without auth/inference; check with `codex login status`), and/or
  - Claude Code headless (historical real permission probes 2.1.308/2.1.322; check current `claude auth status`).
  - Optional read-only planners/reviewers: opencode, agy.

## Installation

> **CLI rename:** the only installed executable and managed MCP server name is `aok`.
> For an existing installation, close old CLI/MCP/TUI processes, reinstall the
> `agent-orchestration-kit` wheel/tool, and run `aok init` in each managed project.
> Regenerate exported host integrations. The legacy state directory, lock names,
> manifest markers, credential service and `AGENT_BRIDGE_HOME` remain stable intentionally
> so task history and credentials do not move. The old executable is not an alias.


The portable wheel supports the independent CLI, local Web/TUI, stdio MCP, host adapter exports and [Python SDK](docs/integrations.md). The optional native desktop renderer is separately installed; see [Desktop setup and limits](docs/design/desktop.md). For platform-specific setup, including Windows and WSL2, use [Install and operate](docs/platforms.md). Run `aok doctor` before attempting native execution.

```bash
git clone https://github.com/leetuanbmt/agent-orchestration-kit.git ~/tools/agent-orchestration-kit
uv tool install --editable ~/tools/agent-orchestration-kit   # puts `aok` on PATH
uv tool update-shell                                          # once, if ~/.local/bin is not on PATH
```

Open a new shell after `update-shell`, then check with `aok --help`.

The install is editable: the tool runs from the checkout, so the rules and skill that `init`
copies always match the installed version. Keep the checkout where it is.

- **Update:** `git -C ~/tools/agent-orchestration-kit pull`. The tool picks up the new code at
  once. Rules and the skill already copied into a project stay as they were; to refresh them,
  run `aok init` in that project. It upgrades unchanged managed files; `--force` overwrites conflicting local edits to those
  files, after backing them up to `.aok/backup-<UTC timestamp>/`.
- **Uninstall from a project:** `aok uninstall` removes only what `init` added and keeps
  files you edited since (with a warning); `--purge` also deletes `.aok/`. Task history stays
  under `~/.agent-bridge`.
- **Uninstall the tool:** `uv tool uninstall agent-orchestration-kit`, then delete the checkout.

Without installing the tool, `scripts/setup.sh <dir> [--force]` and
`scripts/uninstall.sh <dir> [--purge]` do the same from a checkout. The `.mcp.json` they write
runs `uv run --project <kit> aok serve`, an absolute path that breaks if the kit moves.

## Model-agnostic evidence gate

The runtime preserves a single task-state owner across CLI/MCP. Low-risk tasks can use `workflow.review_policy: risk_based` with owner-configured `trusted_verification` commands, avoiding an LLM reviewer without skipping deterministic checks. Business-impact tasks must declare the correct `kind` and a source-backed `business` contract. The [Business Understanding Gate](docs/harness/business-understanding.md) requires separate owner-pinned challenges and reviewed answers before design/edit execution. Use the installed [engineering artifact templates](.claude/skills/agent-orchestration/references/engineering-artifacts/README.md) for FDE, BA (User Stories/Detail Design), DEV (Module/Task Plan), QC (TestCase) and other roles as needed; structured evidence is not proof of AI semantic competence. Test-only work cannot close without checks; review-only work waits for human approval. Verified task contracts and input manifests are rechecked before approval; legacy unbound attempts must be reverified. Native and cross-model capability claims still require real host pilots.

## Quick start

Four commands set up a project; the fifth step is asking Claude Code for a change.

Measured on macOS as a new user with an empty uv cache: cloning, `uv tool install`, `init`,
`config-check` and `health` took 18.5 s together. Logging in to an agent CLI and trusting the
folder in Claude Code are interactive and come on top; until then `health` names the missing
login and the command that fixes it.

**1. Set up a project.**

```bash
cd /path/to/project          # a git repository
aok init            # .mcp.json, .claude/settings.json, rules, skill, selected host files and .aok/settings.yaml
claude                       # once: trust the folder so the aok server can connect
claude mcp list              # expect: aok ... Connected
```

What `init` does:

- `.mcp.json` gets `{"command": "aok", "args": ["serve"]}` with no machine-specific path,
  so it can be committed. Claude Code must find `aok` on its `PATH`.
- Existing `.mcp.json` and `.claude/settings.json` are merged key by key; other servers and deny
  rules stay. Retired AOK-owned path-scoped `Write(...)` rules are removed on upgrade; canonical `Edit(...)` covers file-editing tools. Owner rules remain untouched. `CLAUDE.md` gets a marked block (`<!-- agent-bridge:start/end -->`).
- Every file it changes is first copied to `.aok/backup-<UTC timestamp>/`.
- A different file already at a destination, or a different `aok` server, stops `init`
  unless `--force` is given.
- The install manifest is kept in `<git-dir>/agent-bridge/install-manifest.json`, outside any
  agent's reach.
- Projects set up by the older `codex-bridge` kit are upgraded: its server, settings entries,
  `CLAUDE.md` block and state directory are replaced, and unedited `codex-*` rule and skill files
  are removed (edited ones are kept with a warning). Permission rules you wrote for
  `mcp__codex-bridge__*` tools must be renamed by hand.

**2. Choose a setup (optional).** Skip this to use the legacy setup (Claude Code plans and
reviews, Codex executes on its global login). `init` does not create `.aok/orchestrator.yaml`, and
`project-account-*` and `project-agent-*` refuse to run until it exists, so run `config-init`
before adding accounts. Run these in your own terminal: `config-init
<name>` writes `.aok/`, which only a human may change, and refuses to run without one.

```bash
aok config-init                # list the shipped examples
aok config-init orchestrator   # writes .aok/orchestrator.yaml and .aok/accounts.yaml; never overwrites
aok config-check               # validate
aok agents                     # who plans, executes and reviews; who is available
```

**3. Check health.**

```bash
aok health          # adapters, logins, quota, task counts; exits 1 when not OK
```

**4. Ask Claude Code for a change.** For example: *"Add input validation to the signup handler
and a test for it."* The installed `agent-orchestration` skill drives one of two flows:

```text
you plan:     bridge_create_task → bridge_execute_task → bridge_task_status(wait_s)
                → bridge_task_result → bridge_review_task (→ bridge_resume_task for rework)
agent plans:  bridge_plan → bridge_workflow_status(wait_s) → bridge_run_workflow
                → bridge_workflow_status (DONE / INCOMPLETE / WAITING)
```

**5. Follow progress** with `aok` (terminal dashboard), `aok web --open`, or `aok desktop` with the optional renderer installed. In a narrow terminal, F1/F2/F3 switch Tasks, Detail and Accounts. See
[Monitoring](#monitoring).

<img alt="Web command center with task triage, active work and account capacity" src="docs/artifacts/documentation-backfill/screens/web-overview-light.png" width="900">

## Choose one provider runtime

AOK does not install or authenticate all providers. Run `aok provider list` (local, no provider login or download), then `aok provider guide <provider>`.

- **OpenAI Codex:** `aok provider install codex`, then `aok init` / `aok config-init single-agent` and `aok provider auth codex` if using that example.
- **OpenCode:** `aok provider install opencode` installs only its native package. Its adapter remains read-only.
- **Claude Code / Antigravity:** use the official vendor installer/login. If the binary is not on a trusted PATH, `aok provider adopt claude <absolute-path>` (or `agy`) explicitly pins it. Use `aok config-init single-claude` for a Claude-only workflow; scoped write opt-in, Bash off. AGY remains read-only.
- Managed Codex/OpenCode installs require no Node or npm. `aok provider plan` shows exact vendor release metadata; explicit `install` verifies its checksum and activates an immutable version. `aok provider use` rolls back to an installed version. `aok provider health` checks login status; `aok provider update` upgrades only existing AOK-managed packages. No automatic install/update/login. `aok provider forget` removes an external pin, never the external binary.

The following terminal views are captured from the installed AOK build with synthetic accounts;
they illustrate the actual UI, not real provider authentication or live inference.

<img alt="aok doctor: host, provider authentication, local MCP and verification sandbox" src="docs/artifacts/documentation-backfill/screens/cli-doctor.svg" width="800">
<img alt="aok provider list: detected optional providers" src="docs/artifacts/documentation-backfill/screens/cli-provider.svg" width="800">
<img alt="aok provider health: separate authentication status" src="docs/artifacts/documentation-backfill/screens/cli-provider-health.svg" width="800">

Native provider authentication, subscription entitlement, billable API use and live inference are separate. See [runtime lifecycle decisions](docs/artifacts/runtime-implementation.md) and [platform capabilities](docs/platforms.md).

## FDE & engineering leadership (2027)

Use existing agents across BA, DEV, QA, DevOps and FDE work; the lead retains responsibility,
review and human approval. Assign member responsibility locally, inspect committed member changes
without checkout, and collect delivery evidence without granting production access.

```bash
aok assign-member T0001 --member "QA Linh" --reason "Verify negative cases"
aok branch-review --base feature/previous --head feature/current
aok result T0001
```

[Product vision, architecture, capability matrix and roadmap](docs/fde-leadership.md).
Member labels are local metadata, not remote team identity or permissions.

## Configuration

Three optional files in the project's `.aok/` directory, each the only owner of its settings:

| File | Purpose |
|---|---|
| `.aok/accounts.yaml` | The accounts this project uses (own home, or `login:` naming a machine-wide login) and their limits. Git-ignored (it names machine-specific homes). |
| `.aok/orchestrator.yaml` | Agents, roles, routing, workflow stages. Git-ignored. |
| `.aok/settings.yaml` | Bridge settings: sandbox, verification sandbox, timeouts, path rules, verification allowlist. Tracked, so review every change to it as a security change. |

Older layouts (accounts in `orchestrator.yaml`) still load; `config-check` lists what to move
and `aok config-migrate` (human only) moves it. To change one setting without editing
a file, run `aok config-set <key> <value> --apply` (for example
`config-set roles.executor.default codex-a --apply`; human only, previews without `--apply`).
The [configuration guide](docs/configuration-guide.md) walks through each common setup step by step.

```yaml
# .aok/accounts.yaml
accounts:
  codex-work:  {provider: openai,    home: ~/.codex-accounts/homes/work}
  claude-main: {provider: anthropic, home: ~/.claude-accounts/main, max_concurrency: 1}
```

```yaml
# .aok/orchestrator.yaml
version: 1
agents:
  claude:          {adapter: client}                         # the MCP caller
  claude-headless: {adapter: claude-cli, account: claude-main, model: sonnet}
  codex-a:         {adapter: codex-cli,  account: codex-work}
roles:
  planner: claude-headless
  executor: {agents: [codex-a], strategy: ordered}
  reviewer: claude                                           # you review via bridge_review_task
routing:
  quota_fallback: {enabled: false, min_remaining_pct: 10}
workflow:
  stages: [plan, execute, test, review]
  max_rework: 2
```

Shipped examples (`aok config-init <name>`): `orchestrator`, `claude-executor`,
`single-agent`, `gates-only`, `other-reviewers` and `account-limits`. The table of who plans,
executes and reviews in each is in
[docs/configuration.md](docs/configuration.md#shipped-examples).

Accounts are logged in by a human, either per project (`aok account-login <name>`) or
machine-wide (`aok account-add <name> --provider …`). Quota fallback is off by
default; enabling it authorises the bridge to move a task to another account when quota runs
low (never on AUTH failures).

Full reference: every key and default, accounts, quota, quota fallback and state storage are in
[docs/configuration.md](docs/configuration.md).

## Roles, adapters and providers

| Adapter | Provider | Can write | Isolation | Account home |
|---|---|---|---|---|
| `codex-cli` | `openai` | Yes (default) | Codex OS sandbox (`workspace-write` / `read-only`), no network | `CODEX_HOME` |
| `claude-cli` | `anthropic` | Only with `allow_write: true` | CLI permission rules; OS sandbox for Bash | `CLAUDE_CONFIG_DIR` |
| `client` | — | No | The MCP caller itself; never started by the bridge | — |
| `opencode-cli` | `opencode` | No (refused by config) | Tool permissions denied via config; no OS sandbox | Global login only |
| `agy-cli` | `google` | No (refused by config) | `--mode plan --sandbox`; no OS sandbox | A whole `HOME` |

- `executor` must be able to write, so it is `codex-cli` or `claude-cli` with `allow_write`.
- `planner` and `reviewer` need only read access; `client` means you, through
  `bridge_review_task`.
- **Routing.** A task pinned with `agent` or `account` runs there. Otherwise the bridge picks
  the role's `default`, then the first eligible agent in role order, when the task first starts;
  the task then keeps that agent and session. `strategy: quota` ranks eligible agents by
  remaining quota, and a busy account makes a workflow wait for a slot. See
  [Routing](docs/configuration.md#routing) for every rule.

## Workflow lifecycle

One task, from request to report:

```mermaid
sequenceDiagram
    autonumber
    actor You
    participant C as Claude Code session
    participant B as aok
    participant X as Executor agent
    actor H as Human (terminal)

    You->>C: describe the change
    C->>B: bridge_create_task(spec, allowed_paths, verification_commands)
    B-->>C: READY (path rules checked)
    C->>B: bridge_execute_task
    B->>X: run in its account home
    loop until the task leaves RUNNING / VERIFYING
        C->>B: bridge_task_status(wait_s=55)
    end
    X-->>B: exits
    B->>B: scope check + re-run verification
    alt a check failed
        B-->>C: REWORK (budget left) or BLOCKED
        C->>B: bridge_resume_task(feedback)
    else all gates passed
        B-->>C: REVIEW
        C->>B: bridge_task_result (patch, checks, violations)
        C->>B: bridge_review_task(approve / rework / block)
        alt high risk or sensitive path
            B-->>H: waits at APPROVED
            H->>B: aok approve TASK_ID
        end
        B-->>C: DONE
    end
    C-->>You: report with the evidence
```

States: `BACKLOG → READY → RUNNING → VERIFYING → REVIEW → APPROVED → DONE`, plus `REWORK`,
`FAILED`, `PAUSED`, `BLOCKED` and `CANCELLED`. `DONE`, `CANCELLED` and `BLOCKED` are terminal;
`cancel` still closes a `BLOCKED` task whose work you finished by hand.

| Move | Who | Trigger |
|---|---|---|
| `BACKLOG → READY` | Bridge | Every `depends_on` task is `DONE` |
| `READY` / `REWORK` / `FAILED` / `PAUSED` → `RUNNING` | Client or workflow driver | `bridge_execute_task`, `bridge_resume_task`, `bridge_run_workflow` |
| `RUNNING → VERIFYING` | Bridge | The agent exited cleanly |
| `RUNNING → FAILED` | Bridge | Timeout or crash (`BLOCKED` when the attempt budget is spent) |
| `RUNNING` / `VERIFYING → PAUSED` | Bridge | Quota, auth, network, missing CLI or interrupted runner (a stop signal or a dead runner); does not use the attempt budget |
| `VERIFYING → REVIEW` | Bridge | Scope clean, every verification command passed, agent reported `completed` |
| `VERIFYING → REWORK` | Bridge | Any check failed (`BLOCKED` when the budget is spent); an agent that reports `blocked` and changed nothing skips the checks (`verification.skipped`); an out-of-scope change an earlier attempt left still counts until it is restored |
| `REVIEW → APPROVED` / `REWORK` / `BLOCKED` | Client or reviewer agent | `bridge_review_task` or reviewer run |
| `REVIEW → APPROVED` | Bridge | No `review` stage and every gate passed |
| `APPROVED → DONE` | Bridge, or a human for high risk | Quality gates re-checked |
| Any non-terminal or `BLOCKED` → `CANCELLED` | Client | `bridge_cancel_task` |

A task runs at most `max_rework + 1` times (default 3). A runner that dies mid-run is detected on
the next bridge start: the task becomes `PAUSED` (`INTERRUPTED`) and `bridge_resume_task`
continues the same session. A runner that is stopped by SIGTERM, SIGINT, SIGHUP or SIGALRM (for
example a caller's timeout on `execute`, `resume`, `plan` or `run-workflow`) parks its task the
same way before it exits with 128 + the signal number, and gives the attempt back; `serve` shuts
down the same way. Only SIGKILL leaves the task `RUNNING` until the next start.

## Security model and limitations

The kit reduces what an agent can do and verifies what it did. It is not a complete sandbox for
untrusted code.

**Enforced by the bridge, for every adapter:**

- **Paths.** Checked at task creation (absolute paths, `..`, `~`, symlink escape, protected
  paths, globs that cover the whole project such as `**/*`) and after each run (hash snapshot,
  full worktree diff, `HEAD` must not move). Protected paths (`.env*`, keys, `.git/`, `.aok/`,
  `.mcp.json`, `.claude/settings*.json`) can never be allowed; a run that changes one, the
  repository's git hooks or `.git/config` is BLOCKED for a human (`PROTECTED: …`). Git-ignored
  files are tracked by size and mtime: changes are listed as `ignored_files`, protected ones block,
  and without a `review` stage any change outside `allowed_paths` is a violation (tool caches
  excepted).
- **Verification.** Re-run by the bridge with argv lists only (no shell operators, no paths as
  the program), allowlisted executables and a timeout. Under Landlock (Linux) or Seatbelt (macOS) the checks may
  write only to the worktree, a private `TMPDIR` and `verify_writable`
  (`verify_sandbox` in `.aok/settings.yaml`: `auto` by default, `strict` also cuts TCP, `none`); the worktree is
  diffed again afterwards and what the checks changed is judged like the agent's changes. Nothing
  the agent or a check started outlives it (its process group is ended).
- **Evidence.** A failing git command pauses the task (`EVIDENCE_ERROR`) instead of yielding an
  empty diff. The stored patch keeps every file from its start and names what it had to omit. An
  attempt that ends early (quota, crash, timeout, a dead runner) and left changes outside the task
  blocks it (`SCOPE: …`), so a resume never takes them as its baseline. Files an earlier attempt
  touched are judged against the task's first baseline: an out-of-scope change it left still
  counts (`left by an earlier attempt: …`), and one restored to its task-start state no longer does.
- **Approval.** Executors cannot approve. The client or a reviewer agent approves; the bridge
  approves only when the workflow has no `review` stage. High-risk or sensitive-path tasks, and
  changes to agent instructions (`CLAUDE.md`, `AGENTS.md`, `.claude/**`, `.codex/**`, `.envrc`,
  `.vscode/**`), need a human at an interactive terminal. Approving or closing requires every file
  the attempt touched to still have its verified content.
- **Processes.** Agents and verification commands start from argv lists in their own process
  group; timeout or cancel sends SIGTERM, then SIGKILL. The runner polls for a cancel every
  second, in any process (a CLI `execute` too): it kills the agent or the running check, skips
  the remaining checks and frees the account, and `cancel` waits for that before it returns.
  Orphaned groups from a dead runner are killed on the next start, only if the PID is a `codex`,
  `claude`, `opencode` or `agy` process.
- **Environment and output.** Credential-shaped variables (`*_API_KEY`, `*_TOKEN`, `*_SECRET*`,
  `*PASSWORD*`, `AWS_*`, and always `SSH_AUTH_SOCK`, `*_DSN`, `*DATABASE_URL*`, `*CREDENTIALS*`,
  `KUBECONFIG`, `DOCKER_AUTH_CONFIG`, `*SECRET*`, `*_KEY`, `*_PAT`, `NETRC`, `*_AUTH`) are removed
  before an agent or verification command starts. A project's `env_deny` adds to the defaults; it
  cannot remove them. Stored output passes through secret redaction.
- **Recursion guard.** Every agent process and every verification command gets
  `AGENT_BRIDGE_AGENT=1`; the server, the CLI and the `Bridge` Python API refuse to start under it.
- **Audit.** Every transition, attempt, routing decision, review, account change and workflow
  state is an event in `bridge.db`.

**Per adapter:**

- **Codex CLI** runs in its OS sandbox (`workspace-write` or `read-only`; `danger-full-access`
  cannot be configured), without network, with `/tmp` and `$TMPDIR` not writable and
  `~/.codex/config.toml` ignored. Planner and reviewer runs are `read-only`. The bridge's
  credential store and any `credential_paths` are unreadable to its commands (a Codex
  permission profile, probed on macOS and Linux with Codex 0.169).
- **Claude CLI** uses `--strict-mcp-config` (no MCP servers), `--setting-sources ""`
  (no user/project settings), `--permission-mode dontAsk` and Read/Glob/Grep permissions.
  With `allow_write: true`, Edit/Write stay scoped to task paths, with protected paths denied.
  Rules name the absolute project root, so a `cd` in Bash does not move them; a project path
  containing a space, comma, parenthesis, quote or glob character cannot hold them and Claude runs are refused.
  Read/Edit tools keep their existing permission rules, including credential read denies.
  With `allow_bash: true`, Bash and its child processes run in Claude Code’s OS sandbox:
  credential paths (every account home, registry homes, global CLI credential directories and
  private project account/orchestrator files) cannot be read, writes are limited to the working
  directory and `$TMPDIR`, and network access is denied. Sandbox availability is required;
  unsandboxed retries and command exclusions are disabled. The macOS Keychain remains reachable:
  `security` and `/usr/bin/security` are denied by permission rules only, a speed bump rather
  than a security boundary. Other readable files remain readable.
  Prefer Codex as the executor for untrusted work, because Claude's Read tools and the claude
  process itself are not OS-confined and the Keychain is reachable from sandboxed Bash.
- **opencode and agy** are read-only. opencode runs with edit, bash, webfetch and external
  directories denied through `OPENCODE_CONFIG_CONTENT`; agy runs with `--mode plan --sandbox` and
  keeps browser tools the CLI cannot disable. Probes wrote no files with either; neither has an
  OS sandbox.
- **Optional `claude_hook_settings`** in `.aok/settings.yaml` passes a hooks-only settings file to
  every Claude run. These hooks are trusted code running unsandboxed; the option is off by
  default.

**Credentials.** Each account uses its own auth home, created by a fresh login, never by copying
another profile's tokens. The bridge reads only Codex `rate_limits` events from
`<home>/sessions/**/rollout-*.jsonl`; it never reads `auth.json` or a CLI's other credential
files. A Claude token or API key outside the home lives in the macOS Keychain
(`credential: keychain`) or, on Linux, in `~/.agent-bridge/credentials/<name>`
(`credential: file`, a `0600` file the bridge refuses if anyone else could read it). Never keep
tokens in a shell profile: `token_env` still works, but `config-check` warns about it. The
bridge removes `AGENT_BRIDGE_CLAUDE_*_TOKEN` variables from its own environment when it starts,
redacts the exact value of every secret it loaded from stored output, and on Linux makes itself
non-dumpable. Claude agents and checks on macOS are denied the store (and any `credential_paths`
in `.aok/settings.yaml`), and so are Codex agents; checks on Linux can read it (Landlock restricts
writes only), and any process running as you can. See [Credentials on Linux](docs/setup-mac-and-vm.md#credentials-on-linux).

**Trust model.** Everything the kit runs runs as your user. Human approval guards against
mistakes and model overreach; it is not a boundary against code running as you. Anything that
can run as your user can write the bridge's database or unset `AGENT_BRIDGE_AGENT`, so human-only
steps rely on the agents being confined (the Codex sandbox, Claude permission rules, the
verification sandbox), not on a permission check inside the bridge.

**Known limitations:**

- Deny rules in `.claude/settings.json` guide Claude Code; they are not a security boundary. The
  interactive-terminal check for human-only commands can be defeated by an agent that allocates
  a pseudo-terminal.
- Verification commands are confined by Landlock (Linux 5.13+) or Seatbelt (macOS). The macOS
  profile is best effort: it confines writes and blocks the known launch-service escapes, but it
  allows everything else. Without an available backend, both `auto` and `strict` refuse checks and
  `health` reports NOT OK. Strict Linux TCP confinement requires Landlock ABI 4+. An explicit
  owner choice of `none` on a supported execution host remains unconfined; native Windows
  execution stays blocked. Linux write confinement does not restrict reads, and `auto` keeps the network.
- Git-ignored non-cache and explicitly watched inputs are content-fingerprinted; tool caches are excluded from patch storage. An agent's change to an ignored
  file outside `allowed_paths` is a violation (tool caches excepted); ignored files left only by
  verification commands are listed for the reviewer rather than refused.
- Codex and Claude still write their own session files (`~/.codex/sessions`, `~/.claude.json`).
- Files under `.aok/` are git-ignored and protected from AOK-managed writes; treat them
  as convenience copies, not trusted input.
- One AOK writer per worktree; the workflow driver serializes its own tasks, not other IDEs or
  processes. Snapshot checks cannot identify a same-file external write that is overwritten before
  the ending snapshot. For collaboration, set `runtime.require_linked_worktree: true` in the project
  settings, run each writer in a dedicated linked worktree, and explicitly review the committed
  range before Git integration. The policy refuses writes/verifier subprocesses in the primary
  checkout; it cannot prevent another process editing the task checkout itself. Never run two
  writers in one checkout; `VERIFIED` means the recorded snapshot passed its checks, not that an
  invisible overwritten edit did not occur. No automatic promotion or merge.
- Claude quota is known only after the account's first run through the bridge; Codex quota is a
  snapshot from the latest session, not a live query.
- The Codex sandbox behaviour was verified on macOS only.
- Not supported: opencode or agy as executors, multi-reviewer voting, and stages for custom
  roles. Another CLI needs a new `Adapter` subclass.

More detail: [docs/REPORT.md](docs/REPORT.md) (verified CLI versions, probes and the full
limitation list).

## Monitoring

### Terminal dashboard

Run `aok` (or `aok tui`) in the project. Tasks refresh every 3 seconds; account
probes run independently every 30 seconds. On a supported execution host, the dashboard can
start and resume tasks. Quitting pauses only runs owned by this dashboard; other CLI/MCP/SDK
runs stay with their owners. Native Windows is observer-only.

- **Search**, **Needs you** and **Tasks** in the task pane. The ranked attention list distinguishes
  human approval, stopped runner, blocked, failed, paused, review and rework; automatic approval
  is not human attention, and a dead runner is not active work.
- **Evidence** in the middle: selected task, exact recorded checks, scope, diff and reviews.
- **Agents and Accounts** in the account pane: recorded quota, login and slot state, registered
  profiles and installed CLI handoffs. Wide terminals retain the three panes; below 112 columns
  F1/F2/F3 switch the active pane without changing selected task identity.

Press **Enter** on a row for the actions that fit it; the footer shows only keys valid for the
focused row.

<img alt="Actions for a task in REVIEW" src="docs/artifacts/documentation-backfill/screens/dashboard-actions.svg" width="900">
<img alt="An account selected" src="docs/artifacts/documentation-backfill/screens/dashboard-account.svg" width="900">
<img alt="Compact terminal task pane at 80 columns; F1/F2/F3 switch panes" src="docs/artifacts/documentation-backfill/screens/dashboard-compact.svg" width="600">

| Key | Action |
|---|---|
| `Tab` / `Shift+Tab`, `↑` `↓` | Move between panels and rows (the mouse works too) |
| `F1` / `F2` / `F3` | Tasks / evidence detail / accounts |
| `F4` / `F5` | Registered projects / provider onboarding and health guidance |
| `Enter` | Actions for the selected task or account |
| `/` | Search tasks by id, state, agent or objective |
| `g` / `t` | Run a ready task / resume a paused, failed or rework task |
| `p` / `a` / `v` | Patch and evidence / approve a task waiting for a human / explicitly review a task in `REVIEW` |
| `c` / `m` | Cancel a task / move it to another agent (new session) |
| `l` / `u` / `x` / `d` | On an account: log in / open a shell as it (agy: shows the `eval` line) / mark available / remove |
| `n` | Add a machine-wide account (on a codex-switch home row: add that home) |
| `s` | Settings; `e` there edits `.aok/orchestrator.yaml` (or `.aok/settings.yaml`) in `$EDITOR` |
| `?` / `q` | Keys / quit |

### CLI views

These print tables in a terminal and JSON with `--json` or when piped:

```bash
aok health        # adapters, quota per account, task counts
aok agents        # roles, agents and availability
aok usage         # per-account limits: used, remaining, reset time
aok account-list  # accounts and login state; --all adds profiles and unused CLIs
aok list          # tasks of this project, newest first
aok tasks         # tasks of every project and worktree on this machine
aok status T0001  # selected task state and next action
aok result T0001  # verification, review, evidence and limitations
```

<img alt="aok list" src="docs/artifacts/documentation-backfill/screens/cli-list.svg" width="900">
<img alt="aok account-list" src="docs/artifacts/documentation-backfill/screens/cli-accounts.svg" width="900">
<img alt="aok result: human-readable verification and review evidence" src="docs/artifacts/documentation-backfill/screens/cli-result.svg" width="900">
<img alt="Terminal provider onboarding and availability" src="docs/artifacts/documentation-backfill/screens/dashboard-providers.svg" width="900">

The [current runtime captures](docs/artifacts/documentation-backfill/README.md) are actual
CLI/Textual/Chromium views of a disposable synthetic project; they do not establish owner visual
approval or live provider inference. To regenerate use the installed candidate or `uv run python scripts/screenshots.py .workspace/docs-captures --web` in the kit checkout. Install pinned Node/Playwright first and preserve its browser-cache path when using an isolated HOME. Do not overwrite historical evidence.

### Private HTTPS companion

`aok companion` creates a separate TLS-only, project-scoped, read-only observer session for a trusted browser or mobile client. The browser observer and separate native Kotlin/SwiftUI clients share the existing read-only scope. Installed mobile QC (ADB reverse or simulator localhost) is not physical Wi-Fi onboarding. See [pairing and operation](docs/platforms.md#private-https-companion-web-and-native-mobile-client) and [native Android/iOS clients](mobile/README.md). Never expose this listener to the public Internet.

### Optional native Desktop window

The [native Desktop QC distribution](distribution/USER-GUIDE.md) builds self-contained Python runtime packages for macOS (DMG) and Windows (EXE), with a portable Linux QC package. Native installers and verification receipts are generated by the [Desktop distribution workflow](.github/workflows/desktop-distribution.yml). Only install an artifact whose corresponding checks passed. These unsigned/ad-hoc QC installers are not signed production releases, and do not change provider or Windows execution authority.

`aok desktop` starts a native renderer over the same authenticated loopback dashboard.
Install the optional renderer using [Desktop setup and limits](docs/design/desktop.md).
The normal command requires a graphical session; no authentication or human approval boundary
changes. Windows remains read-only. The image below is a **real QtWebEngine offscreen smoke test**,
not physical desktop or macOS/Windows verification.

<img alt="AOK native QtWebEngine offscreen smoke: read-only operator workspace" src="docs/artifacts/go-live-readiness/linux-offscreen/desktop-offscreen-overview.png" width="900">

### Web dashboard

`aok web [--port N] [--open]` serves a browser dashboard on `127.0.0.1` (default port
8765; `--port 0` picks a free one; Ctrl+C stops it). The printed URL is a one-time link: opening it gives
this browser a session cookie and the link stops working. Do not share it; if it was already used
or is more than ten minutes old, restart the command.

<img alt="Web dashboard overview: tasks waiting on you with the command to copy, work in progress with time used, and account capacity with the quota-fallback policy" src="docs/artifacts/documentation-backfill/screens/web-overview-light.png" width="900">

It covers every project aok knows on this machine and their git worktrees. A sidebar
lists the views and the projects; choosing a project scopes every view. The views:

- **Inbox (default).** Ranked intervention/review queue with exact project and checkout identity,
  persistent nonmodal evidence/Activity/Decision inspector at wide widths, normal modal on
  smaller screens. Switching or selecting never submits a decision.
- **Home.** What is waiting on you, in the bridge's priority order, each with the command to
  copy (`[` and `]` open the previous or next one); the tasks running now with time used against
  their timeout; every account with its state, busy slots and quota left; whether quota fallback
  is on; and the projects.
- **Tasks and Board.** A searchable table with status tabs (project and worktree filters appear
  when there is more than one; columns that would repeat one value are left out), and a board with
  Needs action, In review, Running and Queued lanes and finished work folded underneath.
- **Workflows and Settings.** Existing workflow membership, task state and dependency evidence;
  safe handoffs to host configuration and provider operations.
- **Accounts.** One row per account: available, out of quota or login needed, each quota window
  as a meter with its reset time, slots in use and the agents on it; the quota-fallback policy of
  each project and the recent automatic switches, each opening its task.
- **Task drawer.** Status, a lifecycle stepper, the next step with its command, verification
  checks as pass or fail, scope violations, changed files, the attributed agent report, reviews, attempts
  and the live attempt log; raw fields sit under *Technical details*. The selection is part of the
  URL, so a link reopens it. Its Actions section reviews a task in REVIEW (approve, rework or block,
  with notes), runs a READY task, resumes one in REWORK, FAILED or PAUSED with optional feedback,
  and cancels any open task with a reason.

It refreshes every 3 s and says when the bridge cannot be reached, keeping the last data on screen.
Light, dark or the system theme and English or Vietnamese sit in the Settings view; on a phone the
sidebar opens from the menu button and each task becomes a compact row. A state is shown by a symbol and a
label, never by color alone. The [flat workbench design](docs/design/operator-workspace/flat-web.md) and [current captures](docs/artifacts/documentation-backfill/README.md) document the implementation. Visual acceptance remains separate; before/after captures are historical. Accessibility and security rules are in [docs/design/web-dashboard.md](docs/design/web-dashboard.md).

<img alt="Accounts view in the dark theme: quota windows and recorded account routing state" src="docs/artifacts/documentation-backfill/screens/web-accounts-dark.png" width="900">
<img alt="Inbox: persistent scoped task evidence and review" src="docs/artifacts/documentation-backfill/screens/web-inbox-review.png" width="900">
<img alt="Actual workflow workspace — registered tasks and evidence" src="docs/artifacts/documentation-backfill/screens/web-workflows-light.png" width="900">

<img alt="Task inspector with lifecycle, next step and verification evidence before review" src="docs/artifacts/documentation-backfill/screens/web-drawer-light.png" width="640"> <img alt="Phone layout of Home with the menu button" src="docs/artifacts/documentation-backfill/screens/web-mobile-light.png" width="240">

The web dashboard opens each `bridge.db` with SQLite `mode=ro` and reads account state and quota
only from that database and the project config (it never probes a CLI or reads an account home).
Its actions run the same CLI commands you would type (`aok review`, `execute`, `resume`,
`cancel`); human approval of high-risk tasks, reassignment and account commands stay in the
terminal. An action needs the session cookie, a JSON body and a same-origin request;
`aok web --read-only` hides the actions and refuses them. It listens on `127.0.0.1` only
and rejects other `Host` headers. The threat model is in
[docs/design/web-dashboard.md](docs/design/web-dashboard.md#threat-model).

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `aok: command not found` | Run `uv tool update-shell` and open a new shell. |
| `not a git repository` or `Target must be a git work tree` | The bridge only runs inside a git repository; run `git init` or change directory. |
| `claude mcp list` shows `aok: ⏸ Pending approval` | Open `claude` in the folder once and trust it. |
| `config-check` error | The message names the field; fix `.aok/orchestrator.yaml`. |
| `health` reports NOT OK | An adapter CLI is missing or not logged in, a protected file differs from `HEAD` or still holds what a stopped task wrote into it (`protected_dirty`), or requested verification confinement is unavailable (`verify_unconfined`, see `verify_sandbox`). `health` lists each cause with its fix under `problems`, and account QUOTA/AUTH marks under `warnings`; a human logs in or reviews that file. |
| `no eligible executor agent (…)` | Every executor is disabled, busy or unavailable; the reasons are listed per agent. |
| Task `PAUSED` with `QUOTA` or `AUTH` | Wait for the quota window to reset, or fix the login; then `aok account-clear <name>` if the mark remains, and resume. With quota fallback enabled, resume may move the task to another account. |
| Task `PAUSED` with `INTERRUPTED` | The runner was stopped by a signal or died; `bridge_resume_task` continues the session, `cancel` drops it. |
| `agent_review_failed` event | The reviewer agent errored; the task waits in `REVIEW` for `bridge_review_task`. |
| Workflow `WAITING` | `detail.waiting` and the task states say what needs attention; run `bridge_run_workflow` again afterwards. |
| `ConflictError … already writing` | One writer per worktree; wait, or use another worktree. |
| `account … busy in another bridge process` | The account's concurrency slots are in use elsewhere. Unpinned tasks route around it, and a workflow waits up to `routing.slot_wait_s` (default 1800 s) for a slot; a task pinned to it stays `READY` with no attempt spent, so start it again once a slot is free. |
| `REWORK` with `outside allowed paths` | The executor changed files outside the task; read the patch and rework. A file an earlier attempt left there keeps every later attempt out of `REVIEW` (`left by an earlier attempt: …`) until it is restored. |
| `health` warns about legacy storage | Migrate with `aok storage status`, then `storage migrate --apply` ([details](docs/configuration.md#migrating-and-maintaining-state)). |

## FAQ

**Do I need API keys?** No. Every agent can run on a subscription login in its own auth home.
An API key is optional: a Claude account can use a Console API key instead of a subscription
token, and a Codex account can log in with `account-login --with-api-key` (see
[Accounts](docs/configuration.md#accounts)). Such accounts bill per token and report no 5-hour
or weekly window, so cap them with `budget_usd`.

**Can an agent approve its own work?** No. Executors cannot approve. The client, a reviewer agent
or (without a `review` stage) the bridge after every gate passed approves; high-risk work waits
for a human at a terminal.

**Can I use it without Codex?** Yes. The [`claude-executor`](examples/claude-executor.yaml)
example runs Claude Code headless as the executor. Codex remains the recommended executor because
it runs in an OS sandbox.

**Can several tasks run at the same time?** Across projects and worktrees, yes, up to each
account's `max_concurrency`. Inside one worktree only one task writes at a time; see
[Roadmap](#roadmap).

**Does running the test suite use my quota?** No. `scripts/check.sh` uses fake agent CLIs. Only
the opt-in smoke tests call the real CLIs.

**Is this a sandbox for untrusted code?** No. It narrows what agents can do and verifies what
they did; see the [trust model](#security-model-and-limitations).

**Where is my data?** Task state, logs and audit events stay on your machine under
`~/.agent-bridge/`. The kit adds no telemetry; the agent CLIs talk to their own providers as
usual.

## Roadmap

Items below are not implemented. They are listed so users know what to expect.

- **Planned:** parallel writing tasks, each in its own git worktree, with results combined on a
  branch a human merges ([draft plan](docs/plans/parallel-worktrees.md)).
- **Under consideration:** multi-reviewer voting; stages for custom roles; feeding CI failures
  and pull-request review comments back to the executor that owns the task; notifications when a
  task needs a human.

Ideas and votes are welcome in [GitHub Issues](https://github.com/leetuanbmt/agent-orchestration-kit/issues).

## Development and testing

```bash
uv sync                          # project-local .venv with Python 3.12+
scripts/check.sh                 # full test suite with fake CLIs (deterministic, no quota used)
scripts/check.sh --with-health   # also requires `aok health` to report OK
scripts/check.sh --e2e           # also the end-to-end suite in tests/qa (about 3 more minutes)
```

The end-to-end suite drives the real `aok` CLI, the MCP server over stdio and the web
dashboard in Chromium (Node Playwright; skipped without it) against the fake agent CLIs, each test
in a throwaway `HOME` and git repository. Cases and the latest results:
[docs/qa/e2e-test-cases.md](docs/qa/e2e-test-cases.md); findings:
[docs/qa/e2e-qa-report.md](docs/qa/e2e-qa-report.md).

Opt-in smoke tests against the real CLIs use your quota:

```bash
CODEX_SMOKE=1 uv run pytest -m real_codex                                        # two real Codex runs
CLAUDE_SMOKE=1 uv run pytest tests/e2e/test_real_claude_smoke.py                 # one real Claude review
OPENCODE_SMOKE=1 AGY_SMOKE=1 uv run pytest tests/e2e/test_real_other_smoke.py    # real opencode / agy reviews
```

The fake CLIs in `tests/fakes/` (`codex`, `claude`, `opencode`, `agy`) speak the real JSONL and
stream-json protocols. The suite covers the shipped configurations, routing, pinning, affinity,
quota fallback, bounded rework, reviewer failure, config validation, account isolation,
concurrency slots, legacy mapping, schema upgrades, storage migration, machine-wide accounts and
the dashboards.

## Further documentation

| Document | Content |
|---|---|
| [docs/setup-mac-and-vm.md](docs/setup-mac-and-vm.md) | Step-by-step setup on a Mac and on a remote Linux VM, with Claude subscription tokens or API keys |
| [docs/configuration.md](docs/configuration.md) | Every `orchestrator.yaml` and `.aok/settings.yaml` key, accounts, quota, quota fallback, state storage and migration |
| [docs/cli-reference.md](docs/cli-reference.md) | MCP tools with parameters, every CLI command and human-only commands |
| [docs/REPORT.md](docs/REPORT.md) | Build report: verified CLI versions, security probes, known limitations |
| [docs/audits/executive-summary.md](docs/audits/executive-summary.md) | Architecture, security and reliability audit with reproductions |
| [CHANGELOG.md](CHANGELOG.md) | Release history |

## Contributing and license

Contributions are welcome: bug reports, documentation fixes and new adapters. Read
[CONTRIBUTING.md](CONTRIBUTING.md) for the setup, test commands and conventions. In short: run
`scripts/check.sh`, add a `CHANGELOG.md` entry under *Unreleased*, and keep this README and
[README.vi.md](README.vi.md) in sync.

If the kit is useful to you, a star helps others find it.

Released under the [MIT License](LICENSE) © leetuanbmt.
