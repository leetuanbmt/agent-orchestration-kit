"""The review snapshot must not hash sandbox caches or huge untracked files into the object store."""

from __future__ import annotations

import errno
import os
import subprocess

import pytest

from bridge import review
from bridge.models import State
from bridge.review import diff, snapshot
from tests.conftest import git, run, spec


def _blob(repo, rel: str) -> str:
    """The blob id `rel` would get, computed without writing it."""
    return subprocess.run(["git", "-C", str(repo), "hash-object", rel], check=True,
                          capture_output=True, text=True).stdout.strip()


def _stored(repo, sha: str) -> bool:
    return subprocess.run(["git", "-C", str(repo), "cat-file", "-e", sha],
                          capture_output=True).returncode == 0


# @pt.id KIT-REV-SNAP-001
# @pt.item The review snapshot skips cache directories and untracked files over the size cap
# @pt.condition after the baseline, untracked .codex-tmp/gocache/ab/x-d, untracked big.bin over the cap and untracked src/new.py appear, and tracked .cache/keep.txt changes
# @pt.expected no blob of the cache file or big.bin exists in the object store; both are in changes.files and patch_omitted_files with patch_truncated set; src/new.py and .cache/keep.txt are in the patch
# @pt.target bridge.review._worktree_tree, bridge.review.diff
# @pt.method integration
# @pt.legacy 2026-11-17: harness-vibecode/.git held ~17 GB of unreachable Codex GOCACHE blobs
def test_snapshot_skips_caches_and_big_untracked(repo, monkeypatch):
    monkeypatch.setattr(review, "UNTRACKED_TREE_CAP", 1024, raising=False)
    (repo / ".cache").mkdir()
    (repo / ".cache" / "keep.txt").write_text("old\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "tracked file in a cache dir")
    before = snapshot(repo, [])
    cache = repo / ".codex-tmp" / "gocache" / "ab"
    cache.mkdir(parents=True)
    (cache / "x-d").write_bytes(os.urandom(64))
    (repo / "big.bin").write_bytes(os.urandom(4096))
    (repo / "src" / "new.py").write_text("y = 1\n")
    (repo / ".cache" / "keep.txt").write_text("new\n")
    skipped = [_blob(repo, ".codex-tmp/gocache/ab/x-d"), _blob(repo, "big.bin")]

    changes = diff(repo, before, [])

    assert [s for s in skipped if _stored(repo, s)] == []
    assert "src/new.py" in changes["patch"] and ".cache/keep.txt" in changes["patch"]
    assert {".codex-tmp/gocache/ab/x-d", "big.bin", "src/new.py"} <= set(changes["files"])
    assert changes["patch_omitted_files"] == [".codex-tmp/gocache/ab/x-d", "big.bin"]
    assert changes["patch_truncated"]


# @pt.id KIT-REV-SNAP-002
# @pt.item A write into a skipped cache directory is still a scope violation
# @pt.condition the agent changes src/app.py and writes .codex-tmp/gocache/ab/x-d (outside allowed_paths)
# @pt.expected the cache file is listed in changes.files and as a scope violation; the task goes to REWORK
# @pt.target bridge.review.diff, bridge.review.scope_violations
# @pt.method integration
# @pt.legacy none
def test_cache_write_still_flagged(make_bridge, repo, monkeypatch):
    monkeypatch.setenv("FAKE_CODEX_WRITE", "src/app.py=x = 2\n;.codex-tmp/gocache/ab/x-d=blob")
    b = make_bridge()
    t = run(b.create_task(spec()))["task_id"]
    assert run(b.execute_task(t, wait=True))["state"] == State.REWORK
    a = b.store.attempts(t)[-1]
    assert ".codex-tmp/gocache/ab/x-d" in a["changes"]["files"]
    assert any(".codex-tmp/gocache/ab/x-d" in v for v in a["verification"]["scope_violations"])


def test_same_size_same_mtime_patch_uses_raw_worktree_bytes(repo):
    """A copied Git index stat cache can hide a real edit from the advisory patch."""
    path = repo / "src" / "app.py"
    # A non-racy stat cache and trustctime=false permit Git to trust size/mtime.
    git(repo, "config", "core.trustctime", "false")
    path.write_text("x = 1\n")
    os.utime(path, ns=(1_600_000_000_000_000_000, 1_600_000_000_000_000_000))
    git(repo, "add", "src/app.py")
    git(repo, "commit", "-qm", "pin file stat", "--allow-empty")
    before = snapshot(repo, [])
    mtime = path.stat().st_mtime_ns
    atime = path.stat().st_atime_ns
    index = (repo / ".git" / "index").read_bytes()
    path.write_text("x = 2\n")
    os.utime(path, ns=(atime, mtime))
    assert not subprocess.check_output(["git", "-C", str(repo), "diff", "--name-only"]).strip()

    result = diff(repo, before, [])

    assert "src/app.py" in result["files"]
    assert "-x = 1" in result["patch"] and "+x = 2" in result["patch"]
    assert "src/app.py" not in result["patch_omitted_files"]
    assert "src/app.py" in result["stat"]
    assert not _stored(repo, _blob(repo, "src/app.py"))
    assert (repo / ".git" / "index").read_bytes() == index


def test_stage_seed_preserves_literal_paths_and_protected_exclusion(repo):
    """Stage seed records are NUL-delimited, preserving spaces and tab/newline paths."""
    rel = "src/with space\tand newline\n.py"
    path = repo / rel
    path.write_text("old\n")
    git(repo, "add", "--", rel)
    git(repo, "commit", "-qm", "literal path")
    before = snapshot(repo, [".env"])
    # The tracked odd path and the real protected fixture are both changed.
    path.write_text("new\n")
    (repo / ".env").write_text("SYNTHETIC-ONLY-PROTECTED-EXCLUSION")
    protected_blob = _blob(repo, ".env")
    result = diff(repo, before, [".env"])
    assert rel in result["files"]
    assert "+new" in result["patch"] and "-old" in result["patch"]
    assert rel not in result["patch_omitted_files"]
    assert ".env" in result["files"] and ".env" in result["patch_omitted_files"]
    assert not _stored(repo, protected_blob)
    assert "SYNTHETIC-ONLY-PROTECTED-EXCLUSION" not in result["patch"]


def test_invalid_utf8_git_path_fails_closed(repo):
    if os.name != "posix":
        pytest.skip("raw byte filenames require a POSIX filesystem")
    path = os.fsencode(repo / "src") + b"/invalid-\xff.py"
    try:
        with open(path, "wb") as stream:
            stream.write(b"fixture\n")
    except OSError as exc:
        if exc.errno == errno.EILSEQ:
            assert not os.path.lexists(path)
            pytest.skip("filesystem refused an invalid byte path (EILSEQ); raw Git inventory not exercised")
        raise
    with pytest.raises(review.EvidenceError, match="non-roundtrippable"):
        snapshot(repo, [])



def test_invalid_utf8_inventory_output_fails_closed(repo, monkeypatch):
    # Unlike the filesystem fixture, this exercises raw Git stdout decoding on
    # platforms which reject non-UTF-8 filenames before Git can see them.
    raw = b"? src/invalid-\xff.py\0"
    def git_output(argv, **kwargs):
        assert argv[3] == "ls-files"
        return subprocess.CompletedProcess(argv, 0, raw, b"")
    monkeypatch.setattr(review.subprocess, "run", git_output)
    with pytest.raises(review.EvidenceError, match="non-roundtrippable"):
        review._inventory(repo)
