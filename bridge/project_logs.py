"""Human-initiated diagnostic snapshots; never relocate the authoritative task store."""
from __future__ import annotations

import json
import math
import os
import re
import secrets
import sqlite3
import stat
import subprocess
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import storage
from .executor import AGENT_ENV
from .lead import _boundaries, _run as _trusted_git, review_root
from .models import ACTIVE, TERMINAL, State
from .runtime_trust import probe_env, resolve_binary
from .security import redact, runner_alive

_TASK_ID = re.compile(r"T[0-9]{4,12}")
MAX_EXPORT_BYTES = 16 * 1024 * 1024
MAX_RECORDS = 50_000


def validate_task_id(task_id: str) -> None:
    if not _TASK_ID.fullmatch(task_id):
        raise ValueError("invalid task ID; expected T followed by digits")


def _stat_safe(path: Path, *, directory: bool = False) -> os.stat_result:
    info = path.lstat()
    regular = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if (not regular or (not directory and info.st_nlink != 1)
            or (os.name != "nt" and (info.st_uid != os.getuid() or info.st_mode & 0o022))):
        raise ValueError("unsafe task storage path (symlink, permissions or file type)")
    return info


def _storage_database(root: Path) -> Path:
    # Reuse the trusted, bounded Git boundary used by branch-review instead of
    # running a workspace-supplied git executable during state resolution.
    _, raw = _trusted_git(root, "rev-parse", "--absolute-git-dir")
    gdir = Path(raw.decode("utf-8").strip()).resolve(strict=True)
    _, raw = _trusted_git(root, "rev-parse", "--git-common-dir")
    common = (root / raw.decode("utf-8").strip()).resolve(strict=True)
    base = storage.home(root)
    central = (base / "projects" / storage.project_key(common)
               / "worktrees" / storage.worktree_key(root))
    candidates = (central / "bridge.db", gdir / "agent-bridge/bridge.db",
                  gdir / "codex-bridge/bridge.db", root / ".ai/bridge.db")
    database = next((p for p in candidates if p.exists() or p.is_symlink()), candidates[0])
    if not database.is_file() and not database.is_symlink():
        raise ValueError("no task store for this worktree")
    # Reject unsafe descendants under the trusted local state root or legacy git dir.
    bases = (base, root, gdir)
    base = next((p for p in bases if database.is_relative_to(p)), None)
    if base is None:
        raise ValueError("task store is outside known storage roots")
    current = base
    _stat_safe(current, directory=True)
    for part in database.relative_to(base).parts[:-1]:
        current /= part
        _stat_safe(current, directory=True)
    _stat_safe(database)
    return database


def _attempts(db: sqlite3.Connection, task_id: str) -> tuple[str, list[dict]]:
    task = db.execute("SELECT state FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if task is None:
        raise ValueError(f"unknown task in this worktree: {task_id}")
    state = State(task[0])
    rows = [dict(row) for row in db.execute(
        "SELECT n, ended_at FROM attempts WHERE task_id = ? ORDER BY n", (task_id,))]
    if any(type(row["n"]) is not int or row["n"] < 1 for row in rows):
        raise ValueError("invalid attempt numbers in task store")
    return state.value, rows


def _assert_idle(db: sqlite3.Connection) -> None:
    for table, child in (("tasks", "codex"), ("workflows", "agent")):
        columns = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
        if not columns and table == "workflows":
            continue
        # Older stores may not record process start times. Unknown identity
        # never proves that a live PID is safe.
        names = ("state", "runner_pid", "runner_started", f"{child}_pid", f"{child}_started")
        fields = [name if name in columns else f"NULL AS {name}" for name in names]
        forbidden = ACTIVE | {State.REVIEW, State.APPROVED} if table == "tasks" else {"PLANNING", "RUNNING"}
        for row in db.execute("SELECT " + ", ".join(fields) + f" FROM {table}"):
            if (row["state"] in forbidden
                    or runner_alive(row["runner_pid"], row["runner_started"])
                    or runner_alive(row[f"{child}_pid"], row[f"{child}_started"])):
                raise ValueError("log export requires an idle worktree without pending review/approval; "
                                 "finish or stop active work first")


def _source_info(database: Path, task_id: str, attempt: int) -> tuple[Path, os.stat_result] | None:
    folder = database.parent / "logs"
    path = folder / f"{task_id}-{attempt}.jsonl"
    try:
        _stat_safe(folder, directory=True)
        info = _stat_safe(path)
    except FileNotFoundError:
        return None
    return path, info


def _metadata(database: Path, task_id: str, attempts: list[dict]) -> list[dict]:
    rows = []
    for attempt in attempts:
        n = attempt["n"]
        source = _source_info(database, task_id, n)
        rows.append({"attempt": n, "finished": attempt["ended_at"] is not None,
                     "source": str(source[0]) if source else None,
                     "bytes": source[1].st_size if source else None})
    return rows


def _snapshot(database: Path, task_id: str, attempts: list[dict]) -> tuple[bytes, int]:
    if not attempts or any(row["ended_at"] is None for row in attempts):
        raise ValueError("no complete attempt log snapshot available")
    output = bytearray()
    consumed = count = 0
    for attempt in attempts:
        n = attempt["n"]
        source = _source_info(database, task_id, n)
        if source is None:
            raise ValueError(f"attempt {n} log unavailable; see aok logs {task_id}")
        path, before = source
        if consumed + before.st_size > MAX_EXPORT_BYTES:
            raise ValueError("log snapshot exceeds the export size limit")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags), "rb") as handle:
            opened = os.fstat(handle.fileno())
            if (not stat.S_ISREG(opened.st_mode) or _fingerprint(opened) != _fingerprint(before)):
                raise ValueError("attempt log changed before export")
            raw = handle.read(MAX_EXPORT_BYTES - consumed + 1)
            if len(raw) > MAX_EXPORT_BYTES - consumed:
                raise ValueError("log snapshot exceeds the export size limit")
            consumed += len(raw)
            if (_fingerprint(os.fstat(handle.fileno())) != _fingerprint(opened)
                    or _fingerprint(_stat_safe(path)) != _fingerprint(opened)
                    or len(raw) != opened.st_size):
                raise ValueError("attempt log changed during export")
        if raw and not raw.endswith(b"\n"):
            raise ValueError("attempt log has an incomplete record; snapshot refused")
        for record in raw.splitlines():
            try:
                row = json.loads(record)
                stamp = row["ts"]
                stream = row["stream"]
                line = row["line"]
                if (type(stamp) not in (int, float) or not math.isfinite(stamp)
                        or stream not in ("stdout", "stderr") or not isinstance(line, str)):
                    raise ValueError("invalid log record")
                # Preserve only the log record schema, not task prompts/config/session
                # objects from the database. Reapply the existing best-effort redactor.
                entry = {"attempt": n, "ts": stamp, "stream": stream,
                         "line": redact(line, 100_000)}
                output.extend((json.dumps(entry, ensure_ascii=False, allow_nan=False) + "\n").encode())
            except (ValueError, TypeError, KeyError, OverflowError):
                raise ValueError("attempt log has an invalid record; snapshot refused") from None
            count += 1
            if count > MAX_RECORDS or len(output) > MAX_EXPORT_BYTES:
                raise ValueError("log snapshot exceeds the export size limit")
    return bytes(output), count


def _fingerprint(info: os.stat_result) -> tuple[int, ...]:
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


@contextmanager
def _open_dir(path: str | Path, *, parent: int | None = None, private: bool = False):
    # POSIX only: no Windows ACL downgrade masquerading as private log export.
    fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or info.st_mode & (0o077 if private else 0o022):
            raise ValueError("unsafe project log directory permissions")
        yield fd
    finally:
        os.close(fd)


def _ignored(root: Path, relative: str) -> None:
    # Require actual Git ignore behavior, rather than blindly trusting a marker file.
    # A manually tracked output path is not considered ignored by git check-ignore.
    # branch-review's trusted Git helper sets --literal-pathspecs, which
    # check-ignore does not support. Use its same external binary and
    # sanitized environment for the fixed, generated path instead.
    _, boundary = _boundaries(root)
    git = resolve_binary("git", default="git", root=boundary)
    if git is None:
        raise ValueError("trusted external Git executable unavailable")
    env = probe_env(os.environ, root=boundary)
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_OPTIONAL_LOCKS="0",
               GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="", GIT_PAGER="cat")
    try:
        result = subprocess.run([git, "-C", str(root), "-c", "core.fsmonitor=false",
                                 "-c", f"core.hooksPath={os.devnull}", "--no-pager",
                                 "check-ignore", "-q", "--", relative],
                                env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=5, check=False)
    except subprocess.TimeoutExpired:
        raise ValueError("Git ignore check timed out; export refused") from None
    if result.returncode != 0:
        raise ValueError("project log output is not git-ignored; run aok init or review .aok/.gitignore")


def _save(root: Path, task_id: str, payload: bytes) -> Path:
    if os.name == "nt":
        raise ValueError("private project log export requires a supported POSIX host; use WSL2")
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    name = f"{task_id}-{timestamp}.jsonl"
    relative = f".aok/logs/{name}"
    _ignored(root, relative)
    with _open_dir(root / ".aok") as parent:
        try:
            os.mkdir("logs", mode=0o700, dir_fd=parent)
        except FileExistsError:
            pass
        with _open_dir("logs", parent=parent, private=True) as logs:
            temp = f".{task_id}-{secrets.token_hex(8)}.tmp"
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            fd = os.open(temp, flags, 0o600, dir_fd=logs)
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(payload)
                    handle.flush()
                    os.fsync(handle.fileno())
                # Publish atomically with exclusive link; never truncate or
                # overwrite any existing path, including a symlink.
                _ignored(root, relative)
                os.link(temp, name, src_dir_fd=logs, dst_dir_fd=logs, follow_symlinks=False)
            finally:
                os.unlink(temp, dir_fd=logs)
    return root / relative


def project_logs(root: Path, task_id: str, *, export: bool = False) -> dict[str, Any]:
    """Inspect or export completed attempt logs, without opening a writable Bridge."""
    if os.environ.get(AGENT_ENV):
        raise ValueError("aok refuses to export logs from inside an AOK-started agent")
    validate_task_id(task_id)
    root = review_root(root)
    if export and os.name == "nt":
        raise ValueError("private project log export requires a supported POSIX host; use WSL2")
    database = _storage_database(root)
    mode = "rw" if export else "ro"
    try:
        with closing(sqlite3.connect(database.resolve().as_uri() + f"?mode={mode}", uri=True,
                                     timeout=1.0)) as db:
            db.row_factory = sqlite3.Row
            # Briefly lock task transitions only during explicit export so an
            # AOK-managed task cannot start while we write its ignored artifact.
            # No task/store values or live logs are modified.
            if export:
                db.execute("BEGIN IMMEDIATE")
                _assert_idle(db)
            else:
                db.execute("BEGIN")
            state, attempts = _attempts(db, task_id)
            result = {"task_id": task_id, "state": state,
                      "attempts": _metadata(database, task_id, attempts)}
            if export:
                if state not in TERMINAL | {State.FAILED, State.PAUSED, State.REWORK}:
                    raise ValueError("log export requires a finished or parked task")
                payload, records = _snapshot(database, task_id, attempts)
                target = _save(root, task_id, payload)
                result.update(status="EXPORTED", path=str(target),
                              records=records, bytes=len(payload),
                              note="Diagnostic snapshot only; best-effort redaction, not proof or safe for sharing. "
                                   "Authoritative live state and logs remain in machine storage.")
            return result
    except sqlite3.Error:
        raise ValueError("task store unavailable, busy, or incompatible; no export performed") from None
