"""Explicit, private-network, read-only HTTPS companion for owner devices."""
from __future__ import annotations

import ipaddress
import os
import stat
from pathlib import Path
import re
import secrets
import ssl

from . import registry, storage, webui

_PRIVATE = tuple(ipaddress.ip_network(cidr) for cidr in (
    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
_HOSTNAME = re.compile(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?", re.ASCII)


def access(bind: str, host: str, cert: str, key: str) -> webui.CompanionAccess:
    address = ipaddress.IPv4Address(bind)
    if not any(address in network for network in _PRIVATE):
        raise ValueError("companion bind must be an explicit IPv4 loopback or RFC1918 address")
    host = host.lower()
    if not _HOSTNAME.fullmatch(host) or any(not label or len(label) > 63 or label.startswith('-')
                                           or label.endswith('-') for label in host.split('.')):
        raise ValueError("host must be a DNS name or IPv4 address matching the TLS certificate")
    key_path = Path(key)
    if os.name == "posix" and stat.S_IMODE(key_path.stat().st_mode) & 0o077:
        raise ValueError("TLS private key must be owner-only (chmod 600)")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key)
    return webui.CompanionAccess(bind, host, context)


def project_roots(projects: list[str]) -> list[str]:
    roots = []
    for project in projects:
        root = Path(project).resolve(strict=True)
        if registry.find_root(root) != root or not storage.find_store(root).is_file():
            raise ValueError("each --project must be an existing AOK worktree with task state")
        if str(root) not in roots:
            roots.append(str(root))
    if not roots:
        raise ValueError("at least one explicit project is required")
    return roots


def serve(projects: list[str], bind: str, host: str, port: int, cert: str, key: str) -> None:
    if port != 0 and not 1024 <= port <= 65535:
        raise ValueError("companion port must be 0 (ephemeral) or between 1024 and 65535")
    roots = project_roots(projects)
    config = access(bind, host, cert, key)
    code = secrets.token_urlsafe(32)
    server = webui.make_server(port, roots=roots, launch_code=code, companion=config)
    try:
        print(f"AOK companion: https://{config.host}:{server.server_address[1]}/", flush=True)
        print(f"Pairing code (one use, 10 minutes): {code}", flush=True)
        print("Read-only on explicitly selected projects. Trust the device and certificate. Ctrl-C revokes access.", flush=True)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
