"""Device settings for a worker service proxy socket.

Incus listens on the socket itself (`incus config device add <container> <name>
proxy listen=unix:<path> ...`). Creating a file at that path would block the bind.
"""
from __future__ import annotations

import os
from pathlib import Path


def proxy_device_settings(base_dir: Path, *, service_id: str, uid: int, gid: int, connect: str,
                          name: str | None = None) -> dict:
    base_dir = Path(base_dir)
    base_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(base_dir, 0o700)
    sock = base_dir / f"{service_id}.sock"
    return {
        "name": name or service_id,
        "type": "proxy",
        "listen": f"unix:{sock}",
        "connect": connect,
        "bind": "host",
        "uid": str(uid),
        "gid": str(gid),
        "mode": "0600",
    }
