"""Cross-surface entrypoints preserve the original agent/human boundary."""
from __future__ import annotations

import pytest

from bridge import cli


def test_desktop_help_is_available_without_renderer(capsys):
    with pytest.raises(SystemExit) as result:
        cli.main(["desktop", "--help"])
    assert result.value.code == 0
    text = capsys.readouterr().out
    assert "--port" in text and "--read-only" in text and "--engine" in text


def test_desktop_never_enters_from_a_bridge_started_agent(monkeypatch, capsys):
    monkeypatch.setenv("AGENT_BRIDGE_AGENT", "1")
    with pytest.raises(SystemExit) as result:
        cli.main(["desktop"])
    assert result.value.code == 2
    assert "refused" in capsys.readouterr().err


def test_desktop_dispatches_explicit_local_options(monkeypatch):
    from bridge import desktop

    seen = []
    monkeypatch.setattr(desktop, "run_desktop", lambda **kwargs: seen.append(kwargs))
    cli.main(["desktop", "--port", "0", "--read-only", "--engine", "gtk"])
    assert seen == [{"port": 0, "read_only": True, "engine": "gtk"}]


def test_desktop_rejects_unknown_engine_before_launch(capsys):
    with pytest.raises(SystemExit) as result:
        cli.main(["desktop", "--engine", "arbitrary"])
    assert result.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_cli_error_does_not_emit_terminal_control_sequence(monkeypatch, capsys):
    async def broken(_args):
        raise ValueError("bad\x1b]52;c;clipboard\x07value")

    monkeypatch.setattr(cli, "_run", broken)
    monkeypatch.setattr(cli.sys.stderr, "isatty", lambda: True)
    with pytest.raises(SystemExit) as result:
        cli.main(["status", "T0001"])
    assert result.value.code == 1
    message = capsys.readouterr().err
    assert "error: bad" in message and "\x1b" not in message and "\x07" not in message
