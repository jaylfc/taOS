"""``GET /api/cluster/this-computer``: which computer a session was signed in on.

For display only: it grants nothing. The answer is read only from what was
recorded when the session was minted (node sign-in, the controller's own
screen, its desktop sign-in socket). No address, host name, header, query or
body the client sends is looked at. A browser, a bearer token or an agent is
told ``null``.
"""
from __future__ import annotations

from fastapi import APIRouter, Request

from tinyagentos.cluster import identity

router = APIRouter()

_NONE = {"device_id": None, "device_name": None, "is_controller": None}


async def _session_computer(request: Request) -> dict:
    state = request.app.state
    auth = state.auth
    token = request.cookies.get("taos_session", "")
    agent = request.headers.get("user-agent", "")
    if not token or auth.validate_session(token, user_agent=agent) is None:
        return dict(_NONE)
    if auth.session_on_controller(token, agent):
        return identity.controller_identity(state)
    sso = getattr(state, "sso", None)
    if sso is None or getattr(sso, "_db", None) is None:
        return dict(_NONE)
    node = await sso.node_for_session(token=token) or ""
    if not node.startswith("worker:"):
        return dict(_NONE)
    current = await identity.worker_identity(state, node[len("worker:"):].rsplit(":", 1)[0])
    # Paired again since: the session belongs to a computer that is no more.
    return current if current["device_id"] == node else dict(_NONE)


@router.get("/api/cluster/this-computer")
async def this_computer(request: Request):
    return {**await _session_computer(request),
            "controller": identity.controller_identity(request.app.state)}
