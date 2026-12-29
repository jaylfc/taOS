"""taosctl update -- bring the whole cluster to the newest version.

Wraps /api/updates/plan: the controller first, then each worker, one by one.
"""
from __future__ import annotations

NOUN = "update"


def register(subparsers) -> None:
    p = subparsers.add_parser(NOUN, help="Update the controller and every worker, one by one")
    verbs = p.add_subparsers(dest="verb", required=True, metavar="<verb>")

    every = verbs.add_parser("all", help="Start the update, or show the one that is going (admin)")
    every.add_argument("--accept-old-workers-not-served", action="store_true",
                       help="Go on although workers with the earlier version cannot work meanwhile")
    every.set_defaults(func=_all)

    verbs.add_parser("status", help="Show how far it is, or what a new update would do").set_defaults(func=_status)

    again = verbs.add_parser("retry", help="Try the device again that did not work (admin)")
    again.add_argument("device", nargs="?", help="Device id from `update status` (default: the one that asks)")
    again.set_defaults(func=_retry)

    out = verbs.add_parser("leave-out", help="Go on without one device (admin)")
    out.add_argument("device", help="Device id from `update status`")
    out.set_defaults(func=_leave_out)

    verbs.add_parser("stop", help="Stop here: no further device is updated (admin)").set_defaults(func=_stop)


def _all(args, client):
    return client.post("/api/updates/plan", body={"accept_old_workers_not_served": args.accept_old_workers_not_served})


def _status(args, client):
    return client.get("/api/updates/plan")


def _retry(args, client):
    return client.post("/api/updates/plan/retry", body={"device": args.device})


def _leave_out(args, client):
    return client.post("/api/updates/plan/leave-out", body={"device": args.device})


def _stop(args, client):
    return client.post("/api/updates/plan/stop", body={})
