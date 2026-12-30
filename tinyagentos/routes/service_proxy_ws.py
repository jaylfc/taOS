"""WebSocket passthrough for /apps/<id>/..., with the same sign-in as HTTP.

The HTTP auth middleware never sees a WebSocket handshake, so this route
checks the caller itself before it accepts and before it dials the app: a
valid ``taos_session`` cookie (bound to the browser's User-Agent, as for
HTTP) and a request from this controller's own origin, by the same rule as
writes (``origin_check.same_origin_request``; a page on another port of the
same host is same-site, so the browser would still send the cookie).

Limit: a socket URL the app's JavaScript builds from the site root (for
example ``/socket.io/``) reaches the controller root, not this route; a
WebSocket handshake carries no Referer and follows no redirect, so it
cannot be routed back the way plain requests are.
"""
from __future__ import annotations

import asyncio
import logging

import websockets
from fastapi import APIRouter, WebSocket

from tinyagentos.origin_check import from_this_controller, same_origin_request

logger = logging.getLogger(__name__)

router = APIRouter()

# Headers the websockets client sets itself, plus everything that must not
# reach the app (taOS credentials) or that the proxy replaces (Origin).
_DROP = frozenset({
    "host", "connection", "upgrade", "sec-websocket-key", "sec-websocket-version",
    "sec-websocket-extensions", "sec-websocket-protocol", "sec-websocket-accept",
    "authorization", "proxy-authorization", "origin", "cookie", "content-length",
})


def _signed_in(websocket: WebSocket) -> bool:
    token = websocket.cookies.get("taos_session", "")
    if not token or not same_origin_request(websocket):
        return False
    auth = getattr(websocket.app.state, "auth", None)
    if auth is None:
        return False
    user_agent = websocket.headers.get("user-agent", "")
    return auth.validate_session(token, user_agent=user_agent) is not None


def _upstream_headers(websocket: WebSocket, upstream_base: str) -> list[tuple[str, str]]:
    from tinyagentos.routes.service_proxy import _strip_taos_cookies, app_basic_auth

    headers = [(k, v) for k, v in websocket.headers.items() if k.lower() not in _DROP]
    basic = app_basic_auth(websocket.headers)
    if basic:
        headers.append(("authorization", basic))
    cookie = _strip_taos_cookies(websocket.headers.get("cookie", ""))
    if cookie:
        headers.append(("cookie", cookie))
    # Our own page looks to the app like its own, as in service_proxy.
    origin = websocket.headers.get("origin")
    if origin is not None:
        ours = from_this_controller(websocket, origin)
        headers.append(("origin", upstream_base if ours else origin))
    return headers


@router.websocket("/apps/{app_id}/{path:path}")
async def service_proxy_ws(app_id: str, path: str, websocket: WebSocket):
    if not _signed_in(websocket):
        await websocket.close(code=1008, reason="sign-in required")
        return
    installed_apps = getattr(websocket.app.state, "installed_apps", None)
    loc = await installed_apps.get_runtime_location(app_id) if installed_apps else None
    if loc is None:
        await websocket.close(code=1008, reason="app not available")
        return

    ui_path = (loc.get("ui_path") or "/").rstrip("/")
    upstream_base = f"http://{loc['runtime_host']}:{loc['runtime_port']}"
    url = f"ws://{loc['runtime_host']}:{loc['runtime_port']}{ui_path}/{path}"
    if websocket.url.query:
        url = f"{url}?{websocket.url.query}"
    subprotocols = websocket.scope.get("subprotocols") or None

    try:
        upstream = await websockets.connect(
            url,
            additional_headers=_upstream_headers(websocket, upstream_base),
            subprotocols=subprotocols,
            max_size=None,
            open_timeout=15,
        )
    except Exception as exc:  # noqa: BLE001 - tell the browser, do not accept
        logger.warning("app socket %s: cannot reach the app: %s", app_id, exc)
        await websocket.close(code=1011, reason="app unreachable")
        return

    await websocket.accept(subprotocol=upstream.subprotocol)
    try:
        await _pipe(websocket, upstream)
    finally:
        await upstream.close()
        try:
            await websocket.close()
        except RuntimeError:
            pass  # already closed by the browser


async def _pipe(websocket: WebSocket, upstream) -> None:
    async def _to_app():
        while True:
            msg = await websocket.receive()
            if msg["type"] == "websocket.disconnect":
                return
            if msg.get("text") is not None:
                await upstream.send(msg["text"])
            elif msg.get("bytes") is not None:
                await upstream.send(msg["bytes"])

    async def _to_browser():
        async for message in upstream:
            if isinstance(message, bytes):
                await websocket.send_bytes(message)
            else:
                await websocket.send_text(message)

    tasks = [asyncio.create_task(_to_app()), asyncio.create_task(_to_browser())]
    done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)
    for task in done:
        exc = task.exception()
        if exc is not None and not isinstance(exc, websockets.ConnectionClosed):
            logger.debug("app socket closed: %s", exc)
