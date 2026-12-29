"""A worker's step. The worker is told in the answer to its own heartbeat (it
opens no port), does the update with its own self-update, and says afterwards
which version it runs, whether it is healthy and what it offers.
"""
from __future__ import annotations

from tinyagentos.cluster_update import git
from tinyagentos.cluster_update.store import (
    CHECKING, DONE, FINISHING, LEFT_OUT, OFF, PERSON, UPDATING)

WORK_LIMIT = 30 * 60      # how long a job may go on before the person is asked
GONE_AFTER = 2 * 60       # not heard from while its work ends: it was switched off
SILENT_LIMIT = 15 * 60    # not heard from during the update (installing takes minutes)
UPDATE_LIMIT = 30 * 60
SETTLE = 2 * 60           # a restart may pass through the old version for a moment
CHECK_LIMIT = 5 * 60
START_GRACE = 60          # after the controller's own start, before "off" is said

NO_VERSION = ("This worker does not say which version it runs, so it is not known whether it needs the update. "
              "Run the worker installer once more on that computer; the plan then goes on with it by itself.")


def order_of(plan: dict, step: dict) -> dict:
    return {"id": f"{plan['id']}:{step['pos']}:{step['attempt']}",
            "commit": plan["target"], "branch": plan["branch"]}


def busy(updates, plan: dict, name: str) -> bool:
    return any(n == name for n, _ in updates.work()) or plan["detail"].get("held", {}).get(name, 0) > updates.now()


def heard(updates, step: dict) -> float:
    report = updates.reports.get(step["name"])
    return max(report.at if report else 0.0, step["since"], updates.started_at)


async def _gone(updates, step: dict) -> bool:
    """It was removed, or another computer has its name now: the row is settled."""
    if await updates.worker_id(step["name"]) == step["device_id"]:
        return False
    await updates.set_step(step, state=LEFT_OUT, since=updates.now(), reason="It is no longer part of the cluster.")
    return True


async def ready(updates, plan: dict, step: dict) -> bool:
    """Can this one be updated now? Settles the row when that is already known."""
    name, now = step["name"], updates.now()
    if await _gone(updates, step):
        return False
    worker = updates.cluster.get_worker(name)
    status = worker.status if worker is not None else "offline"
    report = updates.reports.get(name)
    if status not in ("online", "update-available") or report is None:
        starting = now - updates.started_at < START_GRACE and status in ("stale", "online", "update-available")
        if not starting and step["state"] != OFF:
            why = "It is on, but takes no work right now." if status in ("draining", "yielded") else ""
            await updates.set_step(step, state=OFF, since=now, reason=why)
        return False
    if report.commit is None:
        if step["state"] != PERSON:
            await updates.set_step(step, state=PERSON, since=now, reason=NO_VERSION)
        return False
    how = await updates.compare(report.commit, plan["target"], plan["branch"])
    again = step["detail"].get("again")   # its check failed before: the version alone proves nothing
    if again and how == git.NEWER:   # brought further by hand; never set back, but looked at
        lost = set(step["detail"]["services"]) - report.services
        if lost:
            await updates.ask(plan, step, f"It runs a newer version, but no longer offers {', '.join(sorted(lost))}.")
            return False
    if how in (git.SAME, git.NEWER) and not (again and how == git.SAME):
        await updates.set_step(step, state=DONE, running=report.commit, since=now, done_at=now, reason="")
        return False
    if how in (git.OLDER, git.SAME):   # the same once more: only a new start gives a new answer
        return True
    await updates.set_step(step, running=report.commit)
    await updates.ask(plan, step, "It runs a version this update does not follow, or one that cannot be compared. "
                                  "Nothing was changed on it.")
    return False


async def begin(updates, plan: dict, step: dict) -> None:
    report, now = updates.reports[step["name"]], updates.now()
    again = step["detail"].get("again")   # then what it offered before the first try still counts
    # No new work until the check is over. Held before the row is saved: a stop
    # right after it frees the worker, and nothing may hold it again then.
    await updates.hold(step["name"])
    taken = False
    try:
        taken = await updates.start_step(
            step, state=FINISHING, reason="", running=report.commit,
            from_commit=step["from_commit"] if again and report.commit == plan["target"] else report.commit,
            started_at=now, since=now, detail={
                **({"again": True} if again else {}), "boot": report.boot,
                "services": step["detail"]["services"] if again else sorted(report.services)})
    finally:   # also when the row could not be saved: it is not in hand, so it goes on working
        if not taken:
            await updates.free(step["name"])


async def on_heartbeat(updates, plan: dict, step: dict) -> dict | None:
    """The order to hand over in the answer to this heartbeat, if it is time."""
    order, report = order_of(plan, step), updates.reports[step["name"]]
    if step["state"] == FINISHING and not plan["stopping"]:
        # The heartbeat has set it to draining before this (update_holds): nothing can slip in.
        idle = not busy(updates, plan, step["name"])
        if idle and await updates.start_step(step, state=UPDATING, since=updates.now()):
            return order
    elif step["state"] == UPDATING and (report.order or {}).get("id") != order["id"]:
        return order
    return None


async def go_on(updates, plan: dict, step: dict) -> None:
    now, name = updates.now(), step["name"]
    if await _gone(updates, step):
        await updates.free(name)   # whoever has the name now may work
        return
    if step["state"] == FINISHING:
        if now - step["since"] > WORK_LIMIT:
            await updates.ask(plan, step, "It is still at work after 30 minutes. The work goes on; "
                                          "try again later or leave this worker out.")
        elif now - heard(updates, step) > GONE_AFTER:
            if await updates.set_step(step, state=OFF, since=now, reason=""):
                await updates.free(name)
        return

    report = updates.reports.get(name)
    if report is not None:
        said = report.order if report.order and report.order["id"] == order_of(plan, step)["id"] else {}
        old = report.commit == step["from_commit"]
        if said.get("state") in ("rollback", "failed"):
            await updates.set_step(step, running=report.commit)
            await updates.fail(plan, step, f"The update did not work on it: {said['reason'] or 'no reason was given'}.",
                               went_back=old if report.commit else None)
            return
        restarted = bool(report.boot) and report.boot != step["detail"].get("boot")
        if restarted and report.commit:
            how = await updates.compare(report.commit, plan["target"], plan["branch"])
            if how in (git.SAME, git.NEWER):
                await _check(updates, plan, step, report, said)
                return
            if now - report.boot_since > SETTLE:
                await updates.set_step(step, running=report.commit)
                await updates.fail(plan, step, "It came back with its earlier version." if old
                                   else "It came back with a version that is not the one of this update.", went_back=old)
                return
    if now - heard(updates, step) > SILENT_LIMIT:
        await updates.fail(plan, step, "It has not come back. Its state is unknown until it is heard from again.")
    elif now - step["since"] > UPDATE_LIMIT:
        await updates.fail(plan, step, "The update did not finish within 30 minutes.",
                           went_back=(report.commit == step["from_commit"]) if report and report.commit else None)


async def _check(updates, plan: dict, step: dict, report, said: dict) -> None:
    """It runs the target. Done needs its own health answer and all it offered before."""
    now = updates.now()
    if step["state"] == UPDATING:
        await updates.set_step(step, state=CHECKING, running=report.commit, since=now)
        return
    lost = set(step["detail"].get("services", ())) - report.services
    healthy = said.get("state") == "success"
    here = updates.cluster.get_worker(step["name"])
    if healthy and not lost and here is not None and here.status != "offline":
        if await updates.set_step(step, state=DONE, running=report.commit, since=now, done_at=now, reason=""):
            await updates.free(step["name"])
    elif now - step["since"] > CHECK_LIMIT:
        what = f"It no longer offers {', '.join(sorted(lost))}." if lost else "It did not say that it is healthy."
        await updates.fail(plan, step, f"It runs the new version and stays on it, but not everything works. {what}",
                           went_back=False)
