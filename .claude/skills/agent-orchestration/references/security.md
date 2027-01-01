# Security, approvals and accounts

- **Codex CLI** runs with a `workspace-write` (or `read-only`) OS sandbox, no network, `/tmp`
  and `$TMPDIR` not writable, user `~/.codex/config.toml` ignored. `danger-full-access` is not
  configurable. The sandbox is a permission profile passed with `-c` (built-in `:workspace` or
  `:read-only`) that also makes the bridge's credential store and every `credential_paths`
  entry unreadable (probed with `codex sandbox` on Codex 0.169, macOS and Linux bwrap).
- **Claude CLI** uses `--strict-mcp-config` (no MCP servers), `--setting-sources ""`
  (no user/project settings) and `--permission-mode dontAsk`. Read/Glob/Grep and scoped
  file-editing tools obey canonical path-scoped `Edit(...)` rules, including the
  Write tool; `Write(path)` never matches file permission checks in current Claude Code.
  Credential read and protected write denies remain. Upgrade removes obsolete AOK-owned
  rules without rewriting owner settings. A probe showed unscoped Write reaching files outside the worktree,
  while scoped rules refused those writes. Every rule names the absolute project root
  (`//<root>/src/**`): Claude resolves `./` rules against the Bash cwd, which a `cd` moves, so
  `./` rules refused in-scope writes and let deny rules miss after a `cd` (probed on 2.1.322).
  A project path with a space, comma, parenthesis, quote or glob character (`*?[]{}!`) cannot be written as a rule, so
  Claude runs are refused there. With `allow_bash: true`, Bash and its child processes run in Claude
  Code’s OS sandbox: no reads of any account home, registry homes, global CLI credential
  directories or private project account/orchestrator files; writes only to the working directory
  and `$TMPDIR`; no network. Sandbox availability is required, unsandboxed retries are disabled,
  and no commands are excluded. macOS Keychain remains reachable. `security` and
  `/usr/bin/security` are denied by permission rules only: a speed bump, not a boundary.
  The sandbox does not apply to Read/Edit tools. Read tools can read anything the user can
  except the denied credential paths. Prefer Codex as the executor for untrusted work, because
  Claude's Read tools and the claude process itself are not OS-confined and the Keychain is
  reachable from sandboxed Bash.
  Optional owner-configured `claude_hook_settings` must be an absolute regular JSON file
  outside the project with only a `hooks` object;
  its hooks are merged into the sandbox settings when Bash is enabled. Hooks remain trusted
  code running unsandboxed, and the option is off by default.
- **opencode** and **agy** are read-only adapters (planner/reviewer only; the config refuses
  writing). opencode runs with edit, bash, webfetch and external directories denied through
  `OPENCODE_CONFIG_CONTENT` and project config disabled; agy runs `--mode plan --sandbox` and
  keeps browser tools the CLI cannot disable. Probes wrote no files with either; neither has an
  OS sandbox.
- Every agent process gets `AGENT_BRIDGE_AGENT=1`; the CLI, the MCP server and the `Bridge`
  Python API refuse to start under it. Everything still runs as one user: human-only steps rely on
  the agents being confined, not on an OS boundary inside the bridge.
- Verification commands run under Landlock where available (`verify_sandbox` in the tracked
  `.aok/settings.yaml`, `auto` by default; `workflow.verify_sandbox` in orchestrator.yaml is the
  deprecated location, and setting both is an error): writes only to the worktree, a private
  TMPDIR and `verify_writable`; the worktree is fingerprinted before and after checks; mutating tested inputs invalidates evidence. Both auto and strict refuse unavailable confinement; strict TCP requires Landlock ABI 4+. Native Windows is observer-only; use verified WSL2 for execution. Never weaken this
  setting yourself, and treat any `.aok/settings.yaml` change in a diff as a security change.
  On macOS (Seatbelt) a check also cannot write the repository's git config, `config.worktree`,
  `hooks/` or `info/`, and cannot read any configured account home, the registry's `homes/` and
  `credentials/`, any `credential_paths` entry, `~/.codex/auth.json`,
  `~/.claude/.credentials.json`, `.aok/orchestrator.yaml` or `.aok/accounts.yaml`. Claude agents'
  Read tools and Bash sandbox are denied the same credential paths. Landlock (Linux) restricts
  writes only, so a Linux check can read them.
- Git config is code the bridge would run (`core.fsmonitor`, filters, hooks). After every run the
  bridge hashes the repository's config, `config.worktree`, hooks and `info/attributes` from disk
  before any git call; a change BLOCKs the task without running git, and while it is still on
  disk execute/resume are refused and `health` is NOT OK until a human restores it. Bridge git
  calls run with `core.fsmonitor=false` and `core.hooksPath=/dev/null` (via `GIT_CONFIG_*`),
  `--no-ext-diff --no-textconv` and a scrubbed environment.
- The bridge starts processes with argv lists only, scrubs credential-shaped env vars, kills the
  whole process group on timeout or cancel, and redacts secrets from stored output.
- Path rules are checked twice: at task creation (traversal, absolute paths, symlink escape,
  protected files) and after the run (every changed file, HEAD unchanged), for every adapter.
  Files an earlier attempt touched are judged against the task's first baseline, so what it left
  out of scope stays a violation (`left by an earlier attempt: …`) until restored.

Human approval is required before: production deployment, destructive file operations,
migrations touching real data, changes to authentication or secrets, financial transactions,
external publishing, or anything irreversible. Mark such tasks `risk_level: high` and tell the
user the exact command they must run. Ask; never infer consent from silence or from model text.

Accounts:
- Each account is a named auth home (`CODEX_HOME` for openai, `CLAUDE_CONFIG_DIR` for
  anthropic, a whole `HOME` for google/agy; opencode has only its global login), created by a
  human with `aok account-add <name>` (machine-wide, under `~/.agent-bridge/homes/`)
  or `aok account-login <name>` (or `codex-switch home add <name>` for Codex): a fresh
  login, never a copy of another profile's tokens. An account without `home` uses the inherited
  global login read-only. Homes must lie outside the project and outside `~/.codex` /
  `~/.claude`; two accounts never share a home. `account-add` and `account-remove` are
  human-only; `account-use` only prints shell lines and Claude does not run it for the user.
  claude-switch and codex-switch profiles hold copied tokens: list them, never use them.
- A project uses an account by declaring it under `orchestration.accounts` in settings:
  a `login: <name>` for a machine registry login or an inherited official provider sign-in. Its limits live there, so a project need is
  never solved by changing machine-wide settings. When telling a human where to change an
  account, name the file the bridge's error or `config-check` names; `config-migrate` and
  `project-account-*` are human-only.
- A task stays on its agent and account; retries and resumes stay on it. Two things can move
  it, both starting a new session: a human (`aok reassign <id> <agent>`), or the bridge
  itself when the user enabled quota fallback (only to the configured candidates, logged as an
  `account_auto_switched` event). Claude never moves a task or edits that config.
- Quota comes from the latest `rate_limits` event in a Codex account's session rollouts, or the
  limits a CLI reported on its last run through the bridge; `UNKNOWN` without either. A QUOTA
  or AUTH pause marks the account unavailable: report it to the user. AUTH never triggers a
  switch.
- A `credential: keychain` token lives in the macOS login Keychain (service `aok`); a
  `credential: file` token (Linux) in `~/.agent-bridge/credentials/<account>`, which the bridge
  reads only when it is a regular `0600` file the user owns in a `0700` directory. Claude never
  runs `aok account-set-token` and never runs `security find-generic-password` for it;
  the bridge reads it only to build that account's run env or check it. Tokens never go in a
  shell profile; `token_env` is legacy and `config-check` warns about it. The bridge drops
  `AGENT_BRIDGE_CLAUDE_*_TOKEN` variables from its own environment at start, redacts every
  loaded secret's exact value from stored output, and on Linux sets itself non-dumpable; a
  process running as the same user remains the limit.
- Never read, print, copy or log `auth.json`, `.credentials.json`, `~/.codex-accounts/*`,
  `~/.agent-bridge/homes/*`, `~/.agent-bridge/credentials/*`, `~/.gemini/antigravity-cli/*`, an account home's credentials or
  any token. For agy the bridge checks only the token file's size and mtime, never its content. The bridge reads only
  `<codex_home>/sessions/**/rollout-*.jsonl`, and only their `rate_limits` field.
