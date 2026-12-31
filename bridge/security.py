"""Project boundary checks, path patterns, secret redaction and environment scrubbing."""

from __future__ import annotations

import ctypes
import sys
import time
import unicodedata
import fnmatch
import functools
import json
import os
import re
import subprocess
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path, PurePosixPath
from typing import Any

from . import osutil

GLOB_CHARS = set("*?[")
RULE_CHARS = set(",()\"'")


class PathError(ValueError):
    pass


def hook_settings_error(path: str, root: Path) -> str | None:
    """Accept only an owner-supplied hooks-only settings file outside the project."""
    source = Path(path)
    if not source.is_absolute():
        return "path must be absolute"
    try:
        resolved = source.resolve(strict=True)
        if resolved.is_relative_to(root.resolve()):
            return "file must be outside the project root"
        if not resolved.is_file():
            return "path must be a regular file"
        settings = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, RuntimeError, UnicodeError, ValueError):
        return "file must exist, be readable, and contain valid JSON"
    if not isinstance(settings, dict) or set(settings) != {"hooks"}:
        return "JSON must be an object with only the hooks key"
    if not isinstance(settings["hooks"], dict):
        return "hooks must be an object"
    return None


def rule_unsafe(patterns: Iterable[str]) -> list[str]:
    """Patterns that cannot become Claude permission rules like Edit(//root/src/**): these characters
    would let a pattern close the rule and smuggle in another one (e.g. "x),Bash(*")."""
    return [p for p in patterns if RULE_CHARS & set(p) or any(c.isspace() for c in p)]


def root_rule_unsafe(root: Path) -> bool:
    """A project root Claude rules cannot name literally: rule_unsafe characters, or glob
    characters that would make every //root/... rule (denies included) match other paths."""
    text = str(root.resolve())
    return bool(rule_unsafe([text]) or set(text) & set("*?[]{}!"))


@functools.lru_cache(maxsize=512)
def _pattern_regex(pattern: str) -> re.Pattern[str]:
    """`**` crosses directories, `*`/`?` do not. A glob-free pattern also covers its subtree."""
    if not GLOB_CHARS & set(pattern):
        return re.compile(re.escape(pattern.rstrip("/")) + r"(?:/.*)?")
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + r"(?:.*/)?", i + 3
        elif pattern.startswith("/**", i) and i + 3 == len(pattern):
            out, i = out + r"(?:/.*)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + r".*", i + 2
        elif pattern[i] == "*":
            out, i = out + r"[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + r"[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out)


def matches(path: str, patterns: Iterable[str]) -> bool:
    return any(_pattern_regex(p).fullmatch(path) for p in patterns)


def guard_matches(path: str, patterns: Iterable[str]) -> bool:
    """Restrictive matches also cover case/Unicode aliases on case-insensitive filesystems.
    Do not use this for allowed paths: widening permission would invert the safety policy.
    """
    def canonical(value: str) -> str:
        return unicodedata.normalize("NFC", value).casefold()
    return matches(canonical(path), (canonical(pattern) for pattern in patterns))


def literal_prefix(pattern: str) -> str:
    """The leading path segments before the first glob segment, or an empty string."""
    literal = []
    for part in PurePosixPath(pattern).parts:
        if GLOB_CHARS & set(part):
            break
        literal.append(part)
    return "/".join(literal)


def validate_pattern(pattern: str, root: Path, protected: Iterable[str]) -> str:
    """Accept a project-relative path/glob that stays inside root and is not protected."""
    p = pattern.strip()
    # Control characters (newlines) would let a path forge sections of the agent prompt.
    if not p or "\\" in p or any(ord(c) < 32 or ord(c) == 127 for c in p):
        raise PathError(f"invalid path: {pattern!r}")
    pure = PurePosixPath(p)
    if pure.is_absolute() or p.startswith("~") or re.match(r"^[A-Za-z]:", p):
        raise PathError(f"path must be project-relative: {pattern!r}")
    if ".." in pure.parts:
        raise PathError(f"path traversal rejected: {pattern!r}")
    # Resolve the literal prefix so a symlinked directory cannot point outside the project.
    resolved = (root / literal_prefix(p)).resolve()
    if resolved != root and root not in resolved.parents:
        raise PathError(f"path escapes the project (symlink?): {pattern!r}")
    norm = str(pure)
    # A pattern that takes both a top-level file and a deeply nested one (e.g. **/*) is the
    # whole project in disguise.
    everything = matches("zz_any", [norm]) and matches("zz_any/b/c.x", [norm])
    if (norm in (".", "**", "*") or everything or guard_matches(norm, protected)
            or guard_matches(norm + "/x", protected)):
        raise PathError(f"protected or over-broad path: {pattern!r}")
    return norm


def inside_root(path: Path, root: Path) -> bool:
    r = path.resolve()
    return r == root or root in r.parents


# Order matters: the specific token shapes before the generic key=value rule.
_SECRET_RES = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    re.compile(r"\b(sk|rk|pk)-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\b(?:sk_live_|sk_test_|rk_live_)[A-Za-z0-9]{24,}"),
    re.compile(r"\bAIza[A-Za-z0-9_\-]{35,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{40,}"),
    re.compile(r"\bnpm_[A-Za-z0-9]{36,}"),
    re.compile(r"\bxox[abpr]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}"),
    re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._\-]{12,}"),
    re.compile(
        r'(?i)(?P<prefix>"[A-Z0-9_]*(?:api[_-]?key|token|secret|password|passwd)"\s*:\s*")'
        r'(?:\\.|[^"\\])*(?P<suffix>")'
    ),
    re.compile(
        r"(?i)(?P<prefix>\b[a-z][a-z0-9+.-]*://[^\s/:@]+:)"
        r"[^\s/@]*(?P<suffix>@)"
    ),
    re.compile(
        r"(?i)\b([A-Z0-9_]*(?:api[_-]?key|token|secret|password|passwd))\b(\s*[:=]\s*)"
        r"(\"[^\"]*\"|'[^']*'|[^\s,;]+)"
    ),
]


# Exact values of every credential this process loaded (token_env, Keychain, file store), so a
# secret with a shape no pattern knows is still masked. Short values would mask ordinary text.
_LOADED_SECRETS: set[str] = set()


def remember_secret(value: str | None) -> None:
    if value and len(value) >= 8:
        _LOADED_SECRETS.add(value)


def redact(text: str | None, limit: int = 4000) -> str:
    """Mask loaded secrets and credential-shaped substrings, and keep only the tail (most
    diagnostic part)."""
    if not text:
        return ""
    for value in sorted(_LOADED_SECRETS, key=len, reverse=True):
        text = text.replace(value, "[REDACTED]")
    for rx in _SECRET_RES:
        if "prefix" in rx.groupindex:
            text = rx.sub(lambda m: f"{m.group('prefix')}[REDACTED]{m.group('suffix')}", text)
        elif rx.groups >= 3:
            text = rx.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", text)
        elif rx.groups == 1 and rx.pattern.startswith("(?i)\\b(bearer)"):
            text = rx.sub(lambda m: f"{m.group(1)} [REDACTED]", text)
        else:
            text = rx.sub("[REDACTED]", text)
    return text if len(text) <= limit else "…" + text[-limit:]


def redact_obj(value: Any) -> Any:
    """redact() over every key and string of a JSON-like value."""
    if isinstance(value, dict):
        return {redact(str(k), 8000): redact_obj(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_obj(v) for v in value]
    if isinstance(value, str):
        return redact(value, 8000)
    if value is None or isinstance(value, (int, float, bool)):
        return value
    return redact(str(value), 8000)


# Credential carriers stripped from agent and check environments whatever env_deny says; an
# explicit env_allow entry still lets one through on purpose.
ALWAYS_DENY_ENV = ["SSH_AUTH_SOCK", "*_DSN", "*DATABASE_URL*", "*CREDENTIALS*", "KUBECONFIG",
                   "DOCKER_AUTH_CONFIG", "*SECRET*", "*_KEY", "*_PAT", "NETRC", "*_AUTH"]


def clean_env(env: Mapping[str, str], deny: Iterable[str], allow: Iterable[str]) -> dict[str, str]:
    deny, allow = [*deny, *ALWAYS_DENY_ENV], set(allow)
    return {
        k: v for k, v in env.items()
        if k in allow or not any(fnmatch.fnmatchcase(k.upper(), d.upper()) for d in deny)
    }


@functools.lru_cache(maxsize=1)
def _linux_boot_id() -> str | None:
    """Stable for this running kernel; never cache individual process identities."""
    try:
        value = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        return value if re.fullmatch(r"[0-9a-f-]{36}", value) else None
    except OSError:
        return None


def _linux_process_started(pid: int) -> str | None:
    """Read /proc stat field 22 (starttime ticks) without a subprocess.

    comm (field 2) can itself contain whitespace and closing parentheses. The
    final closing parenthesis precedes state (field 3); index 19 is field 22.
    Boot identity prevents matching an old record after a machine reboot.
    """
    try:
        _, sep, fields = Path(f"/proc/{pid}/stat").read_bytes().rpartition(b")")
        if not sep:
            return None
        ticks = int(fields.split()[19])
        boot = _linux_boot_id()
        if boot is not None and ticks >= 0:
            return f"linux:{boot}:{ticks}"
    except (OSError, ValueError, IndexError):
        pass
    return None


def _windows_process_started(pid: int) -> str | None:
    """Creation FILETIME (100 ns units since 1601), obtained from a process handle."""
    from ctypes import wintypes

    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetProcessTimes.argtypes = [wintypes.HANDLE, *([ctypes.POINTER(wintypes.FILETIME)] * 4)]
        kernel.GetProcessTimes.restype = wintypes.BOOL
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.restype = wintypes.BOOL
        handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        try:
            creation, exit_time, kernel_time, user_time = (wintypes.FILETIME() for _ in range(4))
            if not kernel.GetProcessTimes(handle, ctypes.byref(creation), ctypes.byref(exit_time),
                                          ctypes.byref(kernel_time), ctypes.byref(user_time)):
                return None
            value = (int(creation.dwHighDateTime) << 32) | int(creation.dwLowDateTime)
            return f"windows:{value}" if value else None
        finally:
            kernel.CloseHandle(handle)
    except (AttributeError, OSError, ValueError):
        return None


def _legacy_process_started(pid: int) -> str | None:
    """Legacy POSIX start time, in the exact original locale and format."""
    if osutil.WINDOWS:
        return None
    if sys.platform == "darwin":
        try:
            libproc = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
            buf = ctypes.create_string_buffer(136)
            if libproc.proc_pidinfo(int(pid), 3, 0, buf, 136) != 136:
                return None
            sec = int.from_bytes(buf.raw[120:128], "little")
            return time.strftime("%a %b %e %H:%M:%S %Y", time.gmtime(sec))
        except (OSError, AttributeError, ValueError, OverflowError):
            return None
    try:
        ps = subprocess.run(["ps", "-o", "lstart=", "-p", str(int(pid))],
                            capture_output=True, text=True, check=False,
                            env={**os.environ, "LC_ALL": "C", "TZ": "UTC"})
    except OSError:
        return None
    return ps.stdout.strip() or None


def process_started(pid: int) -> str | None:
    """Prefer native stable process identity; fall back on legacy POSIX time."""
    if not isinstance(pid, int) or not 0 < pid <= 0xFFFFFFFF:
        return None
    if osutil.WINDOWS:
        return _windows_process_started(pid)
    if sys.platform.startswith("linux"):
        return _linux_process_started(pid) or _legacy_process_started(pid)
    return _legacy_process_started(pid)


def process_identity_for_record(pid: int, recorded: str, *,
                                lookup: Callable[[int], str | None] | None = None) -> str | None:
    """Read the identity in a format comparable to the stored record.

    Prior Linux records contain UTC ps timestamps. New records use kernel
    identity; compare old timestamps using the original ps format on demand.
    Incomparable or unreadable identities return None, not a false mismatch.
    The optional lookup keeps caller-owned probes/test seams intact.
    """
    current = (lookup or process_started)(pid)
    if current is None or current == recorded:
        return current
    prefixes = ("linux:", "windows:")
    expected_prefix = next((prefix for prefix in prefixes if recorded.startswith(prefix)), None)
    current_prefix = next((prefix for prefix in prefixes if current.startswith(prefix)), None)
    if expected_prefix == current_prefix:
        return current
    if expected_prefix is None and current_prefix == "linux:":
        return _legacy_process_started(pid)
    return None


def runner_alive(pid: int | None, started: str | None) -> bool:
    """A dead/reused PID is not the runner; unknown identity never proves death."""
    if not pid or not osutil.alive(pid):
        return False
    return started is None or process_identity_for_record(pid, started) in (None, started)
