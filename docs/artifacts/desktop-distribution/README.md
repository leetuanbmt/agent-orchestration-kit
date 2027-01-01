# Desktop distribution QC — evidence and decision

**Scope:** actual application, local AOK runtime, and installer lifecycle. User can install without manually installing Python or uv, launch Desktop from a native entrypoint, and use the existing CLI/Web/MCP/SDK. This is an internal QC distribution, not a released or signed product. No deployment, provider login, or automatic updater is implied.

## OSS research and decision

Orca [v1.4.329 release](https://github.com/stablyai/orca/releases/tag/v1.4.329) has real macOS DMGs (339.5 MB arm64, 349.3 MB x64), Windows NSIS installers (265.3 MB arm64, 272.7 MB x64), and Linux DEB/RPM/AppImage. Its [Electron configuration](https://github.com/stablyai/orca/blob/752660d73be1bc9be5a3b3d4dc7d5410056e1f3b/config/electron-builder.config.cjs) and [runtime architecture](https://github.com/stablyai/orca/blob/752660d73be1bc9be5a3b3d4dc7d5410056e1f3b/docs/ARCHITECTURE.md) show an OS-native control surface over a common runtime. Adopt the packaging/runtime boundary, not its Electron/Rust/Node dependency stack or cloud relay. Keep provider binaries and official subscriptions separate.

AOK needs a **real relocatable Python interpreter**: bridge/webactions.py and bridge/tui.py invoke sys.executable -P -m bridge and bridge/sandbox.py invokes sys.executable -I -c. A frozen launcher (e.g. PyInstaller) would change interpreter semantics and require a rewrite or extra sidecar; a copied venv embeds absolute script and interpreter paths. The selected design uses [uv-managed standalone CPython](https://docs.astral.sh/uv/concepts/python-versions/) from [Astral Python Build Standalone](https://docs.astral.sh/python-build-standalone/), copied into a private payload and installed from the existing locked core requirements plus an optional, hash-pinned native renderer lock. This preserves native libraries and the normal interpreter, wheel assets, CLI/MCP/SDK and existing trust gates. Build driver uv 0.13.15 and payload Python 3.12.16 are pinned; build-to-build byte reproducibility, dependency build-isolation pinning and full supply-chain attestation are not established.

- macOS: native .app in DMG, arm64 and Intel matrix; internal ad-hoc signing only. [Apple distribution signing/notarization](https://developer.apple.com/documentation/xcode/packaging-mac-software-for-distribution) is a distinct remaining release gate.
- Windows: NSIS per-user x64 EXE, native launcher with an observer-lifetime Job Object, real CLI stdio and separate Start menu entry. [NSIS user install](https://nsis.sourceforge.io/Reference/RequestExecutionLevel) needs no elevation. Source-specific staging/activation and uninstall latch avoid overwriting prior runtimes and stop new managed launches before checking for existing processes; same-session installer/uninstaller lock. Cross-session contention and direct interpreter launch racing uninstall remain unsupported/unverified. Windows execution remains **observer only**, not a workaround for native agent sandbox.
- Linux: portable QC tarball and launcher, optional QtWebEngine. This is not AppImage/DEB/RPM. A measured Linux archive is **306,957,096 bytes** and unpacked interpreter+renderer ~825 MiB; Linux Qt is not tiny. macOS/Windows system WebView footprints must be measured independently, not inferred from Linux. Core wheel remains lean.

Side-by-side manual updates rather than replacing a loaded runtime. Project files and user state remain separate. No global PATH change or credential redistribution; enable CLI/host MCP PATH explicitly as documented. See [installer guide](../../../distribution/USER-GUIDE.md). First release has no previous native build, signing identity, or update endpoint. Do not advertise an automatic updater until verified.

## Actual package E2E

Local code snapshot tested: 543930fab78cdc7cacfc18cf4aec44717f2bbf9a, tree 7eb240502787264887d50ef8ebc66a13d011f596. Subsequent Windows installer-only lifecycle hardening is not covered by this Linux runtime execution. Native hosted workflow builds and verifies its own exact committed candidate and emits candidate-specific artifact receipts without publishing.

Actual archive SHA-256: 807228536a2afe5afd2d75195d979af80a1901f8da50dfa87534bad88416c0a1 (**not committed as a binary**). [Machine-readable smoke evidence](linux-package-smoke.json).

| ID | Acceptance case | Observed result (Linux package) |
|---|---|---|
| D01 | Clean install/extract to a directory with spaces and #; hash every installed file/link | PASS exact payload |
| D02 | Real aok --help, Desktop/Web commands, ignore poisoned ambient PYTHONPATH; import from installed interpreter | PASS |
| D03 | Actual modern renderer import, not top-level package alone | PASS QtWebEngine + QtPy |
| D04 | Real project init, idempotent init, config validation, provider inventory without authentication | PASS |
| D05 | Real installed CLI MCP stdio handshake and SDK observer call, no native provider | PASS |
| D06 | Launch actual Web read-only on ephemeral loopback port, one-use cookie, observer API, listener closes on launcher exit | PASS |
| D07 | Project uninstall restores owner rules, preserves project | PASS |
| D08 | Move whole installation, launch again with relative bundled runtime | PASS |
| D09 | Remove installed package | PASS |
| D10 | Actual Desktop QtWebEngine offscreen user path: dashboard loads, task opens, approval denied, screenshots, window closes, listener reusable | PASS offscreen only |
| D11 | Mac DMG build, mount and copy; Windows EXE actual silent install, duplicate refusal, observer idle detection, uninstall | BLOCKED locally; exact hosted matrix pending |
| D12 | Physical native app opening/closing on macOS/Windows/Linux, live provider, real distinct-release update, concurrent cross-session install/uninstall | BLOCKED, not verified |
| D13 | Distribution signing and notarization, installer signature, safe automatic updater and rollback | BLOCKED |

The actual native shell exercise reuses [the earlier #94 test probe](../flat-ui/desktop/native-offscreen-smoke.py) from the **bundled interpreter**, with only the test-only display availability override. No production source or sandbox/renderer security flag was changed. QtSoftware fallback is expected in the virtual host. Both native frames are freshly captured, visually inspected, show the synthetic project only, and are distinct (1280×820). [Actual overview](desktop-offscreen-overview.png), [actual task detail](desktop-offscreen-task-detail.png), [assertion evidence](desktop-offscreen-result.json). Xvfb 21.1.16 verified against system Debian archive keyring and package SHA was attempted separately; the host denied local display sockets, so physical display remains BLOCKED. No OS security workaround.

## Findings discovered by dogfood

1. **Packaging, fixed:** installing pywebview and PySide6 separately missed QtPy. The first real package showed ModuleNotFoundError: No module named 'qtpy' in webview.platforms.qt. A superficial top-level renderer import and CLI/Web smoke already passed, so this was a genuine false readiness indicator. Fix: Linux pywebview[pyside6] extra on the hashed renderer lock and explicit actual platform module/renderer assertion. RED on original package; GREEN renderer qtwebengine QtPy 2.4.3, final 11/11 package assertions plus actual Qt offscreen path.
2. **Packaging, fixed:** first archive build hit the temporary filesystem quota (4.9 GB tmpfs) while bundling Qt. Rebuilt in dedicated roomy workspace; no partial artifact was presented as valid. Explicit --out and --work let operators place builds on sufficient storage.
3. **Windows installer source, fixed; native proof pending:** a Linux compile-only NSIS script test with signed Debian NSIS 3.11-1 reported invalid uninstall registry quoting. Corrected and reran with warnings as errors (makensis -WX), exit 0 and zero warnings. Used tiny compile-only fixture, **not** a functional Windows installer or platform PASS. Lifecycle staging, source-specific lock and uninstall fence likewise require actual Windows CI.
4. **AOK own review, verified gate:** actual installed aok branch-review --base 1266b04... --head f095355... --json returned READY_FOR_REVIEW, exact digest, committed diff, 11 files, no deterministic findings, diff-check 0. It did not claim human approval, semantic quality or tests. [Actual self-dogfood receipt](aok-self-dogfood.json).
5. **AOK own review, verified scope controls:** actual read-only tasks blocked when output was written under ignored dist/ and when a concurrent package build changed that directory. Move build outputs outside the audited checkout and use a separate checkout for assessment (not relax scope). On isolated actual source review task, READY → PAUSED with MISSING_BINARY: 'codex' not found on PATH, one attempt, session null, no source changes. The CLI returned exit 0 because state is carried in structured output; automated consumers must examine the state, not process status alone. Native model assessment and acceptance remain BLOCKED.
6. **AOK UX candidate:** Home Accounts displays “Available” for recorded route state in clean fixture even when provider binaries/auth are not established. It is not a live provider readiness probe. Keep this label distinct from provider list/health (NOT_CHECKED), avoid implying Agent readiness. Shared UI follow-up implemented in combined candidate: badge says `Routing available` and the real browser dogfood checks it separately from provider readiness. See [browser evidence](../native-dogfood/browser-dogfood.json).

## Exact prompt/spec and reproducibility

Use the owner-visible [review task spec](review-task.json) and AOK's branch-review exact Git range. The successful package build command (from a clean committed checkout) is:

    python distribution/build.py --out dist/linux-qc --work ../aok-build-cache
    python distribution/smoke.py --artifacts dist/linux-qc --work ../aok-install-smoke --evidence dist/desktop-smoke.json

The native QC workflow is intentionally path-filtered and uses one actual macOS ARM + Intel and Windows x64 matrix per distribution candidate. It checks installer bytes and runs the installed entrypoint. No hosted native result was available when this local receipt was written; no ZIP export/publish or product readiness verdict.
