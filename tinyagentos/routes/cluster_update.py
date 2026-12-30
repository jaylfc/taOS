"""One update for the whole cluster (tinyagentos/cluster_update).

Reading is open to every signed-in caller and to agents. Starting, trying again,
leaving a device out and stopping belong to the owner or an admin: an agent asks
the owner in Decisions, it never decides here. The older "update all workers"
routes live here too and answer from the same plan.
"""
from __future__ import annotations

import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from tinyagentos.agent_token_auth import check_agent_identity
from tinyagentos.auth_context import is_agent_caller, require_admin
from tinyagentos.build_info import build_date
from tinyagentos.cluster_update import legacy, planner
from tinyagentos.cluster_update.service import Refused
from tinyagentos.cluster_update.store import ACTIVE
from tinyagentos.cluster_update.view import shown
from tinyagentos.routes.auth import _require_admin

logger = logging.getLogger(__name__)
router = APIRouter()

_LOOK_AGAIN_AFTER = 60.0


def _decides(request: Request) -> None:
    if is_agent_caller(request):
        raise HTTPException(403, "Agents may read the update but not decide about it. Ask the owner in Decisions.")
    require_admin(request)


def _refused(exc: Refused) -> JSONResponse:
    status = 404 if exc.code == "unknown_device" else 502 if exc.code == "version_unreachable" else 409
    return JSONResponse({"error": str(exc), "code": exc.code}, status_code=status)


def _who(request: Request) -> str:
    user = request.app.state.auth.get_user_by_id(getattr(request.state, "user_id", None) or "")
    return (user or {}).get("username") or "this computer"


class StartBody(BaseModel):
    accept_old_workers_not_served: bool = False


class DeviceBody(BaseModel):
    device: str | None = None


@router.get("/api/updates/plan")
async def read_plan(request: Request):
    """The plan that is going or ended last, and what a new one would do."""
    if getattr(request.state, "via", None) == "registry_jwt_candidate":
        await check_agent_identity(request)   # the middleware only let it through to be checked
    updates = request.app.state.cluster_updates
    plan = await updates.store.latest()
    going = plan is not None and plan["status"] in ACTIVE
    return {"plan": await _shown(updates, plan), "active": going, "preview": None if going else await _preview(updates)}


async def _preview(updates) -> dict:
    """Asks the remote at most once a minute, whoever looks. A look that failed is not kept."""
    kept = getattr(updates, "kept_preview", None)
    if kept is None or time.monotonic() - kept[0] > _LOOK_AGAIN_AFTER:
        try:
            found = await planner.preview(updates)
        except Refused as exc:
            return {"error": str(exc), "code": exc.code}
        kept = updates.kept_preview = (time.monotonic(), found)
    return kept[1]


async def _shown(updates, plan: dict | None) -> dict | None:
    body = shown(plan)
    if body is None:
        return None
    body["target"]["date"] = await build_date(updates.project_dir, body["target"]["commit"])
    for device in body["devices"]:
        device["running_date"] = await build_date(updates.project_dir, device.get("running"))
    return body


@router.post("/api/updates/plan", dependencies=[Depends(_decides)])
async def start_plan(request: Request, body: StartBody | None = None):
    accept = body is not None and body.accept_old_workers_not_served
    try:
        plan, made = await request.app.state.cluster_updates.begin(
            "cluster", _who(request), accept_old_workers=accept)
    except Refused as exc:
        return _refused(exc)
    return JSONResponse({"plan": await _shown(request.app.state.cluster_updates, plan), "created": made}, status_code=202)


@router.post("/api/updates/plan/retry", dependencies=[Depends(_decides)])
async def retry(request: Request, body: DeviceBody | None = None):
    try:
        return {"plan": await _shown(request.app.state.cluster_updates, await request.app.state.cluster_updates.retry(body.device if body else None))}
    except Refused as exc:
        return _refused(exc)


@router.post("/api/updates/plan/leave-out", dependencies=[Depends(_decides)])
async def leave_out(request: Request, body: DeviceBody):
    if not body.device:
        return JSONResponse({"error": "Say which device to leave out.", "code": "device_missing"}, status_code=422)
    try:
        return {"plan": await _shown(request.app.state.cluster_updates, await request.app.state.cluster_updates.leave_out(body.device))}
    except Refused as exc:
        return _refused(exc)


@router.post("/api/updates/plan/stop", dependencies=[Depends(_decides)])
async def stop(request: Request):
    try:
        return {"plan": await _shown(request.app.state.cluster_updates, await request.app.state.cluster_updates.stop())}
    except Refused as exc:
        return _refused(exc)


# -- "update all workers" as it was before the plan ---------------------------

@router.post("/api/cluster/workers/update-all")
async def update_all_workers(request: Request):
    """A plan with the workers only, brought to the version this controller runs.

    Answers 202 with a ``job_id`` at once; poll the job below. One worker at a
    time; after a failure no further worker is touched. Pressed again while it
    goes, it gives back the same job; 409 when another update is going.
    """
    ok, err = _require_admin(request)
    if not ok:
        return err
    updates = request.app.state.cluster_updates
    workers = [w for w in updates.cluster.get_workers() if getattr(w, "kind", "worker") != "device"]
    targets = [w for w in workers if w.name != "local" and w.status == "online"]
    skipped = [w.name for w in workers if w.name == "local" or w.status not in ("online", "draining")]
    going = None
    if not targets and any(w.name in updates.cluster.update_holds for w in workers):
        going = await updates.store.active()   # the only one there is, is being updated right now
    if not targets and going is None:
        return JSONResponse({"updated": [], "failed": [], "skipped": skipped, "total_targets": 0,
                             "message": "No online remote workers to update"}, status_code=202)
    try:
        plan, made = (going, False) if going else await updates.begin(
            "workers", _who(request), detail={"skipped": skipped}, only={w.name for w in targets})
    except Refused as exc:
        return _refused(exc)
    # Another update may be going already. It is this job only when it is one of the
    # workers alone, brings them to the version that runs here now, and has every one
    # of them that was asked for.
    if not made and (plan["scope"] != "workers" or plan["target"] != updates.running
                     or not {w.name for w in targets} <= {s["name"] for s in plan["steps"]}):
        return JSONResponse({"error": "Another update is already going. Look at it in Settings, Software update.",
                             "code": "other_update_going"}, status_code=409)
    return JSONResponse({"job_id": plan["id"], "status": "running"}, status_code=202)


@router.get("/api/cluster/workers/update-all/{job_id}")
async def get_update_all_job_status(request: Request, job_id: str):
    """How far an update started by the route above is."""
    plan = await request.app.state.cluster_updates.store.get(job_id)
    if plan is None:
        return JSONResponse({"error": f"Job '{job_id}' not found"}, status_code=404)
    return legacy.job_of(plan)
