"""Registry guest agents for chat.

A guest is an active agent-registry row holding an unexpired ``chat_session``
grant. It never enters ``config.agents``, so the chat router and the Messages
agent list resolve it here instead of through ``find_agent``.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from tinyagentos.agent_token_auth import _grant_unexpired
from tinyagentos.chat.orphan_reconcile import _CANONICAL_AGENT_ID_RE

logger = logging.getLogger(__name__)

CHAT_SCOPE = "chat_session"

# Per-slug serialisation locks kept on ``state`` so they stay bound to the
# running event loop (state never crosses loops). Two concurrent ensure_guest_dm
# calls for the same slug therefore leave exactly one DM channel.
_GUEST_DM_LOCKS_ATTR = "_guest_dm_locks"


def _stores(state):
    registry = getattr(state, "agent_registry", None)
    grants = getattr(state, "agent_grants", None)
    if registry is None or grants is None:
        return None, None
    return registry, grants


async def _has_chat_grant(grants, canonical_id: str) -> bool:
    now = datetime.now(timezone.utc)
    for g in await grants.list_grants(canonical_id):
        if g.get("scope") == CHAT_SCOPE and _grant_unexpired(g.get("expires_at"), now):
            return True
    return False


def _guest(row: dict, slug: str) -> dict:
    return {
        "name": slug,
        # Identity, routing and membership keep using the slug; only the
        # display name shown to people comes from the registry row.
        "display_name": row.get("display_name") or slug,
        "canonical_id": row["canonical_id"],
        "handle": row.get("handle", ""),
        "guest": True,
    }


async def resolve_guest(state, slug) -> dict | None:
    """Return the guest entry for *slug*, or None when it is not a guest."""
    registry, grants = _stores(state)
    if registry is None or not slug:
        return None
    try:
        row = await registry.get_by_slug(slug)
        if not row or row.get("status") != "active":
            return None
        if not await _has_chat_grant(grants, row["canonical_id"]):
            return None
        return _guest(row, slug)
    except Exception:  # noqa: BLE001 - a guest lookup failure must not break routing
        logger.warning("guest lookup failed for %s", slug, exc_info=True)
        return None


async def list_guests(state) -> list[dict]:
    """Return every active registry agent holding an unexpired chat_session grant."""
    registry, grants = _stores(state)
    if registry is None:
        return []
    out: list[dict] = []
    try:
        for row in await registry.list_all(status="active"):
            cid = row.get("canonical_id") or ""
            slug = _CANONICAL_AGENT_ID_RE.sub("", cid)
            if not slug or slug == cid:
                continue
            if await _has_chat_grant(grants, cid):
                out.append(_guest(row, slug))
    except Exception:  # noqa: BLE001
        logger.warning("guest listing failed", exc_info=True)
        return []
    return out


def _guest_dm_lock(state, slug: str) -> asyncio.Lock | None:
    """Per-slug lock kept on ``state`` (bound to the running loop)."""
    reg = getattr(state, _GUEST_DM_LOCKS_ATTR, None)
    if reg is None:
        reg = {}
        try:
            setattr(state, _GUEST_DM_LOCKS_ATTR, reg)
        except AttributeError:
            return None  # state cannot carry attributes: no serialisation
    lock = reg.get(slug)
    if lock is None:
        lock = reg[slug] = asyncio.Lock()
    return lock


async def _ensure_guest_dm_locked(state, chat_channels, row, slug) -> dict | None:
    """Check-and-create for one slug, caller holds the per-slug lock."""
    display_name = row.get("display_name") or slug
    owner = row.get("user_id") or ""
    saw_archived = False
    for ch in await chat_channels.list_channels(member_id="user"):
        members = ch.get("members") or []
        if (
            ch.get("type") != "dm"
            or members != ["user", slug]
        ):
            continue
        if (ch.get("settings") or {}).get("archived"):
            saw_archived = True
            continue  # archived: never reopened, never replaced
        return ch  # live DM already exists: return it, create nothing
    if saw_archived:
        return None
    channel = await chat_channels.create_channel(
        name=display_name,
        type="dm",
        created_by="user",
        members=["user", slug],
        description=f"Direct messages with {display_name}",
        settings={"owner_user_id": owner} if owner else None,
    )
    hub = getattr(state, "chat_hub", None)
    if hub is not None and owner:
        await hub.send_to_user(
            owner,
            {
                "type": "channel_created",
                "channel": {
                    "id": channel["id"],
                    "name": channel["name"],
                    "type": "dm",
                    "members": ["user", slug],
                    "description": channel.get("description"),
                    "settings": channel.get("settings"),
                },
            },
        )
    return channel


async def ensure_guest_dm(state, canonical_id: str) -> dict | None:
    """Create (or return) the DM between ``user`` and the registry guest
    identified by *canonical_id*.

    Only for an active registry agent with an unexpired chat_session grant
    (eligibility is reused from resolve_guest). Members are ``["user", slug]``,
    type ``dm``, the channel name is the registry display_name (falling back to
    the slug), and ``settings.owner_user_id`` is the agent's owner, exactly as
    _ensure_dm_channel does it.

    Idempotent: a live DM already in place is returned and nothing is created;
    an archived DM is left alone (never reopened, never replaced). Two
    concurrent calls leave exactly one DM. Any failure is logged and returns
    None -- a caller must never see an approval fail because of this.
    """
    registry, _grants = _stores(state)
    if registry is None:
        return None
    chat_channels = getattr(state, "chat_channels", None)
    if chat_channels is None:
        return None
    try:
        slug = _CANONICAL_AGENT_ID_RE.sub("", canonical_id or "")
        if not slug or slug == canonical_id:
            return None
        if await resolve_guest(state, slug) is None:
            return None
        row = await registry.get(canonical_id)
        if not row:
            return None
        lock = _guest_dm_lock(state, slug)
        if lock is not None:
            async with lock:
                return await _ensure_guest_dm_locked(state, chat_channels, row, slug)
        return await _ensure_guest_dm_locked(state, chat_channels, row, slug)
    except Exception:  # noqa: BLE001
        logger.warning("ensure_guest_dm(%s) failed", canonical_id, exc_info=True)
        return None
