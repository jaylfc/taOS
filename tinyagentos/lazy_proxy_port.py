"""Choose the host port a lazy backend proxy binds.

The manifest's public URL is only a preference. A fixed low port (whisper's
9000) collides with whatever else is on the machine, so the port that is
actually bound comes from the taOS safe range and is checked free first.
The same constants live in ``tinyagentos.worker.join_in_place``.
"""
from __future__ import annotations

import hashlib
import logging
import socket
from contextlib import closing
from urllib.parse import urlparse, urlunparse

logger = logging.getLogger(__name__)


def _safe_range() -> tuple[int, int]:
    from tinyagentos.worker.join_in_place import SAFE_PORT_MAX, SAFE_PORT_MIN

    return SAFE_PORT_MIN, SAFE_PORT_MAX


def _port_free(port: int) -> bool:
    """True when the proxy can listen on 127.0.0.1:port.

    The proxy binds that address. A listener on 0.0.0.0 (docker-proxy) makes
    this bind fail too, which is the collision we are avoiding.
    """
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
        # As asyncio.start_server does: a port in TIME_WAIT is not busy.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def url_with_port(url: str, port: int) -> str:
    """Return ``url`` with its port replaced. The host is left as written."""
    parsed = urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    if ":" in host:
        host = f"[{host}]"
    userinfo, at, _ = parsed.netloc.rpartition("@")
    return urlunparse(parsed._replace(netloc=f"{userinfo}{at}{host}:{port}"))


def allocate_lazy_proxy_port(
    name: str,
    preferred: int,
    *,
    avoid: set[int],
) -> int | None:
    """Return a free port in the safe range for ``name``.

    ``preferred`` is used when it already sits in the range and is free.
    Otherwise the search starts at a stable offset of ``name`` (or just
    after ``preferred`` when that port is in range but busy) and skips
    anything in ``avoid`` or currently bound. The chosen port is logged.
    None means the range has no free port; the caller skips the proxy.
    """
    lo, hi = _safe_range()
    span = hi - lo + 1

    def usable(port: int) -> bool:
        return port not in avoid and _port_free(port)

    if lo <= preferred <= hi and usable(preferred):
        logger.info("lazy wiring: %s proxy port %d", name, preferred)
        return preferred

    if lo <= preferred <= hi:
        start = preferred - lo
    else:
        start = int(hashlib.sha256(name.encode()).hexdigest(), 16) % span

    for step in range(span):
        candidate = lo + (start + step) % span
        if candidate == preferred:
            continue
        if usable(candidate):
            logger.info(
                "lazy wiring: %s proxy port %d "
                "(configured %d is outside %d-%d or in use)",
                name,
                candidate,
                preferred,
                lo,
                hi,
            )
            return candidate

    logger.warning(
        "lazy wiring: %s skipped, no free proxy port in %d-%d",
        name,
        lo,
        hi,
    )
    return None
