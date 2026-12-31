# Provider runtime dependency research

Scope: AOK repository snapshot `2a582a27aa8ec09feafeced2e07d7eac50fd3eff`, inspected read-only. Evidence from provider documentation and public release metadata; no account authentication, token retrieval, copying or provider inference was performed. Environment is Linux x86_64. PATH discovery found Codex, Python, uv, Git, Node and npm; Claude, agy and OpenCode were absent. This is availability evidence only; no native login or model execution is claimed.

## Decision

Keep the existing provider-neutral AOK orchestration and verification layer. Support three clear runtime states: external CLI installed and explicitly configured, optional AOK-managed *unmodified* runtime for providers with verified artifacts, and missing/unsupported runtime with exact remediation. Provider-specific runtime is optional; installing AOK must not install all agents or require Node.

Separate **runtime installed**, **provider authenticated**, **supported adapter capabilities**, and **real inference verified**. Do not infer auth from an auth file's existence. Use official CLI status or documented per-invocation credentials; absence of reliable status means UNKNOWN rather than signed-in. Never switch subscription traffic to billable API traffic silently. Do not copy or inspect session token files, forward secrets to browser, read private provider databases, pool accounts to bypass limits, or make a remote anonymous execution API.

## Provider choices

| Provider | User-owned native runtime | Direct programmatic/embedded alternative | Auth/billing boundary |
|---|---|---|---|
| OpenAI Codex | Native binary/CLI (Apache-2.0), subprocess `codex exec --json`, schema output, sandbox | Official stable Python `openai-codex` includes pinned Codex runtime/app-server (JSON-RPC); TS SDK; raw Responses API distinct | User's own native ChatGPT CLI login is official; API key bills OpenAI Platform separately. CI API key or explicitly provisioned Enterprise access token. OSS/local Sign in with ChatGPT is a *new* consent-scoped OAuth integration, not reuse of CLI token files. |
| Claude Code | Anthropic's unmodified CLI, headless `claude -p` with structured output | Agent SDK Python/TS runs native Claude Code binary; client SDK/API or Managed Agents is separate | End user authenticates in vendor binary using own credentials. Third-party product SDK use API/cloud creds; no third-party claude.ai login broker or collection/forwarding of subscription credentials. Under commercial terms for product packaging, preserve all original auth options. |
| Antigravity | Vendor native agy CLI, documented headless mode; interactive sign-in once | Official open-source `google-antigravity` Python package with platform wheels bundling Go localharness; official ACP protocol available | CLI account login uses own Google sign-in/quota; explicit Gemini Developer API key or ADC supported by CLI. Embedded SDK supports API key, ADC or local models, not CLI-subscription login. |
| OpenCode | MIT native executable (V2, `@opencode/cli` npm is optional); local run/JSON and service API | V2 client/server; adapter must target explicit version, V1 compatibility separately | Provider connection methods and billing depend on provider's own supported flow; do not extract tokens. V2 imports old credentials but stores newer ones in SQLite. Claude Agent integration still requires Claude Code binary. |
| MCP | AOK stdio server for separately authorized local clients | Streamable HTTP only if implementing full authentication, origin checks and project-scoped authorization | MCP is a tool protocol, not inference authorization, and does not turn a subscription into general API permission. |

Official sources:
- [Codex native installation and license](https://github.com/openai/codex), [authentication](https://learn.chatgpt.com/docs/auth), [noninteractive](https://learn.chatgpt.com/docs/non-interactive-mode), [SDK](https://learn.chatgpt.com/docs/codex-sdk), [app-server as an integration](https://developers.openai.com/blog/codex-as-a-platform).
- [Sign in with ChatGPT OSS/local](https://developers.openai.com/siwc/token-sharing-open-source), [app-server configuration](https://developers.openai.com/siwc/token-sharing-open-source/codex-app-server). Eligible requests require user authorization; paid/remote product access uses a separate interest process. Do not assume this covers every plan.
- [Claude Code commercial/legal conditions](https://code.claude.com/docs/en/legal-and-compliance), [Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview), [native setup](https://code.claude.com/docs/en/setup), [Claude API](https://platform.claude.com/docs/en/api/overview). Claude Code may be offered as an unmodified binary under stated commercial conditions, explicitly distinct from prohibited programmatic reuse of claude.ai login credentials.
- [AGY installation/auth](https://antigravity.google/docs/install/), [headless](https://antigravity.google/docs/cli/headless/), [CLI reference](https://antigravity.google/docs/cli/reference/), [SDK startup](https://antigravity.google/docs/sdk/quickstart/), [SDK auth](https://antigravity.google/docs/sdk/authentication/).
- [OpenCode source](https://github.com/anomalyco/opencode), [V2 CLI commands](https://opencode.ai/docs/cli/commands/), [providers/auth](https://opencode.ai/docs/cli/providers/), [migration](https://opencode.ai/docs/migrate-v1/).
- [MCP transports](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports), [MCP authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization).

## Node-free managed release installation

### Public release availability: metadata and two Linux archive downloads verified; execution NOT verified

Anonymous HTTPS fetch of `https://api.github.com/repos/openai/codex/releases/latest`, `https://api.github.com/repos/anomalyco/opencode/releases/latest` completed successfully. Both report stable releases (draft=false, prerelease=false). Asset digests below reflect response at research time; pin to tag and revalidate, never hardcode a moving latest tag. Both contain platform-native packages; requiring Node just to install these is unnecessary.

| Repo/release tag | Target | Exact asset | SHA-256 from GitHub metadata |
|---|---|---|---|
| openai/codex rust-v0.180.0 | macOS ARM64 | codex-package-aarch64-apple-darwin.tar.gz | 5f97f7d00c22de7823bfd2da5561a0f76c444749b7b0917fd6ffaa33831934b1 |
| same | macOS x64 | codex-package-x86_64-apple-darwin.tar.gz | e3f772f590c2faf3bfee44c96b3c24f6491cc5b142356a32a567110afede27de |
| same | Linux ARM64 | codex-package-aarch64-unknown-linux-musl.tar.gz | bb96fb69894e0047233cb116a231cb14048c48245dd3a78cc4133925e5c580d8 |
| same | Linux x64 | codex-package-x86_64-unknown-linux-musl.tar.gz | 2cb8bcc392ab7d5a18e767bbd7350fbd88d499ada25d6ba7baaf33dc10b70cb2 |
| same | package checksum manifest | codex-package_SHA256SUMS | 97feec06039bf98bfc09b38d3ee88e713e1ad1649f3bd5061cc2280100f340fc |
| anomalyco/opencode v2.7.0 | macOS ARM64 | opencode-darwin-arm64.zip | 241b846a3008c6b5ca091f50d9cedcfcebd21b298d51e9b83c451bb2821a055c |
| same | macOS x64 baseline | opencode-darwin-x64-baseline.zip | 9bcce90660ab5f1e95e255d6f4fb7c4eaabfbd521fedd701e72d24b6bfa5c2bd |
| same | Linux ARM64 glibc | opencode-linux-arm64.tar.gz | 15ed34ebf68256a86b808ccbd99d32e9ab654186487c06d8199acb662edb498a |
| same | Linux x64 glibc baseline | opencode-linux-x64-baseline.tar.gz | da3079ad0a80fa2c4c751ac5a14e1d6f7877f2529cbc417a039fe563e7171c60 |
| same | Linux ARM64 musl | opencode-linux-arm64-musl.tar.gz | f20b75477ccf5240b260adece64540e8b597f7999ee1ff7c0eee8fa029814202 |
| same | Linux x64 musl baseline | opencode-linux-x64-baseline-musl.tar.gz | 36e0e3b5ab6675c37cbbb5311b46c295526e64d3bff998725e2dffe44f352383 |

Sources: [Codex exact release](https://github.com/openai/codex/releases/tag/rust-v0.180.0), [Codex exact API](https://api.github.com/repos/openai/codex/releases/tags/rust-v0.180.0), [OpenCode exact release](https://github.com/anomalyco/opencode/releases/tag/v2.7.0), [OpenCode exact API](https://api.github.com/repos/anomalyco/opencode/releases/tags/v2.7.0). Codex package archive sizes 178–201 MB, OpenCode zip/tar 115–131 MB; make downloads individually opt-in, not part of AOK install. Avoid single-binary Codex archive when app-server/helpers require package layout. GitHub digests provide publisher-release metadata integrity, not detached independent signatures; distinguish this from signed verification. Native Windows Codex packages exist, but AOK native Windows remains observer-only until independent containment/recovery passes.

Current public OpenCode V2 Unix installer source uses a platform-specific npm tarball directly over HTTP (without invoking Node) and extracts `package/bin/<binary>`; it does not verify an expected artifact digest in the observed script. Prefer the checked GitHub archive contract for AOK-owned installs.

Official standalone Codex installer uses release metadata from releases.openai.com with GitHub fallback, validates package SHA256 manifest, manages versions and links package `bin/codex` into user bin directory; source [install.sh](https://github.com/openai/codex/blob/main/scripts/install/install.sh), [tests](https://github.com/openai/codex/blob/main/scripts/install/test_install_sh.py). Prefer exact versioned release + upstream package checksums over running floating remote scripts automatically.

Claude native installation is Node-free. [Setup](https://code.claude.com/docs/en/setup) documents stable/version argument for `https://claude.ai/install.sh`, Unix launcher `~/.local/bin/claude` into `~/.local/share/claude/versions/`, native Windows PowerShell/CMD installer, and `claude update`. Keep vendor-managed, unmodified; do not intercept login. If distribution is permitted under vendor terms, verify exact release using signed manifest at `https://downloads.claude.ai/claude-code-releases/{VERSION}/manifest.json` and `.sig`, official key [claude-code.asc](https://downloads.claude.ai/keys/claude-code.asc) fingerprint `31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE`; signature supported since 2.1.89. Compare platform binary SHA256 to `platforms.<platform>.checksum`. macOS notarized signed and Windows Authenticode signed. No arbitrary private-prefix native installer flag established here; signed apt/dnf/apk repositories are alternatives but system-wide and not appropriate as default AOK automation.

AGY native installation is Node-free. Vendor installer [Unix](https://antigravity.google/cli/install.sh), [Windows](https://antigravity.google/cli/install.ps1) supports `--skip-path --skip-aliases` to leave profile/aliases untouched. Default Unix `~/.local/bin/agy`, Windows `%LOCALAPPDATA%\agy\bin`, update via `agy update`. [Official setup](https://antigravity.google/docs/install/), [troubleshooting](https://antigravity.google/docs/cli/troubleshooting/). Documentation alone does not establish the current bootstrapper contract. Direct HTTPS read of the published Unix script (no execution) showed `-d/--dir <path>` and SHA512 digest verification from the vendor updater's HTTPS platform manifest. The downloaded script did not recognize the documented skip flags, and performs a native `agy install --dir` environment-setup handoff and macOS quarantine removal; do not execute it automatically. No detached signature established. Keep vendor-managed installation or an explicit external binary unless a pinned, reviewed installation contract is implemented.

### Actual Linux archive inspection

Anonymous direct download of these exact immutable release-tag URLs (not latest), SHA-256 calculated over downloaded bytes, followed by read-only Python tar member inspection; no extraction or execution:

- Codex x64 package: 199,672,769 bytes, SHA-256 **matched** table above. The archive has regular files and directories only (no symlinks/hardlinks). Entrypoint `bin/codex` (317,412,152 bytes); preserve `bin/codex-code-mode-host`, `bin/codex-exec-server`, `codex-package.json`, `codex-path/rg`, `codex-resources/bwrap`, and `codex-resources/voice/*` helpers/libs/NOTICE/licenses. Overall expanded package roughly 500 MB. Upstream installer creates `codex -> bin/codex` after extraction; AOK can invoke absolute `bin/codex` without copying just that executable. No source-code archive substitution. Source repo Apache-2.0; transitive bundled component licenses present; retain notices. Upstream validates installed version via `--version` — AOK's actual invocation not performed in this research.
- OpenCode x64 baseline glibc: 131,118,988 bytes, SHA-256 **matched**. Tar contains exactly one regular file, `opencode` (274,725,040 bytes), no links or other entries. MIT source repo. AOK can extract only this known file to versioned private directory; actual `--version` execution remains separate.

Both downloaded archives were deleted after inspection; no global install, account files, or execution involved. macOS archive layouts and native execution remain unverified.

## Recommended install and lifecycle controls

- Resolve explicitly configured executable or verified AOK-owned versioned path first, then trusted user PATH; never preferentially execute a repository-local lookalike. Avoid shell interpolation and home-directory shadowing.
- For first managed implementation limit to Codex/OpenCode where public stable release metadata has digests. Fetch tag-specific metadata from hardcoded upstream repository, refuse draft/pre-release unless explicitly designed, allowlist platform artifact names, require exact size and SHA256, reject archive traversal/symlinks/devices/duplicates and oversized expansions, extract to private staging directory, smoke `--version`, atomically activate, keep previous verified version for rollback. Preserve bundled runtime helpers. Do not overwrite or uninstall externally installed executables. No implicit updates from task execution path.
- Use explicit vendor install/help route for Claude/AGY, preserving their own authentication and update lifecycle. Do not pipe unreviewed code to a shell as an automatic operation. Use status/check commands after install without model call.
- Probe `codex login status`, `claude auth status`, `agy login --status` (0 signed in, 1 otherwise), `opencode auth list --format json` (V2; list only scope/metadata, do not expose account identity or debug secrets). Auth result is a preflight signal, not entitlement or successful inference. API keys passed via trusted credential environment only to runtime that requires them; do not inherit into arbitrary subprocesses.
- Use CLI JSON stream and explicit timeout/kill contract to retain AOK's approval, evidence and recovery. AGY auto mode requires sandbox and is unavailable to business/enterprise accounts; do not work around by globally enabling dangerous permissions. OpenCode V1/V2 configuration, permission syntax and server protocol changed; version-gate it. Agy headless must have authenticated beforehand. Codex `mcp-server` command has been removed upstream; own AOK MCP remains distinct.
- If later removing separate binaries is important, benchmark official optional SDK wheels/runtime adapters against real workloads first. Codex Python SDK embeds a runtime dependency, Google SDK bundles Go executable; neither requires rewriting AOK to Go. Claude Agent SDK uses Claude Code runtime and cannot evade license or auth requirements. A self-written raw model loop would duplicate tool/sandbox/session policy and lose native agent fidelity; reject baseline rewrite.

## Evidence gates

| Gate | Status |
|---|---|
| Official runtime contracts, auth/billing policies, native install mechanisms | RESEARCHED |
| Exact current Codex/OpenCode stable artifact names and SHA256 metadata | VERIFIED metadata-only, anonymous HTTP |
| Runtime downloads / archive member layout | VERIFIED Codex Linux x64 and OpenCode Linux x64 baseline digests and member listings only |
| Runtime extracted and actually launched | BLOCKED pending implementation and clean environment tests |
| Vendor CLI installs, upgrades and native auth flows | BLOCKED on non-installed hosts / no authorized real sessions |
| Live model execution, JSON schema parity, usage and replay | BLOCKED absent real provider test |
| macOS/Windows/WSL actual execution | BLOCKED; Linux metadata evidence only |

No production-readiness or native-provider PASS derives from this research.
