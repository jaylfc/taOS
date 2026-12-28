"""JSON shapes the taOStask app (and taosctl, and agents) read: jobs and cards.

Field names follow what the app parses (native/apps/taostask/src/tasklogic.cpp):
jobs carry ``status`` (not ``state``), ``band``/``aged``/``priority``/``position``,
``device``, ``engine``, ``model``, ``requester`` {kind,id,name}, ``mine`` and
epoch-second timings; cards carry ``resident`` and ``holder_job_id``. Broker
step statuses the app does not draw are mapped onto the ones it does.
"""
from __future__ import annotations

import asyncio

from tinyagentos.gpu_broker.bands import Placed, stored_band
from tinyagentos.gpu_broker.engine_kinds import runs_renders

# broker step -> the status the app draws (it knows queued/blocked/starting/running/done/failed/cancelled)
_STATUS = {"unloading": "starting", "freeing": "running", "reloading": "running"}


def _requester(job: dict) -> dict:
    if job.get("agent"):
        return {"kind": "agent", "id": job["agent"], "name": job["agent"]}
    if job.get("user_id"):
        return {"kind": "person", "id": job["user_id"], "name": job["user_id"]}
    return {"kind": "system", "id": "", "name": ""}


def job_view(job: dict, *, viewer: str | None, placed: Placed | None = None) -> dict:
    kind = job.get("kind") or "image"
    prompt = job.get("prompt") or ""
    if kind == "render":
        s = job.get("settings") or {}
        prompt = f"Render, frames {s.get('first')} to {s.get('last')}"
    title = prompt.strip().splitlines()[0] if prompt.strip() else ""
    band = placed.band if placed else stored_band(job)
    return {
        "id": job["id"], "kind": kind, "status": _STATUS.get(job["status"], job["status"]),
        "step": job["status"], "title": title[:80], "prompt": prompt, "size": job.get("size"),
        "band": band, "base_band": stored_band(job), "aged": bool(placed and placed.aged),
        "priority": int(job.get("priority") or 0),
        "position": placed.position if placed else None,
        "device": job.get("device") or (placed.lane if placed and placed.lane else None),
        "engine": job.get("engine"), "model": job.get("model"), "app": job.get("app"),
        "requester": _requester(job), "mine": bool(viewer) and job.get("user_id") == viewer,
        "chat_ref": job.get("chat_ref"), "error": job.get("error"),
        "created_at": job["created_at"], "started_at": job.get("started_at"),
        "finished_at": job.get("finished_at"), "updated_at": job.get("updated_at"),
    }


def _resident(broker, dev) -> list[dict]:
    """Engines that live on this card, with the state the broker caused ("unknown" if it never touched one)."""
    out = []
    for name, a in broker.adapters.items():
        spec = a.spec
        on_card = spec.gpu in (dev.uuid, str(dev.index))
        state, job = broker.ledger.engines.get(name, (None, None))
        # started per job: resident only while it runs
        managed = getattr(a, "ctl", None) is not None or runs_renders(spec.kind)
        if not on_card or (managed and state is None):
            continue
        row = {"engine": name, "label": spec.display_label, "model": None, "vram_mb": None,
               "state": state or "unknown", "exclusive": spec.exclusive}
        if state == "held":
            row["held_by"] = job
        out.append(row)
    return out


async def devices_view(broker) -> dict:
    """Every card the probe sees, with the broker's ledger. No reading is unknown, never zero cards."""
    try:
        devs = await asyncio.to_thread(broker._probe)
    except Exception:  # noqa: BLE001 - an unreadable probe is reported as unavailable, not as no cards
        devs = None
    rows = []
    for d in devs or []:
        rows.append({
            "uuid": d.uuid, "index": d.index, "name": d.name, "total_mb": d.total_mb, "used_mb": d.used_mb,
            "free_mb": d.free_mb, "memory_known": True, "connected": True,
            "reserved_mb": broker.ledger.reserved.get(d.uuid, 0),
            "holder_job_id": broker.ledger.holder.get(d.uuid),
            "resident": _resident(broker, d),
        })
    return {"devices": rows, "probe_available": devs is not None}
