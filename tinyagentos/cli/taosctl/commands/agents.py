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
    mp.add_argument(
        "--project", dest="project_id", default=None, help="Optional project id to bind the token/grants to"
    )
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
    vv = vp.add_subparsers(dest="verb", required=True, metavar="<verb>")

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

    gp = vv.add_parser("groups", help="List/create/rename/delete groups")
    gp.add_argument("action", choices=["list", "create", "rename", "delete"])
    gp.add_argument("group_id", nargs="?", type=int)
    gp.add_argument("name", nargs="?")
    gp.add_argument("colour", nargs="?", default=None)
    gp.add_argument("agents", nargs="*", default=[])
    gp.set_defaults(func=_view_groups)

    lp2 = vv.add_parser("labels", help="List/create/rename/delete labels")
    lp2.add_argument("action", choices=["list", "create", "rename", "delete"])
    lp2.add_argument("label_id", nargs="?", type=int)
    lp2.add_argument("text", nargs="?")
    lp2.add_argument("colour", nargs="?", default=None)
    lp2.set_defaults(func=_view_labels)


def _view_list(args, client):
    return client.get("/api/agents/view")


def _view_rename(args, client):
    return client.patch(f"/api/agents/view/agents/{args.agent_id}", {"shown_name": args.name})


def _view_colour(args, client):
    return client.patch(f"/api/agents/view/agents/{args.agent_id}", {"colour": args.colour})


def _view_hide(args, client):
    return client.patch(f"/api/agents/view/agents/{args.agent_id}", {"hidden": True})


def _view_show(args, client):
    return client.patch(f"/api/agents/view/agents/{args.agent_id}", {"hidden": False})


def _view_groups(args, client):
    if args.action == "list":
        return client.get("/api/agents/view").get("groups", [])
    if args.action == "create":
        body = {"name": args.name}
        if args.colour is not None:
            body["colour"] = args.colour
        if args.agents:
            body["agents"] = args.agents
        return client.post("/api/agents/view/groups", body=body)
    if args.action == "rename":
        if args.group_id is None or args.name is None:
            raise SystemExit("rename needs a group id and a name")
        body = {"name": args.name}
        if args.colour is not None:
            body["colour"] = args.colour
        return client.patch(f"/api/agents/view/groups/{args.group_id}", body=body)
    if args.action == "delete":
        if args.group_id is None:
            raise SystemExit("delete needs a group id")
        return client.delete(f"/api/agents/view/groups/{args.group_id}")
    return {}


def _view_labels(args, client):
    if args.action == "list":
        return client.get("/api/agents/view").get("labels", [])
    if args.action == "create":
        body = {"text": args.text}
        if args.colour is not None:
            body["colour"] = args.colour
        return client.post("/api/agents/view/labels", body=body)
    if args.action == "rename":
        if args.label_id is None or args.text is None:
            raise SystemExit("rename needs a label id and text")
        body = {"text": args.text}
        if args.colour is not None:
            body["colour"] = args.colour
        return client.patch(f"/api/agents/view/labels/{args.label_id}", body=body)
    if args.action == "delete":
        if args.label_id is None:
            raise SystemExit("delete needs a label id")
        return client.delete(f"/api/agents/view/labels/{args.label_id}")
    return {}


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
