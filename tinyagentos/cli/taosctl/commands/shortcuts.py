"""taosctl shortcuts -- list agent shortcuts.

Reference noun: shows the pattern every other noun module follows (a NOUN, a
register() that wires verb subparsers, and small handlers that call the client
and return data for the framework to render).
"""
from __future__ import annotations

from urllib.parse import quote

NOUN = "shortcuts"


def register(subparsers) -> None:
    p = subparsers.add_parser(NOUN, help="List agent shortcuts")
    verbs = p.add_subparsers(dest="verb", required=True, metavar="<verb>")

    lp = verbs.add_parser("list", help="List shortcuts for an agent")
    lp.add_argument("agent_id", help="Agent name or id")
    lp.set_defaults(func=_list)

    ap = verbs.add_parser("launch", help="Launch a shortcut and print its redeem ticket")
    ap.add_argument("agent_id", help="Agent name or id")
    ap.add_argument("idx", type=int, help="Shortcut index")
    ap.set_defaults(func=_launch)


def _list(args, client):
    return client.get(f"/api/agents/{quote(args.agent_id, safe='')}/shortcuts")


def _launch(args, client):
    return client.post(
        f"/api/agents/{quote(args.agent_id, safe='')}/shortcuts/{args.idx}/launch"
    )
