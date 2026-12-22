"""Lock-screen feed route (tsk-iwcu2s): GET /api/cluster/lock-feed.

A temporary pre-sign-in feed for the phone's lock screen while full cluster
sync (P3) is weeks out. The phone polls with a dedicated revocable read-only
token (see tinyagentos/lock_feed_store.py) and writes the result into the
lock's 0600 JSON. The greeter never calls this route.

The response is built through an EXPLICIT ALLOWLIST: exactly the fields below
and nothing else, even when the underlying agent records carry message
previews, models, frameworks, personas or task titles. The server enforces
the allowlist; the client never filters.
"""
from __future__ import annotations

import socket
import time

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from tinyagentos.auth_context import current_user
from tinyagentos.lock_feed_store import LOCK_FEED_TOKEN_PREFIX

router = APIRouter()

#: The single route a lock_feed token may reach. The path is a credential-owned
#: exempt path (see auth_middleware._CREDENTIAL_OWNED_EXEMPT_PATHS): the session
#: gate lets it through without a credential and the ROUTE resolves the ``lft_``
#: bearer itself, so every other route still answers 401 for the token.
LOCK_FEED_PATH = "/api/cluster/lock-feed"


class LockFeedTokenCreate(BaseModel):
    label: str = ""


def _controller_node_name() -> str:
    """This controller's display name: the short hostname (same source the
    lock-screen chip uses in routes/auth.py)."""
    return socket.gethostname().split(".")[0].strip()


def _map_status(agent: dict) -> str:
    """Map the controller's agent lifecycle onto the lock feed's three-state
    enum. The records carry no 'currently processing a turn' signal, so the
    honest reading is: running -> online; deploying or paused -> busy (the
    agent is registered and will return); anything else -> offline."""
    status = (agent.get("status") or "").strip()
    if status == "running" and not agent.get("paused"):
        return "online"
    if status in ("deploying", "paused") or agent.get("paused"):
        return "busy"
    return "offline"


async def _owner_unread_counts(request: Request, owner_user_id: str,
                               channel_ids) -> dict:
    """Unread counts for the token owner, counted not listed. Keyed by the
    agent DM channel ids the route asked about; never message content."""
    ch_store = getattr(request.app.state, "chat_channels", None)
    if ch_store is None or getattr(ch_store, "_db", None) is None:
        return {}
    from tinyagentos.routes.chat import _user_can_read_channel

    result: dict[str, int] = {}
    for channel_id in channel_ids:
        if not channel_id:
            continue
        try:
            channel = await ch_store.get_channel(channel_id)
        except Exception:
            channel = None
        if channel is None:
            continue
        if not _user_can_read_channel(channel, owner_user_id):
            # The owner is not entitled to this channel (not a member and not
            # its recorded owner): they see a zero count, never its content.
            result[channel_id] = 0
            continue
        try:
            result[channel_id] = int(
                await ch_store.unread_count_for(owner_user_id, channel_id)
            )
        except Exception:
            result[channel_id] = 0
    return result


async def _agent_feed_entry(request: Request, agent: dict, owner_user_id: str,
                            node_name: str, unread_by_channel: dict) -> dict:
    """One agent entry, built field by field through the allowlist."""
    channel_id = agent.get("chat_channel_id") or ""
    return {
        "id": str(agent.get("id") or agent.get("name") or ""),
        "name": str(agent.get("display_name") or agent.get("name") or ""),
        "emoji": agent.get("emoji") or None,
        # No server-side avatar URL exists yet for the feed; the console-only
        # /auth/lock-avatar route is not reachable with a lock_feed token.
        "avatar_url": None,
        "color": str(agent.get("color") or "#888888"),
        "status": _map_status(agent),
        "node": node_name,
        "unread": int(unread_by_channel.get(channel_id, 0)) if channel_id else 0,
    }


@router.get(LOCK_FEED_PATH)
async def get_lock_feed(request: Request):
    """The pre-sign-in lock-screen feed. The ROUTE owns its credential check
    (the credential-owned exempt path idiom, like the cluster HMAC routes and
    the LLM gateway): the path is exempt from the session gate, so this handler
    resolves the presented ``lft_`` bearer itself and stamps
    ``request.state.lock_feed_owner``. A session, device, registry or local
    bearer is not a lock_feed credential and gets 401; so does a missing or
    revoked one (fail closed)."""
    from fastapi.responses import JSONResponse

    store = getattr(request.app.state, "lock_feed_store", None)
    owner_user_id = None
    auth_header = request.headers.get("authorization", "")
    if store is not None and auth_header.lower().startswith("bearer "):
        presented = auth_header[7:].strip()
        if presented.startswith(LOCK_FEED_TOKEN_PREFIX):
            try:
                record = await store.resolve(presented)
            except Exception:
                record = None
            if record is not None:
                owner_user_id = record["owner_user_id"]
    if not owner_user_id:
        return JSONResponse({"error": "lock_feed token required"}, status_code=401)

    node_name = _controller_node_name()
    config = getattr(request.app.state, "config", None)
    agents = getattr(config, "agents", None) or []

    unread_by_channel = await _owner_unread_counts(
        request, owner_user_id,
        [a.get("chat_channel_id") for a in agents if isinstance(a, dict)],
    )
    entries = [
        await _agent_feed_entry(request, agent, owner_user_id, node_name,
                                unread_by_channel)
        for agent in agents
        if isinstance(agent, dict)
    ]

    approvals_pending = await _owner_pending_approvals(request, owner_user_id)
    notifications_unread = await _owner_notifications_unread(request, owner_user_id)

    return {
        "node": node_name,
        "generated_at": time.time(),
        "agents": entries,
        "approvals_pending": approvals_pending,
        "notifications_unread": notifications_unread,
    }


async def _owner_pending_approvals(request: Request, owner_user_id: str) -> int:
    """Count of decisions awaiting this owner. Counted, never listed."""
    store = getattr(request.app.state, "decision_store", None)
    if store is None or getattr(store, "_db", None) is None:
        return 0
    try:
        rows = await store.list(status="pending", user_id=owner_user_id)
        return len(rows)
    except Exception:
        return 0


async def _owner_notifications_unread(request: Request, owner_user_id: str) -> int:
    store = getattr(request.app.state, "notifications", None)
    if store is None or getattr(store, "_db", None) is None:
        return 0
    try:
        return int(await store.unread_count(user_id=owner_user_id))
    except Exception:
        return 0


def _require_owner_session(request: Request) -> None:
    """Owner-session-only gate for the token admin routes. Pattern lesson 6:
    owner routes refuse non-session tokens explicitly (agent, registry, device,
    local and lock_feed tokens all get 403)."""
    from fastapi import HTTPException

    via = getattr(request.state, "via", None)
    user_id = getattr(request.state, "user_id", None)
    if via != "session" or not user_id:
        raise HTTPException(status_code=403, detail="owner session required")


@router.post(LOCK_FEED_PATH + "/tokens")
async def create_lock_feed_token(request: Request, body: LockFeedTokenCreate,
                                 user=Depends(current_user)):
    """Mint a lock-feed token for the signed-in owner. The plaintext token is
    returned ONCE; only its hash is stored."""
    _require_owner_session(request)
    store = getattr(request.app.state, "lock_feed_store", None)
    if store is None:
        from fastapi.responses import JSONResponse

        return JSONResponse({"error": "lock feed store unavailable"}, status_code=503)
    label = (body.label or "").strip()[:120]
    record = await store.mint(owner_user_id=user.user_id, label=label)
    return {
        "id": record["token_id"],
        "label": record["label"],
        "created_at": record["created_at"],
        "token": record["token"],
    }


@router.get(LOCK_FEED_PATH + "/tokens")
async def list_lock_feed_tokens(request: Request, user=Depends(current_user)):
    """The owner's live tokens: label, created_at, last_used_at. Never the
    token, never the hash."""
    _require_owner_session(request)
    store = getattr(request.app.state, "lock_feed_store", None)
    if store is None:
        from fastapi.responses import JSONResponse

        return JSONResponse({"error": "lock feed store unavailable"}, status_code=503)
    records = await store.list_for_owner(user.user_id)
    return {
        "tokens": [
            {
                "id": r["token_id"],
                "label": r["label"],
                "created_at": r["created_at"],
                "last_used_at": r["last_used_at"],
            }
            for r in records
        ]
    }


@router.delete(LOCK_FEED_PATH + "/tokens/{token_id}")
async def revoke_lock_feed_token(request: Request, token_id: str,
                                 user=Depends(current_user)):
    """Revoke one of the owner's tokens. Takes effect immediately: the next
    request with that token gets 401."""
    _require_owner_session(request)
    store = getattr(request.app.state, "lock_feed_store", None)
    if store is None:
        from fastapi.responses import JSONResponse

        return JSONResponse({"error": "lock feed store unavailable"}, status_code=503)
    revoked = await store.revoke(token_id, user.user_id)
    if not revoked:
        from fastapi.responses import JSONResponse

        return JSONResponse({"error": "not found"}, status_code=404)
    return {"status": "revoked", "id": token_id}


#: Kept so the middleware's prefix contract lives next to the route that owns
#: it (the middleware imports this constant).
__all__ = ["router", "LOCK_FEED_PATH", "LOCK_FEED_TOKEN_PREFIX"]