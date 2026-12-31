"""Explicit, user-local provider runtime lifecycle. No background downloads or sign-in.

Only upstream, pinned native packages with a release-published SHA256 are managed.
Other providers use their official installation/login protocols; AOK never proxies
subscriptions, copies tokens, runs a remote shell installer, or bundles vendor accounts.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Iterator

from . import osutil, registry

MAX_ARCHIVE = 512 * 1024 * 1024
MAX_EXPANDED = 1024 * 1024 * 1024
MAX_FILES = 10_000
TAG = re.compile(r"(?:rust-v|v)?\d+\.\d+\.\d+(?:[-.][A-Za-z0-9.-]+)?\Z")
HASH = re.compile(r"[a-f0-9]{64}\Z")


@dataclass(frozen=True)
class Provider:
    command: str
    config_key: str
    label: str
    adapter: str
    install_url: str
    auth_url: str
    repo: str | None = None


PROVIDERS = {
    "openai": Provider("codex", "codex_bin", "OpenAI Codex", "codex-cli",
                       "https://github.com/openai/codex#quickstart",
                       "https://developers.openai.com/codex/auth", "openai/codex"),
    "anthropic": Provider("claude", "claude_bin", "Claude Code", "claude-cli",
                          "https://code.claude.com/docs/en/setup",
                          "https://code.claude.com/docs/en/quickstart"),
    "google": Provider("agy", "agy_bin", "Google Antigravity", "agy-cli",
                       "https://antigravity.google/docs/install/",
                       "https://antigravity.google/docs/cli/reference/"),
    "opencode": Provider("opencode", "opencode_bin", "OpenCode", "opencode-cli",
                         "https://opencode.ai/docs",
                         "https://opencode.ai/docs/cli/providers/", "anomalyco/opencode"),
}


def _provider(name: str) -> Provider:
    try:
        return PROVIDERS[name]
    except KeyError:
        raise ValueError(f"unknown provider {name!r}; choose {', '.join(PROVIDERS)}") from None


def _platform_asset(provider: str) -> str | None:
    os_name = platform.system()
    machine = platform.machine().lower()
    arm = machine in {"arm64", "aarch64"}
    x64 = machine in {"x86_64", "amd64"}
    if not (arm or x64) or os_name not in {"Linux", "Darwin"}:
        return None
    if provider == "openai":
        arch = "aarch64" if arm else "x86_64"
        target = "apple-darwin" if os_name == "Darwin" else "unknown-linux-musl"
        return f"codex-package-{arch}-{target}.tar.gz"
    if provider == "opencode":
        target = "darwin" if os_name == "Darwin" else "linux"
        arch = "arm64" if arm else "x64-baseline"
        suffix = (".zip" if os_name == "Darwin" else
                  "-musl.tar.gz" if any(Path("/lib").glob("ld-musl-*.so.1")) else ".tar.gz")
        return f"opencode-{target}-{arch}{suffix}"
    return None


def _base(provider: str) -> Path:
    _provider(provider)
    return registry.bridge_home() / "runtime" / provider


def _owned_directory(path: Path, *, create: bool = False) -> Path:
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        raise ValueError("runtime directory must be a real user-owned directory")
    info = path.stat()
    if hasattr(os, "getuid") and (info.st_uid != os.getuid() or info.st_mode & 0o077):
        raise ValueError("runtime directory must be private to the current user (0700)")
    return path


def _managed_base(provider: str, *, create: bool = False, root: Path | None = None) -> Path:
    _provider(provider)
    project = root
    root = registry.bridge_home()
    if project is not None and root.resolve().is_relative_to(project.resolve()):
        raise ValueError("managed runtime store must be outside the project")
    if create:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    _owned_directory(root)
    parent = _owned_directory(root / "runtime", create=create)
    return _owned_directory(parent / provider, create=create)


def _metadata(path: Path) -> dict:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 64 * 1024:
        raise ValueError("invalid runtime metadata")
    info = path.stat()
    if hasattr(os, "getuid") and (info.st_uid != os.getuid() or info.st_mode & 0o077):
        raise ValueError("runtime metadata must be private to the current user")
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict):
        raise ValueError("invalid runtime metadata")
    return data


def _atomic(path: Path, data: dict) -> None:
    fd, name = tempfile.mkstemp(prefix=".runtime-", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(data, out, indent=2)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


@contextlib.contextmanager
def _locked(base: Path) -> Iterator[None]:
    path = base / "install.lock"
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("unsafe runtime lock")
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "r+b") as handle:
        if os.fstat(fd).st_size == 0:
            handle.write(b"\0")
            handle.flush()
        osutil.lock(handle)
        try:
            yield
        finally:
            osutil.unlock(handle)


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlsplit(newurl)
        if parsed.scheme != "https" or parsed.hostname not in {
                "api.github.com", "github.com", "release-assets.githubusercontent.com",
                "objects.githubusercontent.com"} or parsed.username or parsed.password:
            raise ValueError("untrusted runtime download redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, *, metadata_token: str | None = None):
    request = urllib.request.Request(url, headers={"User-Agent": "aok-runtime",
                                                   "Accept": "application/vnd.github+json" if
                                                   url.startswith("https://api.github.com/") else "*/*"})
    # CI may explicitly supply a read-only token for public release metadata.
    # It is never added to asset requests or forwarded across redirects.
    if metadata_token is not None:
        if not url.startswith("https://api.github.com/") or urllib.parse.urlsplit(url).netloc != "api.github.com":
            raise ValueError("release metadata token requires the GitHub API origin")
        request.add_unredirected_header("Authorization", f"Bearer {metadata_token}")
    return urllib.request.build_opener(_Redirect()).open(request, timeout=45)


def release_plan(provider: str, version: str = "latest", *, metadata_token: str | None = None) -> dict[str, Any]:
    """Fetch release metadata, but neither install nor execute anything."""
    spec = _provider(provider)
    asset = _platform_asset(provider)
    if not spec.repo or not asset:
        raise ValueError(f"{spec.label} has no verified managed package for this host; "
                         f"use its official installer: {spec.install_url}")
    if version != "latest" and not TAG.fullmatch(version):
        raise ValueError("version must be latest or an explicit release tag")
    tag = version
    if version != "latest" and not version.startswith(("rust-v", "v")):
        tag = ("rust-v" if provider == "openai" else "v") + version
    suffix = "latest" if version == "latest" else f"tags/{tag}"
    url = f"https://api.github.com/repos/{spec.repo}/releases/{suffix}"
    request = _open(url, metadata_token=metadata_token) if metadata_token else _open(url)
    with request as response:
        raw = response.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError("release metadata was too large")
    data = json.loads(raw)
    tag = data.get("tag_name")
    if (not isinstance(tag, str) or not TAG.fullmatch(tag) or data.get("draft")
            or data.get("prerelease") or (version != "latest" and
                tag != (version if version.startswith(("rust-v", "v")) else
                        ("rust-v" if provider == "openai" else "v") + version))):
        raise ValueError("release is not an explicitly supported stable version")
    matches = [a for a in data.get("assets", []) if a.get("name") == asset]
    if len(matches) != 1:
        raise ValueError(f"upstream release has no unique native asset {asset}")
    item = matches[0]
    expected_url = f"https://github.com/{spec.repo}/releases/download/{tag}/{asset}"
    digest = item.get("digest") or ""
    size = item.get("size")
    if (item.get("browser_download_url") != expected_url or
            not digest.startswith("sha256:") or not HASH.fullmatch(digest[7:]) or
            not isinstance(size, int) or not 0 < size <= MAX_ARCHIVE):
        raise ValueError("release asset is missing trusted digest, size, or canonical URL")
    return {"provider": provider, "version": tag, "asset": asset, "url": expected_url,
            "sha256": digest[7:], "size": size, "source": f"https://github.com/{spec.repo}/releases/tag/{tag}"}


def _download(plan: dict, path: Path) -> None:
    digest = hashlib.sha256()
    total = 0
    with _open(plan["url"]) as inp, path.open("xb") as out:
        while chunk := inp.read(1024 * 1024):
            total += len(chunk)
            if total > plan["size"] or total > MAX_ARCHIVE:
                raise ValueError("runtime download exceeded release size")
            digest.update(chunk)
            out.write(chunk)
    if total != plan["size"] or digest.hexdigest() != plan["sha256"]:
        raise ValueError("runtime download size or SHA256 mismatch")


def _safe_name(name: str) -> PurePosixPath:
    normal = name.rstrip("/")
    path = PurePosixPath(normal)
    if (not normal or path.is_absolute() or "\\" in normal or
            ":" in normal or any(p in {"..", "."} for p in normal.split("/")) or
            any(ord(c) < 32 or ord(c) == 127 for c in normal)):
        raise ValueError("unsafe runtime archive member")
    return path


def _extract(archive: Path, target: Path) -> None:
    """Bounded extraction of upstream regular files only, never links or special files."""
    target.mkdir(mode=0o700)
    total = 0
    seen = set()

    def write(name: str, size: int, mode: int, stream=None, *, directory=False):
        nonlocal total
        rel = _safe_name(name)
        # Avoid duplicate and case-fold ambiguous members across native filesystems.
        key = str(rel).casefold()
        if key in seen or len(seen) >= MAX_FILES:
            raise ValueError("duplicate or excessive archive members")
        seen.add(key)
        path = target.joinpath(*rel.parts)
        if directory:
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
            return
        total += size
        if size < 0 or total > MAX_EXPANDED:
            raise ValueError("runtime archive exceeds expansion limit")
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        copied = 0
        with path.open("xb") as out:
            while chunk := stream.read(min(1024 * 1024, size - copied + 1)):
                copied += len(chunk)
                if copied > size:
                    raise ValueError("runtime member exceeded declared size")
                out.write(chunk)
        if copied != size:
            raise ValueError("runtime member truncated")
        path.chmod(0o500 if mode & stat.S_IXUSR else 0o400)

    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as z:
            for member in z.infolist():
                mode = member.external_attr >> 16
                if stat.S_IFMT(mode) not in {0, stat.S_IFREG, stat.S_IFDIR}:
                    raise ValueError("runtime archive contains a link or special file")
                if member.is_dir():
                    write(member.filename, 0, mode, directory=True)
                else:
                    with z.open(member) as stream:
                        write(member.filename, member.file_size, mode, stream)
    else:
        with tarfile.open(archive, mode="r:gz") as tf:
            for member in tf:
                if member.isdir():
                    write(member.name, 0, member.mode, directory=True)
                elif member.isfile():
                    with tf.extractfile(member) as stream:
                        write(member.name, member.size, member.mode, stream)
                else:
                    raise ValueError("runtime archive contains a link or special file")


def _binary_in(target: Path, provider: str) -> Path:
    name = _provider(provider).command
    candidates = [p for p in target.rglob(name) if p.is_file() and not p.is_symlink()
                  and (provider != "openai" or p.parent.name == "bin")]
    if len(candidates) != 1:
        raise ValueError("upstream archive has no unique expected runtime executable")
    binary = candidates[0]
    binary.chmod(0o500)
    return binary


def _hash_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _check_command(binary: Path, tag: str, provider: str, *, root: Path | None = None) -> str:
    from .runtime_trust import probe_env

    env = probe_env(os.environ, root=root)
    with tempfile.TemporaryDirectory(prefix="aok-runtime-probe-") as probe:
        env.update(HOME=probe, USERPROFILE=probe, CODEX_HOME=probe, CLAUDE_CONFIG_DIR=probe)
        result = subprocess.run([str(binary), "--version"], cwd=probe, env=env,
                                stdin=subprocess.DEVNULL, capture_output=True,
                                text=True, errors="replace", timeout=30, check=False)
        line = (result.stdout or result.stderr).strip().splitlines()
        version = re.search(r"\d+\.\d+\.\d+(?:[-.][A-Za-z0-9.-]+)?", tag)
        if result.returncode or not version or not line or not re.search(
                r"(?<![\d.])" + re.escape(version.group()) + r"(?![\d.])", line[0]):
            raise ValueError(f"runtime version probe did not match the release metadata (exit {result.returncode})")
        args = ["exec", "--help"] if provider == "openai" else ["run", "--help"]
        help_result = subprocess.run([str(binary), *args], cwd=probe, env=env,
                                     stdin=subprocess.DEVNULL, capture_output=True,
                                     text=True, errors="replace", timeout=30, check=False)
        flags = ("--json", "--output-schema", "--output-last-message", "--ignore-user-config") \
            if provider == "openai" else ("--format", "--standalone", "--session")
        if help_result.returncode or not all(flag in help_result.stdout for flag in flags):
            raise ValueError("runtime release lacks the adapter's required command-line options")
        return version.group()


def _activate(base: Path, provider: str, version: str, *, root: Path | None = None) -> None:
    """Switch the active pointer transactionally relative to a validated external pin."""
    from .runtime_trust import adopted_binary, clear_adoption

    adopted_binary(provider, root=root)  # fail before changing the selected runtime
    pointer = base / "active.json"
    previous = _metadata(pointer) if pointer.exists() or pointer.is_symlink() else None
    _atomic(pointer, {"version": version})
    try:
        clear_adoption(provider, root=root)
    except (OSError, ValueError):
        if previous is None:
            pointer.unlink()
        else:
            _atomic(pointer, previous)
        raise


def install_runtime(provider: str, version: str = "latest", *, root: Path | None = None,
                    metadata_token: str | None = None) -> dict:
    from . import platforms
    from .runtime_trust import adopted_binary

    platforms.require_execution_host()
    _provider(provider)
    adopted_binary(provider, root=root)  # refuse an unsafe existing pin before downloading
    plan = (release_plan(provider, version, metadata_token=metadata_token) if metadata_token
            else release_plan(provider, version))
    base = _managed_base(provider, create=True, root=root)
    with _locked(base):
        version_dir = base / plan["version"]
        if version_dir.exists():
            record = _metadata(version_dir / "release.json")
            if record.get("sha256") != plan["sha256"]:
                raise ValueError("local immutable version differs from upstream release digest")
            _validated_binary(base, record)
        else:
            with tempfile.TemporaryDirectory(prefix=".staging-", dir=base) as tmp:
                stage = Path(tmp)
                archive = stage / "asset"
                _download(plan, archive)
                package = stage / "package"
                _extract(archive, package)
                binary = _binary_in(package, provider)
                installed_version = _check_command(binary, plan["version"], provider, root=root)
                files = {path.relative_to(package).as_posix(): _hash_file(path)
                         for path in package.rglob("*") if path.is_file()}
                directories = sorted(path.relative_to(package).as_posix()
                                     for path in package.rglob("*") if path.is_dir())
                record = {**plan, "binary": binary.relative_to(package).as_posix(),
                          "binary_sha256": files[binary.relative_to(package).as_posix()],
                          "files": files, "directories": directories,
                          "installed_version": installed_version}
                _atomic(package / "release.json", record)
                record = _metadata(package / "release.json")
                os.replace(package, version_dir)
                # Validate the actual installed receipt and complete file set before
                # committing the pointer. Only this newly created private version
                # is removed on failed validation.
                try:
                    _validated_binary(base, record)
                except (OSError, ValueError, TypeError):
                    shutil.rmtree(version_dir)
                    raise
        _activate(base, provider, plan["version"], root=root)
    return {**record, "path": str(_validated_binary(base, record).resolve()),
            "authentication": "NOT_CHECKED", "native_execution": "NOT_VERIFIED"}


# Avoid rehashing a 200 MB executable on every read-only dashboard poll. Stat
# identity includes ctime and inode, so replacing/changing it invalidates the cache.
_HASH_CACHE: dict[tuple, str] = {}


def _validated_binary(base: Path, record: dict) -> Path:
    version = record.get("version")
    relative = record.get("binary")
    digest = record.get("binary_sha256")
    if (not isinstance(version, str) or not TAG.fullmatch(version) or
            not isinstance(relative, str) or not isinstance(digest, str) or not HASH.fullmatch(digest)
            or record.get("provider") != base.name):
        raise ValueError("invalid runtime release record")
    directory = _owned_directory(base / version)
    files = record.get("files")
    if (not isinstance(files, dict) or not 0 < len(files) <= MAX_FILES or
            files.get(relative) != digest):
        raise ValueError("runtime receipt is missing component digests")
    expected_dirs = record.get("directories")
    if not isinstance(expected_dirs, list) or not all(isinstance(item, str) for item in expected_dirs):
        raise ValueError("runtime receipt is missing directory inventory")
    actual_names, actual_dirs = set(), set()
    for member in directory.rglob("*"):
        mode = member.lstat().st_mode
        name = member.relative_to(directory).as_posix()
        if stat.S_ISDIR(mode):
            actual_dirs.add(name)
            if hasattr(os, "getuid") and (member.stat().st_uid != os.getuid() or mode & 0o077):
                raise ValueError("runtime package directory is not private")
        elif stat.S_ISREG(mode):
            if name != "release.json":
                actual_names.add(name)
        else:
            raise ValueError("runtime package contains an unexpected special file")
    if actual_names != set(files) or actual_dirs != set(expected_dirs):
        raise ValueError("runtime package file set changed")
    for name, expected in files.items():
        if not isinstance(expected, str) or not HASH.fullmatch(expected):
            raise ValueError("invalid runtime component digest")
        rel = _safe_name(name)
        candidate = directory.joinpath(*rel.parts)
        if (candidate.is_symlink() or not candidate.is_file() or
                candidate.resolve() != directory.resolve().joinpath(*rel.parts)):
            raise ValueError("runtime package contains an unsafe path")
        info = candidate.stat()
        if hasattr(os, "getuid") and (info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise ValueError("runtime package is not private")
        key = (str(candidate), info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        actual = _HASH_CACHE.get(key)
        if actual is None:
            actual = _hash_file(candidate)
            if len(_HASH_CACHE) >= 2048:
                _HASH_CACHE.clear()
            _HASH_CACHE[key] = actual
        if actual != expected:
            raise ValueError("runtime component checksum changed: " + name)
    return directory.joinpath(*_safe_name(relative).parts)


def active_runtime(provider: str, *, root: Path | None = None) -> Path | None:
    """No network or child process; a corrupt active package is a hard refusal."""
    base = _base(provider)
    active_path = base / "active.json"
    if not active_path.exists() and not active_path.is_symlink():
        return None
    base = _managed_base(provider, root=root)
    active = _metadata(base / "active.json").get("version")
    if not isinstance(active, str) or not TAG.fullmatch(active):
        raise ValueError("invalid active runtime version")
    record = _metadata(_owned_directory(base / active) / "release.json")
    if record.get("version") != active:
        raise ValueError("active runtime version record mismatch")
    return _validated_binary(base, record)


def resolve_provider(cfg: Any, provider: str, root: Path | None = None) -> str | None:
    from .runtime_trust import adopted_binary, resolve_binary

    spec = _provider(provider)
    configured = getattr(cfg, spec.config_key)
    selected = adopted_binary(provider, root=root) or active_runtime(provider, root=root)
    if selected is not None:
        trusted = resolve_binary(spec.command, default=spec.command, root=root, managed=selected)
        if configured == spec.command:
            return trusted
        configured_path = Path(configured)
        if (trusted and configured_path.is_absolute() and
                (root is None or not configured_path.absolute().is_relative_to(root.resolve())) and
                configured_path.resolve() == Path(trusted)):
            return trusted
        return None
    return resolve_binary(configured, default=spec.command, root=root)


def status(cfg: Any, root: Path | None = None) -> list[dict]:
    rows = []
    for name, item in PROVIDERS.items():
        try:
            path = resolve_provider(cfg, name, root)
            from .runtime_trust import adopted_binary
            adopted = adopted_binary(name, root=root)
            managed = active_runtime(name, root=root) if adopted is None else None
            error = None if path else "runtime not installed or executable override is not trusted"
        except (OSError, ValueError, TypeError) as exc:
            path = managed = adopted = None
            error = str(exc)
        rows.append({"provider": name, "command": item.command, "label": item.label, "adapter": item.adapter,
                     "executable": path, "source": "adopted" if path and adopted else
                     "managed" if path and managed and path == str(managed.resolve())
                     else "host" if path else "unavailable",
                     "managed_install_supported": bool(_platform_asset(name)),
                     "install_url": item.install_url, "auth_url": item.auth_url,
                     "auth_status": "NOT_CHECKED", "error": error})
    return rows


def use_runtime(provider: str, version: str, *, root: Path | None = None) -> dict:
    """Activate a previously installed immutable version without network or deletion."""
    from . import platforms
    platforms.require_execution_host()
    if not TAG.fullmatch(version):
        raise ValueError("provide an installed release tag")
    base = _managed_base(provider, root=root)
    with _locked(base):
        record = _metadata(_owned_directory(base / version) / "release.json")
        if record.get("version") != version:
            raise ValueError("runtime release record mismatch")
        binary = _validated_binary(base, record)
        _activate(base, provider, version, root=root)
    return {"provider": provider, "version": version, "path": str(binary),
            "authentication": "NOT_CHECKED", "native_execution": "NOT_VERIFIED"}


def guide(provider: str) -> dict:
    spec = _provider(provider)
    writable = provider in ("openai", "anthropic")
    supported = bool(_platform_asset(provider))
    return {"provider": provider, "label": spec.label, "adapter": spec.adapter,
            "managed_install": supported,
            "install": f"aok provider install {spec.command}" if supported else spec.install_url,
            "auth": f"aok provider auth {spec.command}",
            "configuration": ("aok config-init single-agent" if provider == "openai" else
                              "aok config-init single-claude" if provider == "anthropic" else
                              "aok config-init other-reviewers"),
            "write_capability": ("sandboxed writer" if provider == "openai" else
                                 "explicit opt-in; scoped write tools, no Bash by default" if writable
                                 else "read-only; requires separately configured writer"),
            "billing": "Provider-native sign-in or separately billed API credentials; never interchangeable.",
            "note": "Install only a chosen runtime. Auth and live model readiness are not inferred."}
