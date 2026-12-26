"""Caller and target rules for device-link management.

Two small, pure policies kept apart from the store and the routes:

* ``require_owner_session``: link management is a person's decision, so only
  a signed-in session of that person may reach it. Per-agent local tokens,
  the host local token, registry tokens and device bearers are all refused.
* ``validate_peer_base_url``: a peer address is ``scheme://host[:port]`` and
  nothing else, and never points back at this machine.
"""
from __future__ import annotations

import ipaddress
import time
from collections import deque
from urllib.parse import urlparse

from fastapi import HTTPException, Request

TAILNET_V4 = ipaddress.ip_network("100.64.0.0/10")
TAILNET_V6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")


async def require_owner_session(request: Request) -> str:
    """Return the signed-in user id, or refuse with 403.

    ``request.state.via`` is set by the auth middleware. Only ``"session"``
    is a person at a signed-in screen; every token credential is refused,
    including the host token, so a prompt-injected agent that holds a token
    can never reach link management.
    """
    via = getattr(request.state, "via", None)
    uid = getattr(request.state, "user_id", None)
    if via != "session" or not uid:
        raise HTTPException(status_code=403, detail="a signed-in owner session is required")
    return str(uid)


def _tailnet_host(host: str) -> bool:
    if host.endswith(".ts.net"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv4Address):
        return ip in TAILNET_V4
    return ip in TAILNET_V6


def link_is_private(url: str) -> bool:
    """Whether *url* is https, or plain http to a tailnet address or this machine.

    A tailnet address is known by its range or name only, as for a peer address
    below: that this machine is in that tailnet is not checked.
    """
    try:
        parsed = urlparse(url)
        _ = parsed.port  # a malformed port raises only when it is read
        host = (parsed.hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    if parsed.scheme != "http" or not host:
        return parsed.scheme == "https" and bool(host)
    try:
        here = ipaddress.ip_address(host).is_loopback
    except ValueError:
        here = host == "localhost"
    return here or _tailnet_host(host)


def validate_peer_base_url(url: str) -> str:
    """Return the normalised ``scheme://host[:port]`` or raise ``ValueError``.

    Refuses userinfo, path, query, fragment, loopback, link-local, unspecified
    and multicast targets. Plain http is accepted only for tailnet addresses
    (``*.ts.net``, 100.64.0.0/10, fd7a:115c:a1e0::/48); everything else must
    be https.
    """
    raw = (url or "").strip()
    try:
        parsed = urlparse(raw)
        port = parsed.port
    except ValueError as exc:
        raise ValueError("base_url is not a valid address") from exc
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("base_url must be http:// or https:// with a host")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise ValueError("base_url must not carry credentials")
    if parsed.path not in ("", "/") or parsed.params or parsed.query or parsed.fragment:
        raise ValueError("base_url must be only scheme://host[:port]")
    host = parsed.hostname.lower().rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        raise ValueError("base_url must not point at this machine")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and (ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast):
        raise ValueError("base_url must not point at this machine or a link-local address")
    if parsed.scheme == "http" and not _tailnet_host(host):
        raise ValueError("plain http is only allowed for tailnet addresses; use https")
    if ip is None and "." not in host:
        raise ValueError("base_url host must be a fully qualified name")
    shown = f"[{host}]" if ip is not None and ip.version == 6 else host
    return f"{parsed.scheme}://{shown}" + (f":{port}" if port else "")


class FailureWindow:
    """Per-key count of refusals in a sliding window (successes do not count)."""

    def __init__(self, max_failures: int, window_secs: float) -> None:
        self._max = max_failures
        self._window = window_secs
        self._hits: dict[str, deque[float]] = {}

    def _trim(self, key: str, now: float) -> deque[float]:
        q = self._hits.get(key)
        if q is None:
            return deque()
        while q and now - q[0] > self._window:
            q.popleft()
        if not q:
            self._hits.pop(key, None)
        return q

    def blocked(self, key: str, now: float | None = None) -> bool:
        return len(self._trim(key, time.monotonic() if now is None else now)) >= self._max

    def record(self, key: str, now: float | None = None) -> None:
        t = time.monotonic() if now is None else now
        self._trim(key, t)
        if len(self._hits) >= 4096 and key not in self._hits:
            for old in list(self._hits)[:1024]:
                self._hits.pop(old, None)
        self._hits.setdefault(key, deque()).append(t)
