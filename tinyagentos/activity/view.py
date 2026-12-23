"""What one owner may see of the activity feed.

Closed by default. An agent is named only when its owner switched that on for
it (``activity_shown`` in the registry). A message is shown only when everybody
in its thread is the owner or such an agent. The bus has no mark for private
threads, so one with fewer than three members counts as a private conversation.
"""
from __future__ import annotations

import time

from tinyagentos.activity.feed import A2A, MEMORY, MESSAGE, ActivityFeed, Pulse, key
from tinyagentos.device_agents import device_agents, owned_registry_agents
from tinyagentos.routes.device_state import _CAP_NAME, _cap

_PEOPLE_TTL = 10.0
_SMALLEST_THREAD = 3
MOST = 10  # pulses in one answer: the newest, a picture cannot show more

OWNER = "owner"


class People:
    """The agents that one owner lets devices show, and who is meant by a key."""

    def __init__(self, owner_id: str) -> None:
        self.who: dict[str, str] = {key(owner_id): OWNER}  # key -> canonical id of an active agent
        self.names: dict[str, str] = {}  # canonical id -> name, only of those that are shown
        self.everybody: set[str] = set()  # the keys of all owners' agents: whom a message can name

    def name(self, one: str) -> str | None:
        return self.names.get(self.who.get(one, ""))

    def all_shown(self, members: frozenset[str]) -> bool:
        ids = {self.who.get(m) for m in members}
        return len(ids) >= _SMALLEST_THREAD and all(i == OWNER or i in self.names for i in ids)


async def people(request, owner_id: str) -> People:
    state = request.app.state
    cache = getattr(state, "activity_people", None)
    if cache is None:
        cache = state.activity_people = {}
    held = cache.get(owner_id)
    if held is not None and time.monotonic() - held[0] < _PEOPLE_TTL:
        return held[1]
    found = await _people(request, owner_id)
    cache[owner_id] = (time.monotonic(), found)
    return found


async def _people(request, owner_id: str) -> People:
    state = request.app.state
    out = People(owner_id)
    registry = getattr(state, "agent_registry", None)
    if not owner_id or getattr(registry, "_db", None) is None:
        return out
    active: dict[str, dict] = {}  # canonical id -> row
    said: dict[str, set[str]] = {}  # handle or name -> whose it is now; "" for somebody else's
    before: list[tuple[str, str]] = []  # an id that is not active any more, its handle
    for row in await registry.list_all():
        cid, handle = key(row.get("canonical_id")), key(row.get("handle"))
        out.everybody |= {cid, handle} - {""}
        mine, now = row.get("user_id") == owner_id, row.get("status") == "active" and not row.get("revoked_at")
        if now and handle:
            said.setdefault(handle, set()).add(cid if mine else "")
        if mine and now:
            active[cid] = row
        elif mine:
            before.append((cid, handle))
    entries = [e for e in getattr(state.config, "agents", None) or [] if isinstance(e, dict) and e.get("name")]
    deployed: dict[str, str] = {}
    for entry in entries:
        cid = key(entry.get("registry_canonical_id"))
        mine = entry.get("user_id") == owner_id and cid in active
        said.setdefault(key(entry["name"]), set()).add(cid if mine else "")
        out.everybody.add(key(entry["name"]))
        if mine:
            deployed[cid] = str(entry["name"])
    for name, ids in said.items():
        if len(ids) == 1 and "" not in ids:  # two of the same name: nobody knows which one is meant
            out.who[name] = next(iter(ids))
    for cid, handle in before:
        if handle in out.who and out.who[handle] != OWNER:
            out.who[cid] = out.who[handle]
    out.who.update({cid: cid for cid in active})

    listed = {str(a.get("name") or "") for a in await device_agents(request, owner_id)} - {""}
    called = {key(i): g["name"] for g in await owned_registry_agents(state, owner_id) for i in g["ids"]} | deployed
    for cid, row in active.items():
        if row.get("activity_shown") == 1 and called.get(cid) in listed:
            out.names[cid] = _cap(called[cid], _CAP_NAME)
    return out


def shown(pulse: Pulse, who: People) -> list[dict]:
    """The pulse as this owner sees it, [] when it is not for them."""
    sender = who.name(pulse.agent)
    if sender is None:
        return []
    base = {"seq": pulse.seq, "at": pulse.at, "kind": pulse.kind, "from": f"agent:{sender}"}
    if pulse.kind != MESSAGE:
        return [{**base, "to": pulse.service} if pulse.kind != "answer"
                else {**base, "from": pulse.service, "to": f"agent:{sender}"}]
    if not who.all_shown(pulse.members):
        return []
    if not pulse.to:
        return [{**base, "to": A2A}]
    readers = [who.name(k) for k in pulse.to]
    if None in readers:
        return []
    return [{**base, "to": f"agent:{r}", "via": A2A} for r in dict.fromkeys(readers) if r != sender]


def answer(feed: ActivityFeed, who: People, boot: str | None, after: int | None) -> dict:
    seen = [line for pulse in feed.pulses() for line in shown(pulse, who)]
    nodes = []
    for service, name in ((A2A, "A2A"), (MEMORY, "Memory")):
        last = next((p for p in reversed(seen) if service in (p["from"], p["to"], p.get("via"))), None)
        facts = []
        if last is not None:
            ends = [p.removeprefix("agent:") for p in (last["from"], last["to"]) if p != service]
            facts = [{"label": "Last", "value": " to ".join(ends)}]
        nodes.append({"id": service, "kind": service, "name": name, "facts": facts,
                      "last": last["at"] if last else None})
    # Without a place to go on from, or after a restart: what was is no news.
    news = [p for p in seen if p["seq"] > after] if after is not None and boot == feed.boot else []
    return {"boot": feed.boot, "seq": feed.last_seq, "time": time.time(), "nodes": nodes, "pulses": news[-MOST:]}
