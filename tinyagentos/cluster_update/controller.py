"""The controller's step: its own update, which restarts the process in between.

The row says ``updating`` and names this process before anything is changed. The
process that comes up afterwards has another name, so it knows the restart is
behind it and compares what it runs with the target. It never installs again.
"""
from __future__ import annotations

import logging

from tinyagentos.cluster_update import git
from tinyagentos.cluster_update.reports import services_of
from tinyagentos.cluster_update.store import CHECKING, DONE, UPDATING

logger = logging.getLogger(__name__)

RESTART_LIMIT = 10 * 60   # from "please restart" to a new process
CHECK_LIMIT = 5 * 60


def _own_services(updates) -> set[str]:
    local = updates.cluster.get_worker("local") if updates.cluster else None
    return services_of(local.backends, None, local.capabilities) if local is not None else set()


async def begin(updates, plan: dict, step: dict) -> None:
    now, running, target = updates.now(), updates.running, plan["target"]
    if running is None:
        await updates.fail(plan, step, "The version this computer runs cannot be read, so it was not updated.")
        return
    how = await updates.compare(running, target, plan["branch"])
    if how in (git.APART, git.UNKNOWN):
        await updates.ask(plan, step, "This computer runs a version of its own that the update does not follow. "
                                      "Nothing was changed.")
        return
    try:
        behind = await updates.memory_is_behind(plan["taosmd_target"])
    except Exception as exc:  # noqa: BLE001
        await updates.ask(plan, step, f"The memory service cannot be checked, so it was not updated. {exc}")
        return
    if how in (git.SAME, git.NEWER) and not behind:
        if plan["taosmd_target"] is None:   # nothing runs that would say it
            await updates.memory_left_out()
        if step["detail"].get("again"):   # the check failed before: the version alone proves nothing
            await updates.start_step(step, state=CHECKING, running=running, since=now)
        else:
            await updates.set_step(step, state=DONE, running=running, since=now, done_at=now)
        return

    # Work the controller knows about lives in its memory and is gone after the
    # restart, so what is running now is written down with the plan.
    held: dict[str, float] = {}
    for name, until in updates.work():
        held[name] = max(until, held.get(name, 0))
    services = step["detail"]["services"] if step["detail"].get("again") else sorted(_own_services(updates))
    if not await updates.start_step(
            step, held=held, state=UPDATING, running=running, from_commit=running, started_at=now, since=now,
            detail={"boot": updates.boot, "services": services}):
        return
    try:
        result = await updates.apply_controller(target, plan["taosmd_target"])
    except Exception as exc:  # noqa: BLE001 - told to the person below
        logger.exception("cluster update: the controller update raised")
        result = {"error": f"{type(exc).__name__}: {exc}"}
    step = {**step, "state": UPDATING}
    if result.get("error"):
        await updates.fail(plan, step, "The update did not finish on this computer; it still runs its earlier "
                                       f"version. {result['error']}", went_back=True)
        return
    await updates.set_step(step, since=updates.now())   # installed; from here the restart is awaited


async def go_on(updates, plan: dict, step: dict) -> None:
    now, running, target = updates.now(), updates.running, plan["target"]
    if step["state"] == UPDATING:
        if step["detail"].get("boot") == updates.boot:
            if now - step["since"] > RESTART_LIMIT:
                await updates.fail(plan, step, "The update was installed but this computer's taOS did not restart. "
                                               "It still runs the earlier version.", went_back=True)
            return
        if running is None:
            await updates.fail(plan, step, "taOS started again, but the version it runs cannot be read.")
            return
        if await updates.compare(running, target, plan["branch"]) not in (git.SAME, git.NEWER):
            old = running == step["from_commit"]
            await updates.set_step(step, running=running)
            await updates.fail(
                plan, step, "This computer went back to its earlier version." if old
                else "This computer started with a version that is not the one of this update.", went_back=old)
            return
        await updates.set_step(step, state=CHECKING, running=running, since=now)
        return

    lost = set(step["detail"].get("services", ())) - _own_services(updates)
    wrong = await updates.controller_health(plan["taosmd_target"])
    if not lost and wrong is None:
        await updates.set_step(step, state=DONE, since=now, done_at=now, reason="")
    elif now - step["since"] > CHECK_LIMIT:
        what = wrong or f"It no longer offers {', '.join(sorted(lost))}."
        await updates.fail(plan, step, f"This computer runs the new version, but not everything works. {what}",
                           went_back=False)
