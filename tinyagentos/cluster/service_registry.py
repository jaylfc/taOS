"""Merge worker-advertised services into the cluster service store."""
from __future__ import annotations

import asyncio
import logging
import re

from tinyagentos.cluster.link_frames import worker_url
from tinyagentos.cluster.service_store import ClusterServiceStore, MAX_LABEL_LEN

logger = logging.getLogger(__name__)

_SVC_ID_RE = re.compile(r"^svc-[a-z0-9-]{1,60}$")
MAX_SERVICES_PER_HEARTBEAT = 64
MAX_KIND_LEN = 40
MAX_LIST_ITEMS = 16
MAX_ITEM_LEN = 80


def _valid_utf8(s: str) -> bool:
    try:
        s.encode("utf-8")
        return True
    except UnicodeEncodeError:
        return False


def _validate_str_list(val, *, field: str) -> list[str] | None:
    if val is None:
        return []
    if not isinstance(val, list) or len(val) > MAX_LIST_ITEMS:
        return None
    out: list[str] = []
    for item in val:
        if not isinstance(item, str) or len(item) > MAX_ITEM_LEN or not _valid_utf8(item):
            return None
        out.append(item)
    return out


def _normalize_service_entry(svc, *, worker: str, host_id: str | None) -> dict | None:
    if not isinstance(svc, dict):
        logger.warning("worker %s advertised non-object service entry; skipping", worker)
        return None
    sid = svc.get("id")
    if not isinstance(sid, str) or not _SVC_ID_RE.fullmatch(sid):
        logger.warning("worker %s advertised invalid service id %r; skipping", worker, sid)
        return None
    raw_label = svc.get("label")
    label = sid if raw_label is None else raw_label
    if not isinstance(label, str) or len(label) > MAX_LABEL_LEN or not _valid_utf8(label):
        logger.warning("worker %s service %s has invalid label; skipping", worker, sid)
        return None
    raw_kind = svc.get("kind")
    kind = "unknown" if raw_kind is None else raw_kind
    if not isinstance(kind, str) or not kind or len(kind) > MAX_KIND_LEN or not _valid_utf8(kind):
        logger.warning("worker %s service %s has invalid kind; skipping", worker, sid)
        return None
    caps = _validate_str_list(svc.get("capabilities"), field="capabilities")
    if caps is None:
        logger.warning("worker %s service %s has invalid capabilities; skipping", worker, sid)
        return None
    cards = _validate_str_list(svc.get("cards"), field="cards")
    if cards is None:
        logger.warning("worker %s service %s has invalid cards; skipping", worker, sid)
        return None
    return {
        "id": sid,
        "host": worker,
        "host_id": host_id,
        "worker_label": label or sid,
        "label": label or sid,
        "kind": kind,
        "capabilities": caps,
        "cards": cards,
        "control": bool(svc.get("control")),
        "url": worker_url(worker, sid),
        "status": "online",
        "missing_heartbeats": 0,
    }


def _record_unchanged(existing: dict | None, incoming: dict) -> bool:
    if existing is None:
        return False
    return (
        existing.get("host") == incoming.get("host")
        and existing.get("host_id") == incoming.get("host_id")
        and existing.get("worker_label") == incoming.get("worker_label")
        and existing.get("kind") == incoming.get("kind")
        and existing.get("capabilities") == incoming.get("capabilities")
        and existing.get("cards") == incoming.get("cards")
        and bool(existing.get("control")) == bool(incoming.get("control"))
        and existing.get("url") == incoming.get("url")
        and existing.get("status") == incoming.get("status")
        and int(existing.get("missing_heartbeats", 0)) == int(incoming.get("missing_heartbeats", 0))
    )


async def merge_worker_services(
    store: ClusterServiceStore,
    *,
    worker: str,
    services: list[dict] | None,
    now: float | None = None,
    host_id: str | None = None,
) -> dict:
    if services is None:
        return {"accepted": 0, "seen": 0}
    if not isinstance(services, list):
        logger.warning("worker %s sent non-list services field; ignoring", worker)
        return {"accepted": 0, "seen": 0}
    if len(services) > MAX_SERVICES_PER_HEARTBEAT:
        logger.warning(
            "worker %s sent %d services (max %d); truncating",
            worker, len(services), MAX_SERVICES_PER_HEARTBEAT,
        )
        services = services[:MAX_SERVICES_PER_HEARTBEAT]

    all_rows = await store.list()
    by_id = {r["id"]: r for r in all_rows}
    existing = {r["id"]: r for r in all_rows if r["host"] == worker}
    seen: set[str] = set()
    accepted = 0
    for svc in services:
        rec = _normalize_service_entry(svc, worker=worker, host_id=host_id)
        if rec is None:
            continue
        sid = rec["id"]
        owner = by_id.get(sid)
        if owner is not None and owner["host"] != worker:
            logger.warning(
                "worker %s attempted to overwrite service %s owned by %s; refusing",
                worker, sid, owner["host"],
            )
            continue
        seen.add(sid)
        if not _record_unchanged(owner, rec):
            await store.upsert(rec, now=now)
        accepted += 1

    # Missing services: mark offline after 3 missed heartbeats; skip write if already offline.
    for sid, rec in existing.items():
        if sid in seen:
            continue
        cur_missing = int(rec.get("missing_heartbeats", 0))
        if rec.get("status") == "offline" and cur_missing >= 3:
            continue
        missing = cur_missing + 1
        rec2 = dict(rec)
        rec2["missing_heartbeats"] = missing
        if missing >= 3:
            rec2["status"] = "offline"
        await store.upsert(rec2, now=now)
    return {"accepted": accepted, "seen": len(seen)}


async def mark_worker_offline(store: ClusterServiceStore, *, worker: str) -> None:
    await store.mark_host_offline(worker)


async def handle_worker_offline(app, worker: str) -> None:
    """Mark all services on ``worker`` offline and reconcile broker adapters."""
    store = getattr(getattr(app, "state", None), "cluster_service_store", None)
    if store is None:
        return
    await mark_worker_offline(store, worker=worker)
    from tinyagentos.gpu_broker.service import reconcile_worker_service_adapters
    records = await store.list()
    await reconcile_worker_service_adapters(app, records)


async def handle_heartbeat_services(app, worker: str, status: str | None, services: list[dict] | None) -> None:
    """Process the ``services`` list (or offline status) from a worker heartbeat."""
    store = getattr(getattr(app, "state", None), "cluster_service_store", None)
    if store is None:
        return
    try:
        if status == "offline":
            await mark_worker_offline(store, worker=worker)
        elif services is not None:
            await merge_worker_services(store, worker=worker, services=services)
        if status == "offline" or services is not None:
            from tinyagentos.gpu_broker.service import reconcile_worker_service_adapters
            records = await store.list()
            await reconcile_worker_service_adapters(app, records)
    except Exception:
        logger.exception("cluster service reconcile failed for %s", worker)


def bind_offline_hook(app, cluster_manager) -> None:
    """Wire ClusterManager offline transitions to mark_worker_offline + broker reconcile."""
    tasks: set[asyncio.Task] = set()
    cluster_manager._offline_tasks = tasks

    def _done(t: asyncio.Task) -> None:
        tasks.discard(t)
        if not t.cancelled():
            exc = t.exception()
            if exc is not None:
                logger.error("cluster service offline hook failed", exc_info=exc)

    def _on_offline(worker_name: str) -> None:
        try:
            loop = asyncio.get_running_loop()
            t = loop.create_task(handle_worker_offline(app, worker_name))
            tasks.add(t)
            t.add_done_callback(_done)
        except RuntimeError:
            logger.debug("no running event loop to mark %s services offline", worker_name)

    cluster_manager._offline_hook = _on_offline


def init_cluster_services(app, data_dir) -> ClusterServiceStore:
    """Create ClusterServiceStore, attach to app.state, and bind offline hook."""
    store = ClusterServiceStore(data_dir / "cluster_services.db")
    app.state.cluster_service_store = store
    mgr = getattr(app.state, "cluster_manager", None)
    if mgr is not None:
        bind_offline_hook(app, mgr)
    return store
