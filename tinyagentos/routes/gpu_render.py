"""Submit a render: a scene file and the frames to make of it.

``POST /api/gpu/render-jobs`` answers 202 with the job id. State, events and
the finished frames come from the ``/api/gpu-queue/jobs`` routes; cancel is
``DELETE /api/gpu/jobs/{id}``. A person uses their session, an agent its own
registry token with the ``gpu_render`` right and sees only its own renders.
404 while TAOS_GPU_QUEUE is off, 503 when no render engine is configured.
"""
from __future__ import annotations

import asyncio
import shutil
from dataclasses import dataclass

from fastapi import APIRouter, HTTPException, Request

from tinyagentos.agent_token_auth import check_agent_scope, registry_agent_caller
from tinyagentos.atomic_io import _fsync_created_ancestors, durable_replace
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
MAX_FRAME_NUMBER = 1_048_574  # the highest frame Blender has
REQUIRED = object()
DEFAULTS = {"first": REQUIRED, "last": REQUIRED, "width": 1920, "height": 1080, "samples": 64,
            "memory_mib": None, "max_run_s": 3600}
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
    via = str(getattr(request.state, "via", ""))
    if via == "agent_token":
        raise HTTPException(403, "render routes require an agent registry token with gpu_render scope")
    if via.startswith("registry_jwt"):
        # the middleware gives the built-in agent its owner's id: it is still an agent, and needs the right
        agent = await check_agent_scope(request, SCOPE)
    else:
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
    if not values["first"] <= values["last"] < values["first"] + MAX_FRAMES or values["last"] > MAX_FRAME_NUMBER:
        raise HTTPException(400, f"last must be from first to first + {MAX_FRAMES - 1}, "
                                 f"and at most {MAX_FRAME_NUMBER}")
    if values["format"] not in FORMATS:
        raise HTTPException(400, f"format must be one of {list(FORMATS)}")
    for key, (low, high) in LIMITS.items():
        if values[key] is not None and not low <= values[key] <= high:
            raise HTTPException(400, f"{key} must be from {low} to {high}")


async def _keep_scene(broker, job_id: str, request: Request, limit: int) -> None:
    """The body, straight into the job's folder, counted as it arrives. Nothing is left of a
    scene that is too large, is not a scene, or did not arrive whole."""
    path = render.scene_path(broker, job_id)
    part = path.with_name(path.name + ".part")
    size, head, kept = 0, b"", False
    try:
        await asyncio.to_thread(_fsync_created_ancestors, path)
        with open(part, "wb") as out:
            async for block in request.stream():  # raises when the line drops
                size += len(block)
                if size > limit:
                    raise _too_large(limit)
                if len(head) < 8:
                    head += block[:8 - len(head)]
                    if head and not any(m.startswith(head) or head.startswith(m) for m in MAGIC):
                        raise HTTPException(400, "this is not a .blend file")
                await asyncio.to_thread(out.write, block)
        if not head.startswith(MAGIC):
            raise HTTPException(400, "this is not a .blend file")
        await asyncio.to_thread(durable_replace, part, path)
        kept = True
    except OSError as exc:
        raise HTTPException(507, f"the scene could not be kept: {exc.strerror}") from exc
    finally:
        if not kept:
            shutil.rmtree(path.parent, ignore_errors=True)  # this request's own folder, nothing else in it


def _too_large(limit: int) -> HTTPException:
    return HTTPException(413, f"the scene is larger than {limit // (1024 * 1024)} MiB")


def _numbers(query) -> dict:
    values = {}
    for key, default in DEFAULTS.items():
        given = query.get(key)
        if given in (None, ""):
            if default is REQUIRED:
                raise HTTPException(400, f"{key} is required")
            values[key] = default
            continue
        try:
            values[key] = int(given)
        except (TypeError, ValueError):
            raise HTTPException(400, f"{key} must be a whole number") from None
    return values


@router.post("/api/gpu/render-jobs", status_code=202)
async def submit_render_job(request: Request):
    """The body is the .blend file itself. Query: ``first``, ``last``; optional ``width``, ``height``,
    ``samples``, ``format`` (png or exr), ``memory_mib``, ``max_run_s``, ``app``.

    Not a multipart form: that would be spooled to /tmp, which on a small controller
    is memory. Nothing of the body is taken before the caller, the settings and
    the declared size are in order.
    """
    caller = await render_caller(request)
    broker = await _broker(request)
    if not render.renderers(broker):
        raise HTTPException(503, "no render engine is configured (a gpu_engines entry of kind blender)")
    query = request.query_params
    settings = {**_numbers(query), "format": query.get("format") or "png"}
    app = (query.get("app") or "")[:100] or None
    _check(settings)
    limit = (await config(broker)).render_max_scene_mb * 1024 * 1024
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise _too_large(limit)
    job_id = render.new_job_id()
    await _keep_scene(broker, job_id, request, limit)
    if caller.agent:
        band = AGENT
    else:
        band = default_band(agent=None, chat_ref=None, live_person=is_live_person(
            user_id=caller.user_id, via=getattr(request.state, "via", None), agent_name=None, owner=caller.user_id))
    try:
        await render.submit(broker, job_id=job_id, settings=settings, agent=caller.agent, user_id=caller.user_id,
                            band=band, app=app)
    except BaseException:
        if await broker.store.get_job(job_id) is None:
            shutil.rmtree(render.job_dir(broker, job_id), ignore_errors=True)
        raise
    return {"job_id": job_id}
