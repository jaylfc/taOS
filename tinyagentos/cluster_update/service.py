"""The update plan as the rest of taOS uses it (``app.state.cluster_updates``).

The routes start, retry, leave out and stop; the heartbeat hands over orders and
takes reports; the start-up adopts a saved plan and runs the loop.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import time
import uuid
from pathlib import Path

from tinyagentos.cluster import identity
from tinyagentos.cluster_update import apply, git, orders, reports, runner, transitions, worker
from tinyagentos.cluster_update.machine import machine_mark
from tinyagentos.cluster_update.store import (
    FAILED, FINISHING, IN_HAND, LEFT_OUT, OPEN, PAUSED, PERSON, RUNNING, STOPPED, UPDATING, WAITING, WAITING_PLAN,
    ClusterUpdateStore)

logger = logging.getLogger(__name__)

NOTICE = "updates.plan"
COPY_AGE = 24 * 3600   # a plan nobody looked after for a day comes from an old copy


class Refused(Exception):
    """The request cannot be done; ``code`` is for programs, the text for people."""

    def __init__(self, code: str, text: str):
        super().__init__(text)
        self.code = code


class ClusterUpdates:
    def __init__(self, app, data_dir: Path):
        self.app, self.data_dir = app, Path(data_dir)
        self.store = ClusterUpdateStore(self.data_dir / "cluster_updates.db")
        self.project_dir = Path(__file__).resolve().parents[2]
        self.interval = 2.0
        self.now = time.time
        self.boot = uuid.uuid4().hex          # this start of the controller
        self.started_at = 0.0
        self.running: str | None = None       # the commit this process was started from
        self.machine = machine_mark()
        self.reports: dict[str, reports.Report] = {}
        self._compared: dict[tuple[str, str], str] = {}
        self._starting = asyncio.Lock()
        self.apply_controller = lambda commit, memory: apply.controller(self.app, commit, memory)

    @property
    def cluster(self):
        return getattr(self.app.state, "cluster_manager", None)

    # -- start-up and loop -----------------------------------------------------
    async def start(self) -> None:
        """Adopt a saved plan if it is still ours, then keep it going."""
        self.started_at = self.now()
        self.running = await git.head(self.project_dir)
        plan = await self.store.active()
        if plan is not None:
            why = self._not_ours(plan)
            if why:
                await self.end(plan, STOPPED, why)
            elif not await self.store.claim(plan["id"], plan["runner"], self.boot):
                logger.warning("cluster update: another controller process already runs plan %s", plan["id"])
            else:   # before the first worker is back: it takes no work until its check is over
                self.cluster.update_holds |= {
                    s["name"] for s in plan["steps"] if s["kind"] == "worker" and s["state"] in IN_HAND}

    def _not_ours(self, plan: dict) -> str:
        own = identity.controller_device_id(self.data_dir)
        if plan["controller_id"] != own or (plan["machine"] and self.machine and plan["machine"] != self.machine):
            return "The update was started by another controller. Start a new one here."
        if self.now() - plan["alive_at"] > COPY_AGE:
            return "The update is more than a day old, or comes from a backup. Start a new one."
        return ""

    async def loop(self) -> None:
        while True:
            try:
                await runner.tick(self)
            except Exception:
                logger.exception("cluster update: the plan could not go on; trying again")
                await asyncio.sleep(self.interval * 5)
            await asyncio.sleep(self.interval)

    # -- what the steps use ----------------------------------------------------
    async def compare(self, commit: str, target: str, branch: str) -> str:
        key = (commit, target)
        if key not in self._compared:
            answer = await git.compare(self.project_dir, commit, target, branch)
            if answer == git.UNKNOWN:
                return answer
            self._compared[key] = answer
        return self._compared[key]

    def work(self) -> list[tuple[str, float]]:
        """(worker, until when) of every job the cluster runs right now."""
        found = []
        for lease in self.cluster.get_leases():
            parsed = self.cluster._parse_resource_id(lease.resource_id)  # noqa: SLF001
            if parsed:
                found.append((parsed[0], lease.expires_at))
        return found

    async def worker_id(self, name: str) -> str | None:
        return (await identity.worker_identity(self.app.state, name))["device_id"]

    async def hold(self, name: str) -> None:
        """No new work for this worker, whatever it reports, until ``free``."""
        self.cluster.update_holds.add(name)
        await self.cluster.drain_worker(name, graceful=True)

    async def free(self, name: str) -> None:
        """The worker may take work again."""
        self.cluster.update_holds.discard(name)
        found = self.cluster.get_worker(name)
        if found is not None and found.status == "draining":
            await self.cluster.cancel_drain(name)

    async def memory_is_behind(self, target: str | None) -> bool:
        return await apply.memory_is_behind(self.app.state.config, target)

    async def memory_left_out(self) -> None:
        from tinyagentos import memory_update

        with contextlib.suppress(Exception):   # a word to the owner, never a reason to stop
            await memory_update.tell_when_left_out(self.app)

    async def controller_health(self, taosmd_target: str | None) -> str | None:
        return await apply.controller_health(self.app, taosmd_target)

    async def set_step(self, step: dict, **values) -> bool:
        done = await self.store.set_step(step, **values)
        if done:
            await self.changed(step["plan_id"])
        return done

    async def fail(self, plan: dict, step: dict, why: str, *, went_back: bool | None = None) -> None:
        await self._pause(plan, step, FAILED, why, went_back)

    async def ask(self, plan: dict, step: dict, why: str) -> None:
        await self._pause(plan, step, PERSON, why, None)

    async def start_step(self, step: dict, **values) -> bool:
        """Take the device in hand, unless the plan is paused or stopping by now."""
        done = await transitions.start(self.store, step, **values)
        if done:
            await self.changed(step["plan_id"])
        return done

    async def _pause(self, plan: dict, step: dict, state: str, why: str, went_back: bool | None) -> None:
        status = await transitions.pause(self.store, step, state, why, went_back, self.now())
        if status is None:
            return
        if step["kind"] == "worker":
            await self.free(step["name"])
        if status == STOPPED:
            await self._answered(plan)
            return
        notices = getattr(self.app.state, "notifications", None)
        if status == PAUSED and notices is not None:
            await notices.add("The update needs you", f"{step['name']}: {why} Every later device keeps its version.",
                              level="warning", source=NOTICE, data={"request_id": plan["id"]})
        await self.changed(plan["id"])

    async def end(self, plan: dict, status: str, why: str) -> None:
        if await self.store.set_plan(plan["id"], status=status, reason=why, finished_at=self.now()):
            await self._answered(plan)

    async def _answered(self, plan: dict) -> None:
        notices = getattr(self.app.state, "notifications", None)
        if notices is not None:
            await notices.archive_by_source_ref(NOTICE, plan["id"])
        await self.changed(plan["id"])

    async def changed(self, plan_id: str) -> None:
        from tinyagentos.events import SystemEvent

        bus = getattr(self.app.state, "event_bus", None)
        if bus is None:
            return
        try:   # the change is saved by now: a listener that fails must not make it look undone
            await bus.broadcast(SystemEvent(kind="updates.plan.changed", source="system", targets=["broadcast"],
                                            payload={"plan_id": plan_id}))
        except Exception:
            logger.exception("cluster update: the change of plan %s could not be announced", plan_id)

    # -- what a worker says ------------------------------------------------------
    async def heartbeat(self, body) -> dict | None:
        """Take one worker's report; gives the order it should get, if any.
        A heartbeat never fails because of the plan."""
        try:
            self.reports[body.name] = reports.read(body, self.now(), self.reports.get(body.name))
            plan = await self.store.active() if self.store._db is not None else None  # noqa: SLF001
            if plan is None or plan["status"] != RUNNING or plan["runner"] != self.boot:
                return None
            for step in plan["steps"]:
                if step["kind"] == "worker" and step["name"] == body.name and step["state"] in (FINISHING, UPDATING):
                    # The order belongs to one computer, not to a name: another one paired
                    # under it since has another key. The loop then settles the row.
                    key = await self.app.state.cluster_pairing.get_signing_key(body.name)
                    if not key or identity.node_did_for(body.name, key) != step["device_id"]:
                        return None
                    order = await worker.on_heartbeat(self, plan, step)
                    return orders.sign(order, body.name, key) if order else None
        except Exception:
            logger.exception("cluster update: the heartbeat of %s could not be used", body.name)
        return None

    # -- what a person decides ---------------------------------------------------
    async def begin(self, scope: str, started_by: str, *, accept_old_workers: bool = False,
                    detail: dict | None = None, only: set[str] | None = None) -> tuple[dict, bool]:
        """Start a plan, or give back the one that is already going."""
        from tinyagentos.cluster_update.planner import make

        async with self._starting:   # saves a second fetch; the database is the guard
            going = await self.store.active()
            if going is not None and going["status"] != WAITING_PLAN:
                return going, False
            plan, steps = await make(self, scope, accept_old_workers=accept_old_workers, only=only)
            plan |= {"started_by": started_by, "runner": self.boot,
                     "detail": {**plan.get("detail", {}), **(detail or {})}}
            made, is_new = await self.store.create(plan, steps, now=self.now())
        if is_new:
            await self.changed(made["id"])
        return made, is_new

    async def _active(self) -> dict:
        plan = await self.store.active()
        if plan is None:
            raise Refused("no_plan", "No update is going on.")
        return plan

    @staticmethod
    def _pick(plan: dict, device: str | None) -> dict:
        """The row meant by *device*: for one computer with two parts, the part that is not finished."""
        rows = [s for s in plan["steps"] if device in (s["device_id"], s["part_of"])]
        rows = [s for s in rows if s["state"] in (*OPEN, FAILED, *IN_HAND)] or rows
        if not rows:
            raise Refused("unknown_device", "That device is not part of this update.")
        return rows[0]

    async def retry(self, device: str | None) -> dict:
        plan = await self._active()
        device = device or plan["detail"].get("asks")
        step = self._pick(plan, device) if device else None
        if step is None or step["state"] not in (FAILED, PERSON):
            raise Refused("nothing_to_retry", "Nothing is waiting for another try.")
        # After a failure the first list of what it offered stays, and so does the
        # need to check: a missing service must not become the new normal.
        before = step["detail"]
        again = before.get("again") or (step["state"] == FAILED and "services" in before)
        return await self._decide(plan, step, state=WAITING, attempt=step["attempt"] + 1, reason="",
                                  went_back=None,
                                  detail={"services": before["services"], "again": True} if again else {})

    async def leave_out(self, device: str) -> dict:
        plan = await self._active()
        step = self._pick(plan, device)
        if step["kind"] == "controller":
            raise Refused("controller_first", "The controller cannot be left out: every other device follows it. "
                                              "Try again or stop the update.")
        if step["state"] not in (*OPEN, FAILED):
            raise Refused("in_hand", "This device is being updated right now or is already finished.")
        return await self._decide(plan, step, state=LEFT_OUT)

    async def _decide(self, plan: dict, step: dict, **values) -> dict:
        goes_on = await transitions.answer(self.store, step, since=self.now(), **values)
        if goes_on is None:
            raise Refused("changed", "The update has moved on. Look again.")
        await (self._answered(plan) if goes_on else self.changed(plan["id"]))
        return await self.store.get(plan["id"])

    async def stop(self) -> dict:
        """No further device. One that is being updated finishes first."""
        plan = await self._active()
        done = await transitions.stop(self.store, plan["id"], self.now())
        for name in done[0] if done else ():
            await self.free(name)
        await (self._answered(plan) if done and done[1] else self.changed(plan["id"]))
        return await self.store.get(plan["id"])
