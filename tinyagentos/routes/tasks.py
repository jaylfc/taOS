"""Routes for scheduled routines (admin only).

A stored command is never run in a shell: create and change refuse a command
nobody can run with a plain reason, and the run engine dispatches only
through the action registry (routine_actions.py). Each run keeps a result
(when, how long, ok or failed, the reason); a routine can be run now, once,
also when it is off.
"""
from __future__ import annotations

import time

from croniter import croniter
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from tinyagentos.auth_context import require_admin
from tinyagentos.calendar_times import check_zone
from tinyagentos.scheduler.routine_actions import (
    cannot_run_reason,
    is_dispatchable,
    list_actions,
)
from tinyagentos.scheduler.task_runner import run_task_now
from tinyagentos.scheduler.task_upgrade import next_run_or_none

router = APIRouter(dependencies=[Depends(require_admin)])

_NAME_MAX = 200
_SCHEDULE_MAX = 100
_COMMAND_MAX = 200
_DESC_MAX = 2000


def _bad_schedule(schedule: str) -> JSONResponse:
    return JSONResponse(
        {"error": f"invalid schedule: {schedule!r} is not a valid cron expression"},
        status_code=400,
    )


def _schedule_ok(scheduler, schedule: str) -> bool:
    """A cron expression that also happens some day ("0 0 31 2 *" never does)."""
    return croniter.is_valid(schedule) and next_run_or_none(
        scheduler.next_after, {"schedule": schedule}, time.time()) is not None


def _bad_command(command: str) -> JSONResponse:
    return JSONResponse({"error": cannot_run_reason(command)}, status_code=400)


def _bad_timezone(tzid: str) -> JSONResponse:
    return JSONResponse(
        {"error": f"invalid timezone: {tzid!r} is not a known tzid "
                  "(an IANA name such as Europe/London)"},
        status_code=400,
    )


class TaskCreate(BaseModel):
    name: str
    schedule: str
    command: str
    agent_name: str | None = None
    description: str = ""
    timezone: str = ""


class TaskUpdate(BaseModel):
    name: str | None = None
    schedule: str | None = None
    command: str | None = None
    description: str | None = None
    agent_name: str | None = None
    timezone: str | None = None
    enabled: bool | None = None


class PresetApply(BaseModel):
    agent_name: str
    timezone: str = ""


@router.get("/api/tasks")
async def list_tasks(request: Request, agent: str | None = None):
    scheduler = request.app.state.scheduler
    return await scheduler.list_tasks(agent_name=agent)


@router.get("/api/tasks/actions")
async def get_actions(request: Request):
    """The actions a routine can do: id, plain name, what it does."""
    return list_actions()


@router.post("/api/tasks")
async def create_task(request: Request, body: TaskCreate):
    scheduler = request.app.state.scheduler
    if not body.name or not body.schedule or not body.command:
        return JSONResponse({"error": "name, schedule, and command are required"}, status_code=400)
    if len(body.name) > _NAME_MAX or len(body.schedule) > _SCHEDULE_MAX \
            or len(body.command) > _COMMAND_MAX or len(body.description) > _DESC_MAX:
        return JSONResponse({"error": "a field is too long"}, status_code=400)
    if not _schedule_ok(scheduler, body.schedule):
        return _bad_schedule(body.schedule)
    if not is_dispatchable(body.command):
        return _bad_command(body.command)
    if body.timezone:
        try:
            check_zone(body.timezone)
        except ValueError:
            return _bad_timezone(body.timezone)
    task_id = await scheduler.add_task(
        name=body.name,
        schedule=body.schedule,
        command=body.command,
        agent_name=body.agent_name,
        description=body.description,
        timezone=body.timezone,
    )
    return {"status": "created", "id": task_id}


@router.get("/api/tasks/presets")
async def list_presets(request: Request):
    scheduler = request.app.state.scheduler
    return await scheduler.get_presets()


@router.post("/api/tasks/presets/{preset_id}/apply")
async def apply_preset(request: Request, preset_id: int, body: PresetApply):
    scheduler = request.app.state.scheduler
    if not body.agent_name:
        return JSONResponse({"error": "agent_name is required"}, status_code=400)
    if body.timezone:
        try:
            check_zone(body.timezone)
        except ValueError:
            return _bad_timezone(body.timezone)
    result = await scheduler.apply_preset(preset_id, body.agent_name, body.timezone)
    if not result["preset_found"]:
        return JSONResponse({"error": "Preset not found or has no tasks"}, status_code=404)
    return {
        "status": "applied",
        "tasks_created": result["tasks_created"],
        "skipped": result["skipped"],
        "skipped_cannot_run": result.get("skipped_cannot_run", 0),
        "already_applied": result["already_applied"],
    }


@router.get("/api/tasks/{task_id}")
async def get_task(request: Request, task_id: int):
    scheduler = request.app.state.scheduler
    task = await scheduler.get_task(task_id)
    if task is None:
        return JSONResponse({"error": "Task not found"}, status_code=404)
    return task


@router.put("/api/tasks/{task_id}")
async def update_task(request: Request, task_id: int, body: TaskUpdate):
    scheduler = request.app.state.scheduler
    task = await scheduler.get_task(task_id)
    if task is None:
        return JSONResponse({"error": "Task not found"}, status_code=404)
    changes = body.model_dump(exclude_none=True)
    if "agent_name" in body.model_fields_set:
        changes["agent_name"] = body.agent_name or None  # null: no agent any more
    if not changes:
        return JSONResponse({"error": "No fields to update"}, status_code=400)
    if "schedule" in changes and not _schedule_ok(scheduler, changes["schedule"]):
        return _bad_schedule(changes["schedule"])
    if "command" in changes and not is_dispatchable(changes["command"]):
        return _bad_command(changes["command"])
    if changes.get("timezone"):
        try:
            check_zone(changes["timezone"])
        except ValueError:
            return _bad_timezone(changes["timezone"])
    updated = await scheduler.update_task(task_id, **changes)
    if not updated:
        return JSONResponse({"error": "Task not found"}, status_code=404)
    return {"status": "updated", "id": task_id}


@router.delete("/api/tasks/{task_id}")
async def delete_task(request: Request, task_id: int):
    scheduler = request.app.state.scheduler
    deleted = await scheduler.delete_task(task_id)
    if not deleted:
        return JSONResponse({"error": "Task not found"}, status_code=404)
    return {"status": "deleted", "id": task_id}


@router.post("/api/tasks/{task_id}/toggle")
async def toggle_task(request: Request, task_id: int):
    scheduler = request.app.state.scheduler
    # Get current state
    tasks = await scheduler.list_tasks()
    task = next((t for t in tasks if t["id"] == task_id), None)
    if not task:
        return JSONResponse({"error": "Task not found"}, status_code=404)
    new_state = not task["enabled"]
    await scheduler.update_task(task_id, enabled=new_state)
    return {"status": "toggled", "id": task_id, "enabled": new_state}


@router.get("/api/tasks/{task_id}/runs")
async def list_task_runs(request: Request, task_id: int,
                         limit: int = Query(50, ge=1, le=200),
                         cursor: int | None = None):
    """The result of each run: when, how long, ok or failed, the reason.

    Newest first; *limit* caps the page (default 50, 1 to 200, anything
    outside the range is refused with 422) and *cursor* (a run id) returns
    only the runs older than it, so the desktop can page through the history.
    A request without a limit never returns the whole history (round 3, b).
    """
    scheduler = request.app.state.scheduler
    task = await scheduler.get_task(task_id)
    if task is None:
        return JSONResponse({"error": "Task not found"}, status_code=404)
    return await scheduler.list_runs(task_id, limit=limit, cursor=cursor)


@router.post("/api/tasks/{task_id}/run")
async def run_task(request: Request, task_id: int):
    """Run the routine now, once, also when it is off. The schedule does not
    move; the result is recorded. While the routine already has a run open,
    the answer is 409 with a plain sentence: one run at a time, held in the
    database, never stacked."""
    scheduler = request.app.state.scheduler
    task = await scheduler.get_task(task_id)
    if task is None:
        return JSONResponse({"error": "Task not found"}, status_code=404)
    if not is_dispatchable(task["command"]):
        return _bad_command(task["command"])
    outcome = await run_task_now(request.app.state, task_id)
    if outcome.get("status") == "already_running":
        return JSONResponse({"error": outcome["reason"]}, status_code=409)
    return outcome
