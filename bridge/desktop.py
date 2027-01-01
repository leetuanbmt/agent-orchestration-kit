"""Optional native desktop window for the same authenticated local dashboard.

No additional task authority, provider integration, or filesystem bridge is
exposed to the renderer. The window owns the ephemeral HTTP server lifecycle.
"""
from __future__ import annotations

import errno
import importlib
import logging
import os
import platform
import secrets
import sys
import tempfile
import threading
from contextlib import contextmanager

from . import platforms, webui

# These are native renderer identifiers, not user-supplied backend names. Some
# pywebview configurations silently fall back to an older engine; reject that
# fallback before a window can be shown.
_RENDERERS = {
    "gtk": "gtkwebkit2",
    "qt": "qtwebengine",
    "cocoa": "wkwebview",
    "edgechromium": "edgechromium",
}
_UNSAFE_RENDERER_ENV = (
    "QTWEBENGINE_DISABLE_SANDBOX",
    "QTWEBENGINE_CHROMIUM_FLAGS",
    "QTWEBENGINE_REMOTE_DEBUGGING",
    "QTWEBENGINEPROCESS_PATH",
    "WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS",
    "WEBKIT_INSPECTOR_SERVER",
    "WEBKIT_INSPECTOR_HTTP_SERVER",
    "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS",
    "WEBVIEW2_PIPE_FOR_SCRIPT_DEBUGGER",
    "WEBVIEW2_BROWSER_EXECUTABLE_FOLDER",
)


def _error(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


def _engine(host: str, requested: str | None) -> str:
    if host in {"linux", "wsl"}:
        if requested not in (None, "gtk", "qt"):
            raise ValueError("Linux desktop engine must be qt or gtk")
        return requested or "qt"
    if requested is not None:
        raise ValueError("--engine is supported on Linux/WSL only")
    if host == "windows":
        return "edgechromium"
    if host == "macos":
        return "cocoa"
    raise ValueError("desktop is not supported on this host")


def _install_hint(engine: str) -> str:
    if engine == "qt":
        return 'Install the optional Qt renderer in AOK\'s environment: pywebview[pyside6]==6.2.1.'
    if engine == "gtk":
        return "Install pywebview==6.2.1 and the compatible GTK 3/WebKitGTK Python bindings for AOK's Python."
    if engine == "edgechromium":
        return "Install pywebview==6.2.1 and the Microsoft Edge WebView2 Runtime."
    return "Install pywebview==6.2.1 and its macOS Cocoa/WebKit Python dependencies."


def _has_display(host: str) -> bool:
    if host not in {"linux", "wsl"}:
        return True
    # A headless test renderer is not a graphical desktop session.
    if os.environ.get("QT_QPA_PLATFORM", "").lower() in {"offscreen", "minimal", "vnc"}:
        return False
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _windows_runtime_ready() -> bool:
    """Preflight the runtime pywebview would use without touching the registry.

    pywebview 6.2.1 can otherwise import the deprecated MSHTML backend and
    set a browser-emulation registry key before initialized fires. Detect the
    official stable Runtime and required .NET version first.
    """
    try:
        import winreg
    except ImportError:
        return False

    def read(hive, key, name):
        try:
            with winreg.OpenKey(hive, key, 0, winreg.KEY_READ) as item:
                return winreg.QueryValueEx(item, name)[0]
        except OSError:
            return None

    release = read(winreg.HKEY_LOCAL_MACHINE,
                   r"SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full", "Release")
    if not isinstance(release, int) or release < 394802:
        return False

    runtime = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    user_key = r"SOFTWARE" + "\\" + runtime
    # Match the supported package's Windows registry location selection.
    machine_key = user_key if platform.machine() == "x86" else r"SOFTWARE\WOW6432Node" + "\\" + runtime
    for hive, key in ((winreg.HKEY_CURRENT_USER, user_key),
                      (winreg.HKEY_LOCAL_MACHINE, machine_key)):
        version = read(hive, key, "pv")
        if not isinstance(version, str):
            continue
        components = version.split(".")
        if len(components) == 4 and all(part.isascii() and part.isdigit() and len(part) <= 9 for part in components):
            if tuple(map(int, components)) >= (86, 0, 622, 0):
                return True
    return False


def _unsafe_renderer_environment() -> bool:
    # Do not pass user-supplied debug, sandbox-disabling or runtime replacement
    # flags to this privileged local-control surface. Do not reveal their values.
    return any(os.environ.get(key) for key in _UNSAFE_RENDERER_ENV)


@contextmanager
def _bypass_proxy_for_loopback():
    """Never deliberately send the one-use local launch URL through a proxy."""
    keys = ("NO_PROXY", "no_proxy")
    previous = {key: os.environ.get(key) for key in keys}
    # Keep all existing exemptions and add only loopback.
    parts = [part.strip() for key in keys for part in (os.environ.get(key, "").split(",")) if part.strip()]
    value = ",".join(dict.fromkeys([*parts, "127.0.0.1", "localhost"]))
    try:
        for key in keys:
            os.environ[key] = value
        yield
    finally:
        for key, old in previous.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old


def run_desktop(port: int = 0, read_only: bool = False, engine: str | None = None) -> None:
    """Run a native desktop window on the main thread until the user closes it.

    Fails closed if the optional dependency/display/modern renderer is absent.
    Windows always uses the same read-only observer restriction as Web/CLI.
    """
    if not isinstance(port, int) or isinstance(port, bool) or not 0 <= port <= 65535:
        _error("desktop port must be between 0 and 65535")
    host = platforms.host()
    try:
        chosen = _engine(host, engine)
    except ValueError as error:
        _error(str(error))
    if threading.current_thread() is not threading.main_thread():
        _error("desktop must be launched from the main thread")
    if not _has_display(host):
        _error("no graphical desktop session detected; use aok tui or aok web --open on a graphical host")
    if _unsafe_renderer_environment():
        _error("unsafe/custom renderer overrides are set; start Desktop without renderer debug/runtime/sandbox overrides")
    if host == "windows" and not _windows_runtime_ready():
        _error("stable Edge WebView2 Runtime or required .NET Framework is unavailable; install the official Runtime or use aok web --open")
    try:
        webview = importlib.import_module("webview")
    except (ImportError, OSError):
        _error(f"native desktop renderer is unavailable. {_install_hint(chosen)} Or use aok web --open.")

    # pywebview can read a verbose logging environment variable; its debug log
    # includes loaded URLs. Keep the one-use session URL out of terminal logs.
    logging.getLogger("pywebview").setLevel(logging.CRITICAL + 1)
    try:
        webview.settings.update({
            "ALLOW_DOWNLOADS": False,
            "ALLOW_FILE_URLS": False,
            "OPEN_DEVTOOLS_IN_DEBUG": False,
            "REMOTE_DEBUGGING_PORT": None,
            "IGNORE_SSL_ERRORS": False,
            "OPEN_EXTERNAL_LINKS_IN_BROWSER": True,
            "WEBVIEW2_RUNTIME_PATH": None,
        })
    except (AttributeError, KeyError, TypeError):
        _error(f"desktop renderer is incompatible. {_install_hint(chosen)} Or use aok web --open.")

    read_only = bool(read_only or platforms.execution_block_reason())
    launch_code = secrets.token_urlsafe(32)
    try:
        server = webui.make_server(port, launch_code=launch_code, read_only=read_only)
    except OSError as error:
        if error.errno == errno.EADDRINUSE or getattr(error, "winerror", None) == 10048:
            _error(f"desktop port {port} is in use; try aok desktop --port 0")
        _error("could not bind a local desktop server; try aok desktop --port 0")

    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.1},
        name="aok-desktop-http", daemon=True,
    )
    started = False
    try:
        thread.start()
        started = True
        # No secret in CLI args, stdout, project files or a system browser.
        url = f"http://127.0.0.1:{server.server_address[1]}/?code={launch_code}"
        mode = "Read-only" if read_only else "Local operator"
        # Profile is private and isolated even from other local webviews.
        with tempfile.TemporaryDirectory(prefix="aok-desktop-profile-") as profile:
            with _bypass_proxy_for_loopback():
                window = webview.create_window(
                    f"AOK Desktop — {mode}", url, width=1280, height=820,
                    min_size=(400, 480), background_color="#15181d",
                    text_select=True, zoomable=True, js_api=None,
                )
                initialized = []

                def renderer_ready(renderer):
                    accepted = renderer == _RENDERERS[chosen] and not _unsafe_renderer_environment()
                    initialized.append(accepted)
                    return accepted

                # Explicitly reject any deprecated/sandbox-disabled fallback.
                window.events.initialized += renderer_ready
                print(f"AOK Desktop · {mode} · local port {server.server_address[1]}", flush=True)
                print("Close the window to stop the dashboard; running tasks are not cancelled.", flush=True)
                webview.start(gui=chosen, debug=False, private_mode=True,
                              storage_path=profile, http_server=False)
                if initialized != [True] or not window.events.shown.is_set():
                    _error(f"desktop window was not initialized with the required modern renderer. {_install_hint(chosen)} Or use aok web --open.")
    except KeyboardInterrupt:
        pass
    except (ImportError, OSError, RuntimeError, ValueError, AttributeError) as error:
        # Dependency/GUI start failures can include local URLs in their error
        # text. Do not echo arbitrary exception details containing a launch code.
        _error(f"native desktop could not start ({type(error).__name__}). {_install_hint(chosen)} Or use aok web --open.")
    except Exception:
        # pywebview defines its own exception type (not stable across releases).
        _error(f"native desktop could not start. {_install_hint(chosen)} Or use aok web --open.")
    finally:
        if started and thread.is_alive():
            server.shutdown()
            thread.join()
        server.server_close()
