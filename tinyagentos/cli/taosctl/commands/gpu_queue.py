"""taosctl gpu-queue status <job_id> -- show one GPU job's full structured record.

Reference noun: mirrors the jobs module pattern (NOUN, register(), small handler).
"""
from __future__ import annotations

from urllib.parse import quote

NOUN = "gpu-queue"


def register(subparsers) -> None:
    p = subparsers.add_parser(NOUN, help="GPU queue job record (lease_id, hold timeline, artifacts)")
    verbs = p.add_subparsers(dest="verb", required=True, metavar="<verb>")

    sp = verbs.add_parser("status", help="Show one job's full structured record")
    sp.add_argument("job_id", help="Job id")
    sp.set_defaults(func=_status)


def _status(args, client):
    return client.get(f"/api/gpu-queue/jobs/{quote(args.job_id, safe='')}")
