"""GPU queue job record: a complete, structured, API-readable job.

Containerized and remote requesters (for example an agent in a container) cannot
read host filesystem paths, so a job's result is exposed over HTTP as a download
URL instead of a bare result_path. All paths 404 unless TAOS_GPU_QUEUE=on, 503
when on but no engines are configured (same gate as routes/gpu_queue.py).
"""
from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from tinyagentos.auth_context import CurrentUser, current_user, require_owner_or_admin
from tinyagentos.routes.gpu_queue import _broker

router = APIRouter()

# The hold timeline stages a job passes through, in order. A stage is present
# only when the broker recorded its event with that name; the three stages the
# lease driver used to own (idle_wait, zero_proc_verified, smoke_verified) are
# never written by the broker and stay absent. The card names are the states
# gpu_queue_events actually holds (see _timeline).
_TIMELINE_STAGES = ("queued", "unloading", "vram_free", "starting", "running", "freeing",
                   "reloading", "reloaded", "done", "failed", "cancelled", "posted")


def _timeline(events: list[dict]) -> dict[str, float]:
    """First event timestamp per stage name, as the job's hold timeline (stage -> epoch)."""
    timeline = {}
    for event in events:
        stage = event.get("state")
        if stage in _TIMELINE_STAGES and isinstance(event.get("ts"), (int, float)) and stage not in timeline:
            timeline[stage] = event["ts"]
    return timeline


def _stage_seconds(timeline: dict) -> dict:
    """Per-stage duration: each stage's span until the next recorded stage."""
    seconds = {}
    items = sorted(
        ((stage, ts) for stage, ts in (timeline or {}).items()
         if isinstance(ts, (int, float))),
        key=lambda item: item[1],
    )
    for i, (stage, ts) in enumerate(items):
        nxt = items[i + 1][1] if i + 1 < len(items) else None
        seconds[stage] = None if nxt is None else round(nxt - ts, 3)
    return seconds


def _job_record(job: dict, events: list[dict]) -> dict:
    """Shape one stored job into the API-readable job record."""
    timeline = _timeline(events)
    result_path = job.get("result_path") or ""
    artifacts = []
    if result_path:
        name = Path(result_path).name
        artifacts.append({
            "name": name,
            "url": f"/api/gpu-queue/jobs/{job['id']}/artifacts/{quote(name, safe='')}",
        })
    return {
        "job_id": job["id"],
        "gpu_id": job.get("device"),  # the card the job ran on; there is no separate ledger row
        "lease_id": None,  # no lease is recorded on a job until the single GPU ledger exists
        "engine": job.get("engine"),
        "model": job.get("model"),
        "status": job.get("status"),
        "hold_timeline": timeline,
        "stage_seconds": _stage_seconds(timeline),
        "result_artifacts": artifacts,
    }


@router.get("/api/gpu-queue/jobs/{job_id}")
async def get_gpu_queue_job(request: Request, job_id: str, user: CurrentUser = Depends(current_user)):
    """Return the complete structured record for one GPU queue job (owner or admin)."""
    broker = await _broker(request)
    job = await broker.store.get_job(job_id)
    if job is None:
        raise HTTPException(404, "no such job")
    require_owner_or_admin(user, job["user_id"] or "")
    return _job_record(job, await broker.store.first_event_times(job_id))


@router.get("/api/gpu-queue/jobs/{job_id}/artifacts/{name}")
async def get_gpu_queue_job_artifact(request: Request, job_id: str, name: str,
                                   user: CurrentUser = Depends(current_user)):
    """Serve one result artifact over HTTP so remote requesters never touch host files."""
    broker = await _broker(request)
    job = await broker.store.get_job(job_id)
    if job is None:
        raise HTTPException(404, "no such job")
    require_owner_or_admin(user, job["user_id"] or "")
    result_path = job.get("result_path") or ""
    p = Path(result_path)
    if not result_path or p.name != name or not p.is_file():
        raise HTTPException(404, "no such artifact")
    return FileResponse(p)
