"""Runtime capability policy, independent of a repository or authenticated account."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Any

from . import sandbox


def host() -> str:
    if os.name == "nt" or sys.platform == "win32":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("linux"):
        try:
            if "microsoft" in Path("/proc/sys/kernel/osrelease").read_text().lower():
                return "wsl"
        except OSError:
            pass
        return "linux"
    return "unsupported"


def execution_block_reason() -> str | None:
    platform = host()
    if platform == "windows":
        return ("Native Windows is an observer host: agent execution, verification and task "
                "state mutations are blocked until process-tree and sandbox containment are verified. "
                "Run aok and provider CLIs inside WSL2; open its localhost Web dashboard "
                "from Windows.")
    if platform == "unsupported":
        return "Unsupported execution host; use macOS, Linux or a verified WSL2 Linux environment."
    return None


def require_execution_host() -> None:
    if reason := execution_block_reason():
        raise ValueError(reason)


def capabilities(runtime_rows: list[dict] | None = None) -> dict[str, Any]:
    """Runtime preflight, not a product-readiness or model-login certification."""
    platform = host()
    reason = execution_block_reason()
    backend = sandbox.backend()
    strict = backend == "seatbelt" or (backend == "landlock" and sandbox.landlock_abi() >= 4)
    from .runtime import PROVIDERS, status
    from .config import BridgeConfig
    if runtime_rows is None:
        runtime_rows = status(BridgeConfig(), Path.cwd())
    return {
        "runtimes": runtime_rows,
        "host": platform, "mode": "observer" if reason else "execution-host",
        "execution_block_reason": reason,
        "python": sys.version.split()[0],
        "git": shutil.which("git"),
        "uv": shutil.which("uv"),
        "provider_cli_paths": {PROVIDERS[row["provider"]].command: row["executable"] for row in runtime_rows},
        "verification_backend": backend,
        "strict_tcp_confinement_available": strict,
        "capabilities": {
            "project_setup": "AVAILABLE",
            "local_dashboard": "READ_ONLY" if reason else "AVAILABLE",
            "mcp_stdio": "READ_ONLY" if reason else "AVAILABLE",
            "cli": "OBSERVER" if reason else "AVAILABLE",
            "python_sdk": "READ_ONLY" if reason else "AVAILABLE",
            "skills_and_plugin_exports": "AVAILABLE",
            "execution": "BLOCKED" if reason else ("REQUIRES_CONFIG_AND_LOGIN" if backend else "BLOCKED_DEFAULT_VERIFICATION"),
            "verification_auto": "BLOCKED" if reason or not backend else "AVAILABLE",
            "verification_strict": "BLOCKED" if reason or not strict else "AVAILABLE",
            "agent_recovery": "BLOCKED" if reason else "AVAILABLE",
            "remote_browser_execution": "LOCAL_HOST_REQUIRED",
            "private_https_companion": "REQUIRES_TRUSTED_TLS_READ_ONLY",
        },
        "note": "Availability is a preflight only; verify installation, execution and recovery on this host.",
    }
