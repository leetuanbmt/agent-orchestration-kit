# Integration surfaces — verification evidence

Base: UI stack commit `dccb0996cd5e6890934e22bf6f7ceb8049d67ed0`. Linux
local test environment. This workstream stages project-specific adapters
and introduces a typed SDK; it does not claim installation in a vendor host.

## Outcomes

| Gate | Result | Evidence |
|---|---|---|
| Workspace exports for Claude, Codex, Antigravity, OpenCode V2, generic | VERIFIED (local generation) | Parse manifests; check exact project pin/command and canonical skill bytes |
| Claude, Codex, Antigravity plugin exports | VERIFIED (local generation) | Parse manifest and MCP config; validate identical copies of canonical skill and reference payloads |
| Tamper-evident pack payload checks | VERIFIED (local generation) | Verify SHA-256 of each payload file in emitted manifest |
| No overwrites, symlink output, repository modifications, unsupported formats | VERIFIED | Negative cases and before/after project filesystem |
| SDK create/execute/verified outcome/review/result | VERIFIED (fake-provider E2E) | Existing real local runner, subprocess and verification command in an isolated Git repo |
| SDK high-risk task must await human approval | VERIFIED (fake-provider E2E) | Review reaches APPROVED, not DONE; no public human approval method |
| SDK ownership, close/park, native Windows policy | VERIFIED (Linux fixture and platform simulation only) | Duplicate owner refused, active run becomes PAUSED, observer cannot create task and skips recovery |
| Independent CLI, stdio MCP, package install and full regression | Parent combined branch gate | Existing CLI/MCP service and packaging, tested separately |
| Native provider install/discovery/auth (Claude, Codex, Antigravity, OpenCode) | BLOCKED | No authorized real provider CLI sessions in this environment; generation and fake subprocesses are not native proof |
| macOS, native Windows, WSL2, browser and remote systems | BLOCKED for native integration | No execution evidence on those hosts in this workstream |

Executed on Linux:
```text
python -m pytest -q tests/integration/test_integration_exports.py tests/integration/test_sdk.py
..............                                                           [100%]
14 passed in 3.65s
```

The test uses an isolated Git repository with real deterministic checks and
fake local Codex provider subprocesses. It is not evidence of live AI model
quality, a platform-specific provider install, or UI plugin discovery.
No credential or global host configuration is copied into generated packs.
Host format sources, setup steps and exact support limitations are documented
in [Integration surfaces](../integrations.md).
