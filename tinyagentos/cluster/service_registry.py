"""Merge worker-advertised services into the cluster service store."""
from __future__ import annotations

import logging
from tinyagentos.cluster.link_frames import worker_url
from tinyagentos.cluster.service_store import ClusterServiceStore

logger = logging.getLogger(__name__)


async def merge_worker_services(store: ClusterServiceStore, *, worker: str, services: list[dict],
                                now: float | None = None, host_id: str | None = None) -> dict:
    existing = {r["id"]: r for r in await store.list() if r["host"] == worker}
    seen: set[str] = set()
    accepted = 0
    for svc in services or []:
        sid = svc.get("id")
        if not isinstance(sid, str) or not sid.startswith("svc-"):
            continue
        owner = await store.get(sid)
        if owner and owner["host"] != worker:
            logger.warning("worker %s attempted to overwrite service %s owned by %s; refusing", worker, sid, owner["host"])
            continue
        seen.add(sid)
        rec = {
            "id": sid,
            "host": worker,
            "host_id": host_id,
            "label": str(svc.get("label") or sid),
            "kind": str(svc.get("kind") or "unknown"),
            "capabilities": list(svc.get("capabilities") or []),
            "cards": list(svc.get("cards") or []),
            "control": bool(svc.get("control")),
            "url": worker_url(worker, sid),
            "status": "online",
            "missing_heartbeats": 0,
        }
        await store.upsert(rec, now=now)
        accepted += 1
    # missing services
    for sid, rec in existing.items():
        if sid in seen:
            continue
        missing = int(rec.get("missing_heartbeats", 0)) + 1
        rec2 = dict(rec)
        rec2["missing_heartbeats"] = missing
        if missing >= 3:
            rec2["status"] = "offline"
        await store.upsert(rec2, now=now)
    return {"accepted": accepted, "seen": len(seen)}


async def mark_worker_offline(store: ClusterServiceStore, *, worker: str) -> None:
    await store.mark_host_offline(worker)
