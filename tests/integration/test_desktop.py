"""Desktop launcher lifecycle/authority checks with a renderer stand-in.

The stand-in drives the real loopback HTTP server, not a mocked task API.
A graphical pywebview runtime smoke is a separate platform verification.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from bridge import desktop, platforms, progress, webui
from bridge.models import TaskSpec
from bridge.state import Store
from tests.conftest import spec


class InitEvent:
    def __init__(self):
        self.callback = None

    def __iadd__(self, callback):
        self.callback = callback
        return self


class Renderer:
    """Test adapter; native renderer is not installed in the core test suite."""

    def __init__(self, callback=None, renderer="qtwebengine", error=None, shown=True):
        self.settings = {}
        self.callback = callback
        self.renderer = renderer
        self.error = error
        self.shown = shown
        self.window = SimpleNamespace(events=SimpleNamespace(
            initialized=InitEvent(), shown=threading.Event(),
        ))
        self.url = None
        self.profile = None

    def create_window(self, title, url, **kwargs):
        self.title, self.url, self.kwargs = title, url, kwargs
        return self.window

    def start(self, **kwargs):
        self.start_kwargs = kwargs
        self.profile = Path(kwargs["storage_path"])
        assert self.profile.is_dir()
        if self.error:
            raise self.error
        if self.window.events.initialized.callback(self.renderer):
            if self.shown:
                self.window.events.shown.set()
            if self.callback:
                self.callback(self)


def request(url, path, *, method="GET", cookie=None, headers=None, body=None):
    parsed = urlsplit(url)
    conn = HTTPConnection(parsed.hostname, parsed.port, timeout=5)
    try:
        values = headers.copy() if headers else {}
        if cookie:
            values["Cookie"] = cookie
        conn.request(method, path, headers=values, body=body)
        response = conn.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        conn.close()


def stub(monkeypatch, fake, host="linux"):
    monkeypatch.setattr(platforms, "host", lambda: host)
    monkeypatch.setattr(desktop, "_has_display", lambda _: True)
    monkeypatch.setattr(desktop, "_windows_runtime_ready", lambda: True)
    for key in desktop._UNSAFE_RENDERER_ENV:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(desktop, "importlib", SimpleNamespace(import_module=lambda _: fake))


@pytest.mark.parametrize(("host", "read_only", "expected_mode"), [
    ("linux", False, True),
    ("linux", True, False),
    ("windows", False, False),
])
def test_real_server_session_authority_and_close(monkeypatch, repo, capsys, host, read_only, expected_mode):
    store = Store(repo / ".git/agent-bridge/bridge.db")
    task, _ = store.create(TaskSpec(**spec()), "desktop-test")
    store.db.close()
    monkeypatch.setattr(progress, "discover_roots", lambda: [str(repo)])
    before = (repo / ".git/agent-bridge/bridge.db").read_bytes()

    def check(fake):
        url = fake.url
        parsed = urlsplit(url)
        assert parsed.hostname == "127.0.0.1"
        assert parsed.port > 0
        assert request(url, "/api/overview")[0] == 401
        status, headers, _ = request(url, parsed.path + "?" + parsed.query)
        assert status == 303
        assert headers["Location"] == "/"
        cookie = headers["Set-Cookie"].split(";")[0]
        assert "HttpOnly" in headers["Set-Cookie"] and "SameSite=Strict" in headers["Set-Cookie"]
        assert "Set-Cookie" not in request(url, parsed.path + "?" + parsed.query)[1]
        status, headers, body = request(url, "/api/overview", cookie=cookie)
        assert status == 200
        assert headers["Cache-Control"] == "no-store"
        overview = json.loads(body)
        assert overview["actions"] is expected_mode
        assert overview["observer"] is (host == "windows")
        assert overview["projects"]
        assert request(url, "/api/overview", cookie=cookie, headers={"Host": "evil.example"})[0] == 421
        assert request(url, "/api/overview", cookie=cookie, headers={"Origin": "https://evil.example"})[0] == 403
        path = f"/api/projects/{progress.project_id(str(repo))}/tasks/{task['id']}/actions"
        action_headers = {"Origin": f"http://{parsed.netloc}", "Content-Type": "application/json"}
        # The desktop owns no extra authority: no human approval endpoint, no
        # unauthenticated/cross-site execution, and observer hosts refuse writes.
        assert request(url, path, method="POST", headers=action_headers,
                       body='{"action":"approve"}')[0] == 401
        assert request(url, path, method="POST", cookie=cookie,
                       headers={"Origin":"https://evil.example","Content-Type":"application/json"},
                       body='{"action":"execute"}')[0] == 403
        expected = 400 if expected_mode else 405
        assert request(url, path, method="POST", cookie=cookie,
                       headers=action_headers, body='{"action":"approve"}')[0] == expected

    fake = Renderer(check, renderer="edgechromium" if host == "windows" else "qtwebengine")
    stub(monkeypatch, fake, host=host)
    original_no_proxy = os.environ.get("NO_PROXY")
    desktop.run_desktop(read_only=read_only)
    assert "code=" not in capsys.readouterr().out
    assert fake.kwargs["js_api"] is None
    assert fake.start_kwargs["private_mode"] is True
    assert fake.start_kwargs["debug"] is False
    assert fake.start_kwargs["http_server"] is False
    assert fake.settings["ALLOW_FILE_URLS"] is False
    assert fake.settings["ALLOW_DOWNLOADS"] is False
    assert fake.settings["REMOTE_DEBUGGING_PORT"] is None
    assert not fake.profile.exists()
    assert os.environ.get("NO_PROXY") == original_no_proxy
    assert before == (repo / ".git/agent-bridge/bridge.db").read_bytes()
    # Same ephemeral port is reusable after the window closes.
    port = urlsplit(fake.url).port
    server = webui.make_server(port)
    server.server_close()


@pytest.mark.parametrize("renderer,host", [("mshtml", "windows"), ("qtwebkit", "linux"), ("gtkwebkit2", "linux")])
def test_renderer_fallback_rejected(monkeypatch, capsys, renderer, host):
    fake = Renderer(renderer=renderer)
    stub(monkeypatch, fake, host)
    with pytest.raises(SystemExit) as raised:
        desktop.run_desktop()
    assert raised.value.code == 1
    assert not fake.window.events.shown.is_set()
    assert "modern renderer" in capsys.readouterr().err
    server = webui.make_server(urlsplit(fake.url).port)
    server.server_close()


def test_native_startup_error_releases_port_and_hides_launch_url(monkeypatch, capsys):
    fake = Renderer(error=RuntimeError("unexpected renderer failure"))
    stub(monkeypatch, fake)

    def fail_with_url(**_kwargs):
        raise RuntimeError(fake.url)
    fake.start = fail_with_url
    with pytest.raises(SystemExit):
        desktop.run_desktop()
    captured = capsys.readouterr()
    assert "native desktop could not start" in captured.err
    assert "code=" not in captured.out + captured.err
    server = webui.make_server(urlsplit(fake.url).port)
    server.server_close()


def test_missing_dependency_and_headless_fail_without_binding(monkeypatch, capsys):
    fake = Renderer()
    stub(monkeypatch, fake)
    monkeypatch.setattr(desktop, "_has_display", lambda _: False)

    def unexpected_bind(*_args, **_kwargs):
        pytest.fail("desktop should fail preflight before binding")
    monkeypatch.setattr(webui, "make_server", unexpected_bind)
    with pytest.raises(SystemExit):
        desktop.run_desktop()
    assert "no graphical desktop session" in capsys.readouterr().err
    monkeypatch.setattr(desktop, "_has_display", lambda _: True)

    def missing(_):
        raise ImportError("no pywebview")
    monkeypatch.setattr(desktop, "importlib", SimpleNamespace(import_module=missing))
    with pytest.raises(SystemExit):
        desktop.run_desktop()
    assert "renderer is unavailable" in capsys.readouterr().err


def test_unsafe_renderer_override_rejected_without_binding(monkeypatch, capsys):
    stub(monkeypatch, Renderer())
    monkeypatch.setenv("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")

    def unexpected_bind(*_args, **_kwargs):
        pytest.fail("desktop should refuse unsafe override before binding")
    monkeypatch.setattr(webui, "make_server", unexpected_bind)
    with pytest.raises(SystemExit):
        desktop.run_desktop()
    error = capsys.readouterr().err
    assert "renderer overrides" in error
    assert "--no-sandbox" not in error


def test_fixed_port_conflict(monkeypatch, capsys):
    stub(monkeypatch, Renderer())
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        port = sock.getsockname()[1]
        with pytest.raises(SystemExit):
            desktop.run_desktop(port=port)
    assert f"port {port} is in use" in capsys.readouterr().err


def test_windows_missing_runtime_fails_before_import_or_binding(monkeypatch, capsys):
    stub(monkeypatch, Renderer(), host="windows")
    monkeypatch.setattr(desktop, "_windows_runtime_ready", lambda: False)

    def unavailable(*_args, **_kwargs):
        pytest.fail("desktop must reject missing WebView2 before renderer import or bind")
    monkeypatch.setattr(desktop, "importlib", SimpleNamespace(import_module=unavailable))
    monkeypatch.setattr(webui, "make_server", unavailable)
    with pytest.raises(SystemExit):
        desktop.run_desktop()
    assert "stable Edge WebView2 Runtime" in capsys.readouterr().err


@pytest.mark.parametrize(("release", "version", "expected"), [
    (394802, "151.0.7922.34", True),
    (394802, None, False),
    (394801, "151.0.7922.34", False),
    (394802, "0.0.0.0", False),
    (394802, "not a version", False),
])
def test_windows_runtime_registry_read_only(monkeypatch, release, version, expected):
    """Registry fixture verifies preflight logic; native Windows remains unverified."""
    machine = "HKLM"
    user = "HKCU"
    net_key = r"SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full"
    runtime_key = r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    values = { (machine, net_key): release }
    if version is not None:
        values[(machine, runtime_key)] = version
    opened = []
    class RegistryKey:
        def __init__(self, value):
            self.value = value
        def __enter__(self):
            return self
        def __exit__(self, *_exc):
            return False
    def open_key(hive, key, reserved, access):
        assert reserved == 0 and access == 1
        opened.append((hive, key))
        if (hive, key) not in values:
            raise OSError("not installed")
        return RegistryKey(values[(hive,key)])
    def query_value(key, _name):
        return key.value, 0
    fake_winreg = SimpleNamespace(
        HKEY_LOCAL_MACHINE=machine, HKEY_CURRENT_USER=user, KEY_READ=1,
        OpenKey=open_key, QueryValueEx=query_value,
    )
    monkeypatch.setitem(sys.modules, "winreg", fake_winreg)
    monkeypatch.setattr(desktop.platform, "machine", lambda: "AMD64")
    assert desktop._windows_runtime_ready() is expected
    assert opened[0] == (machine, net_key)
