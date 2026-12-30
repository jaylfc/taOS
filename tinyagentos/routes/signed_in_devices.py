"""Signed-in devices of the controller.

A person sees and removes the devices that are signed in to the controller.
Mounted beside ``approvals_router`` (owner session + CSRF).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from tinyagentos.cluster.identity import node_did_for
from tinyagentos.coding_live.containers import end_worker
from tinyagentos.device_link_policy import require_owner_session

logger = logging.getLogger(__name__)

router = APIRouter(tags=["cluster-sso"])


def _iso(ts) -> str | None:
    if ts is None:
        return None
    try:
        return datetime.fromtimestamp(float(ts), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def _pairing(app):
    pairing = getattr(app.state, "cluster_pairing", None)
    return pairing if getattr(pairing, "_db", None) is not None else None


async def _worker_status(app, node_did: str) -> tuple[bool, bool]:
    """Return (known, is_worker). A failed read is not "not a worker", and a
    computer paired again under the same name is not the one of *node_did*."""
    if not isinstance(node_did, str) or not node_did.startswith("worker:"):
        return True, False
    parts = node_did.split(":")
    if len(parts) != 3:
        return True, False
    name = parts[1]
    store = getattr(app.state, "worker_registry", None)
    if store is None or getattr(store, "_db", None) is None:
        logger.warning("signed-in-devices: worker registry unavailable")
        return False, False
    try:
        if not any(row.get("name") == name for row in await store.load_all()):
            return True, False
        pairing = _pairing(app)
        stored = await pairing.stored_node_did(name) if pairing is not None else None
        return True, stored is None or stored == node_did
    except Exception:  # noqa: BLE001
        logger.exception("signed-in-devices: worker registry lookup failed")
        return False, False


async def _is_worker_node(app, node_did: str) -> bool:
    _known, is_worker = await _worker_status(app, node_did)
    return is_worker


async def _worker_online(app, node_did: str) -> bool:
    if not isinstance(node_did, str) or not node_did.startswith("worker:"):
        return False
    name = node_did.split(":")[1]
    cm = getattr(app.state, "cluster_manager", None)
    if cm is not None:
        worker = cm.get_worker(name)
        if worker is not None:
            return bool(getattr(worker, "status", "") == "online")
    store = getattr(app.state, "worker_registry", None)
    if store is not None and getattr(store, "_db", None) is not None:
        try:
            for row in await store.load_all():
                if row.get("name") == name:
                    return row.get("status") == "online"
        except Exception:  # noqa: BLE001
            logger.exception("signed-in-devices: worker registry lookup failed")
    return False


async def _device_name(app, node_did: str) -> str:
    if node_did.startswith("worker:"):
        parts = node_did.split(":")
        return parts[1] if len(parts) == 3 else node_did
    dl = getattr(app.state, "device_link", None)
    if dl is not None:
        try:
            peer = await dl.get_peer(node_did)
            if peer and peer.get("name"):
                return str(peer["name"])
        except Exception:  # noqa: BLE001
            logger.exception("signed-in-devices: device-link lookup failed")
    return node_did


@router.get("/api/settings/signed-in-devices")
async def list_signed_in_devices(request: Request) -> dict:
    user_id = await require_owner_session(request)
    sso = getattr(request.app.state, "sso", None)
    if sso is None:
        return {"devices": []}

    approved = await sso.list_device_approvals(user_id=user_id)
    links = await sso.list_node_links_for_user(user_id=user_id)
    auth = request.app.state.auth
    active = {s["node_did"] for s in await sso.live_sessions_for_user(user_id=user_id)
              if auth.session_exists(s["token"])}

    # A device whose removal was cut short has only its session left: it stays
    # in the list, so it can be removed again.
    meta: dict[str, dict] = {node_did: {} for node_did in active}
    # The approvals table keeps 128 characters of an id, the others keep all.
    full = {d[:128]: d for d in (*active, *(row["node_did"] for row in links))}
    for row in approved:
        node_did = full.get(row["node_did"], row["node_did"])
        entry = meta.setdefault(node_did, {})
        ts = row.get("approved_ts")
        if ts is not None and (entry.get("approved_ts") is None or ts < entry["approved_ts"]):
            entry["approved_ts"] = ts
    for row in links:
        node_did = row["node_did"]
        entry = meta.setdefault(node_did, {})
        ts = row.get("linked_ts")
        if ts is not None and (entry.get("linked_ts") is None or ts < entry["linked_ts"]):
            entry["linked_ts"] = ts

    devices_raw = []
    for node_did, entry in meta.items():
        approved_ts = entry.get("approved_ts")
        linked_ts = entry.get("linked_ts")
        candidates = [t for t in (approved_ts, linked_ts) if t is not None]
        since = min(candidates) if candidates else None

        last_ts = await sso.latest_issue_ts(node_did=node_did, user_id=user_id)
        worker = await _is_worker_node(request.app, node_did)

        devices_raw.append({
            "_sort": last_ts if last_ts is not None else since,
            "id": node_did,
            "name": await _device_name(request.app, node_did),
            "kind": "worker" if worker else "device",
            "signed_in_since": _iso(since),
            "last_sign_in": _iso(last_ts),
            "active": node_did in active,
            "online": (await _worker_online(request.app, node_did)) if worker else None,
        })

    devices_raw.sort(key=lambda d: (d["_sort"] is None, -(d["_sort"] or 0)))
    devices = [{k: v for k, v in d.items() if k != "_sort"} for d in devices_raw]
    return {"devices": devices}


@router.delete("/api/settings/signed-in-devices/{id:path}")
async def remove_signed_in_device(request: Request, id: str):
    user_id = await require_owner_session(request)
    sso = getattr(request.app.state, "sso", None)
    if sso is None:
        return JSONResponse({"error": "unavailable"}, status_code=503)

    approved = await sso.list_device_approvals(user_id=user_id)
    links = await sso.list_node_links_for_user(user_id=user_id)
    sessions = await sso.live_sessions_for_user(user_id=user_id)
    if id[:128] not in {a["node_did"] for a in approved} and id not in {r["node_did"] for r in (*links, *sessions)}:
        return JSONResponse({"error": "not_found", "detail": "no such signed-in device"}, status_code=404)

    # Approval, link and open requests first, so nothing new can start.
    await sso.forget_device(node_did=id, user_id=user_id)

    from tinyagentos.routes.cluster_sso import _revoke_node_sessions_for_user

    # Then the sessions, twice: the second look ends one that was being issued
    # while the approval was still there.
    await _revoke_node_sessions_for_user(request.app, sso, id, user_id)
    await _revoke_node_sessions_for_user(request.app, sso, id, user_id)

    known, worker = await _worker_status(request.app, id)
    unpaired, key_kept = False, True
    if id.startswith("worker:") and known and not worker:
        try:
            unpaired, key_kept = await _unpair(request.app, sso, id, user_id)
        except Exception:  # noqa: BLE001 - signed out already; a doubt never costs the key
            logger.exception("signed-in-devices: could not tell whether the key may go")

    await sso.record_audit(node_did=id, user_id=user_id, outcome="removed")
    return {"removed": True, "unpaired": unpaired, "still_worker": worker, "key_kept": key_kept}


async def _unpair(app, sso, node_did: str, user_id: str) -> tuple[bool, bool]:
    """Take the pairing key of a device nobody else uses: (unpaired, key_kept)."""
    pairing = _pairing(app)
    if pairing is None or await sso.others_use_node(node_did=node_did, user_id=user_id):
        return False, True
    name = node_did.split(":")[1]
    key = await pairing.get_signing_key(name)
    if key is None:
        return True, False
    if node_did_for(name, key) != node_did:  # paired again since: that key is not ours to take
        return True, True
    caller = app.state.auth.get_user_by_id(user_id) or {}
    if not caller.get("is_admin") and await pairing.paired_by(name) != user_id:
        return False, True
    if not await pairing.revoke_if_key(name, key):
        return False, True
    try:
        await end_worker(app.state, name, forget=True)
    except Exception:  # noqa: BLE001
        logger.exception("signed-in-devices: end_worker failed")
    return True, False
