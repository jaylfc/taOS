"""Scheduled task executor: cron tick loop for scheduled routines.

Mirrors tinyagentos/projects/routine_runner.py's routine_tick_loop: a plain
`while True` + try/except-per-iteration + sleep, registered in
app.state._background_tasks so the existing bounded `cancel_and_wait`
shutdown path cancels it alongside every other loop.

SECURITY: the `command` field on a routine is a stored string. It is NEVER
shell-executed. Dispatch is limited to the action registry in
routine_actions.py, keyed by exact command string. A command that is not an
action there cannot run: such rows stay in the database, are shown
"cannot run", and are never claimed or marked as run.

One run at a time: a routine has at most one open run row (ok IS NULL), and
the database holds that lock (task_locks.py). A run now while one is open is
refused with a plain sentence; a run left open by a restart is closed at the
start of the tick loop as failed, so the person is never told a dead routine
is still working.
"""
from __future__ import annotations

import asyncio
import logging
import time

from croniter import croniter

from tinyagentos.scheduler.routine_actions import ACTIONS, is_dispatchable
from tinyagentos.scheduler.task_locks import (
    STOPPED_REASON,
    acquire_settled,
    close_orphaned_runs,
    finish_settled,
    lock_open_run,
)

logger = logging.getLogger(__name__)

TICK_INTERVAL = 60  # seconds between due-task sweeps


async def run_task_now(app_state, task_id: int) -> dict:
    """Run one routine now, once, also when it is off. The schedule does not
    move; the result is recorded as a run. Returns the outcome dict.

    Refuses with status "already_running" (the route answers 409) while the
    routine has a run open, so a button press never stacks a second run on a
    routine that is still working.
    """
    scheduler = app_state.scheduler
    task = await scheduler.get_task(task_id)
    if task is None:
        return {"status": "not_found", "id": task_id}
    if not is_dispatchable(task["command"]):
        return {"status": "cannot_run", "id": task_id,
                "reason": f"cannot run: unknown routine action {task['command']!r}"}
    started_at = int(time.time())
    run_id = await acquire_settled(
        scheduler, lock_open_run(scheduler, task_id, started_at))
    if run_id is None:
        return {"status": "already_running", "id": task_id,
                "reason": "this routine is already running"}
    action = ACTIONS[task["command"]]
    started = time.monotonic()
    try:
        note = await action.handler(app_state)
    except asyncio.CancelledError:
        # The run was stopped (a restart, a shutdown): close the row as failed
        # so it never stays open and locks the routine, then let the
        # cancellation through (tsk-phzxwl round 3, point 1).
        duration_ms = int((time.monotonic() - started) * 1000)
        await finish_settled(
            scheduler, run_id, ok=False, reason=STOPPED_REASON, duration_ms=duration_ms
        )
        raise
    except Exception as exc:  # noqa: BLE001 - the result is what the person sees
        duration_ms = int((time.monotonic() - started) * 1000)
        reason = f"{type(exc).__name__}: {exc}"
        await finish_settled(
            scheduler, run_id, ok=False, reason=reason, duration_ms=duration_ms)
        logger.exception("routine %s run-now failed", task_id)
        return {"status": "failed", "id": task_id, "ok": False, "reason": reason,
                "duration_ms": duration_ms}
    duration_ms = int((time.monotonic() - started) * 1000)
    reason = note if isinstance(note, str) else ""
    await finish_settled(
        scheduler, run_id, ok=True, reason=reason, duration_ms=duration_ms)
    return {"status": "ok", "id": task_id, "ok": True, "reason": reason,
            "duration_ms": duration_ms}


async def run_due_once(app_state, now: float) -> int:
    """Sweep enabled routines once and fire each one that is due.

    Returns the number of commands actually dispatched. Failure-isolated per
    task: one bad task is logged and skipped, never aborting the sweep.

    A routine whose command nobody can run is NOT claimed and NOT marked as
    run: the row stays, shown "cannot run". A routine that runs and fails
    keeps its claim (it did run) and records the failure as its result. A
    routine with a run already open is not claimed again.
    """
    scheduler = app_state.scheduler
    dispatched = 0
    for task in await scheduler.list_enabled():
        try:
            if not is_dispatchable(task["command"]):
                logger.debug(
                    "scheduled task %s: command %r cannot run, not claimed",
                    task["id"], task["command"],
                )
                continue
            schedule = task["schedule"]
            if not croniter.is_valid(schedule):
                continue
            # The tick trusts the stored next_run when there is one (tsk-phzxwl
            # round 3, point 3): after a schedule change or a switch-on it says
            # when the routine is really due, so it does not run within a minute
            # while next_run says tomorrow. A due instant missed while taOS was
            # off still runs once (next_run is past), and only once: the claim
            # moves next_run on. NULL (an old row the upgrade could not compute)
            # falls back to counting from last_run/created_at, as before.
            if task.get("next_run") is not None:
                due_at = int(task["next_run"])
            else:
                base = task["last_run"] if task["last_run"] else task["created_at"]
                due_at = scheduler.next_after(task, base)
            if due_at > now:
                continue
            next_run = scheduler.next_after(task, now)
            run_id = await acquire_settled(scheduler, scheduler.claim_run(
                task["id"], task["last_run"], int(now), next_run, seen=task
            ))
            if run_id is None:
                # Already fired, a run is open, or the row changed meanwhile.
                continue
            dispatched += 1
            action = ACTIONS[task["command"]]
            started = time.monotonic()
            try:
                note = await action.handler(app_state)
            except asyncio.CancelledError:
                # Stopped (a restart, a shutdown): close the row as failed so
                # it never stays open, then let it through (point 1).
                duration_ms = int((time.monotonic() - started) * 1000)
                await finish_settled(
                    scheduler, run_id, ok=False, reason=STOPPED_REASON,
                    duration_ms=duration_ms,
                )
                raise
            except Exception as exc:  # noqa: BLE001 - recorded, never hidden
                duration_ms = int((time.monotonic() - started) * 1000)
                await finish_settled(
                    scheduler, run_id, ok=False,
                    reason=f"{type(exc).__name__}: {exc}",
                    duration_ms=duration_ms,
                )
                logger.exception(
                    "scheduled task tick: run failed for task %s", task.get("id")
                )
                continue
            duration_ms = int((time.monotonic() - started) * 1000)
            reason = note if isinstance(note, str) else ""
            await finish_settled(scheduler, run_id, ok=True, reason=reason,
                                 duration_ms=duration_ms)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "scheduled task tick: fire failed for task %s", task.get("id")
            )
    return dispatched


async def scheduled_task_tick_loop(app_state) -> None:
    """Sweep due scheduled routines every TICK_INTERVAL seconds and dispatch
    each one via the action registry for its command.

    At start, runs left open by a restart (ok IS NULL) are closed as failed,
    so a routine whose handler died with the old process is not left looking
    like it is still working (and blocking new runs) for ever.
    """
    try:
        await close_orphaned_runs(app_state.scheduler)
    except Exception:
        logger.exception("scheduled task tick: could not close orphaned runs")
    while True:
        try:
            await run_due_once(app_state, time.time())
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("scheduled task tick: sweep crashed")
        await asyncio.sleep(TICK_INTERVAL)
