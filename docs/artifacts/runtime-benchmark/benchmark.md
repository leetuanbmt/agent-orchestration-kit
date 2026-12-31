# Runtime dependency and subprocess baseline (PR 86)

## Reviewed baseline

Commit `2a582a27aa8ec09feafeced2e07d7eac50fd3eff`. Offline Linux x86-64 kernel 6.18.64, Python 3.12.16, MCP 2.3.0, PyYAML 6.0.3, Textual 8.2.8, Pydantic 2.14.1, 9 logical CPUs visible. Three fresh worker processes per fixture; six polls per worker (18 samples per polling operation; three task runs per fixture). Real Bridge service, SQLite state, Git, native subprocess APIs, repository's existing protocol-speaking deterministic fake provider programs. Git fixture has 101 tracked Python files. One configuration has Codex only; four accounts span Codex/Claude/Antigravity/OpenCode; six add second isolated Codex and Claude accounts. One provider executes the same checked edit per fixture, without launching unnecessary providers. Isolated HOME, fixture credential markers only, minimal PATH, no real API/login/network.

Verification is explicitly configured to `none` **in the temporary benchmark fixture only** because the cloud kernel lacks available confinement; the deterministic known verifier checks one expected file. This is not evidence for production security or actual provider behavior. Every lifecycle independently validates the changed file, the persisted verification result and DONE state. All nine succeeded.

Reproduce with a Python environment containing candidate dependencies:

```sh
python docs/artifacts/runtime-benchmark/runtime_benchmark.py \
  --repo /path/to/checkout --output /path/to/new-results.json
```

Source and raw measurements accompany this report. Existing fake providers are invoked entirely offline. Preserve the fixture, provider count, Python version, OS and workload on rerun. Repeated warm calls share a Bridge; the first poll per process is included in raw measurements. Elapsed is per operation, CPU is parent and reaped-child deltas from POSIX getrusage. RSS is lifetime high-water mark (not instantaneous or additive memory). Direct child launches counted by audit hook include actual launched commands (not provider descendants). No cold CLI import timing in this dataset.

## Raw baseline summary

Median milliseconds; CPU represented as parent + reaped children, not resource percentage. RSS is worker lifetime high-water MiB. Counts are deterministic direct subprocess launches per operation.

| Accounts | Operation | Wall ms | CPU parent + child ms | Peak worker MiB | Spawns |
|---:|---|---:|---:|---:|---:|
| 1 | doctor | 0.21 | 0.21 + 0.00 | 34.69 | 0 |
| 1 | health | 86.01 | 3.60 + 81.82 | 34.69 | 4 |
| 1 | account list | 28.62 | 1.65 + 26.98 | 34.69 | 1 |
| 1 | agents | 27.41 | 1.40 + 26.12 | 34.69 | 1 |
| 1 | paired account+agents | 27.91 | 2.56 + 25.20 | 34.69 | 1 |
| 1 | task lifecycle | 167.12 | 68.38 + 101.69 | 35.70 | 41 |
| 4 | doctor | 0.17 | 0.17 + 0.00 | 34.65 | 0 |
| 4 | health | 148.65 | 5.62 + 142.81 | 34.65 | 7 |
| 4 | account list | 69.29 | 3.51 + 65.89 | 34.65 | 3 |
| 4 | agents | 72.96 | 4.25 + 68.99 | 34.65 | 3 |
| 4 | paired account+agents | 72.29 | 5.56 + 66.52 | 34.65 | 3 |
| 4 | task lifecycle | 165.96 | 64.50 + 98.96 | 35.65 | 41 |
| 6 | doctor | 0.17 | 0.17 + 0.00 | 34.62 | 0 |
| 6 | health | 143.37 | 5.79 + 136.99 | 34.68 | 7 |
| 6 | account list | 112.60 | 5.15 + 108.07 | 34.68 | 5 |
| 6 | agents | 108.63 | 5.76 + 103.60 | 34.73 | 5 |
| 6 | paired account+agents | 112.87 | 7.68 + 105.51 | 34.73 | 5 |
| 6 | task lifecycle | 160.02 | 63.81 + 93.84 | 35.62 | 41 |

No statistical inference about LLM cost or real providers can be made. Exact subprocess counts are a useful deterministic regression metric even when elapsed fluctuates with co-resident workloads. Fake provider startup includes Python interpreter startup, not actual vendor process costs.

## Findings

- `Bridge.health` runs global Codex version and login, then duplicate Codex version through adapter discovery. With Codex and three other adapters, 6 provider subprocesses + Git status every poll. Global Codex login is not the configured isolated account's auth; health should check only relevant accounts, report unavailable/unknown explicitly, and not require an unused provider.
- `accounts.discover` and `Bridge.list_agents` each synchronously check account login, scaling with account count. Existing `list_agents(logins=...)` reuses the paired listing result; it removes 1/3/5 redundant subprocesses for 1/4/6 accounts with no lost evidence. Antigravity checks marker metadata without spawning; OpenCode global auth listing, Claude and Codex spawn subprocesses.
- Polling cost is overwhelmingly child CPU; substituting Go for Python would not remove these launches. Use bounded presentation-only caching keyed by current executable/account identity and explicit freshness. A failed probe is unknown rather than authenticated. Explicit account verification, login/credential/config changes, and execution gates must not trust stale display results. Preserve security-critical Git checks; do not infer safe optimizations simply from count.
- Each complete verified task launches 39 Git commands (13 ls-files, 12 rev-parse, 5 config, 4 other, 3 diff, 2 write-tree), one provider invocation and one check. This workload does not grow with configured provider count; routing is selective. Git integrity, snapshot and approval gates dominate count; optimize only after separately proving worktree identity/scope/regression parity.
- Doctor's warm platform preflight uses 0 subprocesses here; it is not a bottleneck.

## Onboarding dependency inventory (same commit)

Direct runtime package dependencies: 3 (MCP, YAML, Textual); Pydantic is imported directly but obtained transitively through MCP. The existing locked full development environment has 42 distributions including AOK and pytest/development packages, approximately 57 MiB allocated for site-packages; these are not the production-only package footprint. Previous locked production wheel measurement exists in platform benchmark. The supported installation requires Git, uv (which provisions Python 3.12+) and the kit wheel/tool; a meaningful autonomous task additionally needs one compatible provider CLI and its own login. Codex and Claude can be used selectively, with Agy/OpenCode optional read-only adapters; external account switchers only supplement discovery and are not runtime requirements. Native Windows execution is currently policy-blocked; browser-only execution is a separate blocker, not a dependency issue.

Recommended order: keep Python and one runtime/one state owner; make unused provider dependencies truly optional; do not cache task authorization or login verification; reduce duplicate presentation probes and bound latency; test only the selected provider and explicitly report missing optional ones. Treat installer update, credential recovery and actual platform/provider pilots as independent verification gates.

## Interim service-only optimization

Applied service patch atop `37d82f8` in an isolated checkout. The login_status root keyword was shimmed locally for signature compatibility only; the final root-aware provider resolver is not part of this measurement. Raw `service-after.json` is tagged with this scope and patch digest. Same fixture and repeated workload; all nine tasks again reached verified DONE.

| Accounts | Health subprocesses before → after | Median health wall ms before → after | Median child CPU ms before → after |
|---:|---:|---:|---:|
| 1 | 4 → 3 | 86.01 → 54.93 | 81.82 → 51.86 |
| 4 | 7 → 6 | 148.65 → 116.37 | 142.81 → 111.35 |
| 6 | 7 → 7 | 143.37 → 140.77 | 136.99 → 134.60 |

Six accounts include two actual isolated Codex accounts; the second account is now correctly checked instead of the old unrelated global login. Duplicate version launch always removed. No stale auth cache introduced. Account list/agents counts remain identical, as does the 41-spawn verified task lifecycle. Health diagnostics tests (including fresh explicit verify, duplicate adapter elimination and no unused provider checking) passed 16/16. Wall changes for unrelated operations are not claimed as improvements. Full integrated rerun remains necessary after runtime trust and dependency changes.
