"""Evidence for review: what Codex changed (hash snapshots, not commits), whether it stayed in
scope, and the bridge's own run of the verification commands."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import stat
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypedDict

from . import osutil, sandbox
from .config import DEFAULT_ENV_DENY, BridgeConfig, state_dir
from .executor import AGENT_ENV
from .models import PROTECTED_VIOLATION, READ_ONLY_INTENTS
from .security import PathError, clean_env, guard_matches, literal_prefix, matches, redact


class EvidenceError(RuntimeError):
    """Git could not report the worktree, so a run cannot be judged: never treat that as clean."""


def _git(root: Path, *args: str, env: dict[str, str] | None = None,
         required: bool = True, input_data: bytes | None = None) -> str:
    """Run git in `root` with the repository's code-running config switched off (core.fsmonitor
    and core.hooksPath, passed through GIT_CONFIG_COUNT/KEY/VALUE so the argv stays
    `git -C root <subcommand>`; they take -c precedence, git >= 2.31) and the credential-shaped
    environment variables dropped. Defence in depth: tampering is also caught by hashing the git
    internals before git runs."""
    if args and args[0] == "diff":
        args = (args[0], "--no-ext-diff", "--no-textconv", *args[1:])
    clean = {k: v for k, v in clean_env(os.environ, DEFAULT_ENV_DENY, []).items()
             if not k.startswith("GIT_")}
    overrides = {"GIT_CONFIG_COUNT": "4",
                 "GIT_CONFIG_KEY_0": "core.fsmonitor", "GIT_CONFIG_VALUE_0": "false",
                 "GIT_CONFIG_KEY_1": "core.hooksPath", "GIT_CONFIG_VALUE_1": os.devnull,
                 "GIT_CONFIG_KEY_2": "core.ignoreStat", "GIT_CONFIG_VALUE_2": "false",
                 "GIT_CONFIG_KEY_3": "core.fileMode", "GIT_CONFIG_VALUE_3": "true",
                 "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
    try:
        out = subprocess.run(["git", "-C", str(root), *args],
                             capture_output=True, check=False, input=input_data,
                             env={**clean, **overrides, **(env or {})})
    except OSError as e:
        raise EvidenceError(f"git {args[0]}: {e}") from e
    if out.returncode != 0:
        if not required:
            return ""
        detail = redact(out.stderr.decode(errors="replace").strip(), 300)
        raise EvidenceError(f"git {args[0]} failed with exit {out.returncode}: {detail}")
    return out.stdout.decode(errors="replace")


# Scratch and cache directories agents and tools write inside the worktree (Codex puts GOCACHE in
# .codex-tmp). `git add` would store every file in them as a blob that nothing references.
TREE_SKIP_DIRS = (".codex-tmp", ".cache", "__pycache__", ".pytest_cache", ".pytest_tmp",
                  ".mypy_cache", ".ruff_cache", "node_modules/.cache")
# Untracked files larger than this stay out of the snapshot tree: the patch could not show them.
UNTRACKED_TREE_CAP = 5 << 20


def _object_env(root: Path) -> dict[str, str]:
    """Keep temporary review blobs outside the repository's actual object database."""
    _, common = git_dirs(root)
    base = state_dir(root).resolve()
    directory = base / "evidence-objects"
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink() or directory.resolve().parent != base:
        raise EvidenceError("unsafe evidence object store")
    directory.chmod(0o700)
    return {"GIT_OBJECT_DIRECTORY": str(directory),
            "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(common / "objects")}


def _inventory(root: Path) -> tuple[dict[str, str], set[str]]:
    """Read staged entries, flags and untracked paths with one Git subprocess."""
    out = _git(root, "ls-files", "-v", "-s", "-z", "--cached", "--others", "--exclude-standard")
    if "\ufffd" in out:
        raise EvidenceError("non-roundtrippable Git index path; review in a clean UTF-8 checkout")
    entries: dict[str, str] = {}
    untracked_paths: set[str] = set()
    for entry in filter(None, out.split("\0")):
        if entry.startswith("? "):
            untracked_paths.add(entry[2:])
            continue
        try:
            meta, path = entry.split("\t", 1)
            flag, mode, oid, stage = meta.split()
        except ValueError as exc:
            raise EvidenceError("invalid index entry") from exc
        if flag != "H" or stage != "0" or path in entries:
            raise EvidenceError(f"unsupported index flags/stages for {path}; restore a normal index")
        entries[path] = f"{mode} {oid}"
    if set(entries) & untracked_paths:
        raise EvidenceError("ambiguous index inventory")
    return entries, untracked_paths


def _guard_transforms(root: Path) -> None:
    """Git add may execute configured filters; do not execute them in the verifier."""
    config = _git(root, "config", "--null", "--list")
    for entry in config.split("\0"):
        key = entry.split("\n", 1)[0].lower()
        if key.startswith("filter.") or key in {"core.worktree", "core.attributesfile"}:
            raise EvidenceError(f"unsupported Git transform/redirect: {key}; use a clean review checkout")


def _worktree_tree(root: Path, index: dict[str, str], paths: set[str], protected: list[str]) -> str | None:
    """Build review patch tree in a private object store, never staging protected paths."""
    skip = set()
    for f in paths:
        if guard_matches(f, protected):
            skip.add(f)
        elif f not in index:
            if any(f == d or f.startswith(d + "/") or ("/" + d + "/") in ("/" + f)
                   for d in TREE_SKIP_DIRS):
                skip.add(f)
            else:
                with contextlib.suppress(OSError):
                    if os.lstat(root / f).st_size > UNTRACKED_TREE_CAP:
                        skip.add(f)
    specs = [":/", *(f":(exclude,literal){f}" for f in sorted(skip))]
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d) / "index"
        (Path(d) / "pathspec").write_text("\0".join(specs))
        env = {**_object_env(root), "GIT_INDEX_FILE": str(tmp)}
        # Re-seed the temporary index from verified stage identities, not the
        # real index's stat cache. A same-size/same-mtime file could otherwise
        # be raw-byte dirty yet omitted by git add.
        if index:
            # Protected staged bytes are never included in the review patch. The
            # raw manifest still binds their index identity and flags any change.
            records = b"".join(info.encode("ascii") + b"\t" + path.encode("utf-8") + b"\0"
                               for path, info in sorted(index.items()) if path not in skip)
            if records:
                _git(root, "update-index", "-z", "--index-info", env=env, input_data=records)
        # Do not run git add when every path was excluded or the repository is empty.
        if paths - skip:
            _git(root, "add", "-A", f"--pathspec-from-file={Path(d) / 'pathspec'}",
                 "--pathspec-file-nul", env=env)
        return _git(root, "write-tree", env=env).strip() or None


def _hash(p: Path) -> str | None:
    if not p.is_file():
        return None
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def untracked(root: Path) -> set[str]:
    """Non-ignored untracked files in the worktree."""
    out = _git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    paths = set()
    parts = iter(out.split("\0"))
    for entry in parts:
        if entry.startswith("?? "):
            paths.add(entry[3:])
        elif entry and entry[0] in "RC":
            next(parts, None)
    return paths




def _fingerprint(root: Path, path: str, index: str | None = None) -> str | None:
    """Raw working bytes, file kind/mode and stage identity; never follow a symlink."""
    p = root / path
    try:
        info = p.lstat()
    except FileNotFoundError:
        return f"missing:{index}" if index else None
    if stat.S_ISLNK(info.st_mode):
        data = hashlib.sha256(os.fsencode(os.readlink(p))).hexdigest()
    elif stat.S_ISREG(info.st_mode):
        # No reparse through symlinked parents, which could expose outside files.
        if not p.parent.resolve().is_relative_to(root.resolve()):
            raise EvidenceError(f"unsafe parent path: {path}")
        data = _hash(p)
    elif index and index.startswith("160000 ") and p.is_dir():
        if not (p / ".git").exists() or _git(p, "status", "--porcelain=v1", "-z"):
            raise EvidenceError(f"dirty/unavailable submodule: {path}; review that repository separately")
        data = current_head(p)
    else:
        raise EvidenceError(f"unsupported file kind: {path}")
    return f"{info.st_mode:o}:{index or '-'}:{data}"


def manifest(root: Path, protected: list[str], watch: list[str] | None = None) -> dict[str, Any]:
    """Fingerprint tracked, untracked, protected and non-cache ignored inputs once per gate."""
    root = root.resolve()
    _guard_transforms(root)
    index, untracked_paths = _inventory(root)
    files = set(index) | untracked_paths
    patch_paths = sorted(files)
    for pat in protected:
        if "**" not in pat:
            files.update(str(p.relative_to(root)) for p in root.glob(pat)
                         if p.is_file() or p.is_symlink())
    files.update(f for f in (".aok/settings.yaml", ".aok/orchestrator.yaml", ".aok/accounts.yaml",
                             ".ai/config.json", ".ai/orchestrator.yaml", ".ai/accounts.yaml")
                 if (root / f).is_file() or (root / f).is_symlink())
    raw = {f: _fingerprint(root, f, index.get(f)) for f in files}
    strict = [*protected, *(watch or [])]
    ignored = {f: value for f, value in _ignored(root, strict).items() if f not in files}
    return {"index": index, "paths": patch_paths, "files": {**raw, **_git_internals(root)},
            "ignored": ignored, "watch": list(watch or []),
            "strict_ignored": sorted(f for f in ignored if matches(f, strict))}


def snapshot(root: Path, protected: list[str], watch: list[str] | None = None) -> dict[str, Any]:
    """Complete evidence basis; patch trees are an aid, never the authority for scope."""
    data = manifest(root, protected, watch)
    return {**data, "version": 2, "head": current_head(root),
            "tree": _worktree_tree(root, data["index"], set(data["paths"]), protected)}


def manifest_delta(before: dict[str, Any], after: dict[str, Any], *, include_cache: bool = False) -> list[str]:
    """Exact input drift across tracked/staged/ignored views; reported cache changes are optional."""
    b, a = before["files"], after["files"]
    changed = {f for f in set(b) | set(a) if b.get(f) != a.get(f)}
    ib, ia = before.get("ignored", {}), after.get("ignored", {})
    changed |= {f for f in set(ib) | set(ia) if ib.get(f) != ia.get(f)
                and (include_cache or f in before.get("strict_ignored", []) or f in after.get("strict_ignored", [])
                     or not matches(f, IGNORED_NOISE))}
    return sorted(changed)


def _git_dirs(root: Path) -> tuple[Path, Path] | None:
    """(git dir, common git dir) found on disk without running git; None when the layout is
    not recognised. Main checkout: `.git/` is a directory. Linked worktree: `.git` is a file
    `gitdir: <path>` whose directory has a `commondir` file; config and hooks live in the common
    directory."""
    dot = root / ".git"
    if dot.is_dir():
        return dot, dot
    if not dot.is_file():
        return None
    try:
        line = dot.read_text(errors="replace").splitlines()[0]
    except (OSError, IndexError):
        return None
    if not line.startswith("gitdir:"):
        return None
    gitdir = Path(line[len("gitdir:"):].strip())
    gitdir = (gitdir if gitdir.is_absolute() else root / gitdir).resolve()
    if not gitdir.is_dir():
        return None
    common = gitdir
    marker = gitdir / "commondir"
    if marker.is_file():
        try:
            rel = Path(marker.read_text().strip())
        except OSError:
            return None
        common = (rel if rel.is_absolute() else gitdir / rel).resolve()
        if not common.is_dir():
            return None
    return gitdir, common


def git_dirs(root: Path) -> tuple[Path, Path]:
    """_git_dirs, asking git only when the layout is unrecognisable."""
    found = _git_dirs(root)
    if found:
        return found

    def ask(flag: str) -> Path:
        return Path(_git(root, "rev-parse", "--path-format=absolute", flag).strip())
    return ask("--git-dir"), ask("--git-common-dir")


def is_linked_worktree(root: Path) -> bool:
    """Validate a linked Git worktree and its backlink, not merely a .git file."""
    dot = root / ".git"
    if dot.is_symlink() or not dot.is_file():
        return False
    try:
        gitdir, common = (p.resolve(strict=True) for p in git_dirs(root))
        if gitdir == common or gitdir.parent != common / "worktrees":
            return False
        backlink = gitdir / "gitdir"
        if backlink.is_symlink() or not backlink.is_file():
            return False
        target = Path(backlink.read_text().strip())
        if not target.is_absolute():
            target = gitdir / target
        return target.resolve(strict=True) == dot.resolve(strict=True)
    except (OSError, ValueError, RuntimeError, EvidenceError, subprocess.SubprocessError):
        return False


def git_internal_path(root: Path, key: str) -> Path:
    """Where a `.git/...` key lives on disk (per-worktree config.worktree is in the git dir)."""
    gitdir, common = git_dirs(root)
    name = key[len(".git/"):]
    return (gitdir if name == "config.worktree" else common) / name


def git_write_denies(root: Path) -> list[str]:
    """Paths a verification command must not write: the repository's config, hooks and info.
    Not the whole git dir: the index must stay writable."""
    gitdir, common = git_dirs(root)
    return [str(common / "config"), str(gitdir / "config.worktree"), str(common / "hooks"),
            str(common / "info")]


def verification_read_denies(root: Path, homes: list[str] | list[Path],
                             credential_paths: list[str] | tuple[str, ...] = ()) -> list[str]:
    """Credential paths a verification command must not read (Seatbelt): every account home, the
    registry's homes and credentials directories, the owner's `credential_paths`, the global
    Codex/Claude logins and the project's private bridge config files."""
    from .registry import registry_dir
    home = Path.home()
    paths = [*(str(Path(h).expanduser()) for h in homes), str(registry_dir() / "homes"),
             str(registry_dir() / "credentials"), *credential_paths,
             str(home / ".codex" / "auth.json"), str(home / ".claude" / ".credentials.json"),
             *(str(Path(root) / d / name) for d in (".aok", ".ai")
               for name in ("orchestrator.yaml", "accounts.yaml"))]
    return list(dict.fromkeys(str(Path(p).absolute()) for p in paths))


def _git_internals(root: Path) -> dict[str, str | None]:
    """Hooks, config and attributes of the repository, keyed as .git/... (a protected path).
    Anything that can write the worktree can write them in a main checkout, and git runs hooks
    (and config commands such as core.fsmonitor) outside any sandbox. Read from disk, no git."""
    gitdir, common = git_dirs(root)
    found = {".git/config": _hash(common / "config")}
    # An empty regular config.worktree configures nothing; the Claude Bash sandbox (bwrap)
    # creates one as a mount placeholder, so it hashes like an absent one. Content, a symlink or
    # any other file type still counts.
    worktree_cfg = gitdir / "config.worktree"
    if worktree_cfg.is_symlink():
        # The link and what it points at: a write through an unchanged link still counts.
        found[".git/config.worktree"] = f"symlink:{os.readlink(worktree_cfg)}:{_hash(worktree_cfg)}"
    elif worktree_cfg.exists() and not (worktree_cfg.is_file() and worktree_cfg.stat().st_size == 0):
        found[".git/config.worktree"] = _hash(worktree_cfg) or "not-a-regular-file"
    if (common / "info" / "attributes").is_file():
        found[".git/info/attributes"] = _hash(common / "info" / "attributes")
    hooks = common / "hooks"
    if hooks.is_dir():
        found.update({f".git/hooks/{p.name}": _hash(p) for p in hooks.iterdir() if p.is_file()})
    return found


def tampered_internals(root: Path, before: dict[str, Any]) -> list[str]:
    """`.git/...` keys whose content differs from the baseline, found without running git."""
    b = {k: v for k, v in before["files"].items() if k.startswith(".git/")}
    if not b:
        return []  # a baseline stored before git internals were recorded
    now = _git_internals(root)
    return sorted(k for k in set(b) | set(now) if b.get(k) != now.get(k))


def _ignored(root: Path, protected: list[str] | None = None) -> dict[str, Any]:
    """Hash ignored inputs; known disposable caches use metadata (not a safety exception)."""
    out = _git(root, "ls-files", "--others", "--ignored", "--exclude-standard", "-z")
    stats: dict[str, Any] = {}
    for name in filter(None, out.split("\0")):
        try:
            st = os.lstat(root / name)
            if matches(name, IGNORED_NOISE) and not guard_matches(name, protected or []):
                stats[name] = [st.st_mode, st.st_size, st.st_mtime_ns]
            else:
                stats[name] = _fingerprint(root, name)
        except FileNotFoundError:
            stats[name] = None
    return stats


class Changes(TypedDict):
    """What an attempt changed, as stored on the attempt and read by every reviewer and view.
    Attempts stored before patch_truncated / patch_omitted_files existed lack those keys."""
    files: list[str]
    head_before: str | None
    head_after: str | None
    head_changed: bool
    stat: str
    patch: str
    patch_truncated: bool
    patch_omitted_files: list[str]
    ignored_files: list[str]  # git-ignored files added, removed or modified (size or mtime)


_FILE_DIFF = re.compile(r"(?m)^(?=diff --git )")
_DIFF_NAME = re.compile(r"^diff --git a/(.*?) b/(.*)$", re.M)
_MIN_SHARE = 400  # less than this shows no useful part of a file: name it as omitted instead


def bounded_patch(patch: str, limit: int) -> tuple[str, bool, list[str]]:
    """The redacted patch within `limit` characters, each file's diff kept from its start.
    Files share the limit (small ones whole, the rest split evenly); a cut file says how much is
    missing, and files left with too little room are omitted and named instead."""
    chunks = [c for c in _FILE_DIFF.split(patch) if c]
    texts = [redact(c, len(c) + 1) for c in chunks]
    if sum(map(len, texts)) <= limit:
        return "".join(texts), False, []
    room, share = limit, {}
    for i in sorted(range(len(texts)), key=lambda i: len(texts[i])):
        share[i] = min(len(texts[i]), room // (len(texts) - len(share)))
        room -= share[i]
    out, omitted = [], []
    for i, text in enumerate(texts):
        if share[i] >= len(text):
            out.append(text)
        elif share[i] >= _MIN_SHARE:
            out.append(text[:share[i]] + f"\n… [{len(text) - share[i]} more characters of this "
                       "file's diff not shown]\n")
        else:
            m = _DIFF_NAME.match(text)
            omitted.append(m.group(2) if m else text.split("\n", 1)[0])
    return "".join(out), True, omitted


def diff(root: Path, before: dict[str, Any], protected: list[str]) -> Changes:
    if tampered := tampered_internals(root, before):
        # Never run git against a repository whose config or hooks changed: report only that.
        return {"files": tampered, "head_before": before["head"], "head_after": before["head"],
                "head_changed": False, "stat": "", "patch": "", "patch_truncated": False,
                "patch_omitted_files": [], "ignored_files": []}
    after = snapshot(root, protected, before.get("watch"))
    b, a = before["files"], after["files"]
    # Clean before and dirty now => changed. Dirty before => compare with the current content.
    changed = sorted(f for f in set(b) | set(a)
                     if b.get(f) != a.get(f))
    trees = (before.get("tree"), after["tree"])
    stat = patch = ""
    in_patch: set[str] = set()
    if all(trees) and trees[0] != trees[1]:
        obj_env = _object_env(root)
        stat = _git(root, "diff", "--stat", *trees, env=obj_env)  # type: ignore[arg-type]
        patch = _git(root, "diff", "--no-color", *trees, env=obj_env)  # type: ignore[arg-type]
        in_patch = set(_git(root, "diff", "--name-only", "--no-renames", "-z",
                            *trees, env=obj_env).split("\0"))  # type: ignore[arg-type]
    shown, truncated, omitted = bounded_patch(patch, PATCH_LIMIT)
    # Changed files the trees leave out (caches, big untracked files, ignored protected files)
    # are not in the patch either: name them so the reviewer reads them in the worktree.
    unshown = [f for f in changed if f not in in_patch and not f.startswith(".git/")]
    if unshown:
        truncated, omitted = True, sorted({*omitted, *unshown})
    ig_b, ig_a = before.get("ignored"), after["ignored"]
    # A stored baseline has no ignored-file listing: compare ignored files only when it does.
    ignored = ([] if ig_b is None else
               sorted(f for f in set(ig_b) | set(ig_a) if ig_b.get(f) != ig_a.get(f)))
    return {
        "files": changed,
        "head_before": before["head"],
        "head_after": after["head"],
        "head_changed": before["head"] != after["head"],
        "stat": stat.strip()[:4000],
        "patch": shown,
        "patch_truncated": truncated,
        "patch_omitted_files": omitted,
        "ignored_files": ignored,
        "manifest": {k: after[k] for k in ("files", "ignored", "index", "watch", "strict_ignored")},
        "index_changed": sorted(f for f in set(before.get("index", {})) | set(after["index"])
                                if before.get("index", {}).get(f) != after["index"].get(f)),
    }


PATCH_LIMIT = 30000


# Files a test run leaves behind; created by verification alone they are not scope violations.
VERIFICATION_NOISE = ["__pycache__/**", "**/__pycache__/**", "*.pyc", "**/*.pyc",
                      ".pytest_cache/**", "**/.pytest_cache/**"]


# Git-ignored files tools rewrite all the time; changes to them are never violations.
IGNORED_NOISE = [*VERIFICATION_NOISE, ".mypy_cache/**", "**/.mypy_cache/**", ".ruff_cache/**",
                 "**/.ruff_cache/**", "node_modules/.cache/**", ".coverage", "**/.coverage"]


def escaping_symlinks(root: Path, patterns: list[str], *, protected: list[str] | None = None) -> list[str]:
    """Find escaping scoped links; reject control aliases that widen the safety floor."""
    tracked = _git(root, "ls-files", "-s", "-z")
    links = {entry.split("\t", 1)[1] for entry in tracked.split("\0")
             if entry.startswith("120000 ")}
    links.update(path for path in _git(root, "ls-files", "-o", "--exclude-standard", "-z")
                 .split("\0") if path and (root / path).is_symlink())
    ignored_links = {path for path in
                     _git(root, "ls-files", "-o", "-i", "--exclude-standard", "-z").split("\0")
                     if path and (root / path).is_symlink()}
    prefixes = [(pattern, literal_prefix(pattern)) for pattern in patterns]
    resolved_root = root.resolve()
    # Git records a directory symlink as the link, not its contents. A stable
    # host control alias pointing into a writable product directory would let an
    # ordinary edit change discovered rules while the protected link is unchanged.
    # Allow shared host-control trees only if their destination is also protected.
    for link in sorted(links | ignored_links):
        if not guard_matches(link, protected or []) or not (root / link).is_symlink():
            continue
        try:
            target = (root / link).resolve()
        except (OSError, RuntimeError) as exc:
            raise PathError(f"cannot resolve protected control link: {link}") from exc
        if not target.is_relative_to(resolved_root) or not guard_matches(
                target.relative_to(resolved_root).as_posix(), protected or []):
            raise PathError(f"protected control link targets an unprotected or external path: {link}; "
                            "owner must isolate this control before executor use")
    return sorted(link for link in links | ignored_links
                  if any(matches(link, [pattern])
                         or (prefix and (link == prefix or link.startswith(prefix + "/")))
                         or (not prefix and (link in links or (root / link).resolve().is_dir()))
                         for pattern, prefix in prefixes)
                  and (root / link).is_symlink()
                  and not (root / link).resolve().is_relative_to(resolved_root))


def scope_violations(changed: list[str], spec: dict[str, Any], cfg: BridgeConfig,
                     head_changed: bool, ignored: list[str] | None = None, *,
                     enforce_ignored: bool = False, root: Path | None = None,
                     verification_ignored: list[str] | None = None) -> list[str]:
    """Agent ignored changes gate scope; verification-only ignored changes gate when enforced.
    Protected paths and escaping symlinks always gate, regardless of their source."""
    v = []
    for f in changed:
        if (root is not None and (root / f).is_symlink()
                and not (root / f).resolve().is_relative_to(root.resolve())):
            v.append(f"symlink escapes the project: {f}")
        if guard_matches(f, cfg.protected_paths):
            v.append(f"{PROTECTED_VIOLATION}{f}")
        elif spec.get("kind") in READ_ONLY_INTENTS:
            v.append(f"read-only assessment changed file: {f}")
        elif guard_matches(f, spec.get("excluded_paths", [])):
            v.append(f"excluded path changed: {f}")
        elif not matches(f, spec["allowed_paths"]):
            v.append(f"outside allowed paths: {f}")
    for f in ignored or []:
        if (root is not None and (root / f).is_symlink()
                and not (root / f).resolve().is_relative_to(root.resolve())):
            v.append(f"symlink escapes the project: {f}")
        if guard_matches(f, cfg.protected_paths):
            v.append(f"{PROTECTED_VIOLATION}{f}")
        elif spec.get("kind") in READ_ONLY_INTENTS:
            v.append(f"read-only assessment changed file: {f}")
        elif guard_matches(f, spec.get("excluded_paths", [])):
            v.append(f"excluded path changed: {f}")
        elif ((enforce_ignored or f not in (verification_ignored or []))
              and not matches(f, IGNORED_NOISE)
              and not matches(f, spec["allowed_paths"])):
            v.append(f"ignored file changed outside allowed paths: {f}")
    if head_changed:
        v.append("git HEAD moved: the executor must not commit")
    return v


def content_hashes(root: Path, files: list[str]) -> dict[str, str | None]:
    """sha256 of each file as it is now (None for a missing file): what approval binds to."""
    return {f: _fingerprint(root, f) for f in files}


def protected_after(root: Path, violations: list[str]) -> dict[str, dict[str, str | None]]:
    """What a stopped run left in each protected file it changed. `health` keeps reporting a file
    while it still has this content; a restore or a human edit changes the hash and clears it."""
    paths = [v[len(PROTECTED_VIOLATION):] for v in violations if v.startswith(PROTECTED_VIOLATION)]
    return {"protected_after": protected_hashes(root, paths)} if paths else {}


def protected_hashes(root: Path, paths: list[str]) -> dict[str, str | None]:
    """Like content_hashes, but `.git/...` keys (from _git_internals) resolve through the git
    directory (no git run), since `.git` is a file in a linked worktree."""
    def where(f: str) -> Path:
        return git_internal_path(root, f) if f.startswith(".git/") else root / f
    return {f: _hash(where(f)) for f in paths}


def protected_git_left(root: Path, left: list[dict[str, str | None]]) -> list[str]:
    """`.git/...` paths a stopped run changed that still hold what it left (checked on disk)."""
    return sorted({f for entry in left for f, h in entry.items()
                   if f.startswith(".git/") and protected_hashes(root, [f])[f] == h})


def current_head(root: Path) -> str | None:
    return _git(root, "rev-parse", "--verify", "-q", "HEAD", required=False).strip() or None


def protected_dirty(root: Path, cfg: BridgeConfig) -> list[str]:
    """Tracked protected files whose content differs from HEAD (e.g. a tampered .ai/config.json
    or .mcp.json): they would be loaded by the next bridge start."""
    out = _git(root, "status", "--porcelain=v1", "-z", "--untracked-files=no")
    paths = [entry[3:] for entry in out.split("\0") if len(entry) > 3]
    return sorted(p for p in paths if guard_matches(p, cfg.protected_paths))


# Instructions and settings that agents, shells and editors load from the project. A change to
# one steers every later run, so it always needs a human, whatever sensitive_paths says.
AGENT_INSTRUCTIONS = ["CLAUDE.md", "**/CLAUDE.md", "AGENTS.md", "**/AGENTS.md", ".claude/**",
                      ".codex/**", ".agents/**", ".agent/**", ".cursor/**", ".gemini/**",
                      ".codex-plugin/**", ".claude-plugin/**", ".envrc", "**/.envrc", ".vscode/**"]


def touches_sensitive(changed: list[str], cfg: BridgeConfig) -> bool:
    return any(guard_matches(f, cfg.sensitive_paths) or guard_matches(f, AGENT_INSTRUCTIONS) for f in changed)


def _shell_operators(cmd: str) -> list[str]:
    """Unquoted shell operators (&&, |, ;, >, 2>&1, ...), written with or without spaces."""
    lexer = shlex.shlex(cmd, posix=True, punctuation_chars="&|;<>")
    lexer.whitespace_split = True
    return [token for token in lexer if set(token) <= set("&|;<>")]


def parse_command(cmd: str, cfg: BridgeConfig) -> list[str]:
    """argv for a verification command; no shell, executable must be allowlisted."""
    argv = shlex.split(cmd)
    if not argv:
        raise ValueError("empty verification command")
    if ops := _shell_operators(cmd):
        raise ValueError(f"verification commands run without a shell, so {ops[0]!r} would be "
                         "passed as an argument; give each command separately")
    if "/" in argv[0] or "\\" in argv[0]:
        raise ValueError(f"verification commands name an allowlisted program, not a path: "
                         f"{argv[0]!r} (e.g. 'npx jest' instead of './node_modules/.bin/jest')")
    exe = argv[0]
    if exe not in cfg.verify_allowlist:
        raise ValueError(f"verification executable not allowlisted: {exe!r}")
    return argv


def recheck(root: Path, before: dict[str, Any], changes: dict[str, Any],
            cfg: BridgeConfig) -> dict[str, Any]:
    """Compare the exact pre-test inputs to post-test inputs, including same-path changes."""
    seen = changes.get("manifest")
    if seen is None:
        raise EvidenceError("missing pre-verification manifest")
    if tampered := tampered_internals(root, seen):
        return {"files": sorted(set(changes["files"]) | set(tampered)),
                "ignored_files": changes["ignored_files"], "changed_by_verification": tampered,
                "invalidated": tampered, "index_changed": [], "manifest": None,
                "head_changed": changes["head_changed"]}
    final = manifest(root, cfg.protected_paths, seen.get("watch"))
    changed = manifest_delta(seen, final, include_cache=True)
    later = [f for f in changed if f in seen["files"] or f in final["files"]]
    later_ignored = [f for f in changed if f not in later]
    # Verification may create artifacts, but cannot change the actual tested product inputs.
    invalidated = [f for f in later if not matches(f, VERIFICATION_NOISE)] + [
        f for f in later_ignored if not matches(f, IGNORED_NOISE) or f in seen.get("strict_ignored", []) or f in final.get("strict_ignored", [])]
    # Allow a newly generated ignored report with explicit review, not any overwritten input.
    invalidated = [f for f in invalidated if f not in later_ignored or f in seen["ignored"]]
    index_changed = sorted(f for f in set(seen.get("index", {})) | set(final["index"])
                           if seen.get("index", {}).get(f) != final["index"].get(f))
    return {"files": sorted({*changes["files"], *(f for f in later if not matches(f, VERIFICATION_NOISE))}),
            "ignored_files": sorted({*changes["ignored_files"], *(f for f in later_ignored
                                                                 if not matches(f, IGNORED_NOISE))}),
            "changed_by_verification": sorted(changed), "invalidated": sorted(invalidated),
            "index_changed": sorted(set(index_changed) | set(changes.get("index_changed", []))),
            "manifest": {k: final[k] for k in ("files", "ignored", "index", "watch", "strict_ignored")},
            "head_changed": changes["head_changed"] or before["head"] != current_head(root)}


async def run_verification(cmds: list[str], root: Path, cfg: BridgeConfig,
                           should_cancel: Callable[[], bool] | None = None,
                           on_start: Callable[[int | None], None] | None = None,
                           confine: sandbox.Mode = "none", writable: list[str] | None = None,
                           read_deny: list[str] | None = None) -> list[dict[str, Any]]:
    """Run each command in its own process group. A cancel (polled every second) kills the
    running command and skips the rest. `on_start` gets each command's pid when it starts and
    None once its group has ended, so a dead runner's check can be found and killed.

    `confine` is the workflow's verify_sandbox: under Landlock a check may write only to the
    worktree, its own temporary directory and `writable`."""
    results: list[dict[str, Any]] = []
    tmp = tempfile.mkdtemp(prefix="agent-bridge-check-")
    try:
        await _verify(cmds, root, cfg, should_cancel, on_start, confine,
                      [str(root), tmp, *(str(Path(p).expanduser()) for p in writable or [])],
                      tmp, results, git_write_denies(root) if confine != "none" else [],
                      read_deny if confine != "none" else None)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return results


MAX_VERIFICATION_OUTPUT = 1024 * 1024


async def _bounded_output(stream: asyncio.StreamReader) -> tuple[bytes, bool]:
    """Drain child output with bounded memory. Discard oversized output rather than leak
    a partially redacted token or pass a check whose summary could not be inspected."""
    buffer = bytearray()
    exceeded = False
    while chunk := await stream.read(64 * 1024):
        if exceeded:
            continue
        if len(buffer) + len(chunk) > MAX_VERIFICATION_OUTPUT:
            exceeded = True
            buffer.clear()
        else:
            buffer.extend(chunk)
    return bytes(buffer), exceeded


async def _verify(cmds: list[str], root: Path, cfg: BridgeConfig,
                  should_cancel: Callable[[], bool] | None,
                  on_start: Callable[[int | None], None] | None, confine: sandbox.Mode,
                  writable: list[str], tmp: str, results: list[dict[str, Any]],
                  deny_write: list[str] | None = None,
                  deny_read: list[str] | None = None) -> None:
    # No .pyc litter from the bridge's own checks in the next attempt's baseline; temp files go
    # to a private directory removed afterwards (the only temp location a confined check has).
    env = {**clean_env(os.environ, cfg.env_deny, []), "PYTHONDONTWRITEBYTECODE": "1",
           AGENT_ENV: "1", "TMPDIR": tmp, "TMP": tmp, "TEMP": tmp}
    # Go's default build cache is under $HOME, which a confined check cannot write.
    for key, sub in (("GOCACHE", "go-build"), ("GOTMPDIR", "go-tmp")):
        if key not in env:
            env[key] = os.path.join(tmp, sub)
            os.makedirs(env[key], exist_ok=True)
    loop = asyncio.get_running_loop()
    for cmd in cmds:
        if should_cancel and should_cancel():
            break
        r: dict[str, Any] = {"command": cmd, "passed": False}
        try:
            argv = sandbox.wrap(parse_command(cmd, cfg), writable, confine, deny_write, deny_read)
            if argv is None:
                raise ValueError(f"verify_sandbox {confine}: requested confinement is unavailable; the check was not run")
            proc = await asyncio.create_subprocess_exec(
                *argv, cwd=root, env=env, **osutil.GROUP_KWARGS, stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            )
            if on_start:
                on_start(proc.pid)
            assert proc.stdout is not None
            io = asyncio.create_task(_bounded_output(proc.stdout))
            deadline = loop.time() + cfg.verify_timeout_s
            stop = ""
            # returncode is set when the command exits; proc.wait() would also wait for every
            # pipe to close, which a child left behind can delay for as long as it likes.
            while proc.returncode is None:
                if should_cancel and should_cancel():
                    stop = "cancelled"
                elif loop.time() >= deadline:
                    stop = f"timed out after {cfg.verify_timeout_s}s"
                if stop:
                    with contextlib.suppress(ProcessLookupError, PermissionError):
                        osutil.kill_group(proc.pid, force=True)
                    break
                interval = min(0.1, max(deadline - loop.time(), 0))
                if io.done():
                    await asyncio.sleep(interval)
                else:
                    await asyncio.wait({io}, timeout=interval)
            await osutil.end_group(proc.pid)  # nothing the check started outlives it
            if on_start:
                on_start(None)
            await asyncio.wait({io}, timeout=5)  # a process that left the group may hold it
            if io.done():
                out, output_exceeded = io.result()
            else:
                io.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await io
                out, output_exceeded = b"", True
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(proc.wait(), 5)
            if stop:
                r["error"] = stop
            else:
                r["exit_code"] = proc.returncode
                r["passed"] = proc.returncode == 0 and not output_exceeded
                if output_exceeded:
                    r["error"] = "verification output exceeded 1 MiB or did not close; rerun with concise output"
                output = (out or b"").decode(errors="replace")
                if r["passed"] and (parse_command(cmd, cfg) == ["true"]
                        or re.search(r"(?im)^\s*(?:no tests? (?:ran|collected|found)|0 tests? (?:ran|passed|collected)|ran 0 tests?|collected 0 items?|0 passing\b|tests?\s*[:=]\s*0\b|no test files found)", output)):
                    r["passed"] = False
                    r["error"] = "verification returned no test/assertion evidence"
            r["output_tail"] = redact((out or b"").decode(errors="replace"), 3000)
        except (ValueError, OSError) as e:
            r["error"] = str(e)
        results.append(r)
