"""Keeps the plan going: one device in hand at a time, nothing after a failure.

``tick`` looks at the saved plan and does the one next thing. It holds nothing
in memory between two looks, so a restart in between changes nothing.
"""
from __future__ import annotations

from tinyagentos.cluster_update import controller, worker
from tinyagentos.cluster_update.store import (
    DONE_PLAN, IN_HAND, OPEN, RUNNING, STOPPED, WAITING, WAITING_PLAN)

#: A step module per device kind, in the order the kinds are updated. Desktops
#: and phones are added here once their own steps exist.
STEPS = {"controller": controller, "worker": worker}

MAX_AGE = 14 * 86400
TOO_OLD = "The update waited for two weeks and was stopped. Start a new one for the newest version."
ALIVE_EVERY = 60


async def tick(updates) -> None:
    plan = await updates.store.active()
    if plan is None or plan["runner"] != updates.boot:
        return
    now = updates.now()
    if now - plan["alive_at"] > ALIVE_EVERY:
        await updates.store.set_plan(plan["id"], alive_at=now)
    in_hand = next((s for s in plan["steps"] if s["state"] in IN_HAND), None)
    if in_hand is None and now - plan["created_at"] > MAX_AGE:
        await updates.end(plan, STOPPED, TOO_OLD)
        return
    if plan["status"] not in (RUNNING, WAITING_PLAN):
        return
    if in_hand is not None:
        await STEPS[in_hand["kind"]].go_on(updates, plan, in_hand)
        return
    if plan["stopping"]:
        await updates.end(plan, STOPPED, "Stopped by a person.")
        return
    first = next((s for s in plan["steps"] if s["kind"] == "controller"), None)
    if first is not None and first["state"] in OPEN:
        await controller.begin(updates, plan, first)
        return
    await _next_worker(updates, plan)


async def _next_worker(updates, plan: dict) -> None:
    ready = []
    for step in plan["steps"]:
        if step["kind"] == "worker" and step["state"] in OPEN and await worker.ready(updates, plan, step):
            ready.append(step)
    now = await updates.store.active()
    if now is None or now["id"] != plan["id"] or now["status"] not in (RUNNING, WAITING_PLAN) or now["stopping"]:
        return   # one of them raised a question, or a person stopped it meanwhile
    if ready:
        busy = {name for name, _ in updates.work()}
        least = min(ready, key=lambda s: (s["name"] in busy, updates.cluster.get_worker(s["name"]).load, s["pos"]))
        if now["status"] != RUNNING:
            await updates.store.set_plan(plan["id"], status=RUNNING)
        await worker.begin(updates, plan, least)
        return
    still = [s["state"] for s in now["steps"] if s["state"] in OPEN]
    if not still:
        await updates.end(plan, DONE_PLAN, "")
    elif WAITING not in still and now["status"] != WAITING_PLAN:
        await updates.store.set_plan(plan["id"], status=WAITING_PLAN)
        await updates.changed(plan["id"])
