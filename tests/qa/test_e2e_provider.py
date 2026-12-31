"""Provider onboarding from the real CLI and PTY with isolated synthetic identities.

These tests use deterministic fake vendors, never real account credentials or inference.
Official native package acquisition runs in the separate runtime-native workflow.
"""
from __future__ import annotations

import errno
import json
import os
import select
import subprocess
import time
from pathlib import Path

import pytest

from tests.qa.conftest import BIN, Sandbox

pytestmark = pytest.mark.skipif(os.name == "nt", reason="execution hosts only")


def terminal(box: Sandbox, *args: str, reply: str | None = None) -> tuple[int, str]:
    import fcntl
    import pty
    import struct
    import termios

    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 120, 0, 0))
    proc = subprocess.Popen([str(BIN / "aok"), *args], cwd=box.root,
                            env={**box.env, "TERM": "xterm-256color", "NO_COLOR": "1",
                                 "COLUMNS": "120"}, stdin=slave, stdout=slave, stderr=slave)
    os.close(slave)
    chunks = []
    try:
        if reply is not None:
            os.write(master, (reply + "\n").encode())
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if select.select([master], [], [], 0.1)[0]:
                try:
                    data = os.read(master, 65536)
                except OSError as exc:
                    if exc.errno == errno.EIO:
                        break
                    raise
                if not data:
                    break
                chunks.append(data)
            elif proc.poll() is not None:
                break
        return proc.wait(timeout=2), b"".join(chunks).decode(errors="replace")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(5)
        os.close(master)


def test_provider_inventory_doctor_and_interactive_onboarding(sandbox: Sandbox):
    before = sandbox.ok("provider", "list", "--json")
    assert {r["command"] for r in before} == {"claude", "codex", "agy", "opencode"}
    assert all(r["auth_status"] == "NOT_CHECKED" for r in before)
    assert sandbox.calls() == [] and sandbox.calls("claude") == []
    discovery = sandbox.ok("doctor", "--no-auth", "--json")
    assert len(discovery["runtimes"]) == 4
    assert all(r["auth_status"] == "NOT_CHECKED" for r in discovery["runtimes"])
    for command, credential in (("claude", ".credentials.json"), ("codex", "auth.json")):
        refused = sandbox.cli("provider", "auth", command)
        assert refused.code != 0 and "interactive terminal" in refused.err
        code, text = terminal(sandbox, "provider", "auth", command)
        assert code == 0, text
        assert '"logged_in": true' in text
        row, = sandbox.ok("provider", "health", command, "--json")
        assert row["account"] == f"{command}-work" and row["auth_status"] == "AUTHENTICATED"
        account_home = sandbox.home / ".agent-bridge" / "homes" / f"{command}-work"
        assert (account_home / credential).is_file()
    assert not (sandbox.home / ".claude" / ".credentials.json").exists()
    assert not (sandbox.home / ".codex" / "auth.json").exists()
    code, text = terminal(sandbox, "doctor")
    assert code == 0 and "aok doctor" in text and "Authenticated" in text
    assert "Execution sandbox" in text and "MCP (local stdio)" in text
    assert "Gemini API" not in text  # unsupported capability must not show a fake green check


def test_provider_missing_external_and_update_no_side_effect(sandbox: Sandbox):
    # External fake tools installed but not AOK-managed: must not download/update.
    result = sandbox.ok("provider", "update")
    assert all(r["status"] == "SKIPPED" for r in result["providers"])
    blocked = sandbox.cli("provider", "update", "claude")
    assert blocked.code != 0 and blocked.json["providers"][0]["status"] == "BLOCKED"
    assert sandbox.ok("provider", "install", "claude")["status"] == "DETECTED"
    # Remove all fake tools from PATH (system Git remains, but no vendor CLI).
    path = os.pathsep.join([str(BIN), "/usr/bin", "/bin"])
    missing = sandbox.cli("provider", "install", "claude", env={"PATH": path})
    assert missing.code != 0 and "https://code.claude.com/docs/en/setup" in missing.err
    assert not (sandbox.home / ".agent-bridge" / "runtime").exists()
    assert not (sandbox.home / ".agent-bridge" / "accounts.json").exists()
    assert sandbox.cli("runtime", "list").code == 2
