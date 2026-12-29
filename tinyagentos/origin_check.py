"""Same-origin check for requests a browser makes to this controller.

Shared by the terminal socket and the /apps/<id>/ proxy (HTTP and WebSocket).
"""
from __future__ import annotations

from starlette.requests import HTTPConnection

_DEFAULT_PORTS = {"http": "80", "https": "443", "ws": "80", "wss": "443"}


def _authority(value: str, scheme: str = "") -> str:
    """``host[:port]`` lower-cased, with the scheme's default port dropped."""
    value = value.strip().lower().rstrip("/")
    if value.endswith(":" + _DEFAULT_PORTS.get(scheme, "-")):
        value = value[: value.rfind(":")]
    return value


def desktop_origin_ok(websocket: HTTPConnection) -> bool:
    """True only when the browser says this socket was opened by the desktop.

    The desktop is served by this controller from the host the browser
    addressed, so its origin is that host: the ``Host`` header, or the public
    host a reverse proxy in front of the controller forwards
    (``X-Forwarded-Host``; a page cannot set request headers on a WebSocket).
    This is the same same-origin rule the console unlock uses
    (``routes.auth._same_origin_or_absent``), except that a missing Origin is
    refused: every browser sends one on a WebSocket handshake. A page served
    from another port of this host is same-site, so the browser still sends
    the session cookie, but its Origin differs and it is refused here.
    """
    origin = websocket.headers.get("origin", "")
    if not origin or "://" not in origin:
        return False
    scheme, _, rest = origin.partition("://")
    got = _authority(rest, scheme.lower())
    if not got:
        return False
    allowed = set()
    host = websocket.headers.get("host", "")
    if host:
        allowed.add(_authority(host, scheme.lower()))
    forwarded = websocket.headers.get("x-forwarded-host", "")
    if forwarded:
        allowed.add(_authority(forwarded.split(",", 1)[0], scheme.lower()))
    return got in allowed
