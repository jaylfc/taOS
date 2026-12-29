"""Scheduler observability — live stats and task history for the Activity app."""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from tinyagentos.cluster import identity
from tinyagentos.routes.gpu_jobs import router as _gpu_jobs_router
from tinyagentos.routes.gpu_placement import router as _gpu_placement_router
from tinyagentos.routes.gpu_queue import router as _gpu_queue_router
from tinyagentos.routes.gpu_queue_jobs import router as _gpu_queue_jobs_router
from tinyagentos.routes.gpu_render import router as _gpu_render_router
from tinyagentos.routes.gpu_subjects import router as _gpu_subjects_router

router = APIRouter()
router.include_router(_gpu_queue_router)  # GPU queue API (404 unless TAOS_GPU_QUEUE=on)
router.include_router(_gpu_queue_jobs_router)  # GPU queue job record API (lease_id, hold timeline, artifacts)
router.include_router(_gpu_render_router)  # submit a render job
router.include_router(_gpu_placement_router)  # GPU placement of apps, engines and models
router.include_router(_gpu_jobs_router)  # jobs, bump, cards, stream, settings (taOStask app)
router.include_router(_gpu_subjects_router)  # what the graphics settings can place, engine restart


@router.get("/api/scheduler/stats")
async def scheduler_stats(request: Request):
    """Live scheduler state: resources, concurrency, active tasks, counters."""
    scheduler = getattr(request.app.state, "resource_scheduler", None)
    if scheduler is None:
        return JSONResponse(
            {"error": "resource scheduler not initialised"}, status_code=503
        )
    stats = scheduler.stats()
    here = identity.controller_identity(request.app.state)  # its own processors
    return {**stats, "resources": [{**r, **here} for r in stats.get("resources", [])]}


@router.get("/api/scheduler/tasks")
async def scheduler_tasks(request: Request, limit: int = 100):
    """Recent task history, newest first. Used by the Activity app widget."""
    scheduler = getattr(request.app.state, "resource_scheduler", None)
    if scheduler is None:
        return JSONResponse(
            {"error": "resource scheduler not initialised"}, status_code=503
        )
    limit = max(1, min(500, int(limit)))
    return {"tasks": [r.to_dict() for r in scheduler.history(limit=limit)]}


@router.get("/api/scheduler/backends")
async def scheduler_backends(request: Request):
    """Live backend catalog view — what's loaded where right now.

    This is the backend-driven discovery view that subsystems query for
    "is X available?" questions.
    """
    catalog = getattr(request.app.state, "backend_catalog", None)
    if catalog is None:
        return JSONResponse({"error": "backend catalog not initialised"}, status_code=503)
    return {
        "backends": [b.to_dict() for b in catalog.backends()],
        "models": catalog.all_models(),
    }
