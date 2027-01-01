<h1 align="center">Agent Orchestration Kit (AOK)</h1>

<p align="center"><strong>Evidence-driven AI engineering workflows, from a single task to coordinated delivery.</strong></p>

<p align="center">AOK is a local orchestration runtime for developers, engineering leads and Forward Deployed Engineers (FDEs). Coordinate coding agents on existing Git projects, enforce task boundaries and verify outcomes with real checks, without requiring a hosted orchestration service.</p>

<p align="center">
  <a href="https://github.com/leetuanbmt/agent-orchestration-kit/actions/workflows/ci.yml"><img alt="Default-branch CI" src="https://github.com/leetuanbmt/agent-orchestration-kit/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/Python-3.12%2B-blue">
  <img alt="Release channel: QC preview" src="https://img.shields.io/badge/channel-QC%20preview-orange">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-green"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#documentation">Documentation</a> ·
  <a href="#platform-support">Platform support</a> ·
  <a href="#release-readiness">Release readiness</a> ·
  <a href="README.vi.md">Tiếng Việt</a>
</p>

> **QC preview, not a production release.** The latest verified product candidate is merged into `develop` ([PR #99](https://github.com/leetuanbmt/agent-orchestration-kit/pull/99)). See the [release readiness](#release-readiness) gates before adopting it in an enterprise environment.

<p align="center">
  <img src="docs/artifacts/documentation-backfill/screens/web-inbox-review.png" alt="AOK local Web workspace: review queue, task and verification evidence" width="900">
</p>

<p align="center"><em>Actual Chromium review workspace on an isolated fixture project. <a href="docs/artifacts/documentation-backfill/README.md">Runtime screenshots and evidence</a>.</em></p>

## Overview

A coding agent's success message is not proof that a requirement was understood, its implementation is within scope, or its tests actually passed. AOK makes task contracts, execution, verification and human decisions separate, traceable parts of the same workflow.

| Audience | What AOK helps you do |
|---|---|
| FDE / Engineering Lead | Investigate systems, plan delivery, assess impact, assign responsibility, review committed changes and inspect evidence |
| BA / Product | Capture business rules, user stories, detail design and requirement traceability; challenge understanding before design |
| Developer | Plan and execute scoped feature, bug-fix, refactoring and migration work |
| QC / QA | Define independent acceptance tests, reproduce defects, examine regressions and check evidence before approval |
| DevOps / Operations | Inspect provider capacity, workflow status, failure recovery and readiness; retain human control over sensitive operations |

Supports greenfield and brownfield work, feature/change requests, read-only investigation, bug fixes, behavior-preserving refactoring, migrations and documentation sync. See [FDE and engineering leadership](docs/fde-leadership.md) and the [Prompt Book](docs/prompt-book/README.md). Role capabilities are not separate mandatory agents or a remote team identity system.

## Key capabilities

- **Orchestration:** dependency-aware planning, execution and review with configurable agents, account routing, quotas and bounded retries.
- **Business understanding:** owner-pinned requirements and independent challenge evidence before dependent design or implementation.
- **Verification:** allowed-path and Git HEAD checks, re-run verification commands, evidence-bound approvals, regression and recovery gates.
- **Human control:** terminal-only high-risk approval, responsibility assignment, explicit external-effect reconciliation and recovery.
- **Operator workspace:** CLI, TUI, local authenticated Web and optional Desktop; scoped private HTTPS observers on mobile and Web.
- **Open integrations:** stdio MCP, Python SDK, project-specific skill/agent/plugin exports and optional provider runtimes.

## Architecture

```mermaid
flowchart LR
    U["Engineer / Lead"] --> S["CLI · TUI · Web · Desktop"]
    H["IDE · MCP · Python SDK"] --> R["AOK local runtime"]
    S --> R
    R --> P["Router · roles · accounts"]
    P --> C["Supported provider CLIs"]
    C --> W["Git worktree"]
    R --> G["Scope · verification · review gates"]
    G --> W
    R --> D[("Local task state and audit events")]
    M["Paired mobile / Web observer"] -->|"Private HTTPS · read only"| R
```

A single Python runtime owns task state, routing and verification. UI and integration surfaces invoke that runtime; they do not become separate autonomous execution engines. Each writing task has a bounded scope; one writer per worktree. [Architecture and trust boundaries](docs/platforms.md).

## Platform support

| Platform / surface | Execution | Operator access | Distribution |
|---|---|---|---|
| macOS (ARM64 / x64) | Local, subject to provider and sandbox checks | CLI, TUI, Web, optional Desktop | Python tool/wheel; QC DMG |
| Linux | Local, subject to host confinement | CLI, TUI, Web, optional Desktop | Python tool/wheel; QC portable archive |
| Windows native | **Not supported** | CLI, TUI, Web and Desktop observer-only | Python tool/wheel; QC x64 EXE |
| Windows with WSL2 | Linux execution conditional on host gates | WSL CLI/TUI and host Web | Linux tool inside WSL2; actual WSL pilot pending |
| Web browser | Via a local execution host only | Local actions; paired private observer | Browser, no standalone execution |
| Android / iOS | **Not supported** | Paired private read-only companion | Native QC builds; signed store distribution pending |

See the [full platform capability matrix](docs/platforms.md), [desktop installation guide](distribution/USER-GUIDE.md) and [mobile setup](mobile/README.md). No public multi-tenant hosted control plane, remote terminal, centralized enterprise identity or guaranteed Windows execution.

## Installation

**Prerequisites:** Git, [uv](https://docs.astral.sh/uv/), Python 3.12+ (managed by uv), and a Git project for task execution. A compatible authenticated provider is needed only for model execution. Check your OS and confinement using `aok doctor`.

Install the **verified QC snapshot** (not an official public release package):

```bash
uv tool install "git+https://github.com/leetuanbmt/agent-orchestration-kit.git@82d83b06e82bb85795a48171e5192370b4df3081"
uv tool update-shell
aok doctor
```

Open a new shell after updating PATH. On native Windows use observer mode; for execution use a verified Linux environment. For Desktop QC installers, download the artifacts from the verified [Desktop QC workflow](https://github.com/leetuanbmt/agent-orchestration-kit/actions/runs/53169559025) and follow the [installation and checksum guide](distribution/USER-GUIDE.md). These installers are not production-signed.

**Update and rollback:** install an explicitly verified new or previous Git ref/wheel; close active runners first and follow the [state-preserving update and recovery procedure](docs/platforms.md#3-update-and-recover). Run `aok init` to refresh managed project files after upgrade. It preserves existing owner edits or refuses conflicts; avoid `--force` unless reviewed.

**Uninstall:** run `aok uninstall` inside the managed project, then `uv tool uninstall agent-orchestration-kit` if removing the tool. Project uninstall keeps user edits and machine task history; `--purge` also deletes project-local `.aok/`. See [storage and migration](docs/configuration.md#state-and-storage).

## Quick start

For a fresh Git project on macOS/Linux with no existing AOK configuration, the Codex-only example is the shortest setup; no Claude or other provider installation is required.

```bash
cd /path/to/your-git-project
aok init
aok config-init single-agent
aok provider install codex
aok provider auth codex --account codex-work
aok config-check
aok health
aok web --open
```

Sign in using the official interactive provider flow. `health` must report no blocking problems before executing real work; the Web workspace should show the local project. Existing projects should keep their reviewed config rather than rerunning `config-init`, which refuses to overwrite.

Use an actual project requirement and acceptance criteria, then follow the [Prompt Book](docs/prompt-book/README.md) for your chosen workflow. To run through an IDE/MCP client, see [integration setup](docs/integrations.md). To use terminal only, run `aok`; `aok --help` lists independent CLI commands. The sample onboarding commands are source-checked, not a claim of new authenticated inference.

## Providers and integrations

| Provider | Role support | Setup |
|---|---|---|
| Codex CLI | Planner, executor, reviewer | Managed native install and official login |
| Claude Code | Planner, reviewer; scoped executor opt-in | Official installer and login; adopt trusted absolute binary if required |
| Antigravity (agy) / OpenCode | Read-only planning / review | Official agy setup or managed OpenCode package |
| MCP client / Python SDK | Local orchestration service | No separate provider installation required for observation |

Use `aok provider list`, `aok provider guide <provider>`, `aok provider health`, and `aok provider update`. Managed installs verify vendor checksums; updates apply only to selected managed packages. Official sign-in and account subscriptions remain with the vendor; no bypass or automatic installation of all providers.

Project-bound integrations support Claude Code, Codex, Antigravity, OpenCode and generic compatible hosts through workspace exports and supported plugin formats. Verify host conflicts using `aok integrations check --project .`; native IDE discovery and live provider pilots remain separate validation. The [integration guide](docs/integrations.md) explains supported formats, MCP and SDK entry points, and one-format-per-host policy.

## Configuration

| Location | Responsibility |
|---|---|
| `.aok/settings.yaml` | Tracked, owner-reviewed project settings: runtime security, verification, artifacts and selected integrations |
| `.aok/orchestrator.yaml` | Local agents, roles, routing and workflow settings |
| `.aok/accounts.yaml` | Local account references, quota, concurrency (never commit credentials) |
| `~/.agent-bridge/` | Machine-local auth references, state, locks, logs and audit history; legacy storage name retained |

Use `aok config-check` after edits and `aok config-migrate` to preview older layout migration. Only owners change protected runtime policy. Keep project documentation and tests in their existing locations using `artifacts.paths`; greenfield projects may choose defaults, while brownfield projects retain their established structure. [Configuration guide](docs/configuration-guide.md) · [Artifact paths and conventions](docs/artifact-layout.md).

## Workflow lifecycle

| Phase | Observable output |
|---|---|
| Understand | Requirement sources, business challenges, scope and acceptance criteria |
| Plan | Reviewed task or dependency workflow, checks and risk |
| Execute | Bounded change in the Git worktree, attempts and events |
| Verify | Actual check results, changed paths and source/artifact fingerprints |
| Review and decide | Evidence-bound review; high-risk or read-only review closure by the human |
| Recover | Explicit paused/blocked state, diagnosis, bounded retry or external-effect reconciliation |

Read the [Business Understanding Gate](docs/harness/business-understanding.md), [engineering artifacts](.claude/skills/agent-orchestration/references/engineering-artifacts/README.md) and [project-local verification map](docs/verification/README.md). A contract or a structurally valid proof packet does not establish model-level semantic competence.

## Security and operations

- Local Web is loopback-bound with authenticated session and same-origin action checks. Native Windows and private paired companions are observers; do not publicly expose the listener.
- Scope and verification gates do not turn AOK into a general sandbox for untrusted code. Linux/macOS confinement and provider permissions depend on the actual host and provider version. Unknown or unavailable required verification must not produce a PASS.
- Protected decisions, credential access, external side-effect reconciliation and irreversible release actions require the appropriate human or host permission. Treat task inputs and agent reports as untrusted evidence.
- Local SQLite records task transitions, checks and review evidence. Use account limits and quota policy to control costs; provider requests still reach their vendor. Member labels are responsibility metadata, not team authentication or RBAC.

| Action | Command |
|---|---|
| Host / project readiness | `aok doctor` / `aok health` |
| All projects and tasks | `aok tasks` |
| Review evidence | `aok result T0001` |
| Read-only branch review | `aok branch-review --base develop --head feature/my-work` |
| Quota and accounts | `aok usage` / `aok account-list` |
| Operator views | `aok` / `aok web --open` / `aok desktop` (optional renderer) |

Example task and branch identifiers must be replaced with real ones. See [CLI/MCP reference](docs/cli-reference.md) and [private HTTPS companion setup](docs/platforms.md#private-https-companion-web-and-native-mobile-client).

## Release readiness

The QC snapshot at `82d83b0` is merged to `develop`; the tested PR head is `188cd2f`. All 11 hosted CI jobs succeeded, including real Chromium TLS dogfood and installed Android/iOS emulator journeys. This verifies the named test environment and scoped behavior, **not general production readiness**.

| Gate | Status |
|---|---|
| Core, desktop QC installers, runtime acquisition, mobile native CI | Verified on PR #99 |
| Physical Android debug install/launch | Verified on the named local candidate |
| Real phone private-LAN pairing, physical desktop and owner visual acceptance | Pending |
| Production signing, notarization, store distribution and signed update/rollback | Blocked |
| Authorized live provider execution, multi-model quality and cost benchmark | Pending |

[Current QC evidence](docs/qa/current-release-qc.md) · [Exact run receipts](docs/artifacts/go-live-readiness/hosted-ci-99/README.md) · [Release capability matrix](docs/artifacts/go-live-readiness/README.md). CircleCI opt-in is configured; hosted parity has not yet been verified.

## Troubleshooting

| Problem | First action |
|---|---|
| `aok` is not found | Run `uv tool update-shell` and reopen the shell |
| Provider unavailable or quota exhausted | Inspect `aok provider health` and `aok usage`; authenticate with the vendor or wait for reset |
| Configuration or IDE conflicts | Run `aok config-check` and `aok integrations check --project .` |
| Paused, blocked or rework task | Inspect `aok status <id>` and `aok result <id>`; never replay an unknown external side effect |
| Missing sandbox or native host capability | Use `aok doctor`; resolve the prerequisite rather than disabling safeguards |

See [configuration troubleshooting](docs/configuration-guide.md#troubleshooting) and the [operations reference](docs/cli-reference.md).

## Documentation

| Start here | Reference |
|---|---|
| Install, update, recover, platform differences | [Platform guide](docs/platforms.md) · [Local QC runbook](docs/qa/local-e2e.md) |
| Practical scenarios and prompt examples | [Prompt Book (Vietnamese)](docs/prompt-book/README.md) |
| Settings, artifacts, accounts and integrations | [Configuration guide](docs/configuration-guide.md) · [Configuration reference](docs/configuration.md) · [Integration guide](docs/integrations.md) |
| CLI, MCP, task contracts and workflow | [CLI/MCP reference](docs/cli-reference.md) · [Business understanding](docs/harness/business-understanding.md) |
| Leadership, architecture and verification | [FDE capability and roadmap](docs/fde-leadership.md) · [Verification map](docs/verification/README.md) |
| Desktop / mobile / design | [Desktop](docs/design/desktop.md) · [Mobile](mobile/README.md) · [Web design](docs/design/web-dashboard.md) |
| Development, QA and release | [Test cases](docs/qa/e2e-test-cases.md) · [QC status](docs/qa/current-release-qc.md) · [Changelog](CHANGELOG.md) |

Contributions: [CONTRIBUTING.md](CONTRIBUTING.md). From the source checkout use `uv sync --locked` and `scripts/check.sh` for deterministic checks; see the [local E2E runbook](docs/qa/local-e2e.md) for host-specific tests. Optional live-provider smoke tests consume real quota. For help or a non-sensitive issue, use [GitHub Issues](https://github.com/leetuanbmt/agent-orchestration-kit/issues). Do not post secrets, private project details or customer data.

Licensed under [MIT](LICENSE).
