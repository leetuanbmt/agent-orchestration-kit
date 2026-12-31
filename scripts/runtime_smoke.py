#!/usr/bin/env python3
"""Opt-in native package acquisition smoke. No provider login or model inference."""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import tempfile
from pathlib import Path

from bridge import runtime, runtime_trust
from bridge.config import BridgeConfig


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, default=Path.home(),
                        help="private temporary parent outside the source checkout")
    args = parser.parse_args()
    evidence_path = args.evidence.resolve()
    parent = args.scratch.resolve()
    root = Path(__file__).resolve().parent.parent
    if parent.is_relative_to(root):
        raise ValueError("native smoke needs scratch space outside the project")
    results = {"host": platform.system(), "candidate": subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip(),
        "working_tree_dirty": bool(subprocess.check_output(["git", "-C", str(root), "status", "--porcelain"])),
        "checks": {}, "native_provider_execution": "NOT_RUN"}
    # A dedicated process with no provider or CI secret env, outside project settings.
    metadata_token = os.environ.get("AOK_CI_RELEASE_METADATA_TOKEN")
    environment = runtime_trust.probe_env(os.environ, root=root)
    # Network routing/CA settings are for acquisition in this process only;
    # runtime._check_command builds a separate scrubbed provider environment.
    environment.update({k: v for k, v in os.environ.items() if k.upper() in {
        "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}})
    with tempfile.TemporaryDirectory(prefix="aok-runtime-smoke-", dir=parent) as tmp:
        work = Path(tmp)
        home = work / "home"
        home.mkdir(mode=0o700)
        project = work / "project"
        project.mkdir(mode=0o700)
        environment.update(HOME=str(home), USERPROFILE=str(home),
                           AGENT_BRIDGE_HOME=str(work / "state"))
        os.environ.clear()
        os.environ.update(environment)
        for provider, version in (("openai", "0.180.0"), ("opencode", "2.7.0")):
            installed = runtime.install_runtime(provider, version, root=root, metadata_token=metadata_token)
            path = runtime.resolve_provider(BridgeConfig(), provider, project)
            assert path == installed["path"]
            assert installed["authentication"] == "NOT_CHECKED"
            active = runtime.use_runtime(provider, installed["version"], root=root)
            assert active["path"] == path
            row = next(r for r in runtime.status(BridgeConfig(), project) if r["provider"] == provider)
            assert row["source"] == "managed" and row["auth_status"] == "NOT_CHECKED"
            results["checks"][provider] = {
                "version": installed["installed_version"], "asset": installed["asset"],
                "sha256": installed["sha256"], "download_bytes": installed["size"],
                "components": len(installed["files"]), "result": "PASS",
                "scope": "verified release, extraction, native version/help, selection and reactivation"
            }
    evidence_path.write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
