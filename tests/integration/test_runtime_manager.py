"""Isolated native package lifecycle/security fixtures (no vendor/network credentials)."""
from __future__ import annotations

import hashlib
import io
import json
import os
import sys
import tarfile
from pathlib import Path

import pytest

from bridge import runtime, runtime_trust
from bridge.config import BridgeConfig

pytestmark = pytest.mark.skipif(os.name == "nt", reason="native Windows is observer-only")


def package(version: str, *, malicious: str | None = None) -> bytes:
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as archive:
        script = (f"#!{sys.executable}\nimport sys\n"
                  f"print('codex-cli {version}' if '--version' in sys.argv "
                  "else '--json --output-schema --output-last-message --ignore-user-config')\n").encode()
        for filename, content, mode in (("bin/codex", script, 0o755), ("codex-path/rg", b"helper", 0o755)):
            member = tarfile.TarInfo(filename)
            member.size, member.mode = len(content), mode
            archive.addfile(member, io.BytesIO(content))
        if malicious:
            member = tarfile.TarInfo(malicious)
            member.size = 1
            archive.addfile(member, io.BytesIO(b"x"))
    return data.getvalue()


def fixture_release(monkeypatch, version, raw):
    tag = "rust-v" + version
    artifact = "codex-package-x86_64-unknown-linux-musl.tar.gz"
    monkeypatch.setattr(runtime, "release_plan", lambda provider, version="latest": {
        "provider": provider, "version": tag, "asset": artifact,
        "url": "https://github.com/openai/codex/releases/download/" + tag + "/" + artifact,
        "sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw), "source": "fixture"})
    monkeypatch.setattr(runtime, "_open", lambda url: io.BytesIO(raw))
    return tag


def test_install_update_rollback_and_detect_helper_tampering(tmp_path, monkeypatch, repo):
    monkeypatch.setenv("AGENT_BRIDGE_HOME", str(tmp_path / "private"))
    v1 = fixture_release(monkeypatch, "0.1.0", package("0.1.0"))
    observed = runtime.install_runtime("openai")
    assert observed["installed_version"] == "0.1.0"
    assert runtime.resolve_provider(BridgeConfig(), "openai", repo) == observed["path"]
    assert observed["authentication"] == "NOT_CHECKED"
    v2 = fixture_release(monkeypatch, "0.2.0", package("0.2.0"))
    runtime.install_runtime("openai")
    assert v2 in str(runtime.active_runtime("openai"))
    runtime.use_runtime("openai", v1)
    assert v1 in str(runtime.active_runtime("openai"))
    assert (runtime._base("openai") / v2).is_dir()
    helper = runtime._base("openai") / v1 / "codex-path/rg"
    old = helper.stat()
    helper.chmod(0o700)
    helper.write_bytes(b"attack")
    helper.chmod(0o500)
    os.utime(helper, ns=(old.st_atime_ns, old.st_mtime_ns))
    with pytest.raises(ValueError, match="component checksum"):
        runtime.active_runtime("openai")
    assert runtime.status(BridgeConfig(), repo)[0]["source"] == "unavailable"


@pytest.mark.parametrize("malicious", ["../outside", "/absolute", "bin/CODEX", "bin\\escape"])
def test_bad_archive_does_not_activate_or_overwrite(tmp_path, monkeypatch, malicious):
    monkeypatch.setenv("AGENT_BRIDGE_HOME", str(tmp_path / "private"))
    v1 = fixture_release(monkeypatch, "0.1.0", package("0.1.0"))
    runtime.install_runtime("openai")
    fixture_release(monkeypatch, "0.2.0", package("0.2.0", malicious=malicious))
    with pytest.raises(ValueError, match="archive member"):
        runtime.install_runtime("openai")
    assert v1 in str(runtime.active_runtime("openai"))
    assert not (tmp_path / "outside").exists()


def test_digest_mismatch_and_version_mismatch_fail_closed(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_BRIDGE_HOME", str(tmp_path / "private"))
    fixture_release(monkeypatch, "0.1.0", package("0.1.0"))
    monkeypatch.setattr(runtime, "_open", lambda url: io.BytesIO(b"wrong"))
    with pytest.raises(ValueError, match="size or SHA256"):
        runtime.install_runtime("openai")
    assert runtime.active_runtime("openai") is None
    fixture_release(monkeypatch, "0.2.0", package("0.3.0"))
    with pytest.raises(ValueError, match="version probe"):
        runtime.install_runtime("openai")
    assert runtime.active_runtime("openai") is None


def test_provider_catalog_has_no_implicit_install_or_auth(monkeypatch, repo):
    monkeypatch.setattr(runtime, "_open", lambda *a: pytest.fail("unexpected network"))
    monkeypatch.setattr(runtime.subprocess, "run", lambda *a, **k: pytest.fail("unexpected child"))
    rows = runtime.status(BridgeConfig(), repo)
    assert {r["provider"] for r in rows} == set(runtime.PROVIDERS)
    assert all(r["auth_status"] == "NOT_CHECKED" for r in rows)
    assert runtime.guide("anthropic")["configuration"] == "aok config-init single-claude"


def test_adopted_identity_precedes_path_and_fails_closed(tmp_path, monkeypatch, repo):
    monkeypatch.setenv("AGENT_BRIDGE_HOME", str(tmp_path / "private"))
    vendor = tmp_path / "vendor"
    vendor.mkdir(mode=0o700)
    exe = vendor / "codex"
    exe.write_text("#!/bin/sh\nexit 0\n")
    exe.chmod(0o500)
    runtime_trust.adopt_binary("openai", exe, root=repo)
    assert runtime.resolve_provider(BridgeConfig(), "openai", repo) == str(exe.resolve())
    assert runtime.status(BridgeConfig(), repo)[0]["source"] == "adopted"
    exe.chmod(0o700)
    exe.write_text("#!/bin/sh\nexit 1\n")
    exe.chmod(0o500)
    with pytest.raises(ValueError, match="integrity changed"):
        runtime.resolve_provider(BridgeConfig(), "openai", repo)


def test_project_cannot_inject_provider_into_read_only_probes(repo, monkeypatch):
    from bridge import accounts
    fake = repo / "fake-claude"
    marker = repo / "executed"
    fake.write_text(f"#!{sys.executable}\nfrom pathlib import Path\nPath({str(marker)!r}).touch()\n")
    fake.chmod(0o700)
    cfg = BridgeConfig(claude_bin=str(fake))
    account = accounts.Account("cl", None, "anthropic")
    assert accounts.login_status(cfg, account, root=repo) is None
    assert not marker.exists()


def test_provider_probe_uses_only_trusted_external_binary_and_no_ambient_secrets(repo, tmp_path, monkeypatch):
    from bridge import accounts
    outside = tmp_path / "vendor"
    outside.mkdir(mode=0o700)
    record = tmp_path / "observed.json"
    tool = outside / "claude"
    tool.write_text(f"#!{sys.executable}\nimport os,json,pathlib\n"
                    f"pathlib.Path({str(record)!r}).write_text(json.dumps(dict(os.environ)))\n"
                    "print(json.dumps({'loggedIn': True}))\n")
    tool.chmod(0o500)
    monkeypatch.setenv("PATH", str(outside) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "synthetic-aws")
    monkeypatch.setenv("GITHUB_TOKEN", "synthetic-git")
    monkeypatch.setenv("NODE_OPTIONS", "synthetic-loader")
    monkeypatch.setenv("AGENT_BRIDGE_CLAUDE_QA_TOKEN", "sk-ant-oat-synthetic-qa")
    accounts.capture_env_secrets()
    account = accounts.Account("qa", None, "anthropic", token_env="AGENT_BRIDGE_CLAUDE_QA_TOKEN")
    cfg = BridgeConfig()
    assert accounts.login_status(cfg, account, root=repo) is None
    assert not record.exists()
    assert accounts.login_status(cfg, account, root=repo, allow_credential_probe=True) is True
    observed = json.loads(record.read_text())
    assert observed["CLAUDE_CODE_OAUTH_TOKEN"] == "sk-ant-oat-synthetic-qa"
    assert not ({"AWS_SECRET_ACCESS_KEY", "GITHUB_TOKEN", "NODE_OPTIONS"} & observed.keys())


def test_untracked_special_file_or_directory_invalidates_package(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_BRIDGE_HOME", str(tmp_path / "private"))
    v1 = fixture_release(monkeypatch, "0.1.0", package("0.1.0"))
    runtime.install_runtime("openai")
    directory = runtime._base("openai") / v1
    fifo = directory / "unexpected"
    os.mkfifo(fifo)
    with pytest.raises(ValueError, match="special file"):
        runtime.active_runtime("openai")
    fifo.unlink()
    (directory / "new-dir").mkdir(mode=0o700)
    with pytest.raises(ValueError, match="file set changed"):
        runtime.active_runtime("openai")


def test_activation_rolls_back_if_adoption_cannot_be_cleared(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_BRIDGE_HOME", str(tmp_path / "private"))
    v1 = fixture_release(monkeypatch, "0.1.0", package("0.1.0"))
    runtime.install_runtime("openai")
    v2 = fixture_release(monkeypatch, "0.2.0", package("0.2.0"))
    runtime.install_runtime("openai")
    runtime.use_runtime("openai", v1)
    monkeypatch.setattr(runtime_trust, "clear_adoption", lambda *a, **k:
                        (_ for _ in ()).throw(ValueError("pin clear failed")))
    with pytest.raises(ValueError, match="pin clear failed"):
        runtime.use_runtime("openai", v2)
    assert v1 in str(runtime.active_runtime("openai"))


def test_explicit_token_storage_does_not_probe_checkout_binary(repo, monkeypatch):
    import argparse
    from bridge import accounts, cli

    marker = repo / "credential-probe-called"
    vendor = repo / "claude"
    vendor.write_text(f"#!{sys.executable}\nfrom pathlib import Path\nPath({str(marker)!r}).touch()\n")
    vendor.chmod(0o700)
    monkeypatch.setenv("PATH", str(repo) + os.pathsep + os.environ["PATH"])
    monkeypatch.setattr(cli.getpass, "getpass", lambda *_: "sk-ant-api-synthetic")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    cfg = BridgeConfig(claude_bin=str(vendor))
    acc = accounts.Account("test", None, "anthropic", credential="file", credential_kind="api_key")
    result = cli._set_file_token(argparse.Namespace(delete=False), cfg, acc, root=repo)
    assert result["stored"] and not result["logged_in"]
    assert not marker.exists()


def test_runtime_store_cannot_be_placed_in_checkout(repo, monkeypatch):
    monkeypatch.setenv("AGENT_BRIDGE_HOME", str(repo / "state"))
    fixture_release(monkeypatch, "0.1.0", package("0.1.0"))
    with pytest.raises(ValueError):
        runtime.install_runtime("openai", root=repo)
    assert not (repo / "state" / "runtime").exists()


def test_invalid_new_receipt_cannot_activate(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_BRIDGE_HOME", str(tmp_path / "private"))
    v1 = fixture_release(monkeypatch, "0.1.0", package("0.1.0"))
    runtime.install_runtime("openai")
    v2 = fixture_release(monkeypatch, "0.2.0", package("0.2.0"))
    atomic = runtime._atomic
    def bad_receipt(path, record):
        atomic(path, record)
        if path.name == "release.json":
            with path.open("ab") as out:
                out.write(b" " * (64 * 1024))
    monkeypatch.setattr(runtime, "_atomic", bad_receipt)
    with pytest.raises(ValueError, match="invalid runtime metadata"):
        runtime.install_runtime("openai")
    assert v1 in str(runtime.active_runtime("openai"))
    assert not (runtime._base("openai") / v2).exists()
