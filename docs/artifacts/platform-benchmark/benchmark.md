# Python versus Go: measured decision and process-identity optimization

**Decision: keep the Python runtime and native provider adapter boundaries.** Do not rewrite the
existing runtime in Go. A narrowly scoped Go helper is a future option only for a demonstrated
hot path after simpler optimizations; it must pass an independently specified parity/security
suite. Current measurements establish a useful improvement within Python without a rewrite.

## Evidence and scope

- Measured on Linux x86_64 kernel 6.18.64, 9 CPUs visible, Python 3.12.16, Git 2.56.1,
  Go **1.24.11** (official 78,702,669-byte archive, verified SHA-256
  `bceca00afaac856bc48b4cc33db7cd9eb383c81811379faed3bdbc80edb0af65` from
  [Go's release metadata](https://go.dev/dl/?mode=json&include=all)).
- The source is the actual UI-stack Git snapshot `d7ee7241a33859bb0e5ce20c7c244793883600c5`
  (tree identical to remote UI core `127f7cffa9c00b5b06b39a847b45f02879c15fff`), not an
  invented algorithm. Clone the pinned checkout without hardlinks; modify only throwaway fixtures.
- The **real** fixture has 251 tracked files (7.23 MB source); the **scaled** fixture replicates
  real tracked contents 12 times, 3,263 tracked files (~94 MB working files). Both exercise an
  edited/mode-changed tracked file, a deleted tracked file, untracked names with spaces and
  Unicode, symlinks, and ignored inputs. The scaled fixture is synthetic, not a new real repo.
- Python targeted benchmark invokes the real `bridge.review._inventory + _fingerprint`.
  The Go comparator performs the same inventory and raw SHA-256/file-mode/index identity for
  ordinary files, symlinks and missing files; both produce identical canonical digest/file counts
  in every measured repetition. Both fail the assume-unchanged negative control on both fixtures.
  Go explicitly refuses submodules and malformed UTF-8; it is **not** a complete verifier.
- Five new-process runs per arm; three four-scan processes per arm, discarding first scan
  from warm median (nine warm observations). Interleaved deterministic ordering, no disk-cache
  flush. Cold means process startup, not cold storage. Wall and CPU of measured children
  recorded independently; peak RSS is OS rusage, not concurrent process-tree memory.
- No actual models, credentials, live APIs or billed tokens. This is architecture and runtime
  overhead evidence, not a model/provider quality or platform certification.

Full raw per-repeat values: [results.json](results.json). Reproduction: [source/](source/).

## Matched inventory + raw fingerprint

| Fixture | Python warm scan median | Go warm scan median | Python / Go | Git calls per scan (both) | Python / Go warm RSS |
|---|---:|---:|---:|---:|---:|
| Real (251 tracked files) | 19.06 ms | 9.44 ms | 2.02× | 1 | 34.3 / 14.1 MiB |
| Scaled (3,263 tracked files) | 268.76 ms | 134.61 ms | 2.00× | 1 | 36.8 / 14.1 MiB |

| Fixture | Python cold scan | Go cold scan | Python cold process wall | Go cold process wall |
|---|---:|---:|---:|---:|
| Real | 21.10 ms | 13.03 ms | 175.5 ms | 14.3 ms |
| Scaled | 263.45 ms | 121.54 ms | 445.9 ms | 123.0 ms |

Process startup comparison reflects the actual Python module import graph versus a very small
Go executable, **not equivalent whole-application startup**. Both use Git CLI once; switching
language does not reduce Git subprocess count in the matched path.

Four independent cold subprocess workers scanning the same read-only fixture (3 batches;
not running AI agents):

| Fixture | Median batch wall Python / Go | Summed child CPU Python / Go | Median per-child peak RSS Python / Go |
|---|---:|---:|---:|
| Real | 203.0 / 19.0 ms | 746.1 / 60.8 ms | 34.3 / 14.1 MiB |
| Scaled | 501.1 / 194.1 ms | 1823.8 / 730.3 ms | 35.8 / 14.1 MiB |

Each batch launches **4 Git subprocesses in both languages**. These numbers do not establish
multi-agent throughput or memory behavior on Windows/macOS.

## Actual whole Python evidence path (more work than Go comparator)

| Fixture | Manifest warm | Snapshot warm | Git manifest / snapshot |
|---|---:|---:|---:|
| Real | 22.25 ms | 31.27 ms | 3 / 7 |
| Scaled | 291.51 ms | 330.62 ms | 3 / 7 |

Full manifest also binds protected and ignored files and Git internals. Snapshot creates a
patch tree in a private evidence object database; Go comparator does neither. **Do not**
compare the full Python measurements directly against scoped Go as if semantics matched.

## Actual dashboard scale probe and optimization

Ran actual `bridge.progress.snapshot` with independent Git project/SQLite databases, 32
valid synthetic task records per project and one live harmless runner per workspace, using
the existing Store state machine. Three separate worker processes run six polls each; first
poll is a cold topology/data-cache sample, warm polls remain below the existing 10-second
topology-cache TTL. All snapshots matched projects/tasks/active counts and did not report
a spurious dead runner. No model/provider activity. Raw
[before](dashboard-results.json) and [after](dashboard-after-results.json).

| Project count | Warm wall before → after | Warm CPU before → after | Warm Git calls | Warm ps calls before → after |
|---:|---:|---:|---:|---:|
| 1 | 3.14 → 0.79 ms | 3.21 → 0.79 ms | 0 | 1 → 0 |
| 8 | 24.51 → 6.16 ms | 24.91 → 6.16 ms | 0 | 8 → 0 |
| 24 | **65.62 → 17.09 ms** | **66.79 → 16.94 ms** | 0 | **24 → 0** |

At 24 projects (768 tasks), warm poll wall time fell about **74%** and CPU about **75%**
without changing language, cache freshness or liveness checks. Peak RSS was unchanged
(39.95 → 39.93 MiB). Cold first poll fell 160.64 → 115.07 ms; Git remained 48 calls, while
ps fell 24 → 0. The remaining cold cost is principally topology/data discovery; further
optimization needs evidence, not unsafe identity caching.

Implementation: Linux uses boot UUID plus /proc stat field 22 (parsed after final comm
parenthesis); new Windows records use creation FILETIME via OpenProcess/GetProcessTimes.
macOS native path unchanged. Legacy Linux ps timestamps remain comparable on demand; unknown
or incomparable identity does not prove the owner dead or authorize a kill. Force escalation
rechecks a still-live PID before force. Focused tests **30 passed, 1 skipped**; additional regression suite covering dashboard, account ledger, process utilities, liveness, recovery and orchestration **130 passed, 1 skipped** (overlapping focused cases). The Windows
actual GetProcessTimes test intentionally skipped on Linux. Native Windows functional verification
is **BLOCKED pending a Windows runner**. Legacy timestamps retain second-resolution ambiguity;
POSIX killpg and Windows taskkill are PID-addressed, so identity-check plus group-kill is
not formally atomic against a process-exit/reuse race. Stronger job-handle/pidfd-aware process
tree ownership would be a distinct design change.

## Distribution and maintainability

Measured the current source snapshot: 26 Python runtime modules, 12,088 Python runtime lines,
20,921 Python test lines; runtime includes MCP schema/protocol, SQLite/WAL/state, platform
locking/sandboxing, CLI, terminal UI, Web HTTP/JS, authorizations and provider adapters.
3 direct Python dependencies; 38 actually installed distributions including the kit in a
clean locked `uv sync --no-dev --offline` environment. Actual pure-Python wheel: 234,003 bytes.
The clean runtime venv contains 42,485,656 apparent bytes in regular files **excluding
symlink targets**; Python interpreter is linked from the host. This is not a standalone package
size. The 190-line Go comparator compiled with CGO off and stripped debug symbols is 2,232,504
bytes; this is **not** a substitute for the complete Python installation. Go runtime ports also
need SQLite (native linking or a compatible Go driver), MCP protocol, terminal/web UI,
native Windows/macOS/Linux process and sandbox support, credential handling and hundreds of
regression scenarios. Git and authenticated native provider CLIs remain external dependencies
under either language.

| Option | Benefits | Principal cost / risk | Decision |
|---|---|---|---|
| Keep Python + packaged CLI | Existing tested application, small wheel, uv-managed dependencies; immediate targeted wins | A host-managed or bundled Python runtime; imports on short-lived CLI invocations | **Adopt** |
| Full Go rewrite | Smaller comparable utility binaries and faster cold start; native packaging potential | Not measured end-to-end. Entire agent orchestration, persistence, MCP, security, provider compatibility and platform semantics need reimplementation/requalification | **Reject now** |
| Hybrid Go helper | Potential 2× inventory throughput, lower isolated RSS for a narrow helper | FFI/IPC and cross-platform artifacts; duplicating security/verifier semantics and config increases maintenance; measurable gain only if inventory dominates | **Defer** pending traces/threshold |
| Web-only | Thin cross-platform UI, browser install friction low | Does not grant shell/Git/provider credentials or process/filesystem ownership | **Web UI over local runtime**, not browser-only executor |

Go is a utility candidate, not a solution to provider installation. A 12,088-line security-
sensitive rewrite is unjustified by a roughly 10 ms warm savings on this repository or a
~134 ms saving on a ~94 MB synthetic worktree, particularly when model calls and E2E may take
seconds/minutes. Avoid changing the language until workloads demonstrate the actual p95
bottleneck and a replacement matches every security/behavior gate.

## Reproduction (Linux/POSIX)

From this artifact directory with the exact Git source checkout and its locked Python environment:

```sh
uv sync --locked
PY=/absolute/path/to/kit/.venv/bin/python
GO=/absolute/path/to/official/go/bin/go
REPO=/absolute/path/to/pinned/kit
"$PY" source/benchmark.py --repo "$REPO" --go "$GO" \
  --work /tmp/kit-bench-unique --out /tmp/kit-results.json
"$PY" source/dashboard.py --repo "$REPO" \
  --work /tmp/kit-dashboard-unique --out /tmp/kit-dashboard.json
```

Use new scratch paths for each run. To measure the process-identity improvement, run the
second command against the unmodified and patched snapshots separately, keeping scale and
fixture semantics fixed. Results may vary with host load; no forced GC or disk cache flush.
The Go comparator requires POSIX stat metadata. The benchmark driver requires POSIX wait4
and symlinks. Neither certifies Windows. No paid/model credentials needed.
