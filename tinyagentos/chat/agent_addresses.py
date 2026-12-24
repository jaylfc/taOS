"""Which names address a channel member, after renames.

A channel member is stored as a name: a configured agent's name, a registry
agent's handle (project channels) or its id slug (DMs).  Mentions have to
reach it by its current handle and by the handles it recently had.  The names
are only ever matched to members already in the channel, and every step goes
through the canonical id, so this adds no rights.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def _bare(name: str) -> str:
    return (name or "").strip().lstrip("@").lower()


async def _member_record(registry, config, member: str) -> dict | None:
    for agent in getattr(config, "agents", None) or []:
        if agent.get("name") == member:
            cid = agent.get("registry_canonical_id")
            return await registry.get(cid) if cid else None
    return (
        await registry.get_by_slug(member)
        or await registry.get_by_handle(member, former=True)
    )


async def mention_aliases(state, members) -> dict[str, str]:
    """``{mention token (lower case): member}`` for names that are not members.

    A name that is itself a member, or that another agent holds as its live
    handle, is left alone: live always wins.  A lookup failure costs only the
    aliases, never the routing of the message.
    """
    registry = getattr(state, "agent_registry", None)
    if registry is None:
        return {}
    taken = {_bare(m) for m in members if m}
    out: dict[str, str] = {}
    try:
        former = await registry.former_handles_by_agent()
        for member in members:
            if not member or member == "user":
                continue
            record = await _member_record(registry, state.config, member)
            if record is None or record.get("status") != "active":
                continue
            cid = record["canonical_id"]
            names = [record.get("handle") or ""]
            names += [f["handle"] for f in former.get(cid, [])]
            # The member's own spelling may be a sigil-carrying handle.
            names.append(member)
            for name in names:
                token = _bare(name)
                if not token or (token in taken and name != member):
                    continue
                holder = await registry.get_by_handle(token)
                if holder is not None and holder["canonical_id"] != cid:
                    continue
                if token != member.lower():
                    out.setdefault(token, member)
    except Exception:  # noqa: BLE001 - an unusable registry must not stop routing
        logger.warning("agent alias lookup failed", exc_info=True)
        return {}
    return out


async def channel_aliases(state, channel: dict | None) -> dict[str, str]:
    """``mention_aliases`` for a channel row (none when there is no channel)."""
    return await mention_aliases(state, (channel or {}).get("members") or [])
