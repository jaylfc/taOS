"""The plan goes controller first, then one worker at a time, and "done" is proven."""
from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.asyncio


async def _controller_updated(farm):
    """Press, let the controller install, restart it: the state every worker test starts in."""
    pressed = await farm.press()
    assert pressed.status_code == 202, pressed.text
    await farm.until("controller", "updating")
    for _ in range(100):
        if farm.applied:
            break
        await asyncio.sleep(0.02)
    await farm.restart()


async def test_controller_then_workers_one_by_one(farm_factory, repo):
    async with farm_factory(real=True) as farm:
        one = await farm.worker("one", load=0.1)
        two = await farm.worker("two", load=0.9)
        await _controller_updated(farm)
        await one.beat()
        await two.beat()

        order = await one.order()
        assert order["commit"] == repo.target
        assert await two.beat() is None, "two was touched while one was still updating"
        await one.take(order)
        await one.come_back(repo.target)
        await farm.until("one", "done")

        await two.update_well()
        plan = await farm.until_plan("done")
        assert {d["name"]: d["state"] for d in plan["devices"] if d["kind"] == "worker"} == {
            "one": "done", "two": "done"}
        assert farm.applied == [repo.target], "the controller was updated more than once"
        assert [len(w.orders) for w in (one, two)] == [1, 1]


async def test_no_worker_is_touched_before_the_controller_is_back(farm_factory):
    async with farm_factory(real=True) as farm:
        one = await farm.worker("one")
        await farm.press()
        await farm.until("controller", "updating")
        for _ in range(5):
            assert await one.beat() is None
        # control: the same worker is told once the controller came back
        await farm.restart()
        assert (await one.order())["commit"]


async def test_restart_twice_goes_on_once(farm_factory, repo):
    """A third start finds the plan where it is: nothing is done a second time."""
    async with farm_factory(real=True) as farm:
        one = await farm.worker("one")
        await _controller_updated(farm)
        order = await one.order()
        await one.take(order)
        await farm.restart()
        again = await one.beat()
        assert again is None or again["id"] == order["id"], "a second order for the same update"
        await one.come_back(repo.target)
        await farm.until_plan("done")
        assert farm.applied == [repo.target]


async def test_controller_back_on_its_old_version_stops_everything(farm_factory, repo):
    async with farm_factory(real=True) as farm:
        one = await farm.worker("one")

        async def nothing_changed(commit, taosmd_commit):
            farm.applied.append(commit)
            return {"status": "restarting"}

        farm.app.state.cluster_updates.apply_controller = nothing_changed
        await _controller_updated(farm)
        row = await farm.until("controller", "failed")
        assert row["went_back"] is True and row["running"] == repo.running
        assert (await farm.plan())["status"] == "paused"
        for _ in range(5):
            assert await one.beat() is None
        assert (await farm.row("one"))["state"] == "waiting"


async def test_controller_update_that_does_not_apply_pauses(farm_factory):
    async with farm_factory() as farm:
        one = await farm.worker("one")
        farm.apply_error = "Fetch failed"
        await farm.press()
        row = await farm.until("controller", "failed")
        assert "Fetch failed" in row["reason"]
        assert await one.beat() is None


async def test_controller_that_never_restarts_is_not_called_done(farm_factory):
    async with farm_factory() as farm:
        await farm.press()
        await farm.until("controller", "updating")
        await farm.quiet()
        assert (await farm.row("controller"))["state"] == "updating"
        farm.clock.ahead = 3600
        assert "restart" in (await farm.until("controller", "failed"))["reason"]


@pytest.mark.parametrize("how", ["old version", "said rollback", "silent", "lost a service"])
async def test_a_worker_that_does_not_come_back_right_stops_the_rest(farm_factory, repo, how):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one", load=0.1, backends=("chat:1", "voice:2"))
        two = await farm.worker("two", load=0.9)
        await farm.press()
        await one.beat()
        await two.beat()
        order = await one.order()
        await one.take(order)

        if how == "old version":
            await one.come_back(repo.old, outcome=None)
            assert (await farm.row("one"))["state"] != "done"
            farm.clock.ahead = 300
            await one.beat()
        elif how == "said rollback":
            await one.come_back(repo.old, "rollback", "health check failed")
        elif how == "silent":
            farm.clock.ahead = 1200
        else:
            one.backends = ["chat:1"]
            await one.come_back(repo.target)
            await farm.quiet()
            assert (await farm.row("one"))["state"] == "checking"
            farm.clock.ahead = 400
            await one.beat()

        row = await farm.until("one", "failed")
        assert row["went_back"] is {"old version": True, "said rollback": True, "silent": None,
                                    "lost a service": False}[how]
        if how == "lost a service":
            assert "voice:2" in row["reason"]
        if how == "silent":
            assert "unknown" in row["reason"]
        assert (await farm.plan())["status"] == "paused"
        for _ in range(5):
            assert await two.beat() is None, "a later device was touched after a failure"


async def test_sent_is_not_done(farm_factory, repo):
    """The new version alone is not enough: the worker must say it is healthy."""
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")
        await farm.press()
        order = await one.order()
        await one.take(order)
        await farm.quiet()
        assert (await farm.row("one"))["state"] == "updating"
        await one.come_back(repo.target, outcome=None)
        await farm.quiet()
        assert (await farm.row("one"))["state"] == "checking"
        # control: with its health answer the same worker is done
        one.request = {**one.request, "state": "success"}
        await one.beat()
        await farm.until("one", "done")
