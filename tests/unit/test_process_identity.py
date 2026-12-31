"""Native process identity without sacrificing stale-record recovery safety."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from bridge import executor, osutil, security


# @pt.id KIT-PROC-001-linux-native-legacy
# @pt.item New Linux identities use boot plus ticks; old ps records still match
# @pt.condition A real child is alive, native and legacy records are inspected
# @pt.expected Native liveness launches no ps, legacy identity matches, mismatches never kill
# @pt.target bridge.security.process_started, bridge.security.runner_alive, bridge.executor.kill_stale
# @pt.method integration
# @pt.legacy Linux spawned ps for every liveness check
@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux /proc identity")
def test_linux_native_identity_and_legacy(monkeypatch):
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"], start_new_session=True)
    try:
        identity = security.process_started(proc.pid)
        assert identity and identity.startswith("linux:")
        assert identity == security.process_started(proc.pid)
        legacy = security._legacy_process_started(proc.pid)
        assert legacy
        assert security.process_identity_for_record(proc.pid, legacy) == legacy

        def forbidden(pid):
            raise AssertionError("native PID identity should not launch ps")

        with monkeypatch.context() as m:
            m.setattr(security, "_legacy_process_started", forbidden)
            assert security.runner_alive(proc.pid, identity)
            assert not security.runner_alive(proc.pid, identity + "0")
            assert not executor.kill_stale(proc.pid, identity + "0", grace=0.1)
            assert proc.poll() is None
        assert executor.kill_stale(proc.pid, legacy, grace=0.1)
        proc.wait(timeout=5)
        assert not security.runner_alive(proc.pid, identity)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


# @pt.id KIT-PROC-002-proc-stat
# @pt.item Kernel stat parser tolerates comm spaces/parentheses
# @pt.condition Synthetic stat contains closing parens in process name
# @pt.expected Field 22 is used exactly; incomplete records are not guessed
# @pt.target bridge.security._linux_process_started
# @pt.method unit
# @pt.legacy naive parsing would shift fields
def test_linux_stat_comm(monkeypatch):
    boot = "12345678-1234-1234-1234-123456789012"
    monkeypatch.setattr(security, "_linux_boot_id", lambda: boot)
    stat = b"42 (worker ) name) S " + b"0 " * 18 + b"12345 0 0"
    monkeypatch.setattr(Path, "read_bytes", lambda self: stat)
    assert security._linux_process_started(42) == f"linux:{boot}:12345"
    monkeypatch.setattr(Path, "read_bytes", lambda self: b"42 (truncated) S")
    assert security._linux_process_started(42) is None


# @pt.id KIT-PROC-003-incomparable
# @pt.item Unknown process identity is not proof of death or permission to kill
# @pt.condition Live PID but native identity unreadable/incomparable or reused
# @pt.expected Keep reservation/owner live when uncertain; mismatched record is dead; never kill unknown
# @pt.target bridge.security.runner_alive, bridge.executor.kill_stale
# @pt.method unit
# @pt.legacy failed identity checks could park a still-live runner
def test_unknown_identity_is_conservative(monkeypatch):
    monkeypatch.setattr(osutil, "alive", lambda pid: True)
    monkeypatch.setattr(security, "process_started", lambda pid: None)
    monkeypatch.setattr(executor, "process_started", lambda pid: None)
    assert security.runner_alive(42, "linux:old:1")
    assert not executor.kill_stale(42, "linux:old:1")
    monkeypatch.setattr(security, "process_started", lambda pid: "windows:123")
    assert security.runner_alive(42, "linux:old:1")
    monkeypatch.setattr(security, "process_started", lambda pid: "linux:old:2")
    assert not security.runner_alive(42, "linux:old:1")


# @pt.id KIT-PROC-004-escalation
# @pt.item Force escalation checks whether the PID has been reused
# @pt.condition Identity matches before TERM but differs or becomes unreadable before force
# @pt.expected Never issue force kill for a mismatched or unknown owner
# @pt.target bridge.executor.kill_stale
# @pt.method unit
# @pt.legacy second signal did not recheck record identity
@pytest.mark.parametrize("after_term", ["linux:boot:2", None])
def test_kill_stale_rechecks_before_escalation(monkeypatch, after_term):
    calls = []
    identities = iter(["linux:boot:1", after_term])
    monkeypatch.setattr(executor, "process_started", lambda pid: next(identities))
    monkeypatch.setattr(osutil, "alive", lambda pid: True)
    monkeypatch.setattr(osutil, "group_alive", lambda pid: True)
    monkeypatch.setattr(osutil, "kill_group", lambda pid, force: calls.append(force))
    assert not executor.kill_stale(42, "linux:boot:1", grace=0)
    assert calls == [False]


# @pt.id KIT-PROC-005-windows-filetime
# @pt.item Native Windows creation FILETIME identifies a real child
# @pt.condition A real sleeping child, wrong identity, then terminated process
# @pt.expected Valid native identity while alive, no kill for mismatch, death after wait
# @pt.target bridge.security.process_started, bridge.security.runner_alive, bridge.executor.kill_stale
# @pt.method integration
# @pt.legacy Windows returned None for all start identities
@pytest.mark.skipif(os.name != "nt", reason="native Windows GetProcessTimes")
def test_windows_native_filetime_lifecycle():
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"], **osutil.GROUP_KWARGS)
    try:
        identity = security.process_started(proc.pid)
        assert identity and identity.startswith("windows:")
        assert int(identity.split(":")[1]) > 0
        assert security.runner_alive(proc.pid, identity)
        assert not executor.kill_stale(proc.pid, identity + "0")
        assert proc.poll() is None
        proc.terminate()
        proc.wait(timeout=5)
        assert not security.runner_alive(proc.pid, identity)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
