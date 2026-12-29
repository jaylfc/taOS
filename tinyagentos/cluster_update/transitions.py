"""Changes that depend on what the plan is at this very moment.

Each one reads and writes in a single transaction. A decision made on a plan
that was read before (by a person's request, or by the loop) could otherwise
overwrite what happened in between.
"""
from __future__ import annotations

from tinyagentos.cluster_update.store import (
    CHECKING, FINISHING, PAUSED, RUNNING, STOPPED, UPDATING, WAITING, ClusterUpdateStore)


async def start(store: ClusterUpdateStore, step: dict, *, held: dict | None = None, **values) -> bool:
    """Take the device in hand, unless the plan is paused or stopping by now."""
    async def work():
        plan = await store.plan_now(step["plan_id"])
        if plan is None or plan["stopping"] or plan["status"] == PAUSED or not await store.put_step(step, values):
            return False
        changes: dict = {} if plan["status"] == RUNNING else {"status": RUNNING}
        if held is not None:
            changes["detail"] = {**plan["detail"], "held": held}
        if changes:
            await store.put_plan(step["plan_id"], changes)
        return True

    return await store._immediate_write(work, what="cluster update: start a device")  # noqa: SLF001


async def pause(store: ClusterUpdateStore, step: dict, state: str, why: str, went_back: bool | None,
                now: float) -> str | None:
    """Settle the row and pause the plan for it. Gives the plan's status when this
    row changed it, "" when the plan already waits for another device's answer."""
    async def work():
        plan = await store.plan_now(step["plan_id"])
        if plan is None or not await store.put_step(
                step, {"state": state, "reason": why, "went_back": went_back, "since": now}):
            return None
        said = f"{step['name']}: {why}"
        if plan["stopping"]:
            await store.put_plan(step["plan_id"], {
                "status": STOPPED, "reason": f"Stopped by a person. {said}", "finished_at": now})
            return STOPPED
        if plan["status"] == PAUSED and plan["detail"].get("asks") not in (None, step["device_id"]):
            return ""
        await store.put_plan(step["plan_id"], {
            "status": PAUSED, "reason": said, "detail": {**plan["detail"], "asks": step["device_id"]}})
        return PAUSED

    return await store._immediate_write(work, what="cluster update: pause")  # noqa: SLF001


async def answer(store: ClusterUpdateStore, step: dict, **values) -> bool | None:
    """A person decided about this device. The plan goes on when nothing else
    holds it: a pause for another device stays. None: the row has moved on."""
    async def work():
        plan = await store.plan_now(step["plan_id"])
        if plan is None or not await store.put_step(step, values):
            return None
        if plan["status"] == PAUSED and plan["detail"].get("asks") != step["device_id"]:
            return False
        await store.put_plan(step["plan_id"], {
            "status": RUNNING, "reason": "", "detail": {**plan["detail"], "asks": None}})
        return True

    return await store._immediate_write(work, what="cluster update: answer")  # noqa: SLF001


async def stop(store: ClusterUpdateStore, plan_id: str, now: float) -> tuple[list[str], bool] | None:
    """No further device. Gives the workers that need not finish their work for
    this any more, and whether the plan has ended with it."""
    async def work():
        plan = await store.plan_now(plan_id)
        if plan is None:
            return None
        await store.put_plan(plan_id, {"stopping": 1})
        steps = await store._rows(  # noqa: SLF001
            "SELECT * FROM update_plan_steps WHERE plan_id = ? ORDER BY pos", (plan_id,))
        freed = [s["name"] for s in steps if s["state"] == FINISHING
                 and await store.put_step(s, {"state": WAITING, "since": now})]
        ended = not any(s["state"] in (UPDATING, CHECKING) for s in steps)
        if ended:
            await store.put_plan(plan_id, {
                "status": STOPPED, "reason": "Stopped by a person.", "finished_at": now})
        return freed, ended

    return await store._immediate_write(work, what="cluster update: stop")  # noqa: SLF001
