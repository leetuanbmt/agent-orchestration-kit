# AOK Desktop — local operator workspace

## Decision and capability

The optional Desktop entry point runs the same AOK operator workspace inside a
native OS window. It is not another task engine, a hosted service, an IDE
extension, or a browser tab disguised as a native application. It uses
pywebview with a native renderer only when the operator installs that optional
dependency. This keeps the core CLI/TUI/Web/MCP distribution unchanged.

| Host | Desktop renderer | Task actions | Verification |
| --- | --- | --- | --- |
| Linux | QtWebEngine (default), GTK/WebKitGTK (explicit) | Existing local Web policy | Exact portable QC extraction/relocation PASS, real QtWebEngine offscreen shell; physical display not verified |
| macOS | Cocoa WKWebView | Existing local Web policy | Hosted installed QC macOS arm64/x64 PASS; physical GUI and signing separate |
| Windows | WinForms + Edge WebView2 | Observer only; native execution and mutation blocked | Hosted installed QC Windows x64 PASS; physical GUI/signing separate; native execution remains blocked |
| WSL2 | Qt/GTK through a graphical WSL session, where available | Existing Linux execution policy, contingent on host capability | Not verified |
| Headless/remote browser | No native window | Use `aok tui` or local Web; no remote execution authority granted | Headless refusal verified |

Native desktop does not elevate the operator's permissions or introduce new
action endpoints. Provider installation/authentication, human-only approval,
account changes, task creation and other unsupported dashboard actions still
use the existing CLI/TUI path. Desktop and Web share one frontend and data
contract; differences are local window management, ephemeral authenticated
session, and renderer dependency.

## OSS architecture comparison

The investigation compared real upstream implementations rather than copying
a desktop template. Source-read assessment, not a cross-platform benchmark:

| Alternative | Actual architecture/license | AOK trade-off |
| --- | --- | --- |
| [pywebview](https://github.com/r0x0r/pywebview), [BSD-3-Clause](https://github.com/r0x0r/pywebview/blob/master/LICENSE) | Python process with platform window + WebView; can load an existing local HTTP server and release the GUI loop on close. | Keep existing Python server, existing session/action policy and frontend. Optional dependency; no new Rust/Node runtime or product-side API bridge. Renderer differences must be tested. |
| [Tauri](https://github.com/tauri-apps/tauri/blob/dev/publiccode.yml), Apache-2.0/MIT | Rust native shell with OS WebView, capability system, packaging and updater. | Strong packaged distribution path, but would add Rust toolchain, desktop-specific permission configuration and sidecar lifecycle/packaging for the Python backend. Not justified by the current local-operator need. |
| [Electron](https://github.com/electron/electron/blob/main/docs/tutorial/introduction.md), [MIT](https://github.com/electron/electron/blob/main/LICENSE) | Ships Chromium and Node alongside a desktop shell. | Consistent rendering, but adds another runtime and native package/update/security lifecycle; contradicts keeping the AOK core lightweight. |
| Existing system browser (`aok web --open`) | Python loopback server and default browser, no new package. | Lowest overhead and retained explicitly; a browser tab does not fulfill a native-window request or close-owned server lifecycle. |

Decision: pywebview is the smallest change that actually starts a native
window while preserving the existing authority model. No external code was
copied. Tauri/Electron were not installed or benchmarked; do not infer their
native runtime performance from this source comparison.

The isolated Linux probe installed pywebview 6.2.1 and measured its own
installed package directory at about 2 MiB. Its optional PySide6 Qt package
directory was about 674 MiB (6.12.1); this is a local installed-disk
measurement, not download size, RSS or all-platform footprint. The Qt
option avoids building native Python bindings on a fresh Linux interpreter
but is not lightweight in absolute terms. GTK can reuse compatible system
bindings and WebKitGTK where already available; no measured greenfield GTK
installation or RSS result is claimed. Keep Desktop renderer installation
opt-in for that reason. The AOK core wheel/lock remains unchanged by Desktop.

## Installation and use

An opt-in [native Desktop QC distribution](../../distribution/USER-GUIDE.md) bundles the actual relocatable Python interpreter, exact dependencies and the same CLI/desktop renderer. macOS uses an ad-hoc-signed DMG and Windows uses a per-user unsigned EXE; these are not notarized/signed stable releases. Linux has a portable QC package, not a DEB/RPM/AppImage. The workflow builds on the native target and tests the installed package outside the source tree; renderer imports/packaging are distinct from physical GUI use. Do not bypass OS security prompts. The normal source-based optional renderer remains supported.

From an AOK checkout or source release, install the optional renderer in the
same Python environment as AOK. Examples from an audited checkout:

```sh
# Linux: QtWebEngine via PySide6 (default)
uv tool install --with 'pywebview[pyside6]==6.2.1' .

# macOS / Windows (native system renderer)
uv tool install --with 'pywebview==6.2.1' .
```

On Windows, install Microsoft's official Edge WebView2 Runtime if it is not
already present. Stable WebView2 and .NET Framework 4.6.2+ must be detected read-only before importing the renderer; legacy MSHTML fallback is rejected. On macOS the optional
package selects Cocoa/WebKit bindings; native keyboard focus and packaging
remain a platform test requirement. On Linux, the optional GTK renderer
requires a compatible Python/PyGObject interpreter with GTK 3 and WebKitGTK
typelibs (install through the platform's documented package procedure).
PySide6 and associated Qt packages are installed separately; the AOK wheel
does not redistribute or bundle them. There is no Electron application, no
second UI framework, and no new mandatory dependency in the AOK lockfile.

If a checkout uses a dedicated development environment instead of uv tools,
install the optional dependency in that environment only. Close the previous
desktop instance before changing renderer dependencies; do not alter a
running provider's authentication or project files.

```sh
aok desktop                     # native operator window; free loopback port
aok desktop --read-only          # deliberate observer window
aok desktop --port 8766          # optional fixed loopback port
aok desktop --engine gtk         # Linux/WSL only, if GTK bindings are installed
aok web --open                  # explicit browser alternative, not a native app
```

The application starts with a single native window and an ephemeral
authenticated server bound to `127.0.0.1`. Resize and zoom use the shared
responsive Web interface. Closing the native window stops only its local
server; running tasks are not cancelled or implicitly approved. To recover a
closed or expired session, start Desktop again. Separate launches use
independent sessions, not a shared browser profile. The private renderer
avoids retaining launch credentials or cookies; browser-local theme/language
preferences may reset between Desktop launches.

Errors are explicit: missing graphical session, unsupported modern renderer,
unsafe renderer environment overrides, missing optional dependencies and
port collisions fail closed with diagnostics. No silent browser or deprecated
engine fallback, no `--no-sandbox` workaround. A graphical session is needed
for the normal CLI; software-only offscreen test execution does not establish
physical desktop compatibility.

## Security and lifecycle

- Same loopback-only HTTP server and one-use launch code as AOK Web; the
  Desktop launcher does not print the code, pass it in an external process
  argument, or store it in the project.
- The native renderer creates a private temporary profile. No custom
  JavaScript/Python API is exposed beyond the existing HTTP contract, no
  downloads or file URL access enabled, no devtools/remote debug configured.
- The server keeps existing Host/Origin/Sec-Fetch-Site checks, HttpOnly
  SameSite cookie, no-store, CSP, session requirement and action allowlist.
  The renderer must be the selected modern backend; implicit legacy fallback
  or renderer override flags are not accepted.
- Loopback is exempted from process proxy environment settings while
  launching; external proxies, renderer or operating system policy are not
  replaced. This is a local user control interface, not a sandbox for
  untrusted code or a remotely accessible control plane.
- Human-only final approval remains the actual terminal/user policy. Native
  Windows keeps the existing observation restriction. Closing the window
  tears down the listener and releases the port; already launched task
  processes continue under the existing runner lifecycle.

## Acceptance and evidence

Core tests in `tests/integration/test_desktop.py` use real loopback HTTP,
actual project state and a renderer adapter to test session enforcement,
cross-origin denial, observer mode, lack of approval authority, fixed-port
conflict, missing dependency/display, renderer rejection and listener cleanup.
A separate optional renderer probe exercises actual native QtWebEngine
without weakening production launch checks; see the operator UI artifacts
for the [current exact receipts and remaining platform blockers](../artifacts/go-live-readiness/README.md). No screenshot is
represented as a verified physical/native display if produced offscreen.

Primary references:

- [pywebview installation and optional renderer dependencies](https://pywebview.flowrl.com/guide/installation)
- [pywebview system Web engine selection](https://pywebview.flowrl.com/guide/web_engine)
- [Local-server desktop architecture](https://pywebview.flowrl.com/guide/architecture)
- [Native window and private renderer API](https://pywebview.flowrl.com/api/)
- [pywebview 6.2.1 package release](https://pypi.org/project/pywebview/6.2.1/)

- [Microsoft WebView2 Runtime distribution and detection](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution)
- [Microsoft .NET Framework registry version detection](https://learn.microsoft.com/en-us/dotnet/framework/install/how-to-determine-which-versions-are-installed)
