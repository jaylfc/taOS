"""The outermost wrapper on the tied sockets.

The peer address on the card says which agent is calling; anything that is
not a running agent of ours is turned away before a byte of its body is read.
The app behind still sees the constant agent address it always did.
"""
from __future__ import annotations

import asyncio
import logging

from starlette.responses import JSONResponse

logger = logging.getLogger(__name__)


def create_sender_app(inner, *, card: str, directory, refuse, drop_cookies: bool = False):
    """``refuse(headers, agent)`` gives the reason to refuse a credential."""

    async def app(scope, receive, send):
        kind = scope["type"]
        if kind == "lifespan":
            await inner(scope, receive, send)
            return
        if kind not in ("http", "websocket"):
            return
        client = scope.get("client")
        address = client[0] if client else None
        try:
            agent = await directory.agent_at(card, address) if address else None
            if agent is None:
                reason = "this address is not one of the running agents"
            else:
                # Reads files and SQLite, so not on the event loop.
                reason = await asyncio.to_thread(refuse, scope.get("headers") or [], agent)
        except Exception:  # noqa: BLE001 - when it cannot be checked, it is refused
            logger.exception("agent link: could not check a caller")
            reason = "the caller could not be checked"
        if reason:
            logger.info("agent link: refused %s: %s", address, reason)
            if kind == "websocket":
                await send({"type": "websocket.close", "code": 1008})
                return
            await JSONResponse(
                {"error": reason}, status_code=403, headers={"connection": "close"},
            )(scope, receive, send)
            return
        if drop_cookies:
            scope = dict(scope)
            scope["headers"] = [(k, v) for k, v in scope.get("headers") or [] if k.lower() != b"cookie"]
        await inner(scope, receive, send)

    return app
