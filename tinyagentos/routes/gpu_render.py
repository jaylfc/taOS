"""Submit a render: a scene file and the frames to make of it.

``POST /api/gpu/render-jobs`` answers 202 with the job id. State, events and
the finished frames come from the ``/api/gpu-queue/jobs`` routes; cancel is
``DELETE /api/gpu/jobs/{id}``. A person uses their session, an agent its own
registry token with the ``gpu_render`` right and sees only its own renders.
404 while TAOS_GPU_QUEUE is off, 503 when no render engine is configured.
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile

from tinyagentos.agent_token_auth import registry_agent_caller
from tinyagentos.auth_context import current_user
from tinyagentos.gpu_broker import render
from tinyagentos.gpu_broker.bands import AGENT, default_band, is_live_person
from tinyagentos.gpu_broker.queue_view import config
from tinyagentos.routes.gpu_queue import _broker

router = APIRouter()
SCOPE = "gpu_render"
FORMATS = ("png", "exr")
# a plain, gzip or zstd compressed .blend
MAGIC = (b"BLENDER", b"\x1f\x8b", b"\x28\xb5\x2f\xfd")
MAX_FRAMES = 100_000
LIMITS = {"width": (1, 16384), "height": (1, 16384), "samples": (1, 65536), "max_run_s": (1, 7 * 86400),
          "memory_mib": (0, 1_000_000)}


@dataclass(frozen=True)
class Caller:
    agent: str | None
    user_id: str
    is_admin: bool

    def may_see(self, job: dict) -> bool:
        if self.agent:
            return job["agent"] == self.agent
        return self.is_admin or job["user_id"] == self.user_id


async def render_caller(request: Request) -> Caller:
    """Who asks: an agent holding the right (403 without it), else the signed-in person (401 without one)."""
    agent = await registry_agent_caller(request, SCOPE)
    if agent:
        registry = getattr(request.app.state, "agent_registry", None)
        record = await registry.get(agent) if registry is not None else None
        return Caller(agent, (record or {}).get("user_id") or "", False)
    user = current_user(request)
    return Caller(None, user.user_id, user.is_admin)


def _check(values: dict) -> None:
    if values["first"] < 0:
        raise HTTPException(400, "first must be 0 or more")
    if not values["first"] <= values["last"] < values["first"] + MAX_FRAMES:
        raise HTTPException(400, f"last must be from first to first + {MAX_FRAMES - 1}")
    if values["format"] not in FORMATS:
        raise HTTPException(400, f"format must be one of {list(FORMATS)}")
    for key, (low, high) in LIMITS.items():
        if values[key] is not None and not low <= values[key] <= high:
            raise HTTPException(400, f"{key} must be from {low} to {high}")


async def _keep_scene(broker, job_id: str, scene: UploadFile, limit: int) -> None:
    path = render.scene_path(broker, job_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    size, head = 0, b""
    try:
        with open(path, "wb") as out:
            while block := await scene.read(1024 * 1024):
                size += len(block)
                if size > limit:
                    raise HTTPException(413, f"the scene is larger than {limit // (1024 * 1024)} MiB")
                head = head or block[:8]
                out.write(block)
        if not head.startswith(MAGIC):
            raise HTTPException(400, "this is not a .blend file")
    except OSError as exc:
        shutil.rmtree(path.parent, ignore_errors=True)
        raise HTTPException(507, f"the scene could not be kept: {exc.strerror}") from exc
    except HTTPException:
        shutil.rmtree(path.parent, ignore_errors=True)  # this request's own folder, nothing else in it
        raise


@router.post("/api/gpu/render-jobs", status_code=202)
async def submit_render_job(
    request: Request, scene: UploadFile = File(...), first: int = Form(...), last: int = Form(...),
    width: int = Form(1920), height: int = Form(1080), samples: int = Form(64), format: str = Form("png"),
    memory_mib: int | None = Form(None), max_run_s: int = Form(3600), app: str | None = Form(None),
):
    caller = await render_caller(request)
    broker = await _broker(request)
    if not render.renderers(broker):
        raise HTTPException(503, "no render engine is configured (a gpu_engines entry of kind blender)")
    settings = {"first": first, "last": last, "width": width, "height": height, "samples": samples,
                "format": format, "memory_mib": memory_mib, "max_run_s": max_run_s}
    _check(settings)
    job_id = render.new_job_id()
    await _keep_scene(broker, job_id, scene, (await config(broker)).render_max_scene_mb * 1024 * 1024)
    if caller.agent:
        band = AGENT
    else:
        band = default_band(agent=None, chat_ref=None, live_person=is_live_person(
            user_id=caller.user_id, via=getattr(request.state, "via", None), agent_name=None, owner=caller.user_id))
    await render.submit(broker, job_id=job_id, settings=settings, agent=caller.agent, user_id=caller.user_id,
                        band=band, app=app)
    return {"job_id": job_id}
