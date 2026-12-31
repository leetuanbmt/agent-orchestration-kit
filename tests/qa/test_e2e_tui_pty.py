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
    proc = subprocess.Popen([str(BIN / "agent-bridge"), "tui"], cwd=sandbox.root,
                            env={**sandbox.env, "TERM": "xterm-256color", "COLUMNS": "80", "LINES": "24"},
                            stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    os.close(slave)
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
        while b"Tasks" not in captured and time.monotonic()<deadline and proc.poll() is None:
            time.sleep(.1)
        assert proc.poll() is None and b"Tasks" in captured, bytes(captured[-1000:])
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
        os.close(master)
        reader.join(2)
