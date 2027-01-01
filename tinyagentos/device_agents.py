"""The agent list a paired device gets.

The public lock screen shows deployed agents only. A paired device also gets
the owner's agents that joined from outside (registry rows), limited to those
seen recently: "seen" is the newest message the agent posted on the A2A bus.
"""
from __future__ import annotations

import logging
import time

import httpx
from fastapi import Request

from tinyagentos.agent_avatars import _avatar_slug
from tinyagentos.coding_live.agent_sessions import agents_with_sessions
from tinyagentos.device_agents_view import apply_owner_view, load_owner_view, view_preserved_ids
from tinyagentos.a2a_bus_access import (
    _bus_read_headers,
    _bus_url,
    _controller_service_token,
)
from tinyagentos.routes.auth import _demo_value, assemble_lock_agents

logger = logging.getLogger(__name__)

#: Most agents one device answer lists. Deployed agents are never dropped.
MAX_AGENTS = 64
_ORIGINS = frozenset({"external-selfjoin", "taos-internal", "taos-native"})
_SEEN_WINDOW_S = 7 * 86400
_ONLINE_S = 15 * 60
_IDLE_S = 24 * 3600
_BUS_TTL_S = 10.0
_BUS_LIMIT = 20000


def _clock() -> float:
    return time.time()


def _key(text) -> str:
    return str(text or "").strip().lstrip("@").lower()


async def _fetch_bus(since: float, headers: dict | None = None) -> list[dict] | None:
    """Bus messages newer than ``since``; None when the bus cannot be read.

    ``headers`` carries the credential the caller resolved (the controller's
    service identity for the lock-screen agent list); ``None`` reads go on as
    today without one. The client never follows redirects, so a credential
    never rides one to another host.
    """
    try:
        async with httpx.AsyncClient(timeout=3.0, follow_redirects=False) as client:
            resp = await client.get(
                f"{_bus_url()}/a2a/messages",
                params={"since": since, "limit": _BUS_LIMIT, "fields": "from,ts"},
                headers=headers or None,
            )
            resp.raise_for_status()
            return list(resp.json().get("messages") or [])
    except (httpx.HTTPError, ValueError, AttributeError) as exc:
        logger.warning("device agents: the A2A bus cannot be read: %s", exc)
        return None


async def _last_seen(app_state, headers: dict | None = None) -> dict[str, float]:
    """{sender: newest message time}, read from the bus at most every TTL.

    Only newer messages are asked for after the first read. The bus returns the
    newest ``_BUS_LIMIT`` of a window, so a sender older than those is not
    seen; asking again would not bring it. A failed read keeps what is already
    known.
    """
    cache = getattr(app_state, "device_agent_seen", None)
    if cache is None:
        cache = {"seen": {}, "cursor": 0.0, "read_at": 0.0}
        app_state.device_agent_seen = cache
    if time.monotonic() - cache["read_at"] < _BUS_TTL_S:
        return cache["seen"]
    cache["read_at"] = time.monotonic()
    floor = _clock() - _SEEN_WINDOW_S
    messages = await _fetch_bus(max(cache["cursor"], floor), headers)
    for message in messages or []:
        sender, ts = _key(message.get("from")), message.get("ts")
        if sender and isinstance(ts, (int, float)):
            cache["seen"][sender] = max(ts, cache["seen"].get(sender, 0.0))
            cache["cursor"] = max(ts, cache["cursor"])
    return cache["seen"]


async def owned_registry_agents(app_state, owner_id: str | None) -> list[dict]:
    """The owner's outside agents, one per handle or name, newest row first.

    Each item has ``name`` and ``keys`` (every id, handle and name it has
    been known by, lower case). Rows without this exact owner never appear.
    """
    registry = getattr(app_state, "agent_registry", None)
    if not owner_id or getattr(registry, "_db", None) is None:
        return []
    rows = await registry.list_for_user(owner_id, status="active")
    merged: list[dict] = []
    for row in sorted(rows, key=lambda r: (r.get("created_ts") or "", r.get("id") or 0), reverse=True):
        if (
            row.get("user_id") != owner_id
            or row.get("revoked_at")
            or row.get("origin") not in _ORIGINS
            or str(row.get("framework") or "").lower() == "script"
        ):
            continue
        names = {_key(row.get("handle")), _key(row.get("display_name"))} - {""}
        if not names:
            continue
        keys = names | {_key(row.get("canonical_id"))}
        same = [a for a in merged if a["names"] & names]
        if same:
            # One row can link groups that were apart: the newest keeps all.
            first = same[0]
            for other in same[1:]:
                first["names"] |= other["names"]
                first["keys"] |= other["keys"]
                first["ids"] += other["ids"]
                merged.remove(other)
            first["names"] |= names
            first["keys"] |= keys
            first["ids"].append(row.get("canonical_id"))
            continue
        name = str(row.get("handle") or "").strip().lstrip("@") or row["display_name"]
        merged.append({
            "name": name,
            "framework": str(row.get("framework") or "").lower(),
            "canonical_id": row.get("canonical_id"),
            "ids": [row.get("canonical_id")],
            "names": names,
            "keys": keys,
        })
    return merged


async def name_is_anothers(app_state, owner_id: str, name: str,
                           *, registry_rows: bool = True) -> bool:
    """True when another owner's agent goes by a name with the same picture.

    Pictures are stored by name, so such a name proves nothing about whose
    picture it is. Without ``registry_rows`` only configured agents are looked
    at: a shared agent's own registry row is under whoever set it up.
    """
    slug = _avatar_slug(name)
    others = (None, "", owner_id)
    for agent in getattr(getattr(app_state, "config", None), "agents", None) or []:
        if agent.get("user_id") not in others and _avatar_slug(agent.get("name") or "") == slug:
            return True
    registry = getattr(app_state, "agent_registry", None)
    if not registry_rows or getattr(registry, "_db", None) is None:
        return False
    for row in await registry.list_all():
        if row.get("user_id") not in others and slug in {
            _avatar_slug(row.get("handle") or ""), _avatar_slug(row.get("display_name") or "")
        }:
            return True
    return False


def _status(age: float) -> str:
    # Words the device client already reads: "running" and "idle" show as
    # idle, "offline" as offline.
    if age <= _ONLINE_S:
        return "running"
    return "idle" if age <= _IDLE_S else "offline"


async def _outside_agents(
    request: Request,
    owner_id: str | None,
    preserved_ids: set[str] | None = None,
) -> list[dict]:
    state = request.app.state
    # Demo mode shows invented agents; real ones must not join them.
    if _demo_value("TAOS_LOCK_DEMO_AGENTS", request):
        return []
    candidates = await owned_registry_agents(state, owner_id)
    if not candidates:
        return []

    taken_names: set[str] = set()
    taken_ids: set[str] = set()
    for entry in getattr(state.config, "agents", None) or []:
        if not isinstance(entry, dict):
            taken_names.add(_key(entry))
            continue
        if entry.get("user_id") and entry["user_id"] != owner_id:
            continue
        taken_names |= {_key(entry.get("name")), _key(entry.get("display_name"))}
        taken_ids.add(_key(entry.get("registry_canonical_id")))
    taken = (taken_names | taken_ids) - {""}

    # The bus read carries the controller's SERVICE identity, never the
    # device bearer that opened this request: the list belongs to the owner
    # and the controller vouches for it. No service token available = the
    # read goes on as today without a credential (degraded, not broken).
    headers = _bus_read_headers(_controller_service_token(request))
    seen = await _last_seen(state, headers)
    # One that works in its session need not have posted for days.
    try:
        live = await agents_with_sessions(state, owner_id)
    except Exception:  # the list of agents does not depend on that of sessions
        logger.warning("device agents: the linked sessions cannot be read", exc_info=True)
        live = set()
    now = _clock()
    preserved = preserved_ids or set()
    found = []
    for agent in candidates:
        if agent["keys"] & taken:
            continue
        last = max((seen.get(k, 0.0) for k in agent["keys"]), default=0.0)
        is_recent = now - last <= _SEEN_WINDOW_S or bool(live & set(agent["ids"]))
        is_preserved = bool(preserved & set(agent["ids"]))
        if not is_recent and not is_preserved:
            continue
        found.append({
            "name": agent["name"],
            "framework": agent["framework"],
            "status": _status(now - last) if last else "offline",
            "outside": True,
            "ids": agent["ids"],
            "last_seen": last or None,
            # A question may name the agent by id, handle or name.
            "decision_keys": [k for key in agent["keys"] for k in (key, f"@{key}")],
        })
    return found


async def device_agents(
    request: Request,
    owner_id: str | None,
    *,
    with_view: bool = False,
) -> list[dict]:
    """Deployed and outside agents of this owner, in the order a device shows.

    When ``with_view`` is True and the owner has an agent_view, hidden agents
    are dropped, view fields are attached, and an explicit group/position order
    overrides the default attention/running/name sort. With ``with_view=False``
    (the default) or without a view, the answer is unchanged.
    """
    owner_view = await load_owner_view(request.app.state, owner_id) if with_view else None
    extra = await _outside_agents(request, owner_id, view_preserved_ids(owner_view))
    agents = [
        a for a in await assemble_lock_agents(request, owner_id=owner_id, extra=extra)
        if not a.get("system")
    ]
    registered: dict[str, str] = {}
    config_id_map: dict[str, str] = {}
    for e in getattr(request.app.state.config, "agents", None) or []:
        if not isinstance(e, dict) or e.get("user_id") not in (None, "", owner_id):
            continue
        name = str(e.get("name") or "")
        if e.get("registry_canonical_id"):
            registered[name] = e["registry_canonical_id"]
        else:
            key = str(e.get("id") or e.get("name") or "").strip()
            if key:
                config_id_map[name] = f"config:{key}"
    for agent in agents:
        if not agent.get("outside") and agent["name"] in registered:
            agent["ids"] = [registered[agent["name"]]]
    if owner_view is not None:
        return apply_owner_view(agents, owner_view, MAX_AGENTS, config_id_map=config_id_map)
    agents.sort(key=lambda a: (
        not a.get("attention"),
        str(a.get("status") or "").lower() != "running",
        a["name"].lower(),
    ))
    room = MAX_AGENTS - sum(1 for a in agents if not a.get("outside"))
    kept = []
    for agent in agents:
        if agent.get("outside"):
            if room <= 0:
                continue
            room -= 1
        kept.append(agent)
    return kept
