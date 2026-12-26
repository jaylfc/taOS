"""Helpers for worker-side service proxy sockets."""
from __future__ import annotations

import os
from pathlib import Path


def ensure_proxy_socket(base_dir: Path, *, service_id: str, uid: int, gid: int) -> Path:
    base_dir = Path(base_dir)
    base_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(base_dir, 0o700)
    try:
        os.chown(base_dir, uid, gid)
    except PermissionError:
        # tests may run unprivileged; ignore if cannot chown
        pass
    sock = base_dir / f"{service_id}.sock"
    # create placeholder socket path as a regular file node for permission checks;
    # actual uds binding is done by the proxy server.
    if not sock.exists():
        fd = os.open(sock, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)
    os.chmod(sock, 0o600)
    try:
        os.chown(sock, uid, gid)
    except PermissionError:
        pass
    return sock
