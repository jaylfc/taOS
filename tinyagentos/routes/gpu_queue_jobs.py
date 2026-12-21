"""GPU queue job record: a complete, structured, API-readable job.

Containerized and remote requesters (for example an agent inside
appgroup-dev-apps) cannot read host filesystem paths, so a job's result is
exposed over HTTP as a download URL instead of a bare result_path. All paths
404 unless TAOS_GPU_QUEUE=on, 503 when on but no engines are configured
(same gate as routes/gpu_queue.py).
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from tinyagentos.routes.gpu_queue import _broker

router = APIRouter()

# The hold timeline stages a job passes through, in order. A stage is present
# only when the broker (or a lease driver) recorded its timestamp.
_HOLD_STAGES = ("queued", "idle_wait", "unloaded", "started", "stopped",
                "zero_proc_verified", "reloaded", "smoke_verified", "done")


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


def _job_record(job: dict) -> dict:
    """Shape one stored job into the API-readable job record."""
    try:
        timeline = json.loads(job.get("hold_timeline") or "{}")
    except (ValueError, TypeError):
        timeline = {}
    if not isinstance(timeline, dict):
        timeline = {}
    timeline = {stage: ts for stage, ts in timeline.items()
                if stage in _HOLD_STAGES and isinstance(ts, (int, float))}
    result_path = job.get("result_path") or ""
    artifacts = []
    if result_path:
        name = Path(result_path).name
        artifacts.append({
            "name": name,
            "url": f"/api/gpu-queue/jobs/{job['id']}/artifacts/{name}",
            "path": result_path,
        })
    return {
        "job_id": job["id"],
        "gpu_id": job.get("gpu_id"),
        "lease_id": job.get("lease_id"),
        "engine": job.get("engine"),
        "model": job.get("model"),
        "status": job.get("status"),
        "hold_timeline": timeline,
        "stage_seconds": _stage_seconds(timeline),
        "result_artifacts": artifacts,
    }


@router.get("/api/gpu-queue/jobs/{job_id}")
async def get_gpu_queue_job(request: Request, job_id: str):
    """Return the complete structured record for one GPU queue job."""
    broker = await _broker(request)
    job = await broker.store.get_job(job_id)
    if job is None:
        raise HTTPException(404, "no such job")
    return _job_record(job)


@router.get("/api/gpu-queue/jobs/{job_id}/artifacts/{name}")
async def get_gpu_queue_job_artifact(request: Request, job_id: str, name: str):
    """Serve one result artifact over HTTP so remote requesters never touch host files."""
    broker = await _broker(request)
    job = await broker.store.get_job(job_id)
    if job is None:
        raise HTTPException(404, "no such job")
    result_path = job.get("result_path") or ""
    p = Path(result_path)
    if not result_path or p.name != name or not p.is_file():
        raise HTTPException(404, "no such artifact")
    return FileResponse(p)
