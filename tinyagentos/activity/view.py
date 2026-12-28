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
from tinyagentos.text_repair import clean_text

_PEOPLE_TTL = 10.0
_ABOUT_CAP = 48
_SAVED_AFTER = 1.0  # seconds: the spark to the memory leaves when the message is at the bus
_MODEL_STAYS = 3600.0  # a model that nobody asked for longer has no place
_MODELS = 12  # the models on the screensavers at most; the most recently asked win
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
        self.off_models: set[str] = set()  # models the owner switched off for the screensavers
        self.chosen = False  # the owner used the switch, for whichever agent
        self.everybody: set[str] = set()  # the keys of all owners' agents: whom a message can name
        self.used: list[tuple[str, str, str, float]] = []  # (model, canonical_id, route, last_at) stored uses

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
    if getattr(registry, "_db", None) is not None:
        from tinyagentos.activity.model_switches import read_off, uses

        for model in await read_off(registry, owner_id):
            out.off_models.add(model)
        out.used = await uses(registry, owner_id)
    return out


def shown(pulse: Pulse, who: People, owner_id: str, rights: frozenset[str]) -> list[dict]:
    """The pulse as this device of the owner sees it, [] when it is not for it."""
    if pulse.service.startswith(PREFIX) and ACTIVITY_READ not in rights:
        return []
    if pulse.service.startswith(PREFIX) and pulse.service[len(PREFIX):] in who.off_models:
        return []  # an off model sends no node and no pulse that starts or ends there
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
    base["about"] = _cap(clean_text(pulse.about), _ABOUT_CAP)
    readers = [r for r in (who.name(k) for k in pulse.to) if r and r != sender]
    if not readers and any(who.who.get(k) in who.off for k in pulse.to):
        return []  # one to an agent that is off leaves no trace, also not as one to nobody
    lines = [{**base, "to": f"agent:{r}", "via": A2A} for r in dict.fromkeys(readers)] or [{**base, "to": A2A}]
    # The bus keeps every message in the memory: once, however many read it.
    return [*lines, {"seq": pulse.seq, "at": pulse.at + _SAVED_AFTER, "kind": "save", "from": A2A, "to": MEMORY}]


def kept_models(used: list[tuple[str, str, str, float]], agents: set[str],
                hidden: set[str], rights: frozenset[str]) -> dict[str, float]:
    """The models rule (b) keeps, from the owner's stored uses: model -> its newest
    last_at.

    A model has a node when it is the newest of its (agent, route) for an agent
    the owner shows. A session answer (EXCHANGE in shown()) needs SESSIONS_READ,
    so without it the ``session`` and ``''`` routes do not count for rule (b),
    neither for the node nor for its last time; the gateway and review routes do
    (16786 point 1). ``real_route_agents`` is built from ALL rows first, so a
    hidden session row does not bring an old ``''`` row back. The hidden check
    stands AFTER the choice of the newest, so hiding the newest does not promote
    an older model into its place. The rights are a parameter: the screensaver
    view passes the device's, the owner's list passes all of them (16788c), so a
    model kept by a session is in the owner's list even when no device may see
    it. ACTIVITY_READ not in rights: rule (b) is the screensaver picture right,
    so nothing is kept."""
    if ACTIVITY_READ not in rights:
        return {}
    session_ok = SESSIONS_READ in rights
    real_route_agents: set[str] = set()
    for _model, cid, route, _last_at in used:
        if route and cid in agents:
            real_route_agents.add(cid)
    newest: dict[tuple[str, str], tuple[str, float]] = {}  # (agent, route) -> (model, last_at)
    for model, cid, route, last_at in used:
        if not cid or cid not in agents:
            continue
        if not session_ok and route in ("session", ""):
            continue  # a session answer needs SESSIONS_READ (16786 point 1)
        place = (cid, route)
        if place not in newest or last_at > newest[place][1]:
            newest[place] = (model, last_at)
    kept: dict[str, float] = {}
    for (cid, route), (model, last_at) in newest.items():
        if route == "" and cid in real_route_agents:
            continue  # a '' row of an agent that has a real-route row does not count
        if model in hidden:
            continue  # the hidden check stands AFTER the choice of the newest
        kept[model] = max(kept.get(model, 0.0), last_at)
    return kept


def _models(seen: list[tuple[Pulse, dict]], who: People, rights: frozenset[str]) -> list[dict]:
    """The models that were asked lately, or that their agent still uses, always
    in the same order.

    A model has a node when (a) it was asked in the last hour, as the pulses
    say, or (b) it is the newest model of its (agent, route) for an agent the
    owner shows. So an agent that changed its model shows the new one, and the
    old one leaves after its hour. A review model does not push out the agent's
    own model, because the route differs. Rows with an empty canonical id count
    for (a) only. A model the owner switched off, or whose agents are all
    switched off or stopped, has no node. No pulse is made from a stored row.
    Rule (b) is the owner's screensaver picture: it holds only with the
    activity right, as a model pulse does (shown()); a device without it sees
    the models of the last hour only, as before.
    """
    now = time.time()
    since = now - _MODEL_STAYS
    asked: dict[str, list[Pulse]] = {}
    for pulse, _ in seen:
        if pulse.at >= since and pulse.service.startswith(PREFIX):
            asked.setdefault(pulse.service.removeprefix(PREFIX), []).append(pulse)
    # (b) the newest model of each (agent, route) of a shown agent, from storage,
    # through the one shared rule (kept_models) the owner's list also uses, so the
    # two never drift. The rights gate the session and '' routes (16786 point 1).
    kept = kept_models(who.used, set(who.names), who.off_models, rights)
    # A model qualifies through (a) when it was asked in the last hour, or through
    # (b) when it is the newest of its (agent, route) and no agent of it is off.
    qualify: dict[str, float] = {}  # model -> last seen (pulse or stored)
    for model, pulses in asked.items():
        if model in who.off_models:
            continue
        qualify[model] = max(qualify.get(model, 0.0), pulses[-1].at)
    for model, last_at in kept.items():
        qualify[model] = max(qualify.get(model, 0.0), last_at)
    # Of what qualifies, the _MODELS most recently asked win; the picture then
    # returns them sorted by model id, so the nodes never change places from one
    # answer to the next. short_names() still sees the whole chosen set, so its
    # disambiguation is unchanged.
    ordered = sorted(sorted(qualify), key=lambda m: qualify[m], reverse=True)[:_MODELS]
    names = short_names(ordered)
    nodes = []
    for model in sorted(ordered):
        name = names[model]
        pulses = asked.get(model, [])
        facts = []
        if pulses:
            count = 0
            for agent in {p.agent for p in pulses}:  # an answer that is measured and reported as well counts once
                told = [bool(p.by) for p in pulses if p.agent == agent and p.kind in (ANSWER, EXCHANGE)]
                count += max(told.count(False), told.count(True))
            facts.append({"label": "", "value": f"{count} answer{'' if count == 1 else 's'} in the last hour"})
            counted = [p for p in pulses if not p.by] or pulses
            if counted[-1].detail:
                facts.append({"label": "from", "value": _cap(counted[-1].detail, _CAP_NAME)})
            last = pulses[-1].at
        else:
            facts.append({"label": "", "value": "No answers in the last hour"})
            # qualify[model] is the newest stored last_at over the SHOWN agents
            # only, so an unshown agent's use cannot leak into last.
            last = qualify[model]
        nodes.append({"id": PREFIX + model, "kind": "model", "name": name, "facts": facts, "last": last})
    return nodes


def _reviewer(pairs: list[tuple[Pulse, dict]], rights: frozenset[str], who: People) -> list[dict]:
    """The Reviewer, with the facts of the newest review only: one that has begun has no result yet.

    The node stays while the owner has any stored review use for an agent it
    shows; without a review in the last hour its facts are empty."""
    since = time.time() - _MODEL_STAYS
    seen = [(pulse, line) for pulse, line in pairs if pulse.at >= since and REVIEWER in (pulse.service, pulse.by)]
    if not seen:
        # The node stays when a review use is stored for a shown agent, but with
        # no review in the last hour it has nothing to say. It sends its stored
        # last_at (the newest stored review use of a shown agent), not None, so
        # the faces that read it (web, native saver, Slate) do not see a null.
        stored = [
            at for _m, cid, route, at in who.used
            if route == "review" and cid in who.names
        ]
        if stored:
            return [{
                "id": REVIEWER, "kind": REVIEWER, "name": "Reviewer",
                "facts": [], "last": max(stored),
            }]
        return []
    talks = [(pulse, line) for pulse, line in seen if pulse.service == REVIEWER]  # with the agents, not with a model
    newest, known, again = {}, set(), set()  # the id of each agent's newest review, also when it began before the hour
    for p, _ in pairs:
        if p.service != REVIEWER or p.kind == ANSWER:
            continue
        if p.about and (p.agent, p.about) in known:
            again.add(p.seq)  # a start that is sent again begins nothing
            continue
        newest[p.agent] = p.about
        known.add((p.agent, p.about))

    def late(p: Pulse) -> bool:
        """A step of an older review that arrives after a newer one has begun."""
        return bool(p.about) and p.about != newest.get(p.agent, p.about)

    talks = [(pulse, line) for pulse, line in talks if pulse.seq not in again and not late(pulse)]
    facts, asker, begun = [], seen[-1][0].agent, 0
    if talks:
        last, line = talks[-1]
        asker = last.agent
        facts.append({"label": "Last", "value": (line["from"] if last.kind != ANSWER else line["to"]).removeprefix("agent:")})
        if last.kind == ANSWER and last.detail in _RESULTS:
            facts.append({"label": "Result", "value": _RESULTS[last.detail]})
        begun = max((p.seq for p, _ in talks if p.agent == asker and p.kind != ANSWER), default=0)
    models = [p.service.removeprefix(PREFIX) for p, _ in seen
              if p.by == REVIEWER and p.agent == asker and p.seq > begun and not late(p)]
    if models and ACTIVITY_READ in rights:
        facts.append({"label": "Model", "value": short_names(models[-1:])[models[-1]]})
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
    nodes += _reviewer(pairs, rights, who)
    nodes += _models(pairs, who, rights)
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
