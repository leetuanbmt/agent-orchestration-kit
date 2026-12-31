"""Health probes only selected adapters and configured Codex account homes."""

from bridge import sandbox, service
from bridge.executor import Adapter
from tests.conftest import run


def test_claude_only_does_not_probe_codex(make_orch, monkeypatch):
    monkeypatch.setattr(sandbox, "backend", lambda: "landlock")
    b = make_orch("""
accounts:
  claude-main: {provider: anthropic, home: "{home}/cl"}
agents:
  client: {adapter: client}
  headless: {adapter: claude-cli, account: claude-main, allow_write: true}
roles:
  reviewer: client
  executor: headless
""")
    probes = []
    def available(self):
        probes.append(("available", self.name))
        return "/fake/claude"
    def version(self):
        probes.append(("version", self.name))
        return "2.1.306"
    monkeypatch.setattr(Adapter, "available", available)
    monkeypatch.setattr(Adapter, "version", version)
    h = run(b.health())
    assert h["ok"] and h["codex"] == {"path": None}
    assert probes == [("available", "claude-cli"), ("version", "claude-cli")]


def test_health_deduplicates_versions_and_uses_configured_homes(make_orch, monkeypatch):
    monkeypatch.setattr(sandbox, "backend", lambda: "landlock")
    b = make_orch("""
accounts:
  work: {provider: openai, home: "{home}/work"}
  personal: {provider: openai, home: "{home}/personal"}
agents:
  client: {adapter: client}
  a: {adapter: codex-cli, account: work}
  b: {adapter: codex-cli, account: work}
  c: {adapter: codex-cli, account: personal}
roles:
  reviewer: client
  executor: a
""")
    probes = []
    versions = []
    outcomes = {"work": True, "personal": False}
    def auth(cfg, acc, *, root, allow_credential_probe=False):
        assert root == b.root and acc.home is not None
        probes.append(acc.name)
        return outcomes[acc.name]
    def version(self):
        versions.append(self.name)
        return "0.163.0"
    monkeypatch.setattr(service, "login_status", auth)
    monkeypatch.setattr(Adapter, "version", version)
    h = run(b.health())
    assert h["ok"] and h["codex"]["logged_in"] is True
    assert h["codex"]["accounts"] == {"personal": False, "work": True}
    assert h["codex"]["version"] == h["adapters"]["codex-cli"]["version"]
    assert versions == ["codex-cli"]
    assert probes == ["personal", "work"]
    # Explicit probe remains fresh, independent of any presentation result.
    outcomes["work"] = False
    assert b.verify_account("work")["logged_in"] is False
    assert probes[-1] == "work"
    h = run(b.health())
    assert not h["ok"]
    assert "codex_logged_out" in {p["code"] for p in h["problems"]}
    outcomes["work"] = None
    h = run(b.health())
    assert not h["ok"] and h["codex"]["logged_in"] is None
    assert "codex_auth_unknown" in {p["code"] for p in h["problems"]}
