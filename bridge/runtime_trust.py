"""Local runtime executable and probe environment trust boundary.

PATH is an owner-controlled *external discovery* source, not proof of vendor
provenance. Managed callers must verify a runtime receipt before supplying
`managed`. Project configuration is not authorization to execute another file.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import tempfile
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path


def _in_project(path: Path, root: Path | None) -> bool:
    if root is None:
        return False
    try:
        project = root.resolve(strict=True)
        return path.absolute().is_relative_to(project) or path.resolve().is_relative_to(project)
    except (OSError, RuntimeError, ValueError):
        # An unresolved project/path boundary must never confer permission.
        return True


def _path_entries(value: str, root: Path | None) -> list[str]:
    entries: list[str] = []
    for item in value.split(os.pathsep):
        path = Path(item)
        if not path.is_absolute() or _in_project(path, root):
            continue
        try:
            resolved = path.resolve(strict=True)
            if not resolved.is_dir():
                continue
        except (OSError, RuntimeError, ValueError):
            continue
        name = str(resolved)
        if name not in entries:
            entries.append(name)
    return entries


def _external_executable(path: Path, root: Path | None) -> str | None:
    if not path.is_absolute() or _in_project(path, root):
        return None
    try:
        resolved = path.resolve(strict=True)
        info = resolved.stat()
        if (not stat.S_ISREG(info.st_mode) or not os.access(resolved, os.X_OK)
                or _in_project(resolved, root)):
            return None
        if os.name != "nt" and (info.st_mode & 0o022 or resolved.parent.stat().st_mode & 0o022):
            # Refuse executable bytes or direct containing directory writable by
            # another account. This is not a guarantee against the same OS user.
            return None
        return str(resolved)
    except (OSError, RuntimeError, ValueError):
        return None


def resolve_binary(configured: str, *, default: str, root: Path | None = None,
                   managed: Path | None = None) -> str | None:
    """Resolve a known provider command to an external absolute executable.

    Managed takes precedence only for the default name. A broken managed
    identity fails closed: no PATH fallback. Without a managed receipt, an
    absolute project override is accepted only if it resolves to the exact
    external default PATH executable; custom overrides require future explicit
    machine-owner adoption, not a project setting. Pass the project root for
    every project-bound call. No subprocess, credential access or network.
    """
    if (not default or Path(default).name != default or "/" in default
            or "\\" in default or default in {".", ".."}):
        return None
    if configured == default and managed is not None:
        return _external_executable(managed, root)

    # Construct an absolute candidate per trusted PATH directory; do not call
    # which on a bare name (Windows and empty/relative PATH entries can imply cwd).
    discovered = None
    for directory in _path_entries(os.environ.get("PATH", os.defpath), root):
        candidate = shutil.which(str(Path(directory) / default))
        if candidate is not None:
            discovered = _external_executable(Path(candidate), root)
            break  # never silently fall through a matching but rejected executable
    if discovered is None:
        return None
    if configured == default:
        return discovered
    # The project may spell a trusted default's absolute filename, but not
    # choose another executable, relative wrapper or project-local alias.
    override = _external_executable(Path(configured), root)
    return discovered if override == discovered else None


# Deliberate positive allowlist. Provider-specific isolated homes/credentials
# belong to the account layer after executable authorization, never to probing.
_PROBE_ENV = frozenset({
    "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA",
    "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE",
    "TMP", "TEMP", "TMPDIR", "LANG", "LANGUAGE", "TERM", "COLORTERM", "TZ",
})


def probe_env(base: Mapping[str, str], *, root: Path | None = None) -> dict[str, str]:
    """Minimal OS/home/locale environment; no ambient secrets or loader controls.

    Caller may add account-specific environment only for a verified provider
    identity and an authorized operation. PATH entries are absolute external
    directories; no current-directory lookup. Missing PATH means OS defaults,
    but an explicitly empty/invalid PATH is not widened.
    """
    out = {key: value for key, value in base.items()
           if key.upper() in _PROBE_ENV or key.upper().startswith("LC_")}
    path = next((value for key, value in base.items() if key.upper() == "PATH"), os.defpath)
    entries = _path_entries(path, root)
    # An empty PATH is interpreted as cwd by execvp, not as "no search".
    # A device file is not a searchable directory. Native Windows is observer-only.
    out["PATH"] = os.pathsep.join(entries) if entries else str(Path(os.devnull).absolute())
    return out


# External adoption is an explicit local-human authorization. A project can
# select the provider, but cannot write this host-owned pin or grant a new path.
_PROVIDER = {
    "openai": "openai", "codex": "openai",
    "anthropic": "anthropic", "claude": "anthropic",
    "google": "google", "agy": "google",
    "opencode": "opencode",
}


def _provider(provider: str) -> str:
    if provider not in _PROVIDER:
        raise ValueError(f"unknown runtime provider: {provider!r}")
    return _PROVIDER[provider]


def _pin_path(provider: str, root: Path | None, *, create: bool = False) -> Path:
    from .storage import home

    name = _provider(provider)
    base = home(root)
    directory = base / "runtime-adopted"
    if _in_project(directory, root):
        raise ValueError("runtime adoption registry must be outside the worktree")
    for path in (base, directory):
        try:
            info = path.lstat()
        except FileNotFoundError:
            if not create:
                continue
            path.mkdir(mode=0o700, parents=path == base, exist_ok=True)
            info = path.lstat()
        if (not stat.S_ISDIR(info.st_mode) or (os.name != "nt" and (
                info.st_uid != os.geteuid() or info.st_mode & 0o022
                or (path == directory and stat.S_IMODE(info.st_mode) != 0o700)))):
            raise ValueError("unsafe runtime adoption registry directory")
    return directory / f"{name}.json"


def _identity(info: os.stat_result) -> tuple[int, ...]:
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, info.st_mode, info.st_uid)


@lru_cache(maxsize=64)
def _digest(path: str, identity: tuple[int, ...]) -> str:
    # Cache only a complete hash of the exact inode/size/mode/mtime/ctime.
    # O_NOFOLLOW and fstat prevent hashing a replaced file under the old key.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        if _identity(os.fstat(stream.fileno())) != identity:
            raise ValueError("external runtime changed during verification")
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if _identity(os.fstat(stream.fileno())) != identity:
            raise ValueError("external runtime changed during verification")
    if _identity(Path(path).lstat()) != identity:
        raise ValueError("external runtime changed during verification")
    return digest


def _adoption_identity(path: Path, root: Path | None) -> tuple[Path, str]:
    resolved = _external_executable(path, root)
    if resolved is None:
        raise ValueError("external runtime must be an absolute executable outside the worktree "
                         "with safe owner permissions")
    actual = Path(resolved)
    info = actual.lstat()
    if (os.name == "nt" or info.st_uid not in {0, os.geteuid()}
            or actual.parent.stat().st_uid not in {0, os.geteuid()}):
        raise ValueError("external runtime must be owned by the current user or root on a supported host")
    return actual, _digest(resolved, _identity(info))


def _read_pin(pin: Path) -> dict | None:
    try:
        fd = os.open(pin, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise ValueError("unsafe external runtime adoption pin") from exc
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o600
                or info.st_size > 16 * 1024):
            raise ValueError("unsafe external runtime adoption pin")
        raw = stream.read(16 * 1024 + 1)
    try:
        record = json.loads(raw)
    except (ValueError, UnicodeError) as exc:
        raise ValueError("invalid external runtime adoption pin") from exc
    if not isinstance(record, dict):
        raise ValueError("invalid external runtime adoption pin")
    return record


def adopt_binary(provider: str, path: Path, *, root: Path | None = None) -> dict:
    """Pin an explicitly human-selected, external executable (no install/auth).

    The receipt proves exact bytes/path at adoption, not official vendor
    provenance or the integrity of an interpreter/module dependency closure.
    Native Windows observer mode cannot adopt executables.
    """
    from .platforms import require_execution_host

    require_execution_host()
    name = _provider(provider)
    actual, digest = _adoption_identity(path, root)
    pin = _pin_path(name, root, create=True)
    # An explicitly requested re-adoption can repair changed bytes, but must
    # never overwrite a symlink, non-private/foreign file or other unsafe pin.
    if pin.is_symlink() or pin.exists():
        _read_pin(pin)
    record = {"schema": 1, "provider": name, "path": str(actual), "sha256": digest}
    fd, filename = tempfile.mkstemp(prefix=f".{name}-", dir=pin.parent)
    tmp = Path(filename)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write((json.dumps(record, sort_keys=True) + "\n").encode())
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, pin)
    finally:
        tmp.unlink(missing_ok=True)
    return record


def adopted_binary(provider: str, *, root: Path | None = None) -> Path | None:
    """Return an intact canonical pin; absent is None, invalid raises ValueError.

    Callers must distinguish an invalid pin from no pin, and never fall back
    to PATH or a different executable after an invalid/changed adoption.
    """
    from .platforms import require_execution_host

    name = _provider(provider)
    pin = _pin_path(name, root)
    try:
        pin.lstat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise ValueError("unsafe external runtime adoption pin") from exc
    require_execution_host()
    record = _read_pin(pin)
    if (not record or record.get("schema") != 1 or record.get("provider") != name
            or not isinstance(record.get("path"), str) or not isinstance(record.get("sha256"), str)):
        raise ValueError("invalid external runtime adoption pin")
    path = Path(record["path"])
    try:
        if path.is_symlink() or path.resolve(strict=True) != path:
            raise ValueError("adopted runtime path is no longer canonical")
        actual, digest = _adoption_identity(path, root)
    except OSError as exc:
        raise ValueError("adopted runtime is missing or changed; re-adopt explicitly") from exc
    if actual != path or digest != record["sha256"]:
        raise ValueError("adopted runtime integrity changed; re-adopt explicitly")
    return actual


def clear_adoption(provider: str, *, root: Path | None = None) -> bool:
    """Forget only a private pin. Never remove the external executable."""
    from .platforms import require_execution_host

    require_execution_host()
    pin = _pin_path(provider, root)
    if _read_pin(pin) is None:
        return False
    pin.unlink()
    return True


def execution_env(base: Mapping[str, str], *, root: Path) -> dict[str, str]:
    """Keep task toolchains but disallow ambient executable/loader injection.

    Provider credentials are attached by the selected account layer afterwards.
    Project-specific executables can be invoked explicitly by the sandboxed
    agent, not selected implicitly by PATH or runtime loader controls.
    """
    deny = {"LD_PRELOAD", "LD_LIBRARY_PATH", "PYTHONHOME", "PYTHONPATH",
            "NODE_OPTIONS", "NODE_PATH", "BASH_ENV", "ENV", "RUBYOPT", "PERL5OPT"}
    out = {key: value for key, value in base.items()
           if key.upper() not in deny and not key.upper().startswith("DYLD_")}
    out["PATH"] = probe_env(base, root=root)["PATH"]
    return out
