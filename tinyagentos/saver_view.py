"""What a screensaver is sent, built from the finished answer of ``answer()``
(tsk-ygd2aw). Pure: it reads no store and no feed.

Every field is copied by name, never passed on, so a field that ``answer()``
grows later does not reach a screensaver until somebody adds it here. Behind a
lock ids are replaced; at level ``none`` nothing but ids, kinds and times is
left.
"""
from __future__ import annotations

import re
from typing import Callable

from tinyagentos.activity.models import PREFIX, short_names

_PULSE_KINDS = frozenset({"message", "request", "answer", "exchange", "save"})
_BOOT = re.compile(r"^[0-9a-f]{1,32}$")
_ENDS = ("from", "via", "to")


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _kind_of(node_id: str) -> str:
    return "agent" if node_id.startswith("agent:") else "session" if node_id.startswith("session:") else "service"


def _end_node(end: str) -> dict:
    """The node of an end that ``answer()`` gave no node: a session or a service."""
    if end.startswith("session:"):
        return {"id": end, "kind": "session", "name": "Session", "facts": [], "last": None}
    if end.startswith(PREFIX):
        model = end.removeprefix(PREFIX)
        return {"id": end, "kind": "model", "name": short_names([model])[model], "facts": [], "last": None}
    return {"id": end, "kind": "service", "name": end.title(), "facts": [], "last": None}


def shown_agents(answer: dict) -> list[str]:
    """The names of the agents that have a place in the picture."""
    return [s.removeprefix("agent:") for s in answer.get("shown") or [] if str(s).startswith("agent:")]


def readable(answer: dict, agents: list[dict], *, facts: bool) -> dict:
    """Levels ``all`` and ``names``: a node for every end of every pulse, and
    never the name of a thread. ``facts`` keeps what the nodes say about themselves."""
    nodes = {n["id"]: {"id": n["id"], "kind": n["kind"], "name": n["name"],
                       "facts": n.get("facts") or [], "last": n.get("last")} for n in answer["nodes"]}
    nodes.update({a["id"]: a for a in agents})
    pulses = []
    for pulse in answer["pulses"]:
        if pulse.get("kind") not in _PULSE_KINDS or not (_number(pulse.get("seq")) and _number(pulse.get("at"))):
            continue
        ends = {k: pulse[k] for k in _ENDS if isinstance(pulse.get(k), str)}
        if "from" not in ends or "to" not in ends:
            continue
        if any(e.startswith("agent:") and e not in nodes for e in ends.values()):
            continue  # an agent without a place is not named either
        for end in ends.values():
            nodes.setdefault(end, _end_node(end))
        pulses.append({"seq": pulse["seq"], "at": pulse["at"], "kind": pulse["kind"], **ends})
    if not facts:
        for node in nodes.values():
            node["facts"] = []
    boot = str(answer.get("boot") or "")
    return {
        "boot": boot if _BOOT.match(boot) else "",
        "seq": answer["seq"] if _number(answer.get("seq")) else 0,
        "time": answer["time"] if _number(answer.get("time")) else 0,
        "nodes": list(nodes.values()),
        "pulses": pulses,
    }


def hidden(body: dict, new_id: Callable[[str], str]) -> dict:
    """*body* with every id replaced, on its nodes, pulses and cards."""
    ids = {n["id"]: new_id(n["id"]) for n in body["nodes"]}
    out = {**body,
           "nodes": [{**n, "id": ids[n["id"]]} for n in body["nodes"]],
           "pulses": [{**p, **{k: ids[p[k]] for k in _ENDS if k in p}} for p in body["pulses"]]}
    if "cards" in body:
        out["cards"] = [{**c, "node": ids[c["node"]]} for c in body["cards"]]
    return out


def nameless(body: dict, new_id: Callable[[str], str]) -> dict:
    """Level ``none``, made from the readable body by an allowlist: ids, kinds
    and times. All models are one service, and the nodes stand in the order of
    their new ids, so neither says anything."""
    def merged(node_id: str) -> str:
        return "models" if node_id.startswith(PREFIX) else node_id

    ids = {n["id"]: new_id(merged(n["id"])) for n in body["nodes"]}
    nodes = {ids[n["id"]]: _kind_of(n["id"]) for n in body["nodes"]}
    return {
        "boot": body["boot"], "seq": body["seq"], "time": body["time"],
        "view": "locked",
        "nodes": [{"id": i, "kind": nodes[i]} for i in sorted(nodes)],
        "pulses": [{"seq": p["seq"], "at": p["at"], "kind": p["kind"],
                    **{k: ids[p[k]] for k in _ENDS if k in p}} for p in body["pulses"]],
    }
