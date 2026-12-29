"""Same-origin check for requests a browser makes to this controller.

Shared by the /apps/<id>/ proxy (HTTP and WebSocket), the terminal, chat and
canvas sockets.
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


def _is_addressed_host(conn: HTTPConnection, origin: str) -> bool:
    """True when *origin* names the host the browser addressed.

    That is the ``Host`` header, or the public host a reverse proxy in front
    of the controller names in ``X-Forwarded-Host`` (a page cannot set either).
    The port counts: a page on another port of this host is same-site, so the
    browser still sends the session cookie, but it is not this controller.
    """
    if "://" not in origin:
        return False
    scheme, _, rest = origin.partition("://")
    got = _authority(rest, scheme.lower())
    if not got:
        return False
    allowed = set()
    host = conn.headers.get("host", "")
    if host:
        allowed.add(_authority(host, scheme.lower()))
    forwarded = conn.headers.get("x-forwarded-host", "")
    if forwarded:
        allowed.add(_authority(forwarded.split(",", 1)[0], scheme.lower()))
    return got in allowed


def from_this_controller(conn: HTTPConnection, origin: str) -> bool:
    """True when *origin* (an Origin, or a Referer's) is this controller.

    ``Sec-Fetch-Site`` is the browser's own verdict and no page can set it, so
    it wins where present: it tells http://name from https://name, and holds
    when a reverse proxy rewrites Host. ``none`` says nothing about an Origin,
    so there, and in browsers that send no such header (plain http except
    localhost), the host is compared.
    """
    site = conn.headers.get("sec-fetch-site")
    if site is not None and site != "none":
        return site == "same-origin"
    return _is_addressed_host(conn, origin)


def same_origin_request(conn: HTTPConnection) -> bool:
    """May a request signed in by the session cookie change something?

    ``Sec-Fetch-Site`` decides when present: ``same-origin`` and ``none``
    pass. Otherwise Origin must be the host addressed. With neither header
    the answer is no: every browser sends one of them on a write, and a
    script has the local token.

    What ``none`` lets through: requests no page started, that is an address
    the person typed, a bookmark or a link opened from another program (these
    are GETs), and requests of a browser extension the person gave access to
    this site, which could use the session anyway. A page cannot cause it: its
    forms, links, scripts and redirects say ``cross-site`` or ``same-site``.
    Reloading or going back to the result of a foreign form keeps the first
    verdict in Chromium 150 (measured); the specification does not say, and
    other browsers were not checked.

    Chromium sends no Sec-Fetch-Site on a WebSocket handshake, so there it is
    always Origin that decides, and a proxy in front must keep Host or send
    X-Forwarded-Host.
    """
    site = conn.headers.get("sec-fetch-site")
    if site is not None:
        return site in ("same-origin", "none")
    return _is_addressed_host(conn, conn.headers.get("origin", ""))
