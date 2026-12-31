"""Executable discovery trust controls; synthetic offline files only."""
import os
from pathlib import Path

import pytest

from bridge.runtime_trust import probe_env, resolve_binary


def executable(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\nexit 99\n")
    path.chmod(0o700)
    return path


@pytest.fixture
def binaries(tmp_path, monkeypatch):
    project = tmp_path / "project"
    command = "codex.exe" if os.name == "nt" else "codex"
    local = executable(project / "bin" / command)
    trusted = executable(tmp_path / "trusted" / command)
    monkeypatch.setenv("PATH", str(trusted.parent))
    return project, local, trusted


def test_external_default_resolves_absolute(binaries):
    root, _, trusted = binaries
    assert resolve_binary("codex", default="codex", root=root) == str(trusted.resolve())
    assert resolve_binary(str(trusted), default="codex", root=root) == str(trusted.resolve())


def test_checkout_shadow_is_not_selected(binaries, monkeypatch):
    import os
    root, local, trusted = binaries
    monkeypatch.chdir(root)
    monkeypatch.setenv("PATH", os.pathsep.join(("", "bin", str(local.parent), str(trusted.parent))))
    assert resolve_binary("codex", default="codex", root=root) == str(trusted.resolve())
    monkeypatch.setenv("PATH", os.pathsep.join(("", "bin", str(local.parent))))
    assert resolve_binary("codex", default="codex", root=root) is None


def test_arbitrary_project_override_not_authorized(binaries):
    root, local, trusted = binaries
    outside = executable(trusted.parent / "other")
    for override in (str(local), "bin/codex", "other", str(outside), "./codex"):
        assert resolve_binary(override, default="codex", root=root) is None


def test_symlink_into_checkout_is_not_authorized(binaries, monkeypatch):
    root, local, trusted = binaries
    try:
        trusted.unlink()
        trusted.symlink_to(local)
    except (OSError, NotImplementedError):
        pytest.skip("host does not provide symlink creation for this fixture")
    assert resolve_binary("codex", default="codex", root=root) is None


def test_managed_identity_never_falls_back(binaries, tmp_path):
    root, local, trusted = binaries
    managed = executable(tmp_path / "managed/codex")
    assert resolve_binary("codex", default="codex", root=root,
                          managed=managed) == str(managed.resolve())
    assert resolve_binary(str(local), default="codex", root=root, managed=managed) is None
    assert resolve_binary("codex", default="codex", root=root,
                          managed=root / "missing") is None
    managed.unlink()
    assert resolve_binary("codex", default="codex", root=root, managed=managed) is None


def test_probe_environment_excludes_credentials_and_loader_controls(binaries):
    import os
    root, local, trusted = binaries
    base = {
        "HOME": "/synthetic-home", "SYSTEMROOT": "C:/Windows", "LANG": "C",
        "PATH": os.pathsep.join(("", "bin", str(local.parent), str(trusted.parent))),
        "AWS_SECRET_ACCESS_KEY": "synthetic", "GITHUB_TOKEN": "synthetic",
        "CLAUDE_CODE_OAUTH_TOKEN": "synthetic", "CODEX_HOME": "/untrusted",
        "NODE_OPTIONS": "--require arbitrary.js", "PYTHONPATH": "/untrusted",
        "LD_PRELOAD": "/untrusted", "DYLD_INSERT_LIBRARIES": "/untrusted",
        "BASH_ENV": "/untrusted", "NPM_CONFIG_USERCONFIG": "/untrusted",
        "HTTP_PROXY": "synthetic", "LC_ALL": "C",
    }
    out = probe_env(base, root=root)
    assert out == {"HOME": "/synthetic-home", "SYSTEMROOT": "C:/Windows", "LANG": "C",
                   "LC_ALL": "C", "PATH": str(trusted.parent.resolve())}

def test_empty_probe_path_does_not_search_cwd(binaries):
    root, local, _ = binaries
    out = probe_env({"PATH": str(local.parent)}, root=root)
    assert out["PATH"] and Path(out["PATH"]).is_absolute()
    assert not Path(out["PATH"]).is_dir()


def test_external_adoption_is_explicit_and_digest_bound(binaries, tmp_path, monkeypatch):
    from bridge.runtime_trust import adopt_binary, adopted_binary, clear_adoption
    root, local, trusted = binaries
    custom = executable(tmp_path / "custom/vendor-tool")
    bridge_home = tmp_path / "bridge-private"
    monkeypatch.setenv("AGENT_BRIDGE_HOME", str(bridge_home))
    assert adopted_binary("codex", root=root) is None
    assert not bridge_home.exists()  # passive inventory must not create registry
    if os.name == "nt":
        with pytest.raises(ValueError, match="observer"):
            adopt_binary("codex", custom, root=root)
        assert not bridge_home.exists()
        return
    receipt = adopt_binary("codex", custom, root=root)
    assert receipt["provider"] == "openai"
    pin = bridge_home / "runtime-adopted/openai.json"
    assert pin.stat().st_mode & 0o777 == 0o600
    assert pin.parent.stat().st_mode & 0o777 == 0o700
    assert adopted_binary("openai", root=root) == custom.resolve()
    original = custom.stat()
    custom.write_text("#!/bin/sh\nexit 98\n")  # same length
    os.utime(custom, ns=(original.st_atime_ns, original.st_mtime_ns))
    with pytest.raises(ValueError, match="integrity changed"):
        adopted_binary("codex", root=root)
    adopt_binary("openai", custom, root=root)  # explicit repair
    assert adopted_binary("codex", root=root) == custom.resolve()
    assert clear_adoption("codex", root=root)
    assert custom.is_file() and adopted_binary("codex", root=root) is None
    assert not clear_adoption("codex", root=root)


def test_adoption_rejects_project_paths_and_unsafe_perms(binaries, tmp_path, monkeypatch):
    from bridge.runtime_trust import adopt_binary, adopted_binary
    root, local, trusted = binaries
    if os.name == "nt":
        with pytest.raises(ValueError, match="observer"):
            adopt_binary("codex", trusted, root=root)
        return
    with pytest.raises(ValueError, match="outside"):
        adopt_binary("codex", local, root=root)
    alias = tmp_path / "alias"
    alias.symlink_to(local)
    with pytest.raises(ValueError, match="outside"):
        adopt_binary("codex", alias, root=root)
    trusted.chmod(0o722)
    with pytest.raises(ValueError, match="safe owner"):
        adopt_binary("codex", trusted, root=root)
    trusted.chmod(0o700)
    with pytest.raises(ValueError, match="unknown runtime provider"):
        adopt_binary("../arbitrary", trusted, root=root)
    # The isolated bridge registry must never be created in the checkout.
    monkeypatch.setenv("AGENT_BRIDGE_HOME", str(root / "state"))
    with pytest.raises(ValueError, match="outside"):
        adopt_binary("codex", trusted, root=root)
    assert not (root / "state").exists()


def test_adoption_pin_symlink_or_permissions_fail_closed(binaries, tmp_path, monkeypatch):
    from bridge.runtime_trust import adopt_binary, adopted_binary, clear_adoption
    root, _, trusted = binaries
    if os.name == "nt":
        with pytest.raises(ValueError, match="observer"):
            adopt_binary("codex", trusted, root=root)
        return
    bridge_home = tmp_path / "bridge-private"
    monkeypatch.setenv("AGENT_BRIDGE_HOME", str(bridge_home))
    adopt_binary("codex", trusted, root=root)
    pin = bridge_home / "runtime-adopted/openai.json"
    pin.chmod(0o644)
    with pytest.raises(ValueError, match="unsafe"):
        adopted_binary("codex", root=root)
    with pytest.raises(ValueError, match="unsafe"):
        adopt_binary("codex", trusted, root=root)
    pin.chmod(0o600)
    sentinel = tmp_path / "sentinel"
    sentinel.write_bytes(pin.read_bytes())
    pin.unlink()
    pin.symlink_to(sentinel)
    before = sentinel.read_bytes()
    for action in (lambda: adopted_binary("codex", root=root),
                   lambda: adopt_binary("codex", trusted, root=root),
                   lambda: clear_adoption("codex", root=root)):
        with pytest.raises(ValueError, match="unsafe"):
            action()
    assert sentinel.read_bytes() == before and pin.is_symlink()


def test_adoption_registry_refuses_unsafe_parent_before_create(binaries, tmp_path, monkeypatch):
    from bridge.runtime_trust import adopt_binary, adopted_binary
    root, _, trusted = binaries
    if os.name == "nt":
        with pytest.raises(ValueError, match="observer"):
            adopt_binary("codex", trusted, root=root)
        return
    bridge_home = tmp_path / "bridge-unsafe"
    bridge_home.mkdir()
    bridge_home.chmod(0o777)
    monkeypatch.setenv("AGENT_BRIDGE_HOME", str(bridge_home))
    with pytest.raises(ValueError, match="unsafe"):
        adopt_binary("codex", trusted, root=root)
    with pytest.raises(ValueError, match="unsafe"):
        adopted_binary("codex", root=root)
    assert not (bridge_home / "runtime-adopted").exists()


def test_execution_env_preserves_toolchain_without_loader_path_injection(binaries):
    from bridge.runtime_trust import execution_env
    root, local, trusted = binaries
    env = execution_env({"PATH": os.pathsep.join((".", str(local.parent), str(trusted.parent))),
                         "JAVA_HOME": "/owner/java", "NODE_OPTIONS": "bad", "PYTHONPATH": "bad",
                         "DYLD_INSERT_LIBRARIES": "bad", "LD_PRELOAD": "bad"}, root=root)
    assert env == {"PATH": str(trusted.parent.resolve()), "JAVA_HOME": "/owner/java"}
