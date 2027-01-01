"""User drives the actual CLI terminal UI via a pseudo-terminal, not widget methods."""
from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path

import pytest
from tests.qa.conftest import BIN, Sandbox

pytestmark = pytest.mark.skipif(os.name == "nt", reason="native observer has no POSIX PTY execution host")


def test_terminal_user_run_and_read_patch(sandbox: Sandbox):
    import fcntl
    import pty
    import struct
    import termios
    from bridge import sandbox as confinement

    # Explicit isolated test fixture only: no nested sandbox claim on restricted runners.
    if not confinement.backend():
        sandbox.config(verify_sandbox="none")
    sandbox.env["FAKE_CODEX_WRITE"] = "src/app.py=x = 2\n"
    task = sandbox.create()
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
    proc = subprocess.Popen([str(BIN / "aok"), "tui"], cwd=sandbox.root,
                            env={**sandbox.env, "TERM": "xterm-256color", "COLUMNS": "80", "LINES": "24"},
                            stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    captured = bytearray()
    def drain():
        while True:
            try:
                chunk = os.read(master, 65536)
            except OSError:
                return
            if not chunk:
                return
            captured.extend(chunk)
            if len(captured) > 2_000_000:
                del captured[:-1_000_000]
    reader = threading.Thread(target=drain, daemon=True); reader.start()
    try:
        deadline = time.monotonic()+15
        while b"Open existing dashboard" not in captured and time.monotonic()<deadline and proc.poll() is None:
            time.sleep(.1)
        assert b"Open existing dashboard" in captured
        for _ in range(4):
            os.write(master, b"\t"); time.sleep(.2)
        os.write(master, b"\r")  # deliberate choice of the established fallback profile
        deadline = time.monotonic()+15
        # Navigation renders before task rows; wait for the actual context-dependent action.
        while b"Run task" not in captured and time.monotonic()<deadline and proc.poll() is None:
            time.sleep(.1)
        assert proc.poll() is None and b"Run task" in captured, bytes(captured[-1000:])
        os.write(master,b"g")
        row = sandbox.wait_state(task, {"REVIEW","REWORK","FAILED","BLOCKED"}, 30)
        assert row["state"] == "REVIEW", row
        assert (sandbox.root / "src/app.py").read_text() == "x = 2\n"
        result = sandbox.ok("result",task)
        assert result["attempts"][-1]["verification"]["passed"] is True
        time.sleep(3.5)  # real TUI polling must observe independent state
        start = len(captured)
        os.write(master,b"p")
        deadline = time.monotonic()+10
        while b"patch" not in captured[start:].lower() and time.monotonic()<deadline and proc.poll() is None:
            time.sleep(.1)
        assert b"patch" in captured[start:].lower() and b"x = 2" in captured[start:]
        os.write(master,b"\x1b"); time.sleep(.4); os.write(master,b"q")
        assert proc.wait(timeout=10) == 0
    finally:
        if proc.poll() is None:
            proc.terminate()
            try: proc.wait(timeout=5)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait()
        os.close(slave)
        os.close(master)
        reader.join(2)


def test_terminal_user_reads_project_settings(sandbox: Sandbox):
    """Actual 80x24 terminal, no provider execution or editor changes."""
    import fcntl
    import pty
    import select
    import struct
    import termios

    path = sandbox.root / ".aok/settings.yaml"
    path.parent.mkdir(exist_ok=True)
    path.write_text("version: 1\nintegrations:\n  hosts:\n    codex: {enabled: true}\n")
    sandbox.create()  # a queued task makes the restored task-pane focus deterministic
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
    proc = subprocess.Popen([str(BIN / "aok"), "tui"], cwd=sandbox.root,
                            env={**sandbox.env, "TERM": "xterm-256color", "COLUMNS": "80", "LINES": "24"},
                            stdin=slave, stdout=slave, stderr=slave, start_new_session=True)

    def wait_for(*needles: bytes) -> bytes:
        data = bytearray()
        deadline = time.monotonic() + 15
        while proc.poll() is None and time.monotonic() < deadline:
            if select.select([master], [], [], .1)[0]:
                data.extend(os.read(master, 65536))
                if all(needle in data for needle in needles):
                    return bytes(data)
        pytest.fail(f"missing {needles}: {bytes(data[-3000:])!r}")

    try:
        wait_for(b"Run task")
        os.write(master, b"s")
        wait_for(b".aok/settings.yaml", b"native discovery unverified", b"Close")
        os.write(master, b"q")  # modal Close shortcut
        wait_for(b"Tasks", b"Quit")
        os.write(master, b"q")  # global Quit shortcut
        deadline = time.monotonic() + 10
        # Keep draining the PTY while Textual restores terminal state.
        while proc.poll() is None and time.monotonic() < deadline:
            if select.select([master], [], [], .1)[0]:
                try:
                    os.read(master, 65536)
                except OSError:
                    break
        assert proc.wait(timeout=2) == 0
        assert "codex" in path.read_text()
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        os.close(slave)
        os.close(master)


def test_terminal_operator_projects_providers_and_result(sandbox: Sandbox):
    """New key-driven operator surfaces on a genuine 80-column PTY and unchanged JSON."""
    import fcntl
    import pty
    import select
    import struct
    import termios

    task = sandbox.create(objective="Inspect fixture workspace")
    before = sandbox.ok("list")

    def spawn(*args):
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
        proc = subprocess.Popen([str(BIN / "aok"), *args], cwd=sandbox.root,
                                env={**sandbox.env, "TERM": "xterm-256color",
                                     "COLUMNS": "80", "LINES": "24"},
                                stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
        return master, slave, proc

    def wait_for(master, proc, *needles):
        data = bytearray()
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if select.select([master], [], [], .1)[0]:
                try:
                    data.extend(os.read(master, 65536))
                except OSError:
                    break
                if all(n in data for n in needles):
                    return bytes(data)
            elif proc.poll() is not None:
                break
        pytest.fail(f"missing {needles}: {bytes(data[-3000:])!r}")

    def cleanup(master, slave, proc):
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        os.close(slave)
        os.close(master)

    master, slave, proc = spawn("tui")
    try:
        wait_for(master, proc, b"Open existing dashboard")
        for _ in range(4):
            os.write(master, b"\t"); time.sleep(.2)
        os.write(master, b"\r")
        wait_for(master, proc, b"Projects", b"Providers", b"Run task")
        os.write(master, b"\x1bOS")  # xterm F4
        wait_for(master, proc, b"Registered projects", b"read only")
        os.write(master, b"q")  # modal Close
        wait_for(master, proc, b"Quit", b"Run task")
        os.write(master, b"\x1b[15~")  # xterm F5
        wait_for(master, proc, b"Provider setup", b"aok provider")
        os.write(master, b"q")  # modal Close
        wait_for(master, proc, b"Quit", b"Run task")
        os.write(master, b"q")
        deadline = time.monotonic() + 10
        while proc.poll() is None and time.monotonic() < deadline:
            if select.select([master], [], [], .1)[0]:
                os.read(master, 65536)
        assert proc.wait(timeout=2) == 0
    finally:
        cleanup(master, slave, proc)

    # The actual human TTY renders evidence; the pipe still returns the machine contract.
    master, slave, proc = spawn("result", task)
    try:
        output = wait_for(master, proc, b"Acceptance criteria", b"No recorded attempt",
                          b"--json")
        assert b"PASS" not in output
        assert proc.wait(timeout=5) == 0
    finally:
        cleanup(master, slave, proc)
    assert sandbox.ok("result", task)["attempts"] == []
    assert sandbox.ok("list") == before


# @pt.id QA-E2E-079-tui-empty-keyboard
# @pt.item Actual aok tui on a fresh project, number-key navigation without Fn
# @pt.condition 80x24 POSIX PTY; no tasks and zero matching tasks after search
# @pt.expected UI remains alive; 1-5 navigate; projects/provider views close;
#              numeric search remains text; quit exits 0 without mutating tasks
# @pt.target aok tui
# @pt.method e2e
def test_terminal_empty_project_and_portable_navigation(sandbox: Sandbox):
    import fcntl
    import pty
    import select
    import struct
    import termios

    before = sandbox.ok("list")
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
    proc = subprocess.Popen([str(BIN / "aok"), "tui"], cwd=sandbox.root,
                            env={**sandbox.env, "TERM": "xterm-256color",
                                 "COLUMNS": "80", "LINES": "24"},
                            stdin=slave, stdout=slave, stderr=slave, start_new_session=True)

    def wait_for(*needles: bytes) -> bytes:
        data = bytearray()
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if select.select([master], [], [], .1)[0]:
                try:
                    data.extend(os.read(master, 65536))
                except OSError:
                    break
                if all(needle in data for needle in needles):
                    assert proc.poll() is None
                    return bytes(data)
            elif proc.poll() is not None:
                break
        pytest.fail(f"missing {needles}: {bytes(data[-3000:])!r}")

    try:
        wait_for(b"Open existing dashboard")
        for _ in range(4):
            os.write(master, b"\t"); time.sleep(.2)
        os.write(master, b"\r")
        wait_for(b"No tasks yet", b"Quit")
        os.write(master, b"2")
        wait_for(b"No task selected")
        os.write(master, b"3")
        wait_for(b"Account", b"Agents")
        os.write(master, b"1")
        wait_for(b"No tasks yet")
        os.write(master, b"4")
        wait_for(b"Registered projects", b"read only")
        os.write(master, b"q")
        wait_for(b"No tasks yet")
        os.write(master, b"5")
        wait_for(b"Provider setup", b"aok provider")
        os.write(master, b"q")
        wait_for(b"No tasks yet")
        os.write(master, b"/")
        wait_for(b"search tasks")  # wait for actual focus/paint before typing digits
        os.write(master, b"12345")
        wait_for(b"12345", b"No matching tasks")
        os.write(master, b"\r")
        wait_for(b"No selected row")
        os.write(master, b"q")
        deadline = time.monotonic() + 10
        while proc.poll() is None and time.monotonic() < deadline:
            if select.select([master], [], [], .1)[0]:
                try:
                    os.read(master, 65536)
                except OSError:
                    break
        assert proc.wait(timeout=2) == 0
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        os.close(slave)
        os.close(master)
    assert sandbox.ok("list") == before
    assert sandbox.calls() == []
