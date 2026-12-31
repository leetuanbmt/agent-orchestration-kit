# ADR and release evidence: optional, explicit provider runtimes

## Decision
Retain Python orchestration and existing provider adapters, approvals, task state and evidence. An AOK install **does not install any provider**. The operator selects only the tools used by the project's workflow.

Three acquisition modes: (1) AOK-managed unmodified open-source native package from a pinned official stable release with trusted published digest; (2) explicitly adopted external vendor executable, machine-local path+digest pin; (3) ordinary trusted external PATH discovery. An adopted/managed invalid identity fails closed; project YAML/JSON cannot authorize arbitrary binaries. No alias, silent installation, automatic update, login brokering, shell installer execution, copied provider tokens, anonymous remote API or hidden API billing.

Managed Codex/OpenCode use GitHub release metadata (canonical repositories and asset names, HTTPS redirects restricted, bounded downloads, explicit version, size/SHA256, regular files only, path/case collision checks, expansion caps). Private immutable packages retain helper files and verify every package component against an install receipt, with identity-keyed hash cache. Explicit activation/rollback preserves prior installed versions; a failing adoption transition restores the selected pointer. AOK manages execution eligibility, not vendor subscription entitlement or permission provenance. Claude and AGY remain official vendor-managed installs; the official Claude signed manifest and AGY installer differences require a vendor-reviewed acquisition contract before automatic packaging. Adopt a trusted installed executable without modifying PATH. No Node prerequisite for the two managed native packages. AGY and OpenCode remain read-only until their write containment is separately verified. Codex-only and Claude-only config templates avoid requiring multiple providers; Claude's opt-in writes and Bash-off policy remain.

Alternatives rejected: rewrite in Go (does not eliminate vendor/Git subprocesses); raw model API/SDK replacement (different auth/billing/tool/session policies; would require new execution security and live parity); bundle every proprietary binary or opaque shell script (supply-chain, licensing, upgrade and platform risks). MCP exports remain opt-in local client integrations; never install arbitrary remote MCP servers or forward provider credentials to them. See [provider research](runtime-provider-research.md), [code audit](runtime-code-audit.md), [security audit](runtime-security-audit.md).

## Implementation and evidence
- Independently reproduced and corrected checkout-controlled binary execution in read-only discovery, inherited ambient credentials and loader variables, relative PATH/cwd executable ambiguity, orphan processes after failed callbacks, malformed/oversized protocol stream false PASS, and duplicate/irrelevant global Codex health probes. Explicit secret-bearing account verification is requested; passive listings do not transmit selected secrets. Official status commands distinguish UNKNOWN, logged-out and login-ready. Account native login still belongs to the chosen user's vendor CLI. PATH discovery is user-host trust, not proof of vendor license or provenance; machine-private state is not an OS boundary against arbitrary same-user code. Explicit project execution still assumes owner-approved account/credential and env-allow policies; no claim of fully safe arbitrary untrusted projects.
- Real Linux native acquisitions: Codex 0.180.0 (199,672,769-byte compressed upstream asset, 44 files) and OpenCode 2.7.0 (131,118,988-byte compressed, one file), exact vendor SHA256, extraction, required help flags and version, selection/reactivation. No login or live inference. Official no-login status checks on isolated homes: Codex exit 1 Not logged in, OpenCode JSON empty array with exit 0. Native macOS acquisition is an additional hosted gate; Windows remains observer-only with WSL2 local execution separately unverified. Vendor packages are never redistributed by AOK.
- Real-project dogfood: disposable checkout of develop d8d108c, one deterministic fake Codex provider only; actual aok init, create, execute, verify exact docs file content and review observed READY → REVIEW → DONE. No model or provider-auth claim. Explicit fixture-only sandbox none because cloud nested verifier unavailable.
- Linux unit/platform suite: 422 passed / 8 skipped before final trust regressions. Focused test suite 145 passed; subsequent activation/unsafe-extra-file/root-scope tests passed, final exact-head hosted CI is required. Executor differential: 9/9 direct subprocess tests; baseline/candidate identical failure set in sandbox-restricted environment, not a claim that failed tests passed.
- Independent audit found additional blockers (activation failure mutation, unexpected FIFO/dir, credential CLI missing root); corrected, independent focused verification 51/51 PASS. Final receipt hardening validates on-disk metadata and package before committing active pointer; added negative regression.

## Benchmark
Same actual Git project fixture, real subprocesses with deterministic provider, three independent repeats. See raw [baseline](runtime-benchmark/baseline.json), [integrated](runtime-benchmark/integrated.json), [harness](runtime-benchmark/runtime_benchmark.py).

| Accounts | Health before → after ms | Subprocesses before → after | End task ms before → after |
|---:|---:|---:|---:|
| 1 | 86.0 → 54.4 | 4 → 3 | 167.1 → 144.6 |
| 4 | 148.7 → 115.5 | 7 → 6 | 166.0 → 167.0 |
| 6 | 143.4 → 138.0 | 7 → 7 | 160.0 → 149.4 |

Each task still launches 41 children (39 Git, one provider, one verifier). Retain security-sensitive Git verification; do not misreport a speedup in unmeasured native inference or token cost. Official AGY auth probe adds one child versus old insecure token-file heuristic; account list at 4/6 accounts increases ~69→84 and 113→127ms. Doctor remains zero subprocesses, adds ~2ms for trust/inventory. Parent peak RSS increases roughly 1–2 MiB. No stale auth cache; existing paired TUI listing eliminates redundant login calls. Node-free runtime installation removes a package-manager prerequisite for the selected managed provider but downloads hundreds of MB only on demand.

## Delivery and outstanding gates
- GitHub Actions QA-only E2E job preserves the standard check and removes redundant core execution; official native-runtime acquisition job only on runtime paths or manual invocation. CircleCI shadow pilot configuration validated statically; connected real run, pricing and parity remain BLOCKED. Keep GitHub Actions until measured parity/speed.
- Live authenticated model execution and quota/billing, actual macOS/Windows/WSL2 runtime capabilities, remote Web, vendor-managed installs and native tool/plugin discovery must be verified on authorized environments before Production Ready. No API key/subscription secret or external connection is supplied, so do not infer a PASS from local fixtures or version checks.

## Provider CLI and doctor follow-up

The user-facing contract is now `aok provider` with the CLI product names
`claude`, `codex`, `agy`, and `opencode`; no old `runtime` CLI alias because
the feature was not merged. Internal provider identifiers, version paths and
account storage are unchanged. Authentication is an explicit interactive
native login into the default named account (or a specified existing account),
with an isolated home except OpenCode. Health probes use official status, not
inference, and skip credential-backed probes. Update selects only existing
AOK-managed runtimes; external/vendored upgrades remain vendor-owned. An
unsupported/missing vendor installer returns actionable instructions and a
nonzero result, not an installation PASS. Doctor shows a compact human
component view, optional provider authentication count and machine JSON;
it does not show fictitious Gemini API, remote MCP registry, or sandbox
execution success.

First hosted PR attempt: Linux/macOS standard suites each reported nine
failures; Windows observer and separate QA jobs passed. Six test scenarios
(four codex-switch fixture cases, TUI mock, verification executable mock)
needed fixture updates to model the new absolute-path and sanitized-env
contract. The status and API-key tests now explicitly model trusted discovery
and an actual isolated project. A genuine malformed-account health crash
was corrected without triggering a login probe or marking unknown auth PASS.
Native Linux passed; macOS native release acquisition hit GitHub API
HTTP 403 rate-limit. The native smoke now uses the workflow read-only token
only on the original GitHub metadata request, never on redirects, assets,
or runtime subprocesses. Exact new-head CI remains required.
