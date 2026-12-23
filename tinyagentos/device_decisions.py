"""The questions a small (embedded) device may answer.

An allow list: a question is ordinary only if its type is listed here and it
carries no metadata. Metadata is how the system marks its own questions
(grants, gates, pairing, project creation, shares, invitations), so anything
there, known or not, is refused.
"""
from __future__ import annotations

import json

from fastapi import Request
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

ORDINARY_TYPES = frozenset({"single_select", "multi_select", "approve_deny", "free_text"})

REFUSAL = "this device can only answer ordinary questions; answer this one from a signed-in screen"


def embedded_may_answer(decision: dict) -> bool:
    return decision.get("type") in ORDINARY_TYPES and decision.get("metadata") in (None, {})


def _without_pair_id(value):
    if isinstance(value, dict):
        return {k: _without_pair_id(v) for k, v in value.items() if k != "pair_request_id"}
    if isinstance(value, list):
        return [_without_pair_id(v) for v in value]
    return value


class PairIdForSignedInOnly(APIRoute):
    """Only a signed-in screen is told which pair request a Decision is about.
    On the route class, so that every Decision answer goes through it."""

    def get_route_handler(self):
        inner = super().get_route_handler()

        async def handler(request: Request):
            response = await inner(request)
            body = getattr(response, "body", b"")
            if getattr(request.state, "via", None) == "session" or b"pair_request_id" not in body:
                return response
            headers = {k: v for k, v in response.headers.items() if k != "content-length"}
            return JSONResponse(_without_pair_id(json.loads(body)),
                                status_code=response.status_code, headers=headers)

        return handler
