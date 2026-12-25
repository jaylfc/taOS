"""What one owner may see of the activity feed.

An agent is named only when its owner switched it on (``activity_shown`` 1 in
the registry). A message between them is shown with the
name of its thread, never with its text. A thread stays closed when somebody
else is in it: another person or their agent, or a name that the registry does
not know and that wrote there in the last 30 days. An agent of the owner that is
not switched on, or stopped, is left out itself, with all it writes, and hides
nobody else.
"""
from __future__ import annotations

import time

from tinyagentos.activity.feed import A2A, ANSWER, EXCHANGE, MEMORY, MESSAGE, REVIEWER, ActivityFeed, Pulse, key
from tinyagentos.activity.models import PREFIX, short_names
from tinyagentos.coding_live.agent_sessions import sessions_with_agents
from tinyagentos.device_agents import device_agents, owned_registry_agents
from tinyagentos.device_scopes import ACTIVITY_READ, SESSIONS_READ
from tinyagentos.routes.device_state import _CAP_NAME, _cap

_PEOPLE_TTL = 10.0
_ABOUT_CAP = 48
_SAVED_AFTER = 1.0  # seconds: the spark to the memory leaves when the message is at the bus
_MODEL_STAYS = 3600.0  # a model that nobody asked for longer has no place
_MODELS = 6
_RESULTS = {"pass": "Passed", "block": "Changes needed", "none": "No result"}  # of a review
MOST = 10  # pulses in one answer: the newest, a picture cannot show more

OWNER = "owner"


class People:
    """The agents that one owner lets devices show, and who is meant by a key."""

    def __init__(self, owner_id: str) -> None:
        self.who: dict[str, str] = {key(owner_id): OWNER}  # key -> canonical id of an active agent
        self.names: dict[str, str] = {}  # canonical id -> name, only of those that are shown
        self.closed: set[str] = set()  # other people and their agents
        self.gone: set[str] = set()  # the owner's own agents that are not active any more
        self.off: set[str] = set()  # the owner's own agents that are not switched on, and their sessions
        self.chosen = False  # the owner used the switch, for whichever agent
        self.everybody: set[str] = set()  # the keys of all owners' agents: whom a message can name

    def name(self, one: str) -> str | None:
        return self.names.get(self.who.get(one, ""))

    def open(self, members: frozenset[str], silent: frozenset[str] = frozenset()) -> bool:
        """Two agents of the owner, and nobody else's: one alone with a person is a private talk."""
        agents = {self.who.get(m) for m in members} & self.names.keys()
        known = all(m in self.who or m in self.gone or m in silent for m in members)
        return len(agents) >= 2 and known and not members & self.closed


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
        if mine and row.get("activity_shown") is not None:
            out.chosen = True  # also when that agent stopped since
        if mine and now:
            active[cid] = row
        elif mine:
            before.append((cid, handle))
            out.gone |= {cid, handle} - {""}
        else:
            out.closed |= {cid, handle} - {""}
    entries = [e for e in getattr(state.config, "agents", None) or [] if isinstance(e, dict) and e.get("name")]
    deployed: dict[str, str] = {}
    for entry in entries:
        cid = key(entry.get("registry_canonical_id"))
        mine = entry.get("user_id") == owner_id and cid in active
        if entry.get("user_id") == owner_id and not mine:
            continue  # stopped; anybody can write by this name, so it counts as one nobody knows
        out.everybody.add(key(entry["name"]))
        said.setdefault(key(entry["name"]), set()).add(cid if mine else "")
        if not mine:
            out.closed.add(key(entry["name"]))
        if mine:
            deployed[cid] = str(entry["name"])
    for name, ids in said.items():
        if len(ids) == 1 and "" not in ids:  # two of the same name: nobody knows which one is meant
            out.who[name] = next(iter(ids))
    for cid, handle in before:
        if handle in out.who and out.who[handle] != OWNER:
            out.who[cid] = out.who[handle]
    out.who.update({cid: cid for cid in active})
    for user in state.auth.list_users():
        if user.get("id") != owner_id:
            out.closed |= {key(user.get("id")), key(user.get("username"))} - {""}

    listed = {str(a.get("name") or "") for a in await device_agents(request, owner_id)} - {""}
    called = {key(i): g["name"] for g in await owned_registry_agents(state, owner_id) for i in g["ids"]} | deployed
    for cid, row in active.items():
        if row.get("activity_shown") == 1 and called.get(cid) in listed:
            out.names[cid] = _cap(called[cid], _CAP_NAME)
    if out.chosen:
        out.off = {cid for cid, row in active.items() if row.get("activity_shown") != 1}
    if out.off and getattr(getattr(state, "coding_live_store", None), "_db", None) is not None:
        out.off |= {key(f"session:{s['id']}") for s in await sessions_with_agents(state, owner_id)
                    if s["agents"] and {key(a) for a in s["agents"]} <= out.off}
    return out


def shown(pulse: Pulse, who: People, owner_id: str, rights: frozenset[str]) -> list[dict]:
    """The pulse as this device of the owner sees it, [] when it is not for it."""
    if pulse.service.startswith(PREFIX) and ACTIVITY_READ not in rights:
        return []
    if pulse.kind == EXCHANGE:
        if pulse.owner != owner_id or SESSIONS_READ not in rights or pulse.agent in who.off:
            return []
        return [{"seq": pulse.seq, "at": pulse.at, "kind": pulse.kind,
                 "from": pulse.agent, "via": pulse.service, "to": pulse.agent}]
    sender = who.name(pulse.agent)
    if sender is None:
        return []
    base = {"seq": pulse.seq, "at": pulse.at, "kind": pulse.kind, "from": f"agent:{sender}"}
    if pulse.kind != MESSAGE:
        if pulse.by:
            if pulse.kind == ANSWER:
                return [{"seq": pulse.seq, "at": pulse.at, "kind": pulse.kind, "from": pulse.service, "to": pulse.by}]
            return [{"seq": pulse.seq, "at": pulse.at, "kind": pulse.kind, "from": pulse.by, "to": pulse.service}]
        return [{**base, "to": pulse.service} if pulse.kind != ANSWER
                else {**base, "from": pulse.service, "to": f"agent:{sender}"}]
    if not who.open(pulse.members, pulse.silent) or who.closed.intersection(pulse.to):
        return []
    base["about"] = _cap(pulse.about, _ABOUT_CAP)
    readers = [r for r in (who.name(k) for k in pulse.to) if r and r != sender]
    if not readers and any(who.who.get(k) in who.off for k in pulse.to):
        return []  # one to an agent that is off leaves no trace, also not as one to nobody
    lines = [{**base, "to": f"agent:{r}", "via": A2A} for r in dict.fromkeys(readers)] or [{**base, "to": A2A}]
    # The bus keeps every message in the memory: once, however many read it.
    return [*lines, {"seq": pulse.seq, "at": pulse.at + _SAVED_AFTER, "kind": "save", "from": A2A, "to": MEMORY}]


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
        measured = [p for p in pulses if p.by == ""]
        _reported = [p for p in pulses if p.by == "reviewer"]
        if measured:
            count = sum(p.kind in (ANSWER, EXCHANGE) for p in measured)
            facts = [{"label": "", "value": f"{count} answer{'' if count == 1 else 's'} in the last hour"}]
            if measured[-1].detail:
                facts.append({"label": "from", "value": _cap(measured[-1].detail, _CAP_NAME)})
            last_at = max((p.at for p in pulses), default=0)
        else:
            count = sum(p.kind in (ANSWER, EXCHANGE) for p in pulses)
            facts = [{"label": "", "value": f"{count} answer{'' if count == 1 else 's'} in the last hour"}]
            if pulses[-1].detail:
                facts.append({"label": "from", "value": _cap(pulses[-1].detail, _CAP_NAME)})
            last_at = pulses[-1].at if pulses else 0
        nodes.append({"id": PREFIX + model, "kind": "model", "name": name, "facts": facts, "last": last_at})
    return nodes


def _reviewer(pairs: list[tuple[Pulse, dict]], rights: frozenset[str]) -> list[dict]:
    """The Reviewer, with the facts of the newest review only: one that has begun has no result yet."""
    since = time.time() - _MODEL_STAYS
    seen = [(pulse, line) for pulse, line in pairs if pulse.at >= since and REVIEWER in (pulse.service, pulse.by)]
    if not seen:
        return []
    talks = [(pulse, line) for pulse, line in seen if pulse.service == REVIEWER]  # with the agents, not with a model
    facts, asker, begun = [], seen[-1][0].agent, 0

    # Find the newest asked line per agent (kind != ANSWER, service is REVIEWER)
    newest_asked_about: dict[str, str] = {}
    for pulse, line in reversed(seen):
        if pulse.service == REVIEWER and pulse.kind != ANSWER:
            agent = pulse.agent
            if agent not in newest_asked_about:
                newest_asked_about[agent] = pulse.about
            break  # Take the last one (most recent by recording order)

    if talks:
        last, line = talks[-1]
        asker = last.agent
        last_about = last.about
        # "Last" fact: if about is empty or matches the newest asked about,
        # show from this line; otherwise this pulse's about does not contribute
        if not last_about or last_about == newest_asked_about.get(asker, ""):
            facts.append({"label": "Last", "value": (line["from"] if last.kind != ANSWER else line["to"]).removeprefix("agent:")})
        # if last_about is not empty and != newest asked about -> no "Last" from this pulse (fall through)

        if last.kind == ANSWER and last.detail in _RESULTS and (not last_about or last_about == newest_asked_about.get(asker, "")):
            facts.append({"label": "Result", "value": _RESULTS[last.detail]})
        begun = max((p.seq for p, _ in talks if p.agent == asker and p.kind != ANSWER), default=0)
    models = [p.service.removeprefix(PREFIX) for p, _ in seen
              if p.by == REVIEWER and p.agent == asker and p.seq > begun]
    if models and ACTIVITY_READ in rights:
        # Check model about against newest asked
        model_about = None
        # Find the about from model pulses in this review - use pulse.about directly
        for pulse, line in seen:
            if pulse.service.startswith(PREFIX) and pulse.by == REVIEWER and pulse.agent == asker:
                model_about = pulse.about
                break
        if not model_about or model_about == newest_asked_about.get(asker, ""):
            model_short = short_names(models[-1:])[models[-1]]
            facts.append({"label": "Model", "value": model_short})
    return [{"id": REVIEWER, "kind": REVIEWER, "name": "Reviewer", "facts": facts, "last": seen[-1][1]["at"]}]
def answer(feed: ActivityFeed, who: People, owner_id: str, rights: frozenset[str],
           boot: str | None, after: int | None) -> dict:
    pulses = feed.pulses()
    # Who is in a thread now counts for what was written there before, too.
    rooms = {p.about: p for p in pulses if p.kind == MESSAGE}
    closed = {name for name, p in rooms.items() if not who.open(p.members, p.silent)}
    pairs = [(pulse, line) for pulse in pulses if pulse.kind != MESSAGE or pulse.about not in closed
             for line in shown(pulse, who, owner_id, rights)]
    seen = [line for _, line in pairs]
    nodes = []
    for service, name in ((A2A, "A2A"), (MEMORY, "Memory")):
        last = next((p for p in reversed(seen) if service in (p["from"], p["to"], p.get("via"))
                     and not (service == A2A and p["to"] == MEMORY)), None)
        facts = []
        if last is not None:
            ends = [p.removeprefix("agent:") for p in (last["from"], last["to"]) if p != service]
            facts = [{"label": "Last", "value": " to ".join(ends)}]
        nodes.append({"id": service, "kind": service, "name": name, "facts": facts,
                      "last": last["at"] if last else None})
    nodes += _reviewer(pairs, rights)
    nodes += _models(pairs)
    # Without a place to go on from, or after a restart: what was is no news.
    news = [p for p in seen if p["seq"] > after] if after is not None and boot == feed.boot else []
    # Of what this device may see, never the feed's own count. It does not go back
    # when an agent is switched off, or the same pulses would come twice.
    since = after if after is not None and boot == feed.boot else 0
    seq = max([since, *(p["seq"] for p in seen)])
    news = news[-MOST:]
    if news and news[0]["kind"] == "save" and news[0]["from"] == A2A:  # its message was cut off
        news = news[1:]
    out = {"boot": feed.boot, "seq": seq, "time": time.time(), "nodes": nodes, "pulses": news}
    if who.chosen:  # without a choice the screen goes on as it did, and leaves nobody out
        out["shown"] = sorted({f"agent:{name}" for name in who.names.values()})  # who has a place on it
    return out
