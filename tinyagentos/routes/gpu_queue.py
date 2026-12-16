"""GPU queue API: async image jobs and the queue/event log. All 404 unless TAOS_GPU_QUEUE=on."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from tinyagentos.auth_context import current_user, require_owner_or_admin
from tinyagentos.gpu_broker.service import get_broker, queue_enabled

router = APIRouter()


class ImageJobBody(BaseModel):
    prompt: str
    size: str = "512x512"
    chat_ref: str | None = None
    agent: str | None = None
    app: str | None = None


async def _broker(request: Request):
    if not queue_enabled():
        raise HTTPException(404, "GPU queue is off")
    broker = await get_broker(request.app)
    if broker is None:
        raise HTTPException(503, "GPU queue is on but gpu_engines / gpu_image_engine are not configured")
    return broker


@router.post("/api/images/jobs", status_code=202)
async def submit_image_job(request: Request, body: ImageJobBody):
    broker = await _broker(request)
    if not body.prompt.strip():
        raise HTTPException(400, "prompt required")
    agent = getattr(request.state, "agent_name", None) or body.agent
    job_id = await broker.submit(prompt=body.prompt, size=body.size, chat_ref=body.chat_ref, agent=agent,
                                 user_id=getattr(request.state, "user_id", None), app=body.app)
    return {"job_id": job_id}


@router.get("/api/images/jobs/{job_id}")
async def get_image_job(request: Request, job_id: str):
    job = await (await _broker(request)).store.get_job(job_id)
    if job is None:
        raise HTTPException(404, "no such job")
    return job


@router.delete("/api/images/jobs/{job_id}")
async def cancel_image_job(request: Request, job_id: str, user=Depends(current_user)):
    """Cancel a queued or blocked job. Its owner or an admin may; a job that already started cannot be."""
    broker = await _broker(request)
    job = await broker.store.get_job(job_id)
    if job is None:
        raise HTTPException(404, "no such job")
    require_owner_or_admin(user, job["user_id"] or "")
    if not await broker.cancel_job(job_id):
        raise HTTPException(409, f"job is {job['status']} and can no longer be cancelled")
    return await broker.store.get_job(job_id)


@router.get("/api/gpu/queue")
async def gpu_queue(request: Request):
    return {"jobs": await (await _broker(request)).store.list_jobs()}


@router.get("/api/gpu/queue/events")
async def gpu_queue_events(request: Request, job_id: str | None = None):
    return {"events": await (await _broker(request)).store.events(job_id)}
