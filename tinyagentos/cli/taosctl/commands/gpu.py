"""taosctl gpu placement -- which cards an app, engine or model may use, a model's RAM cap, a VRAM budget.
Also the GPU queue: taosctl gpu jobs|bump|devices|config (see commands/_gpu_queue.py).

  taosctl gpu placement list [--kind app|engine|model]
  taosctl gpu placement get <id> --kind model
  taosctl gpu placement set <id> --kind model --gpus 0,1 [--ram-limit-mib 4096] [--vram-budget-mib 6144]
                     (--gpus any lifts the pin; set replaces the row but keeps a budget it is not given)
  taosctl gpu placement clear <id> --kind model
  taosctl gpu subjects [--kind engine]      every engine, GPU app and known model, placed or not
  taosctl gpu restart <engine>              restart an engine through its engine-ctl (admin)
"""
from __future__ import annotations

from urllib.parse import quote

from tinyagentos.cli.taosctl.argtypes import positive_int
from tinyagentos.cli.taosctl.commands import _gpu_queue

NOUN = "gpu"
KINDS = ("app", "engine", "model")


def register(subparsers) -> None:
    p = subparsers.add_parser(NOUN, help="GPU placement and the GPU queue")
    nouns = p.add_subparsers(dest="sub", required=True, metavar="<group>")
    pl = nouns.add_parser("placement", help="Which cards a subject may use, and its RAM cap")
    verbs = pl.add_subparsers(dest="verb", required=True, metavar="<verb>")

    lp = verbs.add_parser("list", help="List stored placements")
    lp.add_argument("--kind", choices=KINDS, default=None)
    lp.set_defaults(func=_list)

    for verb, fn, text in (("get", _get, "Show one placement"), ("clear", _clear, "Remove it (any card, no cap) (admin)"),
                           ("set", _set, "Pin to cards and/or cap its RAM (admin)")):
        vp = verbs.add_parser(verb, help=text)
        vp.add_argument("id", help="App id, engine name or model id")
        vp.add_argument("--kind", choices=KINDS, required=True)
        vp.set_defaults(func=fn)
        if verb == "set":
            vp.add_argument("--gpus", default="any", help='Comma separated GPU indexes or UUIDs, or "any"')
            vp.add_argument("--ram-limit-mib", type=positive_int, default=None, help="RAM cap in MiB")
            vp.add_argument("--vram-budget-mib", type=positive_int, default=None,
                            help="Graphics memory budget in MiB: a bigger job is refused")
    sp = nouns.add_parser("subjects", help="Every engine, GPU app and known model, with its placement")
    sp.add_argument("--kind", choices=KINDS, default=None)
    sp.set_defaults(func=_subjects)
    rp = nouns.add_parser("restart", help="Restart an engine through its engine-ctl (admin)")
    rp.add_argument("id", help="Engine name")
    rp.set_defaults(func=_restart)
    _gpu_queue.register(nouns)

# ──────────────────────────────────────────────────────────────────────
# Booking CRUD
# ──────────────────────────────────────────────────────────────────────
bc = nouns.add_parser("bookings", help="GPU resource bookings (create/list/cancel)")
bv = bc.add_subparsers(dest="verb", required=True, metavar="<verb>")

# list bookings
lv = bv.add_parser("list", help="List bookings (optionally filtered by owner)")
lv.add_argument("--owner", default=None, help="Filter by owner id")
lv.set_defaults(func=_bookings_list)

# create booking
cv = bv.add_parser("create", help="Create a new GPU resource booking")
cv.add_argument("title", help="Booking title / description")
cv.add_argument("start", help="Start time (ISO-8601 or unix timestamp)")
cv.add_argument("end", help="End time (ISO-8601 or unix timestamp)")
cv.add_argument("--priority", type=int, default=0, help="Booking priority (0=normal)")
cv.set_defaults(func=_booking_create)

# cancel booking
dv = bv.add_parser("cancel", help="Cancel a booking")
dv.add_argument("id", help="Booking id to cancel")
dv.set_defaults(func=_booking_cancel)


def _path(args) -> str:
    return f"/api/gpu/placement/{args.kind}/{quote(args.id, safe='/')}"


def _list(args, client):
    return client.get("/api/gpu/placement", params={"kind": args.kind} if args.kind else None)


def _get(args, client):
    return client.get(_path(args))


def _clear(args, client):
    return client.delete(_path(args))


def _set(args, client):
    gpus = "any" if args.gpus.strip() == "any" else [g.strip() for g in args.gpus.split(",") if g.strip()]
    body = {"gpus": gpus, "ram_limit_mib": args.ram_limit_mib}
    if args.vram_budget_mib is not None:  # left out keeps the stored budget; `clear` lifts everything
        body["vram_budget_mib"] = args.vram_budget_mib
    return client.put(_path(args), json=body)


def _subjects(args, client):
    return client.get("/api/gpu/subjects", params={"kind": args.kind} if args.kind else None)


def _restart(args, client):
    kind = "engine"  # only engines restart; the route answers 409 for the other kinds
    return client.post(f"/api/gpu/subjects/{kind}/{quote(args.id, safe='/')}/restart")


# ── booking handlers ───────────────────────────────────────────────────
async def _bookings_list(args, client):
    """List bookings, optionally filtered by owner."""
    qs = client._state.get("gpu_queue_store")
    if qs is None:
        return {"error": "queue store not available"}
    owner = args.owner
    bookings = await qs.list_bookings(user_id=owner)
    return {"bookings": bookings}


async def _booking_create(args, client):
    """Create a new GPU resource booking."""
    from datetime import datetime
    start = datetime.fromisoformat(args.start.replace("Z", "+00:00")).timestamp() if "T" in args.start else float(args.start)
    end = datetime.fromisoformat(args.end.replace("Z", "+00:00")).timestamp() if "T" in args.end else float(args.end)
    body = {
        "title": args.title,
        "start": start,
        "end": end,
        "priority": args.priority,
        "owner": client._state.get("user", {}).get("id", ""),
    }
    return await client.post("/api/gpu/bookings", json=body)


async def _booking_cancel(args, client):
    """Cancel a booking."""
    return await client.delete(f"/api/gpu/bookings/{args.id}")


def _path(args) -> str:
