"""Coverage for the X-Taos-Version response-header middleware.

The middleware adds the header to every HTTP response so the frontend fetch
wrapper can detect version changes opportunistically without making a
separate /api/version request. It is plain ASGI (not BaseHTTPMiddleware), so
no extra task group or memory-stream hop is added per request or per SSE/LLM
streaming chunk, and non-HTTP scopes pass through untouched.
"""

from __future__ import annotations

from typing import cast

import pytest
from fastapi.testclient import TestClient
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

import tinyagentos
from tinyagentos.middleware.version_header import VersionHeaderMiddleware


def _make_client(via: str | None = None, stream: bool = False) -> TestClient:
    """Wrap a tiny ASGI app in the middleware, optionally setting state.via."""

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        state = scope.setdefault("state", {})
        if via is not None:
            state["via"] = via
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/plain")],
            }
        )
        if stream:
            for chunk in (b"data: one\n\n", b"data: two\n\n"):
                await send({"type": "http.response.body", "body": chunk, "more_body": True})
            await send({"type": "http.response.body", "body": b""})
        else:
            await send({"type": "http.response.body", "body": b"ok"})

    return TestClient(VersionHeaderMiddleware(cast(ASGIApp, app)))


def test_not_subclass_of_base_http_middleware() -> None:
    assert not issubclass(VersionHeaderMiddleware, BaseHTTPMiddleware)


def test_unauthenticated_response_gets_coarsened_version() -> None:
    r = _make_client().get("/")
    assert r.headers["X-Taos-Version"] == "taOS"


@pytest.mark.parametrize("via", [None, "exempt", "loopback"])
def test_exempt_and_loopback_get_coarsened_version(via: str | None) -> None:
    r = _make_client(via=via).get("/")
    assert r.headers["X-Taos-Version"] == "taOS"


def test_authenticated_response_gets_full_version() -> None:
    r = _make_client(via="session").get("/")
    assert r.headers["X-Taos-Version"] == tinyagentos.__version__


def test_sse_stream_passes_through_with_version_header() -> None:
    r = _make_client(stream=True).get("/")
    assert r.headers["X-Taos-Version"] == "taOS"
    assert r.content.count(b"data:") == 2


@pytest.mark.asyncio
async def test_non_http_scope_passes_through_untouched() -> None:
    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "websocket.accept"})

    sent: list[Message] = []

    async def send(message: Message) -> None:
        sent.append(message)

    async def receive() -> Message:
        return {"type": "websocket.connect"}

    scope: Scope = {"type": "websocket", "path": "/ws", "state": {}}
    await VersionHeaderMiddleware(cast(ASGIApp, app))(scope, receive, send)
    assert sent == [{"type": "websocket.accept"}]


@pytest.fixture
def app_client(tmp_path):
    from tinyagentos.app import create_app

    app = create_app(data_dir=tmp_path / "data", catalog_dir=tmp_path / "catalog")
    return TestClient(app)


def test_health_response_has_version_header(app_client):
    r = app_client.get("/api/health")
    assert "X-Taos-Version" in r.headers
    assert r.headers["X-Taos-Version"]


def test_version_endpoint_response_has_version_header(app_client):
    r = app_client.get("/api/version")
    assert "X-Taos-Version" in r.headers


def test_error_response_has_version_header(app_client):
    """Even error responses carry the header -- useful so the frontend
    can detect version changes from any traffic, not just successes.
    The route doesn't exist; auth middleware may intercept with 401
    before routing returns 404 -- either way the header must be present."""
    r = app_client.get("/api/this-does-not-exist")
    assert r.status_code in (401, 404)
    assert "X-Taos-Version" in r.headers
