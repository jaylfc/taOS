"""Host-port allocation for installed apps.

Apps installed via Docker or LXC need a host port to be reachable.
Ports in the well-known / core / taOS-reserved range must never be
assigned to user-installed apps — they collide with system services.

Allocation is deterministic per app_id (stable across restarts) by
hashing the id into the high pool; if the deterministic slot is already
taken we walk forward until we find a free, non-reserved port.
"""
from __future__ import annotations

import hashlib
import logging
import socket
from contextlib import closing
from pathlib import Path

# Ports that must never be assigned to an app host-port.
# Includes IANA well-known ports that commonly run on dev machines,
# core taOS services, and taosmd bus.
RESERVED_PORTS: frozenset[int] = frozenset({
    # Well-known / OS
    22,    # SSH
    25,    # SMTP
    53,    # DNS
    80,    # HTTP
    110,   # POP3
    143,   # IMAP
    443,   # HTTPS
    465,   # SMTPS
    587,   # SMTP submission
    993,   # IMAPS
    995,   # POP3S
    # Common dev / framework defaults that clash
    1080,  # SOCKS
    3000,  # Node / React dev / Grafana
    3306,  # MySQL
    4000,  # LiteLLM legacy host port (kept reserved: existing installs may still use it)
    5000,  # Flask / generic dev
    5173,  # Vite dev
    5432,  # PostgreSQL
    6379,  # Redis
    7832,  # taOS qmd memory service
    7833,  # taOS rkllama NPU backend
    7834,  # taOS LiteLLM proxy (new default host port)
    7835,  # taOS llama-cpp server (default local LLM backend: CUDA/ROCm/Metal/CPU)
    7836,  # taOS hailo-ollama NPU backend
    7837,  # taOS MLX server (Apple Silicon backend, mlx-lm)
    7838,  # taOS LLM gateway agent listener (agents' 127.0.0.1:4000 forwards here)
    7900,  # taosmd A2A bus
    8000,  # Django / generic dev
    8080,  # Tomcat / common web app default
    8443,  # HTTPS alt
    8888,  # Jupyter
    9000,  # MinIO / SonarQube
    9090,  # Prometheus
    27017, # MongoDB
    # taOS core
    6969,  # taOS controller
    # Popular defaults that clash with dev machine installs
    1234,
    7777,
    9222,
    11434,
})

# Popular/default ports that must never be assigned to app host ports.
# These are commonly-run services on developer machines that clash with
# default port assumptions.  Maintained alongside IANA well-known ports.
POPULAR_DEFAULT_PORTS = frozenset({
    1234,      # widespread file-sharing / service default
    7777,      # game / dev server default
    9222,      # LLM gateway / Ollama proxy default
    11434,     # Ollama model server default
})

# High pool used for all app host-port assignments.
# Range narrowed to 30000-32767 to stay below the Linux ephemeral port range
# (32768-60999), preventing allocated ports from being hijacked by outgoing connections.
_POOL_START = 30_000
_POOL_END   = 32_768


logger = logging.getLogger(__name__)


def _write_ip_local_reserved_ports_dropin(pool_start: int, pool_end: int) -> None:
    """Write a sysctl.d drop-in to reserve the given port pool.

    The drop-in at ``/etc/sysctl.d/taos-ports.conf`` ensures that
    ``net.ipv4.ip_local_reserved_ports`` includes the pool range, so that
    outgoing connections do not hijack allocated ports.  The function is
    idempotent: it reads the existing value, merges the pool range, and
    writes back — never removing pre-existing entries.

    If the drop-in cannot be written (e.g. not running as root), the error
    is logged and the function returns without raising, so startup never
    blocks on this.
    """
    dropin_path = Path("/etc/sysctl.d/taos-ports.conf")

    # Read existing value if the file exists.
    existing = ""
    try:
        if dropin_path.exists():
            existing = dropin_path.read_text().strip()
    except (OSError, PermissionError):
        existing = ""

    # Parse existing entries.  The drop-in uses sysctl.d syntax:
    #     net.ipv4.ip_local_reserved_ports = <comma-separated ports/ranges>
    # Be tolerant of a bare comma-separated list (legacy format) too.
    existing_entries: list[str] = []
    if existing:
        for line in existing.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            value = line
            if "=" in line:
                value = line.split("=", 1)[1]
            existing_entries.extend(
                e.strip() for e in value.split(",") if e.strip()
            )

    # Add our pool range as "start-end".
    pool_range = f"{pool_start}-{pool_end - 1}"
    if pool_range not in existing_entries:
        existing_entries.append(pool_range)

    # Also ensure the popular default ports that fall in our pool are reserved.
    popular_in_pool = [str(p) for p in sorted(POPULAR_DEFAULT_PORTS) if pool_start <= p < pool_end]
    all_entries = existing_entries + popular_in_pool
    # Deduplicate while preserving order.
    seen: set[str] = set()
    merged: list[str] = []
    for entry in all_entries:
        if entry not in seen:
            seen.add(entry)
            merged.append(entry)

    value = ",".join(merged)
    new_content = f"net.ipv4.ip_local_reserved_ports = {value}"
    dropin_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        dropin_path.write_text(new_content + "\n")
    except (OSError, PermissionError):
        logger.warning(
            "sysctl.d drop-in could not be written (not running as root?): %s",
            dropin_path,
        )
        return
    logger.debug(
        "sysctl.d drop-in written to %s: %s", dropin_path, new_content
    )


def _is_port_free(port: int) -> bool:
    """Return True if no process is currently bound to *port* on 0.0.0.0."""
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s:
        try:
            s.bind(("0.0.0.0", port))
            return True
        except OSError:
            return False


def allocate_host_port(app_id: str, *, exclude: set[int] | frozenset[int] = frozenset()) -> int:
    """Return a stable, non-reserved, free host port for *app_id*.

    The starting point is derived from a hash of *app_id* so the same
    app always gets the same port on a fresh install (assuming the slot
    is available).  If the preferred slot is occupied or reserved we walk
    forward (wrapping within the pool) until we find a usable port.

    ``exclude`` holds ports already claimed by the caller in this
    allocation round but not yet bound (e.g. earlier ports of a
    multi-port app), so consecutive calls cannot hand out the same port.

    Raises ``RuntimeError`` if the entire pool is exhausted.
    """
    pool_size = _POOL_END - _POOL_START
    # Deterministic starting offset from the app_id.
    digest = int(hashlib.sha256(app_id.encode()).hexdigest(), 16)
    start_offset = digest % pool_size

    for i in range(pool_size):
        candidate = _POOL_START + (start_offset + i) % pool_size
        if candidate in RESERVED_PORTS or candidate in exclude:
            continue
        if _is_port_free(candidate):
            return candidate

    raise RuntimeError(
        f"Port allocator exhausted the full pool {_POOL_START}-{_POOL_END} "
        f"for app '{app_id}' — no free non-reserved port found."
    )


async def init_port_registry(data_dir) -> str:
    """Create/upgrade the persistent port-registry database; return its path.

    Tracks app/service ID -> port, owner, purpose, created. The migration is
    idempotent (baseline-at-latest), so existing databases are stamped at the
    latest version without re-running SQL. Extracted from app startup so the
    route wiring stays a one-line call (file-size ratchet).
    """
    from pathlib import Path

    from tinyagentos.db_migrations import run_migrations_async, PORT_REGISTRY_SCHEMA

    import aiosqlite

    port_registry_path = Path(data_dir) / "port_registry.db"
    port_registry_path.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(str(port_registry_path), isolation_level=None) as _conn:
        await run_migrations_async(
            _conn,
            [(2, PORT_REGISTRY_SCHEMA)],
            namespace="port_registry",
        )
    return str(port_registry_path)
