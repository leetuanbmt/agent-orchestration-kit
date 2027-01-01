# Configuration guide

[README](../README.md) · Configuration guide · [Configuration reference](configuration.md) · [CLI and MCP reference](cli-reference.md)

This guide walks through setting up aok for a project, task by task. Every key and
default is listed in the [configuration reference](configuration.md); this page explains which
file to edit and which command to run for each common job.

## The three files

Each setting lives in exactly one owner file. The tracked `.aok/settings.yaml` is under the project-local `.aok/` directory; local account/routing declarations stay there too.

| File | What you put there | In git | Who edits it |
|---|---|---|---|
| `.aok/accounts.yaml` | The accounts this project uses, and their limits | No | You, or the `project-account-*` commands |
| `.aok/orchestrator.yaml` | Agents, roles (planner, executor, reviewer), routing, workflow stages | No | You |
| `.aok/settings.yaml` | Runtime and host integration intent: verification sandbox, timeouts, path rules, env rules, allowed check commands, business pins; host selection in integrations | Yes | You, through a reviewed commit |

```mermaid
flowchart LR
    reg["Machine logins<br/>(~/.agent-bridge/accounts.json)"]
    acc[".aok/accounts.yaml<br/>accounts + limits"]
    orch[".aok/orchestrator.yaml<br/>agents, roles, workflow"]
    cfg[".aok/settings.yaml<br/>runtime + integrations (tracked)"]
    acc -- "login: name (optional)" --> reg
    orch -- "agent.account" --> acc
    acc --> eff(("effective config"))
    orch --> eff
    cfg --> eff
```

- All three are optional. Without `orchestrator.yaml` the legacy setup applies: your Claude
  Code session plans and reviews, and Codex on its global login executes.
- Agents can never write `.aok/`: a task that changes it is blocked.
- `.aok/settings.yaml` is shared through git. A commit that loosens it, such as
  `"verify_sandbox": "none"`, applies to everyone who pulls it. Review it like a security change.
- The same name in two files (an account in both `orchestrator.yaml` and `accounts.yaml`, or
  `verify_sandbox` in both `orchestrator.yaml` and `.aok/settings.yaml`) is an error that names both
  files. Nothing silently overrides anything.

## After every change

```bash
aok config-check    # valid? what is still in an old location?
aok agents          # who plans, executes and reviews; who is available
aok health          # logins, quota, limits; exits 1 when something blocks work
```

`config-check` prints a readable summary in a terminal and JSON with `--json`.

The CLI, the terminal dashboard and the web dashboard read the files on each start. The MCP
server Claude Code talks to picks up edits to `.aok/settings.yaml`, `.aok/orchestrator.yaml`,
`.aok/accounts.yaml` and the machine account registry on its next tool call, with no `/mcp`
reconnect. It defers the reload while one of its own tasks is running. An invalid edit keeps the
previous settings and shows as NOT OK in `health` (`config_reload_failed`) until you correct the
file. After upgrading the kit's code, reconnect `aok` with `/mcp`.

## Project documentation conventions

Use the optional `artifacts.paths` mapping in `.aok/settings.yaml` to keep each existing project's conventions, including explicit `${feature}`, `${module}`, `${task}` scope. Start with read-only inspection and verify approved source authority independently. See [artifact layout examples and lifecycle](artifact-layout.md).

## Project settings in TUI

Use `aok tui`, then `s` to open project setup. The view lists the canonical settings, local routing and accounts separately, shows workspace preflight versus native readiness, and offers explicit edit targets. The screenshot is an actual Textual 120×30 fixture capture, not a native IDE proof.

![Actual TUI project settings fixture](images/tui-project-settings.svg)

## Change one setting

Every key in `.aok/orchestrator.yaml`, `.aok/accounts.yaml` and `.aok/settings.yaml` can be changed
from the terminal; the first part of the key picks the file. The command previews, and only
`--apply` backs the file up to `.aok/backup-<UTC stamp>/` and writes it:

```bash
aok config-set roles.executor.default codex-b           # preview
aok config-set roles.executor.default codex-b --apply
aok config-unset roles.executor.default --apply         # back to the default
```

The value is parsed as YAML: `5`, `true`, `null`, `[a, b]`, `{five_hour_pct: 80}` or plain text.
The whole configuration is checked before anything is written, and a change that would put a
setting in an outdated place is refused. Comments in a YAML file are not kept (they stay in the
backup). Keys named `token`, `secret` or `password` are refused; `token_env` is allowed. Both
commands need an interactive terminal. The YAML and JSON shown below stay the reference for what
each key means; the matching `config-set` command is next to each.

## Start a new project

```bash
aok init                       # install the kit (MCP server, rules, skill)
aok config-init                # list the example setups
aok config-init orchestrator   # write .aok/orchestrator.yaml and .aok/accounts.yaml
```

`config-init` refuses if either file already exists, and it needs an interactive terminal. Each
example is a ready pair of files; the table of who plans, executes and reviews in each is in the
[configuration reference](configuration.md#shipped-examples).

Then edit the account homes in `.aok/accounts.yaml` (or `aok config-set
accounts.<name>.home <dir> --apply`), log each account in, and run `config-check`.

## Add an account

An account is one login with its own auth home. There are three ways to give a project one.

**A new login just for this project.**

```bash
aok project-account-add codex-work --provider openai
aok account-login codex-work
```

This writes the account to `.aok/accounts.yaml` with a new home under
`~/.agent-bridge/homes/codex-work`. It then prints the agent line to add under `agents:` in
`orchestrator.yaml`, for example:

```yaml
agent-codex-work: {"adapter": "codex-cli", "account": "codex-work", "allow_write": true}
```

Let the bridge add that agent and put it first in the executor role (it previews unless
`--apply`):

```bash
aok project-agent-add agent-codex-work --account codex-work --role executor --default --apply
```

The adapter comes from the account's provider (`allow_write: true` for `codex-cli` and
`claude-cli`). The command backs `orchestrator.yaml` up to `.aok/backup-<stamp>/` and rewrites it;
comments in `orchestrator.yaml` are not kept. Or add the line above by hand, and the agent's name
to a role (see [Choose who does what](#choose-who-does-what)).
`--home DIR` uses an existing home instead; `--agent NAME` and `--model M` change the printed
agent line.

**A login you already have on this machine.** Machine-wide logins are made once with
`aok account-add <name> --provider ...` and listed by `aok account-list`. A
project uses one only when it declares it:

```bash
aok project-account-add shared --login work
```

or by hand in `.aok/accounts.yaml`:

```yaml
accounts:
  shared: {login: work, limits: {weekly_pct: 90}}
```

Provider and home come from the machine login. A `login:` entry may not set `home`. If it sets
`provider`, that must match the login's. Limits are the project's own: the machine login's
limits never apply to it.

**By hand.** Write the entry in `.aok/accounts.yaml` yourself:

```yaml
accounts:
  codex-work:  {provider: openai, home: ~/.codex-accounts/homes/work}
  claude-main: {provider: anthropic, home: ~/.claude-accounts/main, max_concurrency: 1}
  codex-global: {provider: openai}   # no home: the CLI's own global login, used read-only
```

The same entries from the terminal:

```bash
aok config-set accounts.codex-work '{provider: openai, home: ~/.codex-accounts/homes/work}' --apply
aok config-set accounts.claude-main.max_concurrency 1 --apply
```

Homes must be absolute (or `~/...`), outside the project and outside `~/.codex` and
`~/.claude`. Two accounts never share a home. `max_concurrency` (1–8, default 1) caps how many
agents run on the account at once, across every bridge on the machine.

### Claude with a long-lived token or an API key

Instead of logging in inside the home, an `anthropic` account can take a token from the macOS
Keychain, a private file (Linux) or an environment variable:

```bash
# claude setup-token token in the Keychain
aok project-account-add claude-ci --provider anthropic --credential keychain
aok account-set-token claude-ci        # prompts for the token; never on the command line

# Console API key in the Keychain
aok project-account-add claude-api --provider anthropic --credential keychain --credential-kind api_key
aok account-set-token claude-api

# token in ~/.agent-bridge/credentials/claude-vm, mode 0600 (Linux, or no Keychain)
aok project-account-add claude-vm --provider anthropic --credential file
aok account-set-token claude-vm        # no-echo prompt, or one line on stdin

# token in an environment variable (older setups; config-check warns)
aok project-account-add claude-env --provider anthropic --token-env AGENT_BRIDGE_CLAUDE_ENV_TOKEN
```

The rules and limits of each form:

- **Claude long-lived token (`claude setup-token`).** Instead of a login in `home`, an
  `anthropic` account can name an environment variable that holds the token:
  `token_env: AGENT_BRIDGE_CLAUDE_PRINTLESS_TOKEN`. The bridge reads that variable from its own environment and
  passes it as `CLAUDE_CODE_OAUTH_TOKEN` to that account's runs only. Other accounts, and
  verification commands, never see it.
  - The name must match `AGENT_BRIDGE_CLAUDE_<NAME>_TOKEN`. The namespace stops a tampered
    config from pointing at another secret, such as `GITHUB_TOKEN`. The `_TOKEN` suffix keeps it
    under the built-in scrub, so no other process inherits it.
  - Only a value starting with `sk-ant-oat` (what `setup-token` prints) is forwarded.
  - The variable must be in the environment of the process that starts the bridge. The bridge
    moves it out of its own environment when it starts, but every other process that inherited
    it keeps it, so never export it from a shell profile. Prefer `credential: file`; see
    [Credentials on Linux](setup-mac-and-vm.md#credentials-on-linux) for the move.
  - While the variable is unset, the account reads as logged out.
  - Never write the token into `orchestrator.yaml`. The file lives in the worktree, and agents
    can read the worktree. Claude agents are denied `.aok/orchestrator.yaml`, but Codex agents
    are not.
- **Adding an account from the CLI.** Instead of editing `.aok/accounts.yaml`, a human can
  run:

  ```bash
  aok project-account-add claude-thuyseatch --provider anthropic --credential keychain --executor
  aok account-set-token claude-thuyseatch
  aok project-account-add shared --login work   # declare a machine registry login
  ```

  - The command writes only the account to `.aok/accounts.yaml`. It never rewrites
    `orchestrator.yaml`; a name that already exists in either file is refused.
  - It declares the account with its own new `0700` home (default
    `~/.agent-bridge/homes/<name>`, or `--home`), or with `--login <name>` a reference to a
    registry login.
  - It prints, under `paste`, the agent line (`agent-<name>`; Codex and Claude agents get
    `allow_write`) to add to `agents:` in `orchestrator.yaml`. With `--executor` it also says
    to put that agent first in `roles.executor`.
  - The merged config is validated, including the home isolation check, before anything is
    written. `config-check` shows the result.
  - `aok project-account-remove <name>` asks you to type the name, then removes the
    account, any agent entries in `accounts.yaml` that use it (older layout) and the stored
    Keychain token. It keeps the home, which may hold a login. An account it does not own is
    refused with the file that does. Remove the agents in `orchestrator.yaml` that use the
    account first: the merged config must still load, or nothing is written.
  - Usage limits per provider window, at creation (`--five-hour-pct 80 --weekly-pct 90`) or
    later:

    ```bash
    aok project-account-limits vydnt --five-hour-pct 80 --weekly-pct 90
    aok project-account-limits vydnt --clear   # remove both
    ```

    Each value is the percent of that window used at which the account stops taking work;
    these are `limits.five_hour_pct` and `limits.weekly_pct`. Other `limits` keys in the entry
    are kept.
  - All three commands are human-only and need a terminal.
- **An Anthropic Console API key (`credential_kind: api_key`).** With `credential: keychain` or
  `token_env`, the stored secret can be an API key instead of a setup-token:

  ```bash
  aok project-account-add claude-api --provider anthropic --credential keychain --credential-kind api_key
  aok account-set-token claude-api   # prompts for the sk-ant-api... key
  ```

  - Runs get only `ANTHROPIC_API_KEY`, and only for a value starting with `sk-ant-api`. A
    setup-token in an `api_key` account, or a key in an `oauth_token` account (the default), is
    never forwarded and reads as logged out: the two bill different sources.
  - When the named secret is missing or has the wrong prefix, the run stops with PAUSED AUTH
    instead of using whatever login the home holds. This applies to both kinds.
  - With `ANTHROPIC_API_KEY` as its only credential (empty `CLAUDE_CONFIG_DIR`), `claude auth
    status` reports `loggedIn: true`, `authMethod: api_key`, `apiKeySource:
    ANTHROPIC_API_KEY` (Claude Code, probed 2026-11-08 with a fake key; the CLI does not check
    the key there). A rejected key shows up on the first run as PAUSED AUTH.
  - API-key usage is billed per token and does not report the 5-hour and weekly windows, so
    `five_hour_pct` and `weekly_pct` never stop such an account. Use `budget_usd` instead.
- **Checking one account.** Both commands are read-only and safe to run from Claude Code:
  - `aok account-show <name>` prints the account's `account-list` row, plus where its
    token comes from (`keychain agent-bridge/<key>` or `env <VAR>`, never the value), the
    agents that use it and the roles whose `default` is one of them.
  - `aok account-verify <name>` checks the CLI login and, for a `token_env` or
    keychain account, that the secret is present and has its kind's prefix (`sk-ant-oat` or
    `sk-ant-api`). It exits 1 when the account cannot run.
- **The same token in the macOS Keychain (`credential: keychain`).** Instead of `token_env`
  (the two cannot be combined), an `anthropic` account can keep its `setup-token` token in the
  login Keychain. A human stores it once with `aok account-set-token <name>`.
  `security` prompts for the token itself, so it never appears on a command line. Remove it with
  `--delete`.
  - The bridge reads the item on every run, so a new token needs no restart of Claude Code.
  - The item is keyed by the account's home (service `aok`), so projects that use
    the same account share it. A missing, locked or wrong-shaped item reads as logged out.
  - Only `CLAUDE_CODE_OAUTH_TOKEN` reaches that account's runs; a global token or an
    `env_allow`ed `ANTHROPIC_API_KEY` is removed from them. Under Seatbelt, verification
    commands cannot reach the Keychain: the `security` binary, the Security services and the
    keychain files are denied. Without the services deny, a `ctypes` call into
    Security.framework reached it; this was probed.
  - Limit: the Keychain keeps the token off disk and out of git. It does not stop unsandboxed
    code running as you, such as a Claude agent with `allow_bash`, from asking `security`
    for it. Linux has no Keychain support; use `token_env` there.

### Remove an account

```bash
aok project-account-remove codex-work
```

It asks you to type the name, removes the account and its Keychain token, and keeps the home.
First remove the agents that use the account; otherwise the command refuses and names them:

```bash
aok project-agent-remove agent-codex-work --apply
```

That removes the agent from `agents:` and from every role (a role it would leave empty is
refused), and lists unfinished tasks pinned to it. It previews unless `--apply`; the old file is
kept in `.aok/backup-<stamp>/` and comments in `orchestrator.yaml` are not kept.

## Set up on another machine

`.aok/accounts.yaml` and `.aok/orchestrator.yaml` are git-ignored; only `.aok/settings.yaml` is
tracked. A clone on a second machine therefore has neither file, and logins never travel with the
project: a `login:` entry names a login in that machine's own registry
(`~/.agent-bridge/accounts.json`), and its tokens stay on that machine. Make a fresh login there.

1. Clone the project and install the bridge:

```bash
uv sync
```

2. Recreate the two ignored files with `config-init`, or with `project-account-add` and
   `project-agent-add`, as in [Start a new project](#start-a-new-project) and
   [Add an account](#add-an-account).

3. Install the provider's CLI first (Codex, Claude Code, agy or opencode), following that
   provider's own install instructions. The machine does not need Codex unless an agent uses it.
   `health` reports `<adapter> is not installed` for a missing CLI, and `agents` shows an
   `unavailable_reason` for it. Set `*_bin` in `.aok/settings.yaml` if the CLI is not on `PATH`.

4. Create the machine login. `account-add` registers it and then logs in, unless the account is
   already logged in:

```bash
aok account-add work --provider openai
```

   If it fails with `account work (openai) already exists`, the machine login is already
   registered: skip to step 6. To log it in again, first declare it in the project (step 6), then
   run `aok account-login codex-work`, because `account-login` takes the name of an
   account declared in `.aok/accounts.yaml`.

5. On a machine with no browser, such as a Linux box reached over SSH, add `--device-auth`
   (`account-add` and `account-login` both take it). For an `openai` account it is passed to
   `codex login`; it is not used for the other providers.

```bash
aok account-add work --provider openai --device-auth
```

6. Declare the login in the project and add the agent, using the machine login's registry name:

```bash
aok project-account-add codex-work --login work
aok project-agent-add agent-codex-work --account codex-work --role executor --default --apply
```

7. Check the result:

```bash
aok account-verify codex-work
aok agents
aok health
```

On Linux, `verify_sandbox: auto` confines the verification commands with Landlock where
it is available (see [Verification checks and their sandbox](#verification-checks-and-their-sandbox)).
`agents` shows quota as `UNKNOWN` for an account until a task has run on it: the bridge reads
the limits the provider's CLI reported on its last run, and Codex's own session records.

## Limit how much an account is used

Limits stop an account from taking new work. They are set per account in `.aok/accounts.yaml`.

```bash
aok project-account-limits codex-work --five-hour-pct 80 --weekly-pct 90
aok project-account-limits codex-work --clear            # remove both
aok usage codex-work                                     # used, threshold, reset time
```

Each value is the percent of the provider's 5-hour or weekly window **used** at which the
account stops. Budgets in USD, cost estimates and the other keys go in the same `limits:` block
by hand:

```yaml
accounts:
  claude-main:
    provider: anthropic
    home: ~/.claude-accounts/main
    limits:
      five_hour_pct: 85
      weekly_pct: 90
      budget_usd: {day: 20, month: 300}
      reserve_usd: 2
```

The same from the terminal, for any limit key:

```bash
aok config-set accounts.claude-main.limits.weekly_pct 90 --apply
aok config-set accounts.claude-main.limits.budget_usd '{day: 20, month: 300}' --apply
aok config-unset accounts.claude-main.limits --apply
```

An account over a limit is skipped by routing, and a task pinned to it is refused with the
limit and its reset time. It takes work again after the reset. See
[Per-account limits](configuration.md#per-account-limits-opt-in) for budgets, pricing and how
cost is counted.

## Choose who does what

Roles are set in `.aok/orchestrator.yaml`:

```yaml
version: 1
agents:
  claude:   {adapter: client}                                    # your Claude Code session
  codex-a:  {adapter: codex-cli, account: codex-work}
  codex-b:  {adapter: codex-cli, account: shared}
  reviewer: {adapter: claude-cli, account: claude-main, model: sonnet}
roles:
  planner:  claude
  executor: {agents: [codex-a, codex-b], default: codex-b, strategy: ordered}
  reviewer: reviewer
workflow:
  stages: [execute, test, review]
  max_rework: 2
```

Add or remove an agent, and its place in a role, with the human-only agent commands (preview
unless `--apply`; the old file goes to `.aok/backup-<stamp>/` and comments in `orchestrator.yaml`
are not kept):

```bash
aok project-agent-add codex-b --account shared --role executor [--default] --apply
aok project-agent-add me --adapter client --role planner --apply
aok project-agent-add reviewer --account claude-main --model sonnet --role reviewer --apply
aok project-agent-remove codex-b --apply
```

`--allow-bash` (claude-cli only) lets the agent run Bash in Claude Code's sandbox (writes only to
the worktree and `$TMPDIR`, no network); the macOS Keychain stays reachable, so give it trusted
work only. Role order, `default` and `strategy` change with `config-set`:

```bash
aok config-set roles.executor.agents '[codex-a, codex-b]' --apply
aok config-set roles.executor.default codex-b --apply
aok config-set agents.reviewer.model sonnet --apply
aok config-set workflow.max_rework 2 --apply
aok config-set routing.quota_fallback.enabled true --apply
```

A role written as a bare agent name (`reviewer: reviewer`) becomes `{agents: [reviewer]}` when you
set a key under it.

- **Executor order.** An unpinned task goes to `default` first, then to the first eligible agent
  in `agents` order: enabled, CLI installed, logged in, under its limits and its
  `max_concurrency`.
- **`strategy`.** `ordered` is the order above. `quota` picks the agent whose account has the
  most quota left. `explicit` requires every task to name its agent.
- **Write access.** Only `codex-cli` and `claude-cli` can execute. `codex-cli` writes by
  default; `claude-cli` needs `allow_write: true`. The adapter uses absolute path-scoped
  `Edit(//root/path)`, which Claude applies to all file-editing tools, including Write.
  Do not add `Write(path)` rules; AOK removes obsolete managed rules on `aok init`.
  `opencode-cli` and `agy-cli` only plan and review.
- **Stages.** `plan` (planner agent), `execute`, `test` (the bridge re-runs the checks) and
  `review`. Without `review`, the bridge approves work that passed every check. High-risk work
  still waits for a human.
- **Quota fallback.** `routing.quota_fallback.enabled: true` lets the bridge move a task to
  another agent when its account runs out of quota or hits a limit. It is off by default.

## Verification checks and their sandbox

The bridge re-runs each task's verification commands itself and confines them. Set these keys in `.aok/settings.yaml` under `runtime`:

```yaml
version: 1
runtime:
  verify_sandbox: auto
  verify_writable: ["~/.cache/uv"]
  verify_timeout_s: 900
```

| `verify_sandbox` | Effect |
|---|---|
| `auto` (default) | Checks may write only to the worktree, a private temp dir and `verify_writable`. |
| `strict` | As `auto`, and network connections are denied. Checks are refused where no sandbox exists. |
| `none` | No confinement. `health` keeps warning. |

```bash
aok config-set verify_sandbox strict --apply
aok config-set verify_writable '[~/.cache/uv]' --apply
aok config-set verify_timeout_s 900 --apply
```

These keys change what the bridge allows and `.aok/settings.yaml` is tracked, so the command prints
"security setting: .aok/settings.yaml is tracked, so this applies to every clone". Do not use
`workflow.verify_sandbox`: it is refused, because the key belongs in `.aok/settings.yaml`.

If a check fails with `Permission denied` on a cache directory outside the project, add that
directory to `verify_writable` (absolute or `~/...`). Commands a check may start are listed in
`verify_allowlist`. Copy only the keys you change: anything you leave out keeps its default.
The full list with defaults is `templates/aok.example.yaml`.

## Move an older project to this layout

Projects that only have legacy `.ai/config.json` may read it until migrated; dual active files are refused, not merged. Customized legacy runtime routing (embedded accounts, non-default default_account or auto_switch) requires an owner-reviewed conversion to local account/orchestration files before migration; AOK refuses rather than copying machine-local home references into tracked settings or guessing routes. Migrate before new runtime edits. Older account/agent layouts still load unchanged. `config-check` lists what is in an old place under **Move**:
accounts in `orchestrator.yaml`, agents in `accounts.yaml`, machine logins used without a
declaration, and `workflow.verify_*` in `orchestrator.yaml`.

```bash
aok config-migrate            # preview: runtime JSON → settings YAML and local layout moves
aok config-migrate --apply    # back up, write new settings, remove active legacy JSON
aok config-check
```

- `config-migrate` refuses if the result would behave differently from what you have now.
- It copies each machine login's limits into the project, so no cap is lost.
- Comments in `orchestrator.yaml` are not kept; they stay in the backup.
- It does not move `workflow.verify_*`. Move those keys to `.aok/settings.yaml.runtime` by hand, and delete
  them from `orchestrator.yaml` in the same edit: having them in both files is an error.

## Troubleshooting

| Message | Cause | Fix |
|---|---|---|
| `account 'x' is declared in both .../orchestrator.yaml and .../accounts.yaml; keep it in one file` | The same account (or `agent 'x'`) in two files | Delete one; accounts belong in `accounts.yaml`, agents in `orchestrator.yaml` |
| `account x: unknown login 'y'; registry logins: [...]` | `login:` names a machine login that does not exist | Use a listed name, or create it with `aok account-add` |
| `account x: login 'y' supplies the home; remove 'home'` | A `login:` entry also sets `home` | Remove `home` |
| `agent x: unknown account 'y'` | An agent points at an account no file declares | Declare it in `accounts.yaml` |
| `adapter codex-cli needs an account` | An agent without `account:` | Add `account:` (only `client` agents have none) |
| `verify_sandbox is set in both .aok/settings.yaml and ...` | The key is in both files | Keep it only in `.aok/settings.yaml` |
| `verify_writable needs absolute paths (or ~/...)` | A relative path | Use an absolute path or `~/...` |
| `account x over its configured limit: weekly_pct: ...` | The account reached a limit | Wait for the reset shown, or raise it with `project-account-limits` |
| Claude still reports an old limit or old roles after you edited `.aok/` | The MCP server reloads on its next tool call, but defers while one of its own tasks runs; an invalid edit keeps the previous settings and shows as NOT OK in `health` | Wait for the task to finish, or fix the file (`aok config-check`); `/mcp` reconnect is only needed after upgrading the kit's code |
| `account x (openai) already exists` | `account-add` with a name that is already a machine login for that provider | Do not add it again: declare it with `project-account-add <name> --login x`; use `account-login <name>` to log it in again once declared |
| `<path> already exists but no registry account owns it; rerun ... --home <path> ... or remove the directory for a fresh one` | The directory exists and no registry account owns it | Rerun the printed `account-add ... --home <path>` command to keep the login in it, or remove the directory for a fresh one |
| `refused: <command> needs an interactive terminal (human only)` | A human-only command run from a script, a pipe or by Claude | Run it yourself in a terminal |

## What only a human does

These commands need an interactive terminal, and Claude Code is told not to run them:
- `config-init`, `config-migrate`, `config-set` and `config-unset`;
- `project-account-add`, `project-account-limits` and `project-account-remove`;
- `project-agent-add` and `project-agent-remove`;
- `account-add`, `account-login`, `account-remove` and `account-set-token`;
- `approve` and `reassign`.

Agents never get `.aok/`, credentials or account homes. See the security section of the
[README](../README.md) for what is and is not enforced.
