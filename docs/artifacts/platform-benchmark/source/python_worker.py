"""Benchmark the real Python implementation, not a hand-written approximation."""
import hashlib
import json
import sys
import time
from pathlib import Path

from bridge.config import BridgeConfig
from bridge.review import _fingerprint, _inventory, manifest, snapshot

subprocesses = 0


def audit(event, args):
    global subprocesses
    if event == "subprocess.Popen":
        subprocesses += 1


sys.addaudithook(audit)
root = Path(sys.argv[1]).resolve()
mode = sys.argv[2]
n = int(sys.argv[3])
protected = BridgeConfig().protected_paths


def run():
    before = subprocesses
    start = time.perf_counter()
    if mode == "inventory":
        index, untracked = _inventory(root)
        paths = sorted(set(index) | untracked)
        digest = hashlib.sha256()
        for path in paths:
            value = _fingerprint(root, path, index.get(path))
            digest.update(path.encode("utf-8") + b"\0" + (value or "null").encode("utf-8") + b"\0")
        files, checksum = len(paths), digest.hexdigest()
    else:
        m = (manifest if mode == "manifest" else snapshot)(root, protected)
        files = len(m["files"])
        checksum = hashlib.sha256(json.dumps(m, sort_keys=True).encode()).hexdigest()
    return {
        "files": files, "digest": checksum, "seconds": time.perf_counter() - start,
        "git_subprocesses": subprocesses - before,
    }


for _ in range(n):
    print(json.dumps(run()), flush=True)
