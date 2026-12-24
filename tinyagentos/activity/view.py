"""What one owner may see of the activity feed.

Closed by default. An agent is named only when its owner switched that on for
it (``activity_shown`` in the registry). A message is shown only when everybody
in its thread is the owner or such an agent. The bus has no mark for private
threads, so one with fewer than three members counts as a private conversation.
"""
from __future__ import annotations

import time

from tinyagentos.activity.feed import A2A, ANSWER, EXCHANGE, MEMORY, MESSAGE, ActivityFeed, Pulse, key
from tinyagentos.activity.models import PREFIX, short_names
from tinyagentos.device_agents import device_agents, owned_registry_agents
from tinyagentos.device_scopes import ACTIVITY_READ, SESSIONS_READ
from tinyagentos.routes.device_state import _CAP_NAME, _cap

_PEOPLE_TTL = 10.0
_SMALLEST_THREAD = 3
_MODEL_STAYS = 3600.0  # a model that nobody asked for longer has no place
_MODELS = 6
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


def forget(state, owner_id: str) -> None:
    """Who may be shown has changed: nothing read before this counts any more."""
    state.activity_people_generation = getattr(state, "activity_people_generation", 0) + 1
    getattr(state, "activity_people", {}).pop(owner_id, None)


async def people(request, owner_id: str) -> People:
    state = request.app.state
    cache = getattr(state, "activity_people", None)
    if cache is None:
        cache = state.activity_people = {}
    held = cache.get(owner_id)
    if held is not None and time.monotonic() - held[0] < _PEOPLE_TTL:
        return held[1]
    generation = getattr(state, "activity_people_generation", 0)
    found = await _people(request, owner_id)
    if generation == getattr(state, "activity_people_generation", 0):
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


def shown(pulse: Pulse, who: People, owner_id: str, rights: frozenset[str]) -> list[dict]:
    """The pulse as this device of the owner sees it, [] when it is not for it."""
    if pulse.service.startswith(PREFIX) and ACTIVITY_READ not in rights:
        return []
    if pulse.kind == EXCHANGE:
        if pulse.owner != owner_id or SESSIONS_READ not in rights:
            return []
        return [{"seq": pulse.seq, "at": pulse.at, "kind": pulse.kind,
                 "from": pulse.agent, "via": pulse.service, "to": pulse.agent}]
    sender = who.name(pulse.agent)
    if sender is None:
        return []
    base = {"seq": pulse.seq, "at": pulse.at, "kind": pulse.kind, "from": f"agent:{sender}"}
    if pulse.kind != MESSAGE:
        return [{**base, "to": pulse.service} if pulse.kind != ANSWER
                else {**base, "from": pulse.service, "to": f"agent:{sender}"}]
    if not who.all_shown(pulse.members):
        return []
    if not pulse.to:
        return [{**base, "to": A2A}]
    readers = [who.name(k) for k in pulse.to]
    if None in readers:
        return []
    return [{**base, "to": f"agent:{r}", "via": A2A} for r in dict.fromkeys(readers) if r != sender]


def _models(seen: list[tuple[Pulse, dict]]) -> list[dict]:
    """The models that were asked lately, always in the same order."""
    since = time.time() - _MODEL_STAYS
    asked: dict[str, list[Pulse]] = {}
    for pulse, _ in seen:
        if pulse.at >= since and pulse.service.startswith(PREFIX):
            asked.setdefault(pulse.service.removeprefix(PREFIX), []).append(pulse)
    newest = sorted(asked, key=lambda m: asked[m][-1].seq)[-_MODELS:]
    nodes = []
    for model, name in sorted(short_names(newest).items()):
        pulses = asked[model]
        count = sum(p.kind in (ANSWER, EXCHANGE) for p in pulses)
        facts = [{"label": "", "value": f"{count} answer{'' if count == 1 else 's'} in the last hour"}]
        if pulses[-1].detail:
            facts.append({"label": "from", "value": _cap(pulses[-1].detail, _CAP_NAME)})
        nodes.append({"id": PREFIX + model, "kind": "model", "name": name, "facts": facts, "last": pulses[-1].at})
    return nodes


def answer(feed: ActivityFeed, who: People, owner_id: str, rights: frozenset[str],
           boot: str | None, after: int | None) -> dict:
    pairs = [(pulse, line) for pulse in feed.pulses() for line in shown(pulse, who, owner_id, rights)]
    seen = [line for _, line in pairs]
    nodes = []
    for service, name in ((A2A, "A2A"), (MEMORY, "Memory")):
        last = next((p for p in reversed(seen) if service in (p["from"], p["to"], p.get("via"))), None)
        facts = []
        if last is not None:
            ends = [p.removeprefix("agent:") for p in (last["from"], last["to"]) if p != service]
            facts = [{"label": "Last", "value": " to ".join(ends)}]
        nodes.append({"id": service, "kind": service, "name": name, "facts": facts,
                      "last": last["at"] if last else None})
    nodes += _models(pairs)
    # Without a place to go on from, or after a restart: what was is no news.
    news = [p for p in seen if p["seq"] > after] if after is not None and boot == feed.boot else []
    # Of what this device may see, never the feed's own count. It does not go back
    # when an agent is switched off, or the same pulses would come twice.
    since = after if after is not None and boot == feed.boot else 0
    seq = max([since, *(p["seq"] for p in seen)])
    return {"boot": feed.boot, "seq": seq, "time": time.time(), "nodes": nodes, "pulses": news[-MOST:]}
