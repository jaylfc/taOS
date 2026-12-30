"""The upstream HTTP client and header rules shared by taOS's reverse proxies.

A proxy's client is shared by every user. httpx keeps every cookie a
response sets and sends it on later requests to that host (cookies ignore
ports), so the default jar would replay one person's app session on
everyone's requests. This client's jar refuses every cookie; the browser's
own Cookie header is still forwarded per request.
"""
from __future__ import annotations

from http.cookiejar import CookieJar, DefaultCookiePolicy

import httpx

# Hop-by-hop headers (RFC 2616 13.5.1, plus Proxy-Authorization and Host):
# never forwarded between a proxy and its upstream, in either direction.
HOP_BY_HOP_HEADERS = frozenset({
    "connection",
    "keep-alive",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
    "host",
})


def new_proxy_client(timeout: float = 60.0) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=timeout,
        cookies=CookieJar(policy=DefaultCookiePolicy(allowed_domains=[])),
    )


def as_received(headers: dict[str, str]) -> dict[str, str | bytes]:
    """Request headers as the bytes the browser sent.

    httpx encodes text as ASCII and raises on anything else, so one cookie
    with an accent in it would break every request to the app.
    """
    return {k: v if v.isascii() else v.encode("latin-1") for k, v in headers.items()}
