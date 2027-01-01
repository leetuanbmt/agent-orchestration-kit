"""Real CLI onboarding via a POSIX terminal; account authentication is deliberately not exercised."""
from __future__ import annotations

import errno
import gzip
import json
import re
import os
import select
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

from tests.qa.conftest import KIT, make_project

pytestmark = pytest.mark.skipif(os.name == "nt", reason="POSIX PTY fixture")


@pytest.fixture
def fresh(tmp_path):
    root = make_project(tmp_path / "project")
    home = tmp_path / "home"
    home.mkdir()
    # Only the fixture home and runtime tools are visible; no ambient provider credentials.
    env = {key: os.environ[key] for key in ("LANG", "LC_ALL", "SYSTEMROOT") if key in os.environ}
    env["PATH"] = os.pathsep.join((str(Path(sys.executable).parent), os.defpath))
    env.update(HOME=str(home), AGENT_BRIDGE_HOME=str(home / ".agent-bridge"),
               PYTHONPATH=str(KIT), TERM="xterm-256color", COLUMNS="80", LINES="24",
               XDG_CONFIG_HOME=str(home / ".config"), XDG_DATA_HOME=str(home / ".local/share"),
               XDG_CACHE_HOME=str(home / ".cache"))
    if os.environ.get("AOK_ONBOARDING_INSTALLED"):
        env.pop("PYTHONPATH", None)
        probe = subprocess.run([sys.executable, "-c", "import bridge; print(bridge.__file__)"],
                               cwd=root, env=env, capture_output=True, text=True, check=True)
        assert "site-packages" in probe.stdout, probe.stdout
    return root, home, env


def files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and ".git" not in p.relative_to(root).parts}


class Terminal:
    def __init__(self, root, env, command=None, inline=False):
        import fcntl
        import pty
        import struct
        import termios
        self.master, slave = pty.openpty()
        self._eof = False
        self._inline = inline
        self._cursor_queries = 0
        self.transcript = bytearray()
        self.observations = []
        try:
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
            self.proc = subprocess.Popen(command or [str(Path(sys.executable).parent / "aok"), "tui"],
                                         cwd=root, env=env, stdin=slave, stdout=slave,
                                         stderr=slave, start_new_session=True)
        except BaseException:
            os.close(self.master)
            raise
        finally:
            # The reader can observe EOF after the last child closes the slave.
            os.close(slave)

    def _read(self, timeout):
        if self._eof:
            time.sleep(timeout)
            return b""
        if not select.select([self.master], [], [], timeout)[0]:
            return b""
        try:
            chunk = os.read(self.master, 65536)
        except OSError as exc:
            if exc.errno != errno.EIO:  # Linux PTY EOF; macOS returns empty bytes.
                raise
            chunk = b""
        self._eof = not chunk
        self.transcript.extend(chunk)
        if self._inline and not self._eof:
            # A PTY is not a real terminal emulator. Respond to inline driver's
            # cursor-position query at the synthetic origin; label fixture only.
            count = self.transcript.count(b"\x1b[6n")
            while self._cursor_queries < count:
                os.write(self.master, b"\x1b[1;1R")
                self._cursor_queries += 1
        return chunk

    def wait(self, *labels, timeout=15):
        received = bytearray()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            received.extend(self._read(min(.1, max(0, deadline - time.monotonic()))))
            if all(label.encode() in received for label in labels):
                self.observations.append({"observed": labels})
                return
            if self._eof:
                break
        pytest.fail(f"Missing labels {labels}: {bytes(received[-5000:])!r}")

    def wait_exit(self, timeout=10):
        """Drain concurrently with waiting, so terminal output cannot block child exit."""
        deadline = time.monotonic() + timeout
        while True:
            code = self.proc.poll()
            if code is not None and self._eof:
                return code
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(self.proc.args, timeout)
            self._read(min(.05, remaining))

    def key(self, data):
        self.observations.append({"keys": data})
        os.write(self.master, data.encode())

    def settle(self, duration=.65):
        """Wait for the terminal to process input and drain output before moving focus."""
        end = time.monotonic() + duration
        while time.monotonic() < end:
            self._read(min(.05, max(0, end - time.monotonic())))

    def click_label(self, label):
        """Click the cell in which the terminal actually rendered a menu label."""
        from rich.cells import cell_len
        text = self.transcript.decode(errors="replace")
        cursors = list(re.finditer(r"\x1b\[(\d+);(\d+)H", text))
        for index, match in reversed(list(enumerate(cursors))):
            end = cursors[index + 1].start() if index + 1 < len(cursors) else len(text)
            segment = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text[match.end():end])
            if label not in segment:
                continue
            row, column = map(int, match.groups())
            column += cell_len(segment.split(label, 1)[0].replace("\r", "").replace("\n", ""))
            # Xterm SGR mouse protocol: button=left, press M then release m, 1-based cells.
            assert row > 0 and column > 0
            self.observations.append({"mouse_click": label, "row": row, "column": column})
            self.key(f"\x1b[<0;{column};{row}M\x1b[<0;{column};{row}m")
            return
        pytest.fail(f"No rendered cursor position for {label!r}")

    def close(self):
        try:
            self.wait_exit(timeout=1)
        except subprocess.TimeoutExpired:
            # Our own start_new_session group, including descendants retaining the PTY.
            for sig, timeout in ((signal.SIGTERM, 1), (signal.SIGKILL, 2)):
                try:
                    os.killpg(self.proc.pid, sig)
                except ProcessLookupError:
                    pass
                try:
                    self.wait_exit(timeout=timeout)
                    break
                except subprocess.TimeoutExpired:
                    continue
            else:
                raise RuntimeError("PTY process group did not exit after SIGKILL")
        finally:
            # A child can close its terminal descriptors and still be in our session.
            # Kill any remaining member of the isolated process group before teardown.
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            finally:
                os.close(self.master)
        if evidence := os.environ.get("AOK_ONBOARDING_PTY_EVIDENCE"):
            target = Path(evidence)
            target.mkdir(parents=True, exist_ok=True)
            name = re.sub(r"[^a-zA-Z0-9_-]+", "-", os.environ.get("PYTEST_CURRENT_TEST", "onboarding"))
            name = f"{name}-{time.monotonic_ns()}"
            with gzip.open(target / f"{name}.ansi.gz", "wb") as output:
                output.write(self.transcript)
            (target / f"{name}.json").write_text(json.dumps({
                "command": self.proc.args, "terminal": "80x24 POSIX PTY",
                "fixture": True, "exit_code": self.proc.returncode,
                "events": self.observations,
            }, indent=2) + "\n")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def test_terminal_wait_exit_drains_backpressure_and_preserves_exit(tmp_path):
    # Deliberately exceed typical PTY buffers and preserve every byte, including tail.
    payload = b"X" * (1024 * 1024) + b"END"
    code = "import os; os.write(1, b'X' * (1024 * 1024) + b'END'); raise SystemExit(7)"
    with Terminal(tmp_path, {}, [sys.executable, "-c", code]) as terminal:
        assert terminal.wait_exit(timeout=5) == 7
        assert terminal.transcript == payload


def test_terminal_wait_exit_timeout_and_group_cleanup(tmp_path):
    # Leader and descendant both hold the PTY; cleanup must signal both.
    marker = tmp_path / "descendant-stopped"
    code = """
import os, signal, sys, time
pid = os.fork()
if pid == 0:
    def stop(*_):
        with open(sys.argv[1], "w") as f:
            f.write("SIGTERM")
        os._exit(0)
    signal.signal(signal.SIGTERM, stop)
    os.write(1, b"CHILD_READY")
    while True:
        time.sleep(1)
else:
    while True:
        time.sleep(1)
"""
    start = time.monotonic()
    with Terminal(tmp_path, {}, [sys.executable, "-c", code, str(marker)]) as terminal:
        terminal.wait("CHILD_READY")
        with pytest.raises(subprocess.TimeoutExpired):
            terminal.wait_exit(timeout=.2)
        assert terminal.proc.poll() is None
    assert terminal.proc.poll() is not None
    assert marker.read_text() == "SIGTERM"
    assert time.monotonic() - start < 10


def test_fresh_setup_inspect_cancel_restart_and_non_tty(fresh):
    root, home, env = fresh
    before = files(root)
    with Terminal(root, env) as terminal:
        terminal.wait("Initialize", "Inspect only")
        terminal.key("\t\r")
        terminal.wait("Read-only workspace inspection", "None")
        terminal.key("\x1b")
        terminal.wait("Initialize", "Inspect only")
        terminal.key("\x1b")
        assert terminal.wait_exit(timeout=10) == 0
    assert files(root) == before and not (home / ".agent-bridge").exists()
    with Terminal(root, env) as terminal:
        terminal.wait("Initialize", "Inspect only")
        terminal.key("\x1b")
        assert terminal.wait_exit(timeout=10) == 0
    result = subprocess.run([sys.executable, "-m", "bridge.cli", "tui"], cwd=root, env=env,
                            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
    assert result.returncode != 0 and "aok init" in (result.stdout + result.stderr)
    assert files(root) == before and not (home / ".agent-bridge").exists()


@pytest.mark.parametrize("mode", ["inherited", "registry", "project", "project-new", "registry-claude"])
def test_real_setup_modes(fresh, mode):
    root, home, env = fresh
    provider_home = home / "isolated-provider"
    provider_home.mkdir()
    credential = provider_home / "auth.json"
    secret = b'{"fixture_secret":"never-copy-this-secret"}'
    credential.write_bytes(secret)
    if mode.startswith("registry"):
        registry = home / ".agent-bridge"
        registry.mkdir()
        (registry / "accounts.json").write_text(json.dumps({
            "my-login": {"provider": "anthropic" if mode == "registry-claude" else "openai", "home": str(provider_home)}
        }))
    before = files(root)
    before_home = files(home)
    with Terminal(root, env) as terminal:
        terminal.wait("Initialize", "Inspect only")
        terminal.key("\r")
        terminal.wait("Choose an account source", "Project-specific account")
        if mode.startswith("registry"):
            terminal.key("\t\r")
            terminal.wait("Registered machine login", "my-login")
            terminal.key("\t\r")
        else:
            if mode.startswith("project"):
                # Disabled registry button is skipped in Tab navigation.
                terminal.key("\t\r")
            else:
                terminal.key("\r")
            terminal.wait("Provider and account", "Review")
            if mode.startswith("project"):
                terminal.key("\t")
                terminal.settle()
                terminal.key("\x1b[200~project-codex\x1b[201~")
                terminal.settle()
                terminal.key("\t")
                terminal.settle()
                if mode == "project":
                    # Bracketed paste is the real terminal protocol used to paste a long path.
                    terminal.key(f"\x1b[200~{provider_home}\x1b[201~")
                    terminal.settle()
                terminal.key("\t")
                terminal.settle()
                terminal.key("\r")
            else:
                terminal.key("\t\r")
        terminal.wait("Review before writing", "Apply setup",
                      *({"registry-claude": ["scoped writes", "Bash disabled"],
                          "project-new": ["Create fresh private auth home"]}.get(mode, [])))
        assert files(root) == before and files(home) == before_home
        terminal.key("\x1b[Z\r")  # from Back to explicit Apply
        deadline = time.monotonic() + 15
        settings_path = root / ".aok/settings.yaml"
        while time.monotonic() < deadline and not settings_path.exists():
            time.sleep(.1)
        assert settings_path.exists(), "confirmed setup did not write settings"
        data = yaml.safe_load(settings_path.read_text())
        assert data["version"] == 2
        account = next(iter(data["orchestration"]["accounts"].values()))
        if mode.startswith("registry"):
            assert account == {"login": "my-login"}
            if mode == "registry-claude":
                assert data["orchestration"]["agents"]["selected"]["allow_write"] is True
                assert not data["orchestration"]["agents"]["selected"].get("allow_bash")
        elif mode.startswith("project"):
            assert "login" in account and "home" not in account
            machine_accounts = json.loads((home / ".agent-bridge/accounts.json").read_text())
            expected_home = home / ".agent-bridge/homes/project-codex" if mode == "project-new" else provider_home
            assert machine_accounts[account["login"]]["home"] == str(expected_home)
            assert str(expected_home) not in settings_path.read_text()
            if mode == "project-new":
                assert expected_home.is_dir() and expected_home.stat().st_mode & 0o777 == 0o700
                assert not (expected_home / "auth.json").exists()
        else:
            assert account == {"provider": "openai"}
        assert credential.read_bytes() == secret
        assert not any(b"never-copy-this-secret" in payload for payload in files(root).values())
        assert not (root / ".aok/accounts.yaml").exists()
        assert not (root / ".aok/orchestrator.yaml").exists()
        terminal.wait("Tasks", "Quit", timeout=20)
        terminal.key("q")
        assert terminal.wait_exit(timeout=10) == 0
    # Subsequent launch is the dashboard, not a setup wizard.
    with Terminal(root, env) as terminal:
        terminal.wait("Tasks", "Quit")
        terminal.key("q")
        assert terminal.wait_exit(timeout=10) == 0


def test_migration_preview_cancel_apply_and_reopen(fresh):
    root, home, env = fresh
    config = root / ".aok"
    config.mkdir()
    (config / "settings.yaml").write_text("version: 1\nruntime: {max_attempts: 2}\n")
    (config / "orchestrator.yaml").write_text(
        "accounts: {default: {provider: openai}}\n"
        "agents: {coder: {adapter: codex-cli, account: default}, client: {adapter: client}}\n"
        "roles: {executor: coder, planner: client, reviewer: client}\n")
    (config / "accounts.yaml").write_text("accounts: {}\n")
    before = files(root)
    with Terminal(root, env) as terminal:
        terminal.wait("Review migration", "Inspect only")
        terminal.key("\r")
        terminal.wait("Apply migration", "private backup")
        assert files(root) == before
        terminal.key("\t\r")  # Back -> Cancel, not Apply.
        assert terminal.wait_exit(timeout=10) == 0
    assert files(root) == before and not (home / ".agent-bridge").exists()
    with Terminal(root, env) as terminal:
        terminal.wait("Review migration", "Inspect only")
        terminal.key("\r")
        terminal.wait("Apply migration", "private backup")
        terminal.key("\x1b[Z\r")
        terminal.wait("Tasks", "Quit", timeout=20)
        terminal.key("q")
        assert terminal.wait_exit(timeout=10) == 0
    assert yaml.safe_load((config / "settings.yaml").read_text())["version"] == 2
    assert not (config / "orchestrator.yaml").exists()
    assert not (config / "accounts.yaml").exists()
    backups = list(config.glob("backup-*"))
    assert len(backups) == 1
    for name in ("settings.yaml", "orchestrator.yaml", "accounts.yaml"):
        assert (backups[0] / name).read_bytes() == before[f".aok/{name}"]
        assert (backups[0] / name).stat().st_mode & 0o077 == 0
    with Terminal(root, env) as terminal:
        terminal.wait("Tasks", "Quit")
        terminal.key("q")
        assert terminal.wait_exit(timeout=10) == 0


def test_preview_refuses_concurrent_configuration(fresh):
    root, home, env = fresh
    with Terminal(root, env) as terminal:
        terminal.wait("Initialize", "Inspect only")
        terminal.key("\r")
        terminal.wait("Choose an account source", "Project-specific account")
        terminal.key("\r")
        terminal.wait("Provider and account", "Review")
        terminal.key("\t\r")
        terminal.wait("Review before writing", "Apply setup")
        config = root / ".aok"
        config.mkdir()
        settings = config / "settings.yaml"
        settings.write_text("version: 2\nruntime: {max_attempts: 1}\n")
        before = files(root)
        terminal.key("\x1b[Z\r")
        terminal.wait("Configuration changed during review")
        assert files(root) == before and not (home / ".agent-bridge").exists()
        terminal.key("\t\t\r")  # Apply -> Back -> Cancel
        assert terminal.wait_exit(timeout=10) == 0


def test_configure_existing_unbound_profile(fresh):
    root, home, env = fresh
    config = root / ".aok"
    config.mkdir()
    path = config / "settings.yaml"
    path.write_text("version: 2\nruntime: {max_attempts: 1}\n")
    before = files(root)
    with Terminal(root, env) as terminal:
        terminal.wait("Configure profile", "Open existing dashboard")
        terminal.key("\r")
        terminal.wait("Choose an account source", "Project-specific account")
        terminal.key("\r")
        terminal.wait("Provider and account", "Review")
        terminal.key("\t\r")
        terminal.wait("Review before writing", "Apply setup")
        assert files(root) == before
        terminal.key("\x1b[Z\r")
        terminal.wait("Tasks", "Quit", timeout=20)
        terminal.key("q")
        assert terminal.wait_exit(timeout=10) == 0
    data = yaml.safe_load(path.read_text())
    assert data["runtime"] == {"max_attempts": 1}
    assert data["orchestration"]["accounts"] == {"openai-login": {"provider": "openai"}}
    assert not (root / ".mcp.json").exists()

def test_mouse_inspection_is_read_only(fresh):
    root, home, env = fresh
    before = files(root)
    before_home = files(home)
    with Terminal(root, env) as terminal:
        terminal.wait("Initialize", "Inspect only", "Setup guide", "Leave the workspace unchanged.")
        terminal.click_label("Inspect only")
        terminal.wait("Read-only workspace inspection", "None")
        assert files(root) == before
        assert files(home) == before_home
        terminal.key("\x1b")
        terminal.wait("Initialize", "Inspect only")
        terminal.click_label("Cancel")
        assert terminal.wait_exit(timeout=8) == 0
    assert files(root) == before
    assert files(home) == before_home


def test_preview_refuses_concurrent_registry(fresh):
    root, home, env = fresh
    before = files(root)
    with Terminal(root, env) as terminal:
        terminal.wait("Initialize", "Inspect only")
        terminal.key("\r")
        terminal.wait("Choose an account source")
        terminal.key("\r")
        terminal.wait("Provider and account", "Review")
        terminal.key("\t\r")
        terminal.wait("Review before writing", "Apply setup")
        registry = home / ".agent-bridge"
        registry.mkdir()
        path = registry / "accounts.json"
        path.write_text(json.dumps({"external": {"provider": "anthropic", "home": None}}))
        registry_before = path.read_bytes()
        terminal.key("\x1b[Z\r")
        terminal.wait("Registered accounts changed")
        assert files(root) == before and path.read_bytes() == registry_before
        terminal.key("\t\t\r")
        assert terminal.wait_exit(timeout=10) == 0


def test_bare_prompt_setup_cancel_preserves_draft(fresh):
    root, home, env = fresh
    before = files(root)
    with Terminal(root, env, command=[str(Path(sys.executable).parent / "aok")], inline=True) as terminal:
        terminal.wait("AOK", "SETUP_NEEDED")
        terminal.key("Explain this project")
        terminal.settle()
        terminal.key("\r")
        terminal.wait("Initialize", "Inspect only")
        terminal.key("\x1b")
        terminal.wait("Setup cancelled. Your draft is retained.", "Explain this project")
        terminal.settle()
        terminal.key("\x03")
        assert terminal.wait_exit(timeout=10) == 0
    assert files(root) == before
    assert not (home / ".agent-bridge").exists()
