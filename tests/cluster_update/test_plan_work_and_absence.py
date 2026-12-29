"""Work goes first, a device that is off holds up nobody, and nobody goes backwards."""
from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest

from tinyagentos.cluster.worker_protocol import GpuLease
from tinyagentos.cluster_update import runner

pytestmark = pytest.mark.asyncio


def _lease(farm, worker: str, seconds: float = 600) -> str:
    cluster = farm.app.state.cluster_manager
    import time

    cluster._leases["l_1"] = GpuLease(  # noqa: SLF001
        lease_id="l_1", resource_id=f"{worker}:gpu-cuda-0", caller="job",
        expires_at=time.time() + seconds)
    return "l_1"


async def test_a_controller_that_has_the_target_is_not_touched(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")
        await farm.press()
        await farm.until("controller", "done")
        await one.order()
        assert farm.applied == []


async def test_a_running_job_ends_first(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")
        _lease(farm, "one")
        await farm.press()
        await farm.until("one", "finishing its work")
        for _ in range(5):
            assert await one.beat() is None, "an update was handed out under a running job"
        # no new job may start on it meanwhile
        claimed = await farm.app.state.cluster_manager.claim_lease("one:gpu-cuda-0", "other", 60)
        assert claimed is None
        farm.app.state.cluster_manager._leases.clear()  # noqa: SLF001
        assert (await one.order())["commit"] == repo.target


async def test_a_job_that_does_not_end_is_a_question_and_goes_on(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")
        lease = _lease(farm, "one", 100000)
        await farm.press()
        await farm.until("one", "finishing its work")
        farm.clock.ahead = 31 * 60
        await one.beat()
        row = await farm.until("one", "waits for a person")
        assert "work" in row["reason"]
        assert (await farm.plan())["status"] == "paused"
        cluster = farm.app.state.cluster_manager
        assert lease in cluster._leases, "the job was cut off"  # noqa: SLF001
        assert await one.beat() is None
        assert cluster.get_worker("one").status == "online", "it must take work again"


async def test_work_known_before_the_controller_restarted_still_counts(farm_factory, repo):
    async with farm_factory(real=True) as farm:
        one = await farm.worker("one")
        _lease(farm, "one", 600)
        await farm.press()
        await farm.until("controller", "updating")
        for _ in range(100):
            if farm.applied:
                break
            await asyncio.sleep(0.02)
        await farm.restart()   # leases live in memory only
        await one.beat()
        await farm.until("one", "finishing its work")
        assert await one.beat() is None
        farm.clock.ahead = 700
        assert (await one.order())["commit"] == repo.target


async def test_a_worker_that_is_off_does_not_hold_up_the_others(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        off = await farm.worker("off", load=0.0)
        on = await farm.worker("on", load=0.9)
        farm.app.state.cluster_manager.get_worker("off").status = "offline"
        await farm.press()
        await on.update_well()
        await farm.until("on", "done")
        assert (await farm.row("off"))["state"] == "waits until it is on"
        assert (await farm.until_plan("waiting"))["status"] == "waiting"
        # days later it is switched on, and gets the update by itself
        farm.clock.ahead = 3 * 86400
        await farm.quiet()
        await off.update_well()
        await farm.until_plan("done")


async def test_a_plan_older_than_two_weeks_is_stopped(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        off = await farm.worker("off")
        farm.app.state.cluster_manager.get_worker("off").status = "offline"
        await farm.press()
        await farm.until_plan("waiting")
        farm.clock.ahead = 15 * 86400
        assert (await farm.until_plan("stopped"))["reason"]
        assert await off.beat() is None


async def test_a_worker_with_something_newer_is_left_as_it_is(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        ahead = await farm.worker("ahead", load=0.0)
        behind = await farm.worker("behind", load=0.9)
        _lease(farm, "ahead")
        await farm.press()
        # while the plan is going, somebody brought it to a later release by hand
        order = await behind.order()
        ahead.commit = repo.commit("newer than the plan")
        await ahead.beat()
        await behind.take(order)
        await behind.come_back(repo.target)
        await farm.until("ahead", "done")
        assert (await farm.row("ahead"))["running"] == ahead.commit
        assert ahead.orders == [] and len(behind.orders) == 1


async def test_a_worker_on_another_line_stops_the_plan_and_asks(farm_factory, repo):
    side = repo.elsewhere()
    async with farm_factory(current=True) as farm:
        odd = await farm.worker("odd", commit=side)
        await farm.press()
        row = await farm.until("odd", "waits for a person")
        assert (await farm.plan())["status"] == "paused"
        assert row["reason"]
        assert await odd.beat() is None


async def test_a_worker_that_does_not_say_its_version_is_unknown_not_done(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        mute = await farm.worker("mute", commit=None, load=0.0)
        on = await farm.worker("on", load=0.9)
        await farm.press()
        row = await farm.until("mute", "waits for a person")
        assert row["running"] is None and "version" in row["reason"]
        assert await mute.beat() is None
        await on.update_well()          # it holds up nobody
        await farm.until("on", "done")
        # brought up to date by hand, it now says so, and the plan sees it
        mute.commit = repo.target
        await mute.beat()
        await farm.until_plan("done")


async def test_the_controllers_own_worker_is_one_row(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        same = farm.app.state.cluster_updates.machine = "same-computer"
        mine = await farm.worker("mine", machine=same)
        await farm.press()
        await mine.update_well()
        plan = await farm.until_plan("done")
        assert [d["kind"] for d in plan["devices"]] == ["controller"]
        assert len(mine.orders) == 1


async def test_a_worker_removed_from_the_cluster_is_left_out(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        await farm.worker("gone")
        farm.app.state.cluster_manager.get_worker("gone").status = "offline"
        await farm.press()
        await farm.until("gone", "waits until it is on")
        removed = await farm.client.delete("/api/cluster/workers/gone")
        assert removed.status_code == 200, removed.text
        await farm.until("gone", "left out")
        await farm.until_plan("done")


async def test_a_step_that_cannot_be_saved_does_not_keep_the_worker_from_work(farm_factory, repo, monkeypatch):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")
        updates, manager = farm.app.state.cluster_updates, farm.app.state.cluster_manager
        real, tried = updates.start_step, []

        async def full(*_a, **_k):
            tried.append("one" in manager.update_holds)
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(updates, "start_step", full)
        await farm.press()
        for _ in range(250):
            if tried:
                break
            await asyncio.sleep(0.02)
        await asyncio.sleep(0)
        assert tried and all(tried), "it was held at that moment"
        assert "one" not in manager.update_holds
        assert manager.get_worker("one").status == "online"
        monkeypatch.setattr(updates, "start_step", real)   # control: later it goes on
        monkeypatch.setattr(updates, "interval", 0.02)
        await one.update_well()


async def test_a_listener_that_fails_does_not_undo_a_saved_step(farm_factory, repo, monkeypatch):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")

        async def breaks(_event):
            raise RuntimeError("no listener")

        monkeypatch.setattr(farm.app.state.event_bus, "broadcast", breaks)
        await farm.press()
        await one.update_well()
        await farm.until("one", "done")


async def test_draining_cannot_be_cancelled_during_the_update(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")
        manager = farm.app.state.cluster_manager
        url = "/api/cluster/workers/one/cancel-drain"
        await farm.press()
        await one.take(await one.order())
        got = await farm.client.post(url)
        assert got.status_code == 409 and "update" in got.json()["error"]
        assert manager.get_worker("one").status == "draining"
        assert manager.get_workers_for_capability("chat") == [], "work would go to it before its check"
        await one.come_back(repo.target)
        await farm.until("one", "done")
        # control: outside an update it can be cancelled as before
        await manager.drain_worker("one", graceful=True)
        assert (await farm.client.post(url)).status_code == 200
        assert manager.get_worker("one").status == "online"


@pytest.mark.parametrize("taken", [False, True])
async def test_a_new_computer_under_an_old_name_never_gets_its_order(farm_factory, repo, monkeypatch, taken):
    """Removed during its update, then another computer is paired with the same name."""
    async with farm_factory(current=True) as farm:
        updates, manager = farm.app.state.cluster_updates, farm.app.state.cluster_manager
        old = await farm.worker("one")
        await farm.press()
        order = await old.order()
        if taken:
            await old.take(order)
        # The heartbeat must hold it back by itself: from here on no look of the loop is on its way.
        looks, looked = [], runner.tick

        async def no_look(_updates):
            looks.append(1)

        monkeypatch.setattr(runner, "tick", no_look)
        while len(looks) < 2:
            await asyncio.sleep(0.01)
        assert (await farm.client.delete("/api/cluster/workers/one")).status_code == 200
        new = await farm.worker("one")
        assert new.key != old.key
        assert await new.beat() is None and new.orders == []
        assert (await farm.row("one"))["state"] in ("updating", "finishing its work"), "nobody closed the row yet"
        await looked(updates)
        row = await farm.row("one")
        assert row["state"] == "left out", row
        assert "one" not in manager.update_holds
        await new.beat()
        assert manager.get_worker("one").status == "online", "the new computer takes work"


async def test_a_worker_that_is_gone_during_the_check_does_not_stop_the_loop(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        updates, manager = farm.app.state.cluster_updates, farm.app.state.cluster_manager
        one = await farm.worker("one")
        await farm.press()
        await one.take(await one.order())
        real = manager.get_worker
        manager.get_worker = lambda name: None if name == "one" else real(name)
        try:
            one.commit, one.boot = repo.target, "b" * 32
            one.request = {**one.request, "state": "success"}
            updates.reports["one"] = replace(updates.reports["one"], commit=repo.target, boot="b" * 32,
                                             order=one.request)
            await farm.until("one", "checking")
            await runner.tick(updates)   # must not raise
            farm.clock.ahead += 6 * 60
            await farm.until("one", "failed")
        finally:
            manager.get_worker = real


async def test_a_held_worker_that_went_offline_says_it_is_being_updated(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")
        await farm.press()
        await one.take(await one.order())
        manager = farm.app.state.cluster_manager
        manager.get_worker("one").status = "offline"   # as the monitor does with an idle draining one
        got = await farm.client.post("/api/cluster/workers/one/cancel-drain")
        assert got.status_code == 409 and got.json()["code"] == "update_held", got.text
        gone = await farm.client.post("/api/cluster/workers/nobody/cancel-drain")
        assert gone.status_code == 404
