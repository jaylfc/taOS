"""The upstream HTTP client for taOS's reverse proxies.

A proxy's client is shared by every user. httpx keeps every cookie a
response sets and sends it on later requests to that host (cookies ignore
ports), so the default jar would replay one person's app session on
everyone's requests. This client's jar refuses every cookie; the browser's
own Cookie header is still forwarded per request.
"""
from __future__ import annotations

from http.cookiejar import CookieJar, DefaultCookiePolicy

import httpx


def new_proxy_client(timeout: float = 60.0) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=timeout,
        cookies=CookieJar(policy=DefaultCookiePolicy(allowed_domains=[])),
    )
