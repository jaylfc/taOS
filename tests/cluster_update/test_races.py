"""Two things at the same moment. One side is held at the critical point by an
event, the other runs through, then the first goes on."""
from __future__ import annotations

import asyncio

import pytest

from tinyagentos.cluster_update import git
from tinyagentos.cluster_update import worker as steps

pytestmark = pytest.mark.asyncio


class Hold:
    """Stops one task right after it has read the plan, until ``go`` is set."""

    def __init__(self, store, method: str, monkeypatch):
        self.reached, self.go, self.tasks = asyncio.Event(), asyncio.Event(), set()
        real = getattr(store, method)

        async def read(*args, **kw):
            got = await real(*args, **kw)
            if asyncio.current_task() in self.tasks and not self.go.is_set():
                self.reached.set()
                await self.go.wait()
            return got

        monkeypatch.setattr(store, method, read)

    def start(self, work) -> asyncio.Task:
        task = asyncio.ensure_future(work)
        self.tasks.add(task)
        return task


async def test_leaving_one_out_does_not_lift_the_pause_of_another(farm_factory, repo, monkeypatch):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one", load=0.1)
        two = await farm.worker("two", load=0.5)
        three = await farm.worker("three", load=0.9)
        await farm.press()
        await one.take(await one.order())
        updates = farm.app.state.cluster_updates
        hold = Hold(updates.store, "active", monkeypatch)
        leaving = hold.start(updates.leave_out((await farm.row("two"))["device"]))
        await asyncio.wait_for(hold.reached.wait(), 5)   # it saw a plan that is going
        await one.come_back(repo.old, "rollback", "it did not start")
        await farm.until_plan("paused")
        hold.go.set()
        await leaving
        await farm.quiet()
        assert (await farm.plan())["status"] == "paused", "the pause of one was lifted by leaving out two"
        assert (await farm.row("two"))["state"] == "left out"
        assert await three.beat() is None and await two.beat() is None
        # control: the answer that belongs to the pause lifts it, and it is still known whose it is
        assert (await farm.client.post("/api/updates/plan/retry", json={})).status_code == 200
        assert await one.order()


async def test_a_stop_at_the_moment_a_worker_is_begun(farm_factory, repo, monkeypatch):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")
        real, at_begin, go = steps.begin, asyncio.Event(), asyncio.Event()

        async def held(*args):
            at_begin.set()
            await go.wait()
            await real(*args)

        monkeypatch.setattr(steps, "begin", held)
        updates = farm.app.state.cluster_updates
        await farm.press()
        await asyncio.wait_for(at_begin.wait(), 5)
        hold = Hold(updates.store, "get", monkeypatch)
        stopping = hold.start(updates.stop())
        await asyncio.wait_for(hold.reached.wait(), 5)   # "stop" is written, begin is not
        go.set()
        await farm.quiet()
        hold.go.set()
        await stopping
        assert (await farm.plan())["status"] == "stopped"
        assert farm.app.state.cluster_manager.get_worker("one").status == "online", "it was left drained"
        assert await one.beat() is None


async def test_a_stop_right_after_a_worker_was_begun(farm_factory, repo, monkeypatch):
    """The row is saved, the hold is not taken yet: it must not come after the stop."""
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")
        updates = farm.app.state.cluster_updates
        real, begun, go = updates.changed, asyncio.Event(), asyncio.Event()

        async def held(plan_id):
            if not begun.is_set() and (await farm.row("one"))["state"] == "finishing its work":
                begun.set()
                await go.wait()
            await real(plan_id)

        monkeypatch.setattr(updates, "changed", held)
        await farm.press()
        await asyncio.wait_for(begun.wait(), 5)
        await updates.stop()
        go.set()
        await farm.quiet()
        await one.beat()
        assert farm.app.state.cluster_manager.get_worker("one").status == "online", "held for good"
        assert await farm.app.state.cluster_manager.claim_lease("one:gpu-cuda-0", "job", 60) is not None


async def test_the_order_goes_out_while_its_waiting_time_ends(farm_factory, repo, monkeypatch):
    """The loop decided "too long at work"; the heartbeat hands out the order first."""
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")
        updates, manager = farm.app.state.cluster_updates, farm.app.state.cluster_manager
        lease = await manager.claim_lease("one:gpu-cuda-0", "job", 3600)
        await farm.press()
        await farm.until("one", "finishing its work")
        real, asked, go = updates.ask, asyncio.Event(), asyncio.Event()

        async def held(*args):
            asked.set()
            await go.wait()
            await real(*args)

        monkeypatch.setattr(updates, "ask", held)
        farm.clock.ahead += 31 * 60
        await asyncio.wait_for(asked.wait(), 5)
        await manager.release_lease(lease.lease_id)
        assert await one.beat()
        go.set()
        await farm.quiet()
        assert (await farm.row("one"))["state"] == "updating"
        assert await manager.claim_lease("one:gpu-cuda-0", "job", 60) is None, "a job got in under the update"


async def test_a_stop_during_the_begin_of_the_controller_installs_nothing(farm_factory, repo, monkeypatch):
    from tinyagentos.cluster_update import controller

    async with farm_factory() as farm:
        real, at_begin, go = controller.begin, asyncio.Event(), asyncio.Event()

        async def held(*args):
            at_begin.set()
            await go.wait()
            await real(*args)

        monkeypatch.setattr(controller, "begin", held)
        updates = farm.app.state.cluster_updates
        await farm.press()
        await asyncio.wait_for(at_begin.wait(), 5)
        await updates.store.set_plan((await farm.plan())["id"], stopping=1)
        go.set()
        await farm.until_plan("stopped")
        assert farm.applied == []


async def test_another_fetch_at_the_same_moment_does_not_change_the_target(repo, monkeypatch):
    side = repo.elsewhere()
    real, done = git.run, []

    async def run(cwd, *args, **kw):
        got = await real(cwd, *args, **kw)
        if args[0] == "fetch" and not done:
            done.append(args)
            await real(cwd, "fetch", "--quiet", "origin", "--", "side")
        return got

    monkeypatch.setattr(git, "run", run)
    assert await git.newest(repo.checkout, "master") == repo.target != side
    assert done, "the other fetch did run in between"
    left = (await real(repo.checkout, "for-each-ref", "--format=%(refname)"))[1].split()
    assert all(ref.startswith(("refs/heads/", "refs/remotes/")) for ref in left), left


async def test_two_looks_at_two_branches_at_once(repo):
    side = repo.elsewhere()
    got = await asyncio.gather(*(git.newest(repo.checkout, b) for b in ("master", "side") * 4))
    assert got == [repo.target, side] * 4


async def test_fetches_into_one_checkout_take_turns(repo, monkeypatch):
    """Git walks all refs while it fetches: a ref made or removed meanwhile ends it with "bad object"."""
    side, real, busy, most = repo.elsewhere(), git.run, 0, 0

    async def counted(cwd, *args, **kw):
        nonlocal busy, most
        if args[0] not in ("fetch", "update-ref"):
            return await real(cwd, *args, **kw)
        busy += 1
        most = max(most, busy)
        try:
            await asyncio.sleep(0.01)
            return await real(cwd, *args, **kw)
        finally:
            busy -= 1

    monkeypatch.setattr(git, "run", counted)
    looks = [git.newest(repo.checkout, b) for b in ("master", "side")]
    looks += [git.compare(repo.checkout, "a" * 40, repo.target, "master") for _ in range(2)]
    got = await asyncio.gather(*looks)
    assert got[:2] == [repo.target, side]
    assert most == 1


async def test_a_waiting_plan_makes_room_when_only_taosmd_is_newer(farm_factory):
    async with farm_factory() as farm:
        store = farm.app.state.cluster_updates.store
        plan = {"scope": "cluster", "target": "a" * 40, "taosmd_target": "b" * 40, "controller_id": "c"}
        rows = [{"device_id": "w", "kind": "worker", "name": "w"}]
        first, made = await store.create(plan, rows)
        assert made and await store.set_plan(first["id"], status="waiting")
        same, made = await store.create(plan, rows)
        assert not made and same["id"] == first["id"]   # control: the same two versions
        newer, made = await store.create({**plan, "taosmd_target": "d" * 40}, rows)
        assert made and newer["taosmd_target"] == "d" * 40
        assert (await store.get(first["id"]))["status"] == "stopped"
