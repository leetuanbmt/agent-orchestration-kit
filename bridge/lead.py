"""Read-only, bounded evidence for a lead reviewing committed work.

This does not run an agent or worktree checks, change a task, or approve a branch.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from pathlib import Path
from typing import Any

from . import osutil
from .config import DEFAULT_PROTECTED_PATHS, load_config
from .review import EvidenceError
from .runtime_trust import probe_env, resolve_binary
from .security import guard_matches, redact

MAX_OUTPUT = 1 << 20
MAX_FILES = 500
GIT_TIMEOUT_S = 20


def _boundaries(start: Path) -> tuple[Path, Path]:
    """Find the nearest Git worktree marker and exclude enclosing checkouts too.

    No Git subprocess is invoked until this lexical boundary is established.
    A .git symlink is not an acceptable worktree marker.
    """
    start = start.resolve(strict=True)
    if not start.is_dir():
        raise ValueError("branch review requires a worktree directory")
    roots = []
    for parent in (start, *start.parents):
        marker = parent / ".git"
        if marker.is_symlink():
            raise EvidenceError("unsafe .git symlink in review path")
        if marker.is_dir() or marker.is_file():
            roots.append(parent)
    if not roots:
        raise EvidenceError("branch review requires a Git worktree with a .git marker")
    return roots[0], roots[-1]


def review_root(start: Path) -> Path:
    root, _ = _boundaries(start)
    _, raw = _run(root, "rev-parse", "--show-toplevel")
    try:
        actual = Path(raw.decode("utf-8", errors="strict").strip()).resolve(strict=True)
    except (OSError, UnicodeError) as exc:
        raise EvidenceError("invalid Git worktree root") from exc
    if actual != root:
        raise EvidenceError("Git worktree root does not match the established boundary")
    return root


def review_protected_paths(root: Path) -> list[str]:
    """Honor project restrictions without reading an external config via symlink."""
    config = root / ".ai" / "config.json"
    try:
        if config.is_symlink() or not config.resolve().is_relative_to(root):
            raise EvidenceError("unsafe project protected-path configuration")
        return load_config(root).protected_paths
    except (ValueError, OSError, RuntimeError) as exc:
        raise EvidenceError("project protected-path configuration unavailable or invalid") from exc


def _run(root: Path, *args: str, allowed_codes: frozenset[int] = frozenset({0})) -> tuple[int, bytes]:
    """Read only Git committed data; never run external diff/textconv, hooks, or fetch."""
    _, boundary = _boundaries(root)
    git = resolve_binary("git", default="git", root=boundary)
    if git is None:
        raise EvidenceError("trusted external Git executable unavailable")
    env = probe_env(os.environ, root=boundary)
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_OPTIONAL_LOCKS="0",
               GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="", GIT_PAGER="cat")
    argv = [git, "-C", str(root), "--literal-pathspecs",
            "-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}",
            "-c", "diff.external=", "--no-pager", *args]
    with subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, **osutil.GROUP_KWARGS) as proc:
        assert proc.stdout is not None
        deadline = time.monotonic() + GIT_TIMEOUT_S
        with ThreadPoolExecutor(max_workers=1) as pool:
            read = pool.submit(proc.stdout.read, MAX_OUTPUT + 1)
            try:
                raw = read.result(timeout=GIT_TIMEOUT_S)
                if len(raw) > MAX_OUTPUT:
                    raise EvidenceError("branch review output exceeded 1 MiB; review a smaller range")
                code = proc.wait(timeout=max(0.1, deadline - time.monotonic()))
            except (TimeoutError, subprocess.TimeoutExpired, EvidenceError) as exc:
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    osutil.kill_group(proc.pid, force=True)
                if proc.poll() is None:
                    proc.kill()
                proc.wait(timeout=5)
                if isinstance(exc, EvidenceError):
                    raise
                raise EvidenceError("branch review Git command timed out") from None
    if code not in allowed_codes:
        raise EvidenceError(f"branch review Git command failed ({code}): "
                            f"{redact(raw.decode(errors='replace'), 300)}")
    return code, raw


def _commit(root: Path, ref: str) -> str:
    if not ref or len(ref) > 300 or ref.startswith("-") or not ref.isprintable():
        raise ValueError("base/head must be explicit printable Git refs or commit IDs")
    _, raw = _run(root, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
    value = raw.decode("ascii").strip()
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", value):
        raise EvidenceError("ref did not resolve to exactly one commit")
    return value


def branch_review(root: Path, base: str, head: str, protected_paths: list[str], *,
                  expected_digest: str | None = None) -> dict[str, Any]:
    """Build an exact commit-range packet, not a product/merge verdict.

    Git metadata covers every changed object. Protected changes are deliberately
    omitted from the patch and force a human review; all other patch bytes are
    hashed before redaction. Existing dirty worktree bytes are never included.
    """
    if os.environ.get("AGENT_BRIDGE_AGENT"):
        raise ValueError("branch review cannot run inside an AOK-started provider")
    if expected_digest is not None and not re.fullmatch(r"[0-9a-f]{64}", expected_digest):
        raise ValueError("expected digest must be a SHA-256 hex string")
    root = review_root(root)
    protected_paths = [*DEFAULT_PROTECTED_PATHS, *protected_paths]
    base_id, head_id = _commit(root, base), _commit(root, head)
    ancestry, _ = _run(root, "merge-base", "--is-ancestor", base_id, head_id,
                       allowed_codes=frozenset({0, 1}))
    if ancestry != 0:
        raise EvidenceError("selected base is not an ancestor of head; choose the actual branch base")
    diff_args = ("diff", "--no-ext-diff", "--no-textconv", "--no-renames",
                 "--no-color", "--submodule=short")
    _, metadata = _run(root, *diff_args, "--raw", "--no-abbrev", "-z", base_id, head_id, "--")
    entries = metadata.split(b"\0")
    if entries[-1] != b"" or (len(entries) - 1) % 2:
        raise EvidenceError("invalid Git raw change inventory")
    if (len(entries) - 1) // 2 > MAX_FILES:
        raise EvidenceError(f"branch changes more than {MAX_FILES} files; review a narrower range")
    files = []
    findings = []
    inspect_paths = []
    for descriptor, path_bytes in zip(entries[0:-1:2], entries[1:-1:2]):
        try:
            old_mode, new_mode, _, _, status = descriptor.decode("ascii")[1:].split()
            path = path_bytes.decode("utf-8", errors="strict")
        except (ValueError, UnicodeError) as exc:
            raise EvidenceError("non-roundtrippable or malformed Git change inventory") from exc
        visible_path = redact(path, 1000)
        files.append({"path": visible_path, "status": status, "old_mode": old_mode, "new_mode": new_mode})
        if guard_matches(path, protected_paths):
            findings.append({"severity": "high", "path": visible_path, "line": None,
                             "message": "Protected change; patch omitted; human inspection required."})
        elif "160000" in (old_mode, new_mode):
            findings.append({"severity": "medium", "path": visible_path, "line": None,
                             "message": "Submodule change; separately review the pinned commits."})
        else:
            inspect_paths.append(path)
    if sum(len(os.fsencode(path)) + 1 for path in inspect_paths) > 32_768:
        raise EvidenceError("review range paths exceed the bounded command size")
    patch = b""
    check_code = None
    check = b""
    if inspect_paths:
        _, patch = _run(root, *diff_args, "--full-index", base_id, head_id, "--", *inspect_paths)
        # Git's default binary diff is a marker, not a payload; immutable
        # object IDs in the raw inventory bind those changes.
        if b"\nBinary files " in patch or b"\nGIT binary patch\n" in patch:
            findings.append({"severity": "medium", "path": None, "line": None,
                             "message": "Binary changes require a separate inspection; binary content omitted."})
        check_code, check = _run(root, *diff_args, "--check", base_id, head_id, "--", *inspect_paths,
                                 allowed_codes=frozenset({0, 2}))
        if check_code:
            for line in check.decode(errors="replace").splitlines():
                if line.startswith("+"):
                    continue  # exact source content is not needed in findings
                location = re.match(r"^(.*):(\d+):\s*(.*)$", line)
                findings.append({"severity": "medium",
                                 "path": redact(location[1], 1000) if location else None,
                                 "line": int(location[2]) if location else None,
                                 "message": redact(location[3] if location else line, 300)})
            if not findings:
                findings.append({"severity": "medium", "path": None, "line": None,
                                 "message": "Git diff check did not pass."})
    # Resolve mutable ref names again, preventing a stale packet from being
    # accepted as a review of the branch's current commit range.
    if (_commit(root, base), _commit(root, head)) != (base_id, head_id):
        raise EvidenceError("base/head changed while collecting review evidence; run again")
    metadata_sha = hashlib.sha256(metadata).hexdigest()
    patch_sha = hashlib.sha256(patch).hexdigest()
    digest = hashlib.sha256(json.dumps({
        "base": base_id, "head": head_id, "inventory_sha256": metadata_sha,
        "inspect_paths": inspect_paths, "patch_sha256": patch_sha,
        "check_exit_code": check_code, "check_sha256": hashlib.sha256(check).hexdigest(),
    }, sort_keys=True).encode()).hexdigest()
    if expected_digest is not None and expected_digest != digest:
        raise EvidenceError("branch review evidence changed; review the new commit range")
    text = patch.decode(errors="replace")
    binary = b"\nGIT binary patch\n" in patch
    visible = "" if binary else redact(text, MAX_OUTPUT)
    if (visible != text and not binary) or text.encode("utf-8") != patch:
        findings.append({"severity": "high", "path": None, "line": None,
                         "message": "Patch contains redacted or non-UTF-8 content; inspect locally."})
    return {
        "status": "BLOCKED" if findings else ("READY_FOR_REVIEW" if files else "NO_CHANGES"),
        "base": base_id, "head": head_id, "digest": digest,
        "inventory_sha256": metadata_sha, "inspected_patch_sha256": patch_sha,
        "diff_check_sha256": hashlib.sha256(check).hexdigest(),
        "files": files, "findings": findings, "diff_check_exit_code": check_code,
        "patch": visible, "patch_redacted_or_omitted": binary or visible != text or len(inspect_paths) != len(files),
        "note": "Committed diff evidence only; no semantic approval, tests, merge, worktree changes or AI execution.",
    }
