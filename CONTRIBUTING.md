# Contributing

Thanks for helping improve agent-orchestration-kit. Bug reports, documentation fixes, tests and
new adapters are all welcome.

## Set up

```bash
git clone https://github.com/leetuanbmt/agent-orchestration-kit.git
cd agent-orchestration-kit
uv sync --locked            # project-local .venv, Python 3.12+
uv run aok --help
```

## Run the checks

```bash
scripts/check.sh            # full suite against fake agent CLIs: no logins, no quota
scripts/check.sh --e2e      # also the end-to-end suite (CLI, MCP server, web dashboard in Chromium)
scripts/check-linux.sh      # native-capable Linux Docker preflight where available
```

The end-to-end browser tests require pinned Node/Playwright/Chromium; skipped tests are not
verified coverage. CI runs core Ubuntu/macOS, Windows observer checks, Ubuntu QA and browser
dogfood; path-filtered Desktop, mobile and Runtime Native workflows add platform jobs. See
[local E2E runbook](docs/qa/local-e2e.md) and [current release QC](docs/qa/current-release-qc.md).
Use disposable local fixtures to preflight an exact candidate before a separately authorized
hosted run. Never rerun an identical failure or change assertions to green a build.

Smoke tests against the real Codex, Claude, opencode and agy CLIs are opt-in and use your quota;
the commands are in the README under *Development and testing*.

## Conventions

- **Branches.** `develop` is the integration/QC branch; `main` is the release branch. Base work
  on the latest relevant merged develop commit, or the preceding unmerged candidate when
  stacking dependent PRs. Open integration PRs against the intended preceding branch or develop;
  promote to main only after explicitly authorized release verification. No automatic merge or CI rerun.
- **Tests.** New behaviour comes with a test. Each test function carries the comment block used
  across `tests/` (`# @pt.id`, `@pt.item`, `@pt.condition`, `@pt.expected`, `@pt.target`,
  `@pt.method`, `@pt.legacy`). Use the fake CLIs in `tests/fakes/` instead of real agents.
- **Changelog.** Add an entry under *Unreleased* in `CHANGELOG.md`.
- **Docs.** Backfill current README (EN/VI), relevant design/configuration and verification maps
  with actual source changes, user journeys, evidence and state. Keep historical evidence
  immutable and link newer receipts. Do not infer visual or release acceptance from green tests.
- **Local QC only.** On a QC-only workstation, keep all disposable checkout/build/AVD/evidence
  under the project's ignored `.workspace/`. Do not modify a developer's active checkout;
  implementation and commits occur in the approved development environment. See the [runbook](docs/qa/local-e2e.md).
- **Security-sensitive code.** Changes to path checks, verification, approvals, account handling
  or process control need a test that fails without the change. Never weaken a check to make a
  test pass.
- **No credentials.** Never commit tokens or auth files, and do not paste `aok health`
  output from a real machine into issues: it lists your account names.

## Working on this repository with Claude Code

The repository uses its own bridge: `CLAUDE.md` and `.claude/rules/` tell a Claude Code session
to delegate code changes to the configured executor through `aok` and to review the
evidence before approving. If you use Claude Code here, that workflow applies to you too.

## Reporting bugs

Open a [GitHub issue](https://github.com/leetuanbmt/agent-orchestration-kit/issues) with what you
ran, what you expected and what happened, plus your OS and the versions from `aok health`
(the `adapters` section). Remove account names, paths and anything token-like first.
