"""Real CLI onboarding via a POSIX terminal; account authentication is deliberately not exercised."""
from __future__ import annotations

import gzip
import json
import re
import os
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
    def __init__(self, root, env):
        import fcntl
        import pty
        import struct
        import termios
        self.master, self.slave = pty.openpty()
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
        self.transcript = bytearray()
        self.observations = []
        self.proc = subprocess.Popen([str(Path(sys.executable).parent / "aok")], cwd=root, env=env,
                                     stdin=self.slave, stdout=self.slave, stderr=self.slave,
                                     start_new_session=True)

    def wait(self, *labels, timeout=15):
        import select
        received = bytearray()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if select.select([self.master], [], [], .1)[0]:
                chunk = os.read(self.master, 65536)
                self.transcript.extend(chunk)
                received.extend(chunk)
                if all(label.encode() in received for label in labels):
                    self.observations.append({"observed": labels})
                    return
            elif self.proc.poll() is not None:
                break
        pytest.fail(f"Missing labels {labels}: {bytes(received[-5000:])!r}")

    def key(self, data):
        self.observations.append({"keys": data})
        os.write(self.master, data.encode())

    def settle(self, duration=.65):
        """Wait for the terminal to process input and drain output before moving focus."""
        import select
        end = time.monotonic() + duration
        while time.monotonic() < end:
            if select.select([self.master], [], [], .05)[0]:
                self.transcript.extend(os.read(self.master, 65536))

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
        import select
        deadline = time.monotonic() + 6
        while self.proc.poll() is None and time.monotonic() < deadline:
            if select.select([self.master], [], [], .1)[0]:
                self.transcript.extend(os.read(self.master, 65536))
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        os.close(self.master)
        os.close(self.slave)
        if evidence := os.environ.get("AOK_ONBOARDING_PTY_EVIDENCE"):
            target = Path(evidence)
            target.mkdir(parents=True, exist_ok=True)
            name = re.sub(r"[^a-zA-Z0-9_-]+", "-", os.environ.get("PYTEST_CURRENT_TEST", "onboarding"))
            name = f"{name}-{time.monotonic_ns()}"
            with gzip.open(target / f"{name}.ansi.gz", "wb") as output:
                output.write(self.transcript)
            (target / f"{name}.json").write_text(json.dumps({
                "command": "aok (bare executable)", "terminal": "80x24 POSIX PTY",
                "fixture": True, "exit_code": self.proc.returncode,
                "events": self.observations,
            }, indent=2) + "\n")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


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
        assert terminal.proc.wait(timeout=10) == 0
    assert files(root) == before and not (home / ".agent-bridge").exists()
    with Terminal(root, env) as terminal:
        terminal.wait("Initialize", "Inspect only")
        terminal.key("\x1b")
        assert terminal.proc.wait(timeout=10) == 0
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
        assert terminal.proc.wait(timeout=10) == 0
    # Subsequent launch is the dashboard, not a setup wizard.
    with Terminal(root, env) as terminal:
        terminal.wait("Tasks", "Quit")
        terminal.key("q")
        assert terminal.proc.wait(timeout=10) == 0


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
        assert terminal.proc.wait(timeout=10) == 0
    assert files(root) == before and not (home / ".agent-bridge").exists()
    with Terminal(root, env) as terminal:
        terminal.wait("Review migration", "Inspect only")
        terminal.key("\r")
        terminal.wait("Apply migration", "private backup")
        terminal.key("\x1b[Z\r")
        terminal.wait("Tasks", "Quit", timeout=20)
        terminal.key("q")
        assert terminal.proc.wait(timeout=10) == 0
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
        assert terminal.proc.wait(timeout=10) == 0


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
        assert terminal.proc.wait(timeout=10) == 0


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
        assert terminal.proc.wait(timeout=10) == 0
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
        assert terminal.proc.wait(timeout=8) == 0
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
        assert terminal.proc.wait(timeout=10) == 0
