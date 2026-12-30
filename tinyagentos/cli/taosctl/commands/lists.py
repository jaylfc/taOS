"""taosctl lists -- the signed-in agent's own running list (tsk-2g3oow).

The four verbs mirror the four MCP tools: show, add, change, order. Identity
is the signed-in agent's own, carried by the token; --agent names the list to
act on and is never another agent's identity (the route authorises it). No
verb deletes. done needs --proof, dropped needs --reason (the server refuses).
"""
from __future__ import annotations

NOUN = "lists"


def register(subparsers) -> None:
    p = subparsers.add_parser(NOUN, help="The signed-in agent's running list")
    verbs = p.add_subparsers(dest="verb", required=True, metavar="<verb>")

    sp = verbs.add_parser("show", help="Show the list")
    sp.add_argument("--agent", required=True, help="Agent whose list to show")
    sp.add_argument("--state", help="Filter by state: open, working, asks, done, dropped")
    sp.add_argument("--project", help="Filter by project id")
    sp.set_defaults(func=_show)

    ap = verbs.add_parser("add", help="Add an item (the person's own words in --asked)")
    ap.add_argument("--agent", required=True, help="Agent whose list to add to")
    ap.add_argument("--text", required=True, help="The item text")
    ap.add_argument("--asked", default="", help="The person's own words that raised it")
    ap.add_argument("--project", help="Project id the item belongs to")
    ap.add_argument("--question", help="Question id this item was asked from")
    ap.set_defaults(func=_add)

    cp = verbs.add_parser("change", help="Change an item (done needs --proof, dropped --reason)")
    cp.add_argument("--agent", required=True, help="Agent whose list to change")
    cp.add_argument("--item", required=True, help="Item id")
    cp.add_argument("--state", help="New state: open, working, asks, done, dropped")
    cp.add_argument("--text", help="Correct the item text")
    cp.add_argument("--proof", help="Proof (required to enter done)")
    cp.add_argument("--reason", help="Reason (required to enter dropped)")
    cp.add_argument("--base-version", type=int, required=True, help="Version this change is based on")
    cp.set_defaults(func=_change)

    op = verbs.add_parser("order", help="Reorder items (repeat --item as id:position, top first)")
    op.add_argument("--agent", required=True, help="Agent whose list to reorder")
    op.add_argument("--item", action="append", required=True, metavar="ID:POSITION",
                    help="An item as id:position; repeat in the new order")
    op.set_defaults(func=_order)


def _show(args, client):
    return client.get(
        f"/api/agents/{args.agent}/list",
        params={"state": args.state, "project_id": args.project},
    )


def _add(args, client):
    body = {"text": args.text, "asked": args.asked}
    if args.project:
        body["project_id"] = args.project
    if args.question:
        body["question_id"] = args.question
    return client.post(f"/api/agents/{args.agent}/list/items", body=body)


def _change(args, client):
    body = {"base_version": args.base_version}
    if args.state is not None:
        body["state"] = args.state
    if args.text is not None:
        body["text"] = args.text
    if args.proof is not None:
        body["proof"] = args.proof
    if args.reason is not None:
        body["reason"] = args.reason
    return client.patch(f"/api/agents/{args.agent}/list/items/{args.item}", body=body)


def _order(args, client):
    entries = []
    for spec in args.item:
        if ":" not in spec:
            raise SystemExit(f"--item expects id:position, got: {spec}")
        item_id, _, pos = spec.rpartition(":")
        try:
            position = int(pos)
        except ValueError:
            raise SystemExit(f"--item position must be an integer, got: {pos}")
        entries.append({"id": item_id, "position": position})
    # The route wants the version each move is based on: read them first, as the
    # list_order tool does.
    listed = client.get(f"/api/agents/{args.agent}/list")
    versions = {item["id"]: item["version"] for item in listed.get("items", [])}
    for entry in entries:
        if entry["id"] not in versions:
            raise SystemExit(f"item not on the list: {entry['id']}")
        entry["base_version"] = versions[entry["id"]]
    return client.put(f"/api/agents/{args.agent}/list/items/reorder", body={"items": entries})
