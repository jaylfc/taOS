"""Adds X-Taos-Version to every HTTP response so the frontend can detect
backend version changes via opportunistic header sniffing rather than
a dedicated /api/version request.

Pure ASGI (``__init__(self, app)`` + ``async def __call__(self, scope,
receive, send)``) instead of Starlette's BaseHTTPMiddleware: no extra
anyio task group and no memory-stream hop per request or per SSE/LLM
streaming chunk. Non-HTTP scopes (lifespan, websocket) pass through
untouched.
"""
from __future__ import annotations

from starlette.types import ASGIApp, Message, Receive, Scope, Send

import tinyagentos

# Unauthenticated callers (exempt paths, loopback shutdown) receive a
# coarsened value -- enough for the SPA to know a backend is alive, but not
# the exact build fingerprint an attacker could use for targeted CVE scanning.
# The full version is only revealed to callers that presented a credential
# (session, local token, registry JWT, or device bearer).
_COARSENED_VERSION = "taOS"


class VersionHeaderMiddleware:
    """Inject X-Taos-Version into every HTTP response."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def guarded_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                via = scope.get("state", {}).get("via")
                version = (
                    _COARSENED_VERSION
                    if via in (None, "exempt", "loopback")
                    else tinyagentos.__version__
                )
                headers = message.setdefault("headers", [])
                headers[:] = [h for h in headers if h[0].lower() != b"x-taos-version"]
                headers.append((b"X-Taos-Version", version.encode("latin-1")))
            await send(message)

        await self.app(scope, receive, guarded_send)
