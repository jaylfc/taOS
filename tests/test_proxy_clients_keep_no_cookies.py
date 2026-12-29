"""Shared upstream clients of the reverse proxies keep no cookies.

Each proxy has one module-level httpx client shared by every user. httpx
stores every Set-Cookie it sees and sends it on later requests to the same
host, so a shared client with the default jar replays one person's app
session on everyone's requests (and to every app on the same host, since
cookies ignore ports).
"""
from __future__ import annotations

import httpx
import pytest

from tinyagentos.routes import service_proxy, shortcut_proxy, userspace_apps


@pytest.mark.parametrize("client", [
    pytest.param(service_proxy._http_client, id="service_proxy"),
    pytest.param(shortcut_proxy._proxy_client, id="shortcut_proxy"),
    pytest.param(userspace_apps._container_proxy_client, id="userspace_apps"),
])
def test_shared_proxy_client_stores_no_upstream_cookie(client):
    request = httpx.Request("GET", "http://127.0.0.1:30500/")
    response = httpx.Response(
        200, request=request,
        headers=[("set-cookie", "app_sid=one-users-session; Path=/"),
                 ("set-cookie", "other=x; Domain=127.0.0.1; Path=/")],
    )
    # What httpx does with every response it receives (Client._send_handling_auth).
    client.cookies.extract_cookies(response)
    assert len(client.cookies.jar) == 0
