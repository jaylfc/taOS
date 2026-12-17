"""GPU queue API for every face (taOStask, taosctl, agents): jobs, bump, cards, stream, settings.

All 404 unless TAOS_GPU_QUEUE=on, 503 when on but no engines are configured
(same gate as routes/gpu_queue.py). A person sees and moves their own jobs; an
admin sees and moves everyone's. Band 0 is only for the job's own person in a
live session. Every change writes a queue event.
"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel

from tinyagentos.auth_context import CurrentUser, current_user, require_admin, require_owner_or_admin
from tinyagentos.gpu_broker import queue_config
from tinyagentos.gpu_broker.api_views import devices_view, job_view
from tinyagentos.gpu_broker.bands import BANDS, LIVE, is_live_person, stored_band
from tinyagentos.gpu_broker.queue_view import config, placed
from tinyagentos.gpu_broker.stream import frames
from tinyagentos.routes.gpu_queue import _broker

router = APIRouter()
_STATES = ("queued", "blocked", "starting", "unloading", "running", "freeing", "reloading", "done", "failed",
           "cancelled")


class BumpBody(BaseModel):
    band: int | None = None
    priority: int | None = None


async def _views(broker, jobs: list[dict], viewer: str) -> list[dict]:
    where = {j["id"]: p for j, p in await placed(broker)}
    return [job_view(j, viewer=viewer, placed=where.get(j["id"])) for j in jobs]


async def _own_job(broker, job_id: str, user: CurrentUser) -> dict:
    job = await broker.store.get_job(job_id)
    if job is None:
        raise HTTPException(404, "no such job")
    require_owner_or_admin(user, job["user_id"] or "")
    return job


@router.get("/api/gpu/jobs")
async def list_jobs(request: Request, state: str | None = None, limit: int = 50, include_history: bool = True,
                    user: CurrentUser = Depends(current_user)):
    """Jobs the broker runs. ``state`` is a comma list of statuses; history (finished jobs) is on by default."""
    broker = await _broker(request)
    states = [s.strip() for s in (state or "").split(",") if s.strip()]
    if any(s not in _STATES for s in states):
        raise HTTPException(400, f"state must be among {list(_STATES)}")
    if not states and not include_history:
        states = [s for s in _STATES if s not in ("done", "failed", "cancelled")]
    jobs = await broker.store.list_jobs(max(1, min(limit, 500)), user_id=None if user.is_admin else user.user_id,
                                        states=states or None)
    return {"jobs": await _views(broker, jobs, user.user_id)}


@router.get("/api/gpu/jobs/{job_id}")
async def get_job(request: Request, job_id: str, user: CurrentUser = Depends(current_user)):
    broker = await _broker(request)
    job = await _own_job(broker, job_id, user)
    view = (await _views(broker, [job], user.user_id))[0]
    return {**view, "events": await broker.store.events(job_id)}


def _timings_csv(timings: dict) -> str:
    """One row per phase; empty ms when a phase never ran (still queued or failed before it)."""
    rows = ["phase,ms"]
    for key in ("wait_queue_ms", "wait_engine_held_ms", "load_ms", "ready_ms", "run_ms", "free_ms"):
        value = timings.get(key)
        rows.append(f"{key},{'' if value is None else round(value, 3)}")
    for name, value in (timings.get("unload_ms") or {}).items():
        rows.append(f"unload_ms:{name},{'' if value is None else round(value, 3)}")
    for name, value in (timings.get("reload_ms") or {}).items():
        rows.append(f"reload_ms:{name},{'' if value is None else round(value, 3)}")
    return "\n".join(rows) + "\n"


@router.get("/api/gpu/jobs/{job_id}/timings")
async def job_timings(request: Request, job_id: str, format: str | None = None,
                      user: CurrentUser = Depends(current_user)):
    """Per-phase timing for a job: queue wait, unload, load, warm-up, run, free, reload.

    ``?format=csv`` (or ``Accept: text/csv``) returns a CSV export a bench can
    subtract queue and swap time from.
    """
    broker = await _broker(request)
    job = await _own_job(broker, job_id, user)
    timings = await broker.store.get_timings(job_id)
    if timings is None:
        timings = {}
    want_csv = format == "csv" or "text/csv" in (request.headers.get("accept") or "")
    if want_csv:
        return PlainTextResponse(_timings_csv(timings), media_type="text/csv",
                                 headers={"Content-Disposition": f'attachment; filename="{job_id}-timings.csv"'})
    return {"job_id": job_id, "timings": timings}


@router.get("/api/metrics")
async def metrics(request: Request):
    """Prometheus text exposition: per-engine load_ms, unload_ms, wait_ms histograms and counters."""
    broker = await _broker(request)
    return PlainTextResponse(broker.prometheus_text(),
                             media_type="text/plain; version=0.0.4; charset=utf-8")


@router.delete("/api/gpu/jobs/{job_id}")
async def cancel_job(request: Request, job_id: str, user: CurrentUser = Depends(current_user)):
    """Cancel a queued or blocked job (its owner or an admin)."""
    broker = await _broker(request)
    job = await _own_job(broker, job_id, user)
    if not await broker.cancel_job(job_id):
        raise HTTPException(409, f"job is {job['status']} and can no longer be cancelled")
    return (await _views(broker, [await broker.store.get_job(job_id)], user.user_id))[0]


@router.post("/api/gpu/jobs/{job_id}/bump")
async def bump_job(request: Request, job_id: str, body: BumpBody, user: CurrentUser = Depends(current_user)):
    """Move a waiting job: a new band and/or priority (lower runs first). Own jobs, or any as admin."""
    broker = await _broker(request)
    if body.band is None and body.priority is None:
        raise HTTPException(400, "give band and/or priority")
    if body.band is not None and body.band not in BANDS:
        raise HTTPException(400, f"band must be one of {list(BANDS)}")
    job = await _own_job(broker, job_id, user)
    if body.band == LIVE and not is_live_person(
            user_id=user.user_id, via=getattr(request.state, "via", None),
            agent_name=getattr(request.state, "agent_name", None), owner=job["user_id"]):
        raise HTTPException(403, "band 0 is only for the person waiting on their own task in a live session")
    if not await broker.store.set_order(job_id, band=body.band, priority=body.priority):
        raise HTTPException(409, f"job is {job['status']} and can no longer be moved")
    detail = {"by": user.user_id, "as": "owner" if job["user_id"] == user.user_id else "admin"}
    if body.band is not None:
        detail["band"] = {"from": stored_band(job), "to": body.band}
    if body.priority is not None:
        detail["priority"] = {"from": int(job["priority"] or 0), "to": body.priority}
    await broker._event(job_id, "bumped", detail)
    broker.notify_placement_changed()
    broker.hub.publish("reordered")
    return (await _views(broker, [await broker.store.get_job(job_id)], user.user_id))[0]


@router.get("/api/gpu/devices")
async def devices(request: Request, user: CurrentUser = Depends(current_user)):
    return await devices_view(await _broker(request))


@router.get("/api/gpu/stream")
async def stream(request: Request, user: CurrentUser = Depends(current_user)):
    broker = await _broker(request)  # 404/503 before the stream starts: the app falls back on 404
    return StreamingResponse(frames(request, broker, user), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/api/gpu/queue/config")
async def get_config(request: Request, user: CurrentUser = Depends(current_user)):
    broker = await _broker(request)
    return queue_config.view(broker, await config(broker))


@router.put("/api/gpu/queue/config", dependencies=[Depends(require_admin)])
async def put_config(request: Request, body: dict):
    broker = await _broker(request)
    try:
        changes = queue_config.validate(broker, body)
    except queue_config.ConfigRejected as exc:
        raise HTTPException(400, str(exc)) from exc
    cfg = await config(broker)
    changes = {k: v for k, v in changes.items() if getattr(cfg, k) != v}
    if not changes:  # nothing changed: nothing stored, no event
        return queue_config.view(broker, cfg)
    before = {k: getattr(cfg, k) for k in changes}
    for key, value in changes.items():
        setattr(cfg, key, value)
    await broker.store.set_config(changes)
    queue_config.apply(broker, cfg)
    await broker._event("", "config_changed", {"from": before, "to": changes,
                                               "by": getattr(request.state, "user_id", None), "at": time.time()})
    broker.notify_placement_changed()  # aging and limits apply to waiting jobs at once
    return queue_config.view(broker, cfg)
