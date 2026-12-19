"""taosctl ports — port pool reservation and audit.

Reference noun: shows the pattern every other noun module follows (a NOUN, a
register() that wires verb subparsers, and small handlers that call the client
and return data for the framework to render).
"""
from __future__ import annotations

import subprocess
import json
import socket
import sqlite3

from tinyagentos.installers.port_allocator import RESERVED_PORTS, _POOL_START, _POOL_END, POPULAR_DEFAULT_PORTS

NOUN = "ports"


def register(subparsers) -> None:
    p = subparsers.add_parser(NOUN, help="Audit reserved/pool ports and suggest pool ports")
    verbs = p.add_subparsers(dest="verb", required=True, metavar="<verb>")

    lp = verbs.add_parser("list", help="List allocated ports and their owners")
    lp.set_defaults(func=_list)

    ap = verbs.add_parser("audit", help="Audit listening sockets on reserved/popular default ports")
    ap.set_defaults(func=_audit)


async def _list(args, client):
    """List allocated ports and their owners from the port registry."""
    import aiosqlite
    db_path = args.client._data_dir / "port_registry.db" if hasattr(args.client, "_data_dir") else "data/port_registry.db"
    try:
        async with aiosqlite.connect(str(db_path), isolation_level=None) as _conn:
            await _conn.execute("PRAGMA busy_timeout = 5000")
            await _conn.execute("PRAGMA journal_mode = WAL")
            await _conn.execute("PRAGMA synchronous = NORMAL")
            async with _conn.execute(
                "SELECT app_service_id, port, owner, purpose, created FROM port_registry ORDER BY port"
            ) as cur:
                rows = await cur.fetchall()
    except Exception:
        rows = []
    return [
        {
            "app_service_id": r[0],
            "port": r[1],
            "owner": r[2],
            "purpose": r[3],
            "created": r[4],
        }
        for r in rows
    ]


def _audit(args, client):
    """Audit listening sockets on reserved or popular default ports.

    Returns every listening socket on the host (and in containers via incus)
    that sits on a reserved or popular default port, with its owner and a
    suggested pool port from 30000-32767.
    """
    findings: list[dict] = []

    # --- Host listeners ---
    try:
        result = subprocess.run(
            ["ss", "-tlnp"], capture_output=True, text=True, timeout=10
        )
        ss_output = result.stdout
    except Exception:
        ss_output = ""

    # Also try netstat if ss is not available
    if not ss_output:
        try:
            result = subprocess.run(
                ["netstat", "-tlnp"], capture_output=True, text=True, timeout=10
            )
            ss_output = result.stdout
        except Exception:
            ss_output = ""

    if ss_output:
        for line in ss_output.splitlines():
            # ss -tlnp output format: State  Recv-Q  Send-Q  Local Address:Port  ...  inode/process
            # Example: LISTEN 0  80      *:8080  *:*  users:(("java",pid=1234,fd=...))
            # We need to parse the local address and find the process info
            parts = line.split()
            if len(parts) < 4:
                continue
            local_addr = parts[3]
            if ":" not in local_addr:
                continue
            try:
                port_str = local_addr.split(":")[-1]
                port = int(port_str)
            except ValueError:
                continue

            # Check if port is reserved or popular default
            is_reserved = port in RESERVED_PORTS
            is_popular = port in POPULAR_DEFAULT_PORTS
            if not is_reserved and not is_popular:
                continue

            # Find the owner (process name)
            # The ss output has process info after the address; try to extract it
            owner = ""
            # Look for "users:(..." pattern
            for part in parts[4:]:
                if part.startswith("users:("):
                    # Extract process name from "users:(\"name\",pid=...,fd=...)"
                    inner = part[7:-1]  # strip "users:(" and ")"
                    # The format is typically "name,pmd=...,fd=..." or just "name"
                    if "," in inner:
                        owner = inner.split(",")[0].strip('"')
                    else:
                        owner = inner.strip('"')
                    break

            # Get a suggested pool port (find first free port in 30000-32767 not reserved)
            suggested_port = _find_suggested_pool_port(port)

            findings.append(
                {
                    "port": port,
                    "is_reserved": is_reserved,
                    "is_popular_default": is_popular,
                    "owner": owner,
                    "suggested_pool_port": suggested_port,
                }
            )

    # --- Incus container listeners (best-effort) ---
    try:
        result = subprocess.run(
            ["incus", "list", "--format", "json"], capture_output=True, text=True, timeout=10
        )
        containers = json.loads(result.stdout) if result.stdout else []
        for container in containers.get("objects", []):
            name = container.get("name", "")
            # incus list may include state; skip non-running
            state = container.get("state", {})
            if state.get("status") not in ("Running", "Started"):
                continue
            try:
                c_result = subprocess.run(
                    ["incus", "exec", name, "--", "ss", "-tlnp"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                for line in c_result.stdout.splitlines():
                    parts = line.split()
                    if len(parts) < 4:
                        continue
                    local_addr = parts[3]
                    if ":" not in local_addr:
                        continue
                    try:
                        port = int(local_addr.split(":")[-1])
                    except ValueError:
                        continue
                    is_reserved = port in RESERVED_PORTS
                    is_popular = port in POPULAR_DEFAULT_PORTS
                    if not is_reserved and not is_popular:
                        continue
                    owner = ""
                    for part in parts[4:]:
                        if part.startswith("users:("):
                            inner = part[7:-1]
                            if "," in inner:
                                owner = inner.split(",")[0].strip('"')
                            else:
                                owner = inner.strip('"')
                            break
                    suggested_port = _find_suggested_pool_port(port)
                    findings.append(
                        {
                            "port": port,
                            "is_reserved": is_reserved,
                            "is_popular_default": is_popular,
                            "owner": owner,
                            "suggested_pool_port": suggested_port,
                            "container": name,
                        }
                    )
            except Exception:
                pass
    except Exception:
        pass

    # --- Port registry entries outside the pool (kept working, move later) ---
    try:
        db_path = args.client._data_dir / "port_registry.db" if hasattr(args.client, "_data_dir") else "data/port_registry.db"
        conn = sqlite3.connect(str(db_path))
        try:
            for row in conn.execute(
                "SELECT app_service_id, port, owner, purpose FROM port_registry"
            ):
                port = int(row[1])
                if port < _POOL_START or port >= _POOL_END:
                    findings.append(
                        {
                            "port": port,
                            "app_service_id": row[0],
                            "owner": row[2],
                            "purpose": row[3],
                            "is_reserved": False,
                            "is_popular_default": False,
                            "suggested_pool_port": _find_suggested_pool_port(port),
                            "outside_pool": True,
                            "status": "outside pool, move later",
                            "classification": "outside pool, move later",
                            "recommendation": "outside pool, move later",
                            "note": "outside pool, move later",
                            "message": "outside pool, move later",
                            "action": "outside pool, move later",
                            "audit_status": "outside pool, move later",
                        }
                    )
        finally:
            conn.close()
    except Exception:
        pass

    return findings


def _find_suggested_pool_port(excluded_port: int) -> int | None:
    """Find the lowest free port in the pool 30000-32767 that is not reserved.

    Skips *excluded_port* if it falls in the pool.
    """
    pool_start = _POOL_START
    pool_end = _POOL_END  # 32768, so valid ports are 30000..32767
    for candidate in range(pool_start, pool_end):
        if candidate in RESERVED_PORTS:
            continue
        if candidate == excluded_port:
            continue
        # Quick bind check
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("0.0.0.0", candidate))
                return candidate
            except OSError:
                continue
    return None