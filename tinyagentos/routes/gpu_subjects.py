"""What the graphics settings can place, and restarting an engine so a change takes effect now.

``GET /api/gpu/subjects`` (any signed-in user): every engine in ``gpu_engines``, every
installed app whose manifest asks for a graphics card and every known model (downloaded
on this controller, run by the GPU queue, or placed), each with its placement, host and
the limits its kind enforces. It never builds the broker or calls an engine, so it
answers with the queue off and with no card. A source that cannot be read is named in
``unknown``, never shown as an empty list. No engine URL or secret name leaves here.

``POST /api/gpu/subjects/engine/{id}/restart`` (admin): through the engine's ctl only
(``gpu_broker/engine_restart.py``). 409 with a plain reason when it cannot happen.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request

from tinyagentos.auth_context import require_admin
from tinyagentos.gpu_broker.engine_restart import RestartFailed, RestartRefused, restart_engine
from tinyagentos.gpu_broker.placement_service import get_placement_store
from tinyagentos.gpu_broker.registry import EngineConfigError, parse_engine_specs, restart_support
from tinyagentos.gpu_broker.service import get_broker, queue_enabled
from tinyagentos.gpu_broker.subjects import NO_RESTART, NPU_FORMATS, SubjectList, app_host, controller_host, uses_gpu
from tinyagentos.gpu_placement import KINDS

logger = logging.getLogger(__name__)
router = APIRouter()
BAD_ENGINES = "the gpu_engines setting in the controller config is malformed; see the controller log"


def _specs(request: Request):
    server = getattr(getattr(request.app.state, "config", None), "server", None) or {}
    try:
        return parse_engine_specs(server), None
    except EngineConfigError as exc:  # the message quotes the entry (URLs, secret names): log it, do not answer it
        logger.warning("gpu_engines is malformed: %s", exc)
        return [], BAD_ENGINES


async def _add_apps(state, subjects: SubjectList, unknown: dict) -> None:
    registry, installed = getattr(state, "registry", None), getattr(state, "installed_apps", None)
    if registry is None:
        unknown["app"] = "the app catalog is not loaded, so apps that use a graphics card cannot be listed"
        return
    ids = [row["app_id"] for row in await installed.list_installed()] if installed is not None else []
    ids += [row.get("id") for row in registry.list_installed() if row.get("id")]
    for app_id in dict.fromkeys(ids):
        manifest = registry.get(app_id)
        if manifest is None or not uses_gpu(manifest):
            continue
        location = await installed.get_runtime_location(app_id) if installed is not None else None
        subjects.add("app", app_id, source="installed", name=manifest.name, host=app_host(location))


def _downloaded(root: Path) -> list[str]:
    from tinyagentos.routes.models import get_downloaded_models

    return [f["filename"] for f in get_downloaded_models(root) if f.get("format") not in NPU_FORMATS]


async def _add_models(state, subjects: SubjectList, unknown: dict) -> None:
    roots = list(dict.fromkeys(Path(p) for p in (getattr(state, "models_dir", None),
                                                 getattr(state, "models_root", None)) if p))
    for root in roots:  # each folder on its own: one unreadable folder never hides another's models
        try:
            names = await asyncio.to_thread(_downloaded, root)
        except Exception:  # noqa: BLE001 - logged and reported as unknown, never as no models
            logger.exception("a model folder is unreadable for the GPU subjects list")
            unknown["model"] = "a model folder on this controller could not be read, so the list may be incomplete"
            continue
        for name in names:
            subjects.add("model", name, source="downloaded", host=controller_host())
    queue = getattr(state, "gpu_queue_store", None)
    if queue is not None:
        for name in await queue.models_seen():
            subjects.add("model", name, source="queue")


@router.get("/api/gpu/subjects")
async def list_subjects(request: Request, kind: str | None = None):
    if kind is not None and kind not in KINDS:
        raise HTTPException(400, f"kind must be one of {list(KINDS)}")
    state = request.app.state
    subjects = SubjectList(await (await get_placement_store(request.app)).list())
    specs, engines_unknown = _specs(request)
    unknown = {"engine": engines_unknown} if engines_unknown else {}
    for spec in specs:
        subjects.add_engine(spec)
    await _add_apps(state, subjects, unknown)
    await _add_models(state, subjects, unknown)
    return subjects.view(unknown, kind)


@router.post("/api/gpu/subjects/{kind}/{subject_id:path}/restart", dependencies=[Depends(require_admin)])
async def restart_subject(request: Request, kind: str, subject_id: str):
    if kind not in KINDS:
        raise HTTPException(400, f"kind must be one of {list(KINDS)}")
    if kind != "engine":
        raise HTTPException(409, f"a {kind} has no restart: {NO_RESTART}")
    specs, bad = _specs(request)
    if bad:
        raise HTTPException(409, bad)
    spec = next((s for s in specs if s.name == subject_id), None)
    if spec is None:
        raise HTTPException(404, f"no engine named {subject_id!r} in gpu_engines")
    supported, why = restart_support(spec)
    if not supported:
        raise HTTPException(409, why)
    if not queue_enabled():
        raise HTTPException(409, "a restart goes through the GPU queue, which is off on this controller")
    try:
        broker = await get_broker(request.app)
    except (RuntimeError, EngineConfigError) as exc:
        raise HTTPException(409, f"the GPU queue cannot start: {exc}") from exc
    if broker is None:
        raise HTTPException(409, "the GPU queue has no image engine configured, so it is not running")
    try:
        return await restart_engine(broker, subject_id)
    except KeyError:
        raise HTTPException(404, f"the GPU queue has no engine named {subject_id!r}") from None
    except RestartRefused as exc:
        raise HTTPException(409, str(exc)) from exc
    except RestartFailed as exc:
        raise HTTPException(502, str(exc)) from exc
