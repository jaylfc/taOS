"""taosctl agents -- inspect and manage agents.

Reference noun: shows the pattern every other noun module follows (a NOUN, a
register() that wires verb subparsers, and small handlers that call the client
and return data for the framework to render).
"""
from __future__ import annotations

from urllib.parse import quote

NOUN = "agents"


def register(subparsers) -> None:
    p = subparsers.add_parser(NOUN, help="Inspect and manage agents")
    verbs = p.add_subparsers(dest="verb", required=True, metavar="<verb>")

    lp = verbs.add_parser("list", help="List all agents")
    lp.set_defaults(func=_list)

    gp = verbs.add_parser("get", help="Get one agent by name")
    gp.add_argument("name", help="Agent name")
    gp.set_defaults(func=_get)

    ap = verbs.add_parser("archived", help="List archived agents")
    ap.set_defaults(func=_archived)

    mp = verbs.add_parser(
        "mint",
        help="Mint (or reuse) an internal agent identity + registry token (admin)",
    )
    mp.add_argument("--handle", required=True, help="Agent handle, e.g. @taOS-dev")
    mp.add_argument("--slug", required=True, help="Canonical-id slug, e.g. taos-dev")
    mp.add_argument(
        "--scopes",
        default="a2a_send,a2a_receive",
        help="Comma-separated scopes to grant (default a2a_send,a2a_receive)",
    )
    mp.add_argument("--project", dest="project_id", default=None,
                    help="Optional project id to bind the token/grants to")
    mp.set_defaults(func=_mint)

    sp = verbs.add_parser(
        "seed-internal",
        help="Idempotently mint the four internal driver agents + tokens (admin)",
    )
    sp.set_defaults(func=_seed_internal)

    _add_view(verbs)


def _add_view(verbs):
    """`taosctl agents view ...`: this person's own view of their agents."""
    vp = verbs.add_parser(
        "view",
        help="Manage this person's own view of their agents (shown name, colour, labels, groups, order, hidden)",
    )
    vv = vp.add_subparsers(dest="view_cmd", required=True, metavar="<verb>")

    lp = vv.add_parser("list", help="List the view (agents, groups, labels)")
    lp.set_defaults(func=_view_list)

    rp = vv.add_parser("rename", help="Rename how an agent is shown")
    rp.add_argument("agent_id", help="Agent canonical id")
    rp.add_argument("name", help="Shown name (empty clears it)")
    rp.set_defaults(func=_view_rename)

    cp = vv.add_parser("colour", help="Set an agent's colour (or empty for none)")
    cp.add_argument("agent_id", help="Agent canonical id")
    cp.add_argument("colour", help="Colour name or empty")
    cp.set_defaults(func=_view_colour)

    hp = vv.add_parser("hide", help="Hide an agent from this person's list")
    hp.add_argument("agent_id", help="Agent canonical id")
    hp.set_defaults(func=_view_hide)

    sp = vv.add_parser("show", help="Show a hidden agent")
    sp.add_argument("agent_id", help="Agent canonical id")
    sp.set_defaults(func=_view_show)

    gp = vv.add_parser("groups", help="List, create, rename, recolour or delete groups")
    gs = gp.add_subparsers(dest="groups_cmd", required=True, metavar="<command>")
    gl = gs.add_parser("list", help="List groups")
    gl.set_defaults(func=_groups_list)
    gc = gs.add_parser("create", help="Create a group")
    gc.add_argument("name", help="Group name")
    gc.add_argument("--colour", default=None, help="Colour name")
    gc.add_argument("--agent", action="append", dest="agents", default=None, help="Agent id")
    gc.set_defaults(func=_groups_create)
    gr = gs.add_parser("rename", help="Rename a group")
    gr.add_argument("group_id", help="Group id")
    gr.add_argument("name", help="New name")
    gr.set_defaults(func=_groups_rename)
    gco = gs.add_parser("colour", help="Set a group's colour")
    gco.add_argument("group_id", help="Group id")
    gco.add_argument("colour", help="Colour name")
    gco.set_defaults(func=_groups_colour)
    gd = gs.add_parser("delete", help="Delete a group")
    gd.add_argument("group_id", help="Group id")
    gd.set_defaults(func=_groups_delete)

    lp2 = vv.add_parser("labels", help="List, create, rename, recolour, delete or set labels")
    ls = lp2.add_subparsers(dest="labels_cmd", required=True, metavar="<command>")
    ll = ls.add_parser("list", help="List labels")
    ll.set_defaults(func=_labels_list)
    lc = ls.add_parser("create", help="Create a label")
    lc.add_argument("text", help="Label text")
    lc.add_argument("--colour", default=None, help="Colour name")
    lc.set_defaults(func=_labels_create)
    lr = ls.add_parser("rename", help="Rename a label")
    lr.add_argument("label_id", help="Label id")
    lr.add_argument("text", help="New text")
    lr.set_defaults(func=_labels_rename)
    lco = ls.add_parser("colour", help="Set a label's colour")
    lco.add_argument("label_id", help="Label id")
    lco.add_argument("colour", help="Colour name")
    lco.set_defaults(func=_labels_colour)
    ld = ls.add_parser("delete", help="Delete a label")
    ld.add_argument("label_id", help="Label id")
    ld.set_defaults(func=_labels_delete)
    lset = ls.add_parser("set", help="Replace the labels on one agent")
    lset.add_argument("agent_id", help="Agent canonical id")
    lset.add_argument("label_ids", nargs="*", type=int, help="Label ids")
    lset.set_defaults(func=_labels_set)


def _agent_url(agent_id) -> str:
    return f"/api/agents/view/agents/{quote(str(agent_id), safe='')}"


def _view_list(args, client):
    return client.get("/api/agents/view")


def _view_rename(args, client):
    return client.patch(_agent_url(args.agent_id), {"shown_name": args.name})


def _view_colour(args, client):
    return client.patch(_agent_url(args.agent_id), {"colour": args.colour})


def _view_hide(args, client):
    return client.patch(_agent_url(args.agent_id), {"hidden": True})


def _view_show(args, client):
    return client.patch(_agent_url(args.agent_id), {"hidden": False})


def _groups_list(args, client):
    return client.get("/api/agents/view").get("groups", [])


def _groups_create(args, client):
    body = {"name": args.name}
    if args.colour is not None:
        body["colour"] = args.colour
    if args.agents:
        body["agents"] = args.agents
    return client.post("/api/agents/view/groups", body=body)


def _groups_rename(args, client):
    return client.patch(
        f"/api/agents/view/groups/{quote(str(args.group_id), safe='')}", {"name": args.name},
    )


def _groups_colour(args, client):
    return client.patch(
        f"/api/agents/view/groups/{quote(str(args.group_id), safe='')}", {"colour": args.colour},
    )


def _groups_delete(args, client):
    return client.delete(f"/api/agents/view/groups/{quote(str(args.group_id), safe='')}")


def _labels_list(args, client):
    rows = client.get("/api/agents/view").get("labels", [])
    return [
        {"id": row["id"], "name": row.get("text", row.get("name")), "colour": row.get("colour")}
        for row in rows
    ]


def _labels_create(args, client):
    body = {"text": args.text}
    if args.colour is not None:
        body["colour"] = args.colour
    return client.post("/api/agents/view/labels", body=body)


def _labels_rename(args, client):
    return client.patch(
        f"/api/agents/view/labels/{quote(str(args.label_id), safe='')}", {"text": args.text},
    )


def _labels_colour(args, client):
    return client.patch(
        f"/api/agents/view/labels/{quote(str(args.label_id), safe='')}", {"colour": args.colour},
    )


def _labels_delete(args, client):
    return client.delete(f"/api/agents/view/labels/{quote(str(args.label_id), safe='')}")


def _labels_set(args, client):
    return client.patch(_agent_url(args.agent_id), {"labels": list(args.label_ids)})


def _list(args, client):
    return client.get("/api/agents")


def _get(args, client):
    return client.get(f"/api/agents/{quote(args.name, safe='')}")


def _archived(args, client):
    return client.get("/api/agents/archived")


def _mint(args, client):
    scopes = [s.strip() for s in args.scopes.split(",") if s.strip()]
    body = {"handle": args.handle, "slug": args.slug, "scopes": scopes}
    if args.project_id:
        body["project_id"] = args.project_id
    return client.post("/api/agents/registry/mint-internal", body=body)


def _seed_internal(args, client):
    return client.post("/api/agents/registry/seed-internal")
