# Cross-platform implementation evidence

Stack base: PR #83 final head `dccb0996cd5e6890934e22bf6f7ceb8049d67ed0`.
The user selected **Python** as the retained production core. Go is evaluated solely in the
[benchmark](platform-benchmark/benchmark.md). Comparable inventory workload was approximately
2x faster in the Go comparator, but does not include full runtime security, SQLite, MCP, UI,
providers and recovery. No Go dependency or second runtime was introduced.

## Runtime changes and evidence

| Finding | Implementation and verified local evidence |
| --- | --- |
| Windows unsafe native execution | Central host capability policy; CLI/MCP/service/SDK/Web/TUI refuse unsupported execution. Native Windows observer and WSL2 are distinct. Linux simulation only pending real Windows runner. |
| Verification fallback / old kernel strict network | Auto refuses unavailable confinement; strict refuses Landlock ABI <4; explicit none still an owner configuration on supported hosts. Regression with simulated backend, no claim that this nested cloud sandbox can run native agents. |
| Process identity and subprocess cost | Linux boot-id + proc start ticks; Windows GetProcessTimes; legacy identity comparison supported, known mismatch/unknown never authorizes orphan kill. Dashboard (24 worktrees/768 tasks) 65.62→17.09 ms median warm (74% faster), 24→0 ps subprocesses, actual controlled Linux workload. |
| SQLite URI / special paths | Escaped read-only URI; real path with `#` and `%20` tested. |
| Case-insensitive protected aliases | Restrictive paths normalized/case-folded; allowed scope remains exact. Portable drive-qualified paths refused. |
| Installer safety | Private POSIX backups, atomic replacement, journal before writes, interrupted upgrade and abrupt-process-exit recovery; refuse independent edits. Linux focused 22/22. Native Windows ACL/host execution not claimed. |
| Verification output memory | Streaming drain with 1 MiB evidence cap; overbudget output discarded, check cannot pass. No truncated credential fragment stored. |
| Evidence patch stat cache | Deterministic same-size/mtime hidden edit reproduced; rebuild private patch index from stage identities rather than real index stat cache. Focused isolated evidence suite 83/83. Correctness costs one extra Git subprocess per snapshot. |
| Recovery scan | Query active/orphanable review rows directly, not newest 10,000 history. |
| Integration | New canonical export packs for Claude/Codex/Antigravity/OpenCode/generic, typed local async SDK, CLI/MCP share service. Native plugin discovery/auth still not verified. |

## Platform / interface gate

- Linux wheel build, install and managed update, idempotent init, CLI/MCP/SDK inspection,
  loopback HTTP/read-only Chromium and uninstall tested on isolated temporary repositories.
  Locked cached dependencies used locally; fresh online resolver/other OS tests use hosted CI.
- Windows native observer, installation, real Chromium, process identity and journal recovery
  have an explicit hosted smoke job. Native Windows agent execution, Windows ACL/child-tree
  containment and WSL2 execution with authenticated providers remain BLOCKED until actual evidence.
- macOS and Linux existing native host suites include fake-provider execution, scope and recovery;
  fresh exact-head hosted results are required for this branch.
- Standalone/remote Web and native multi-provider execution require separately authorized, tested
  execution hosts; no SaaS/anonymous remote execution was added.
- Browser visual baselines from #83 were verified independently on macOS and Linux. The platform
  branch retains them and runs its normal browser regression.
