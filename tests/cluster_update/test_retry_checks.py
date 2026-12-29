"""Trying again after a failed check is a new check against what the device
offered before the whole update, never a look at the version alone."""
from __future__ import annotations

import pytest

from tinyagentos.cluster.worker_protocol import WorkerInfo

pytestmark = pytest.mark.asyncio
RETRY = "/api/updates/plan/retry"


async def _late(farm, *workers) -> None:
    """More than the time a check may take goes by; the workers go on sending."""
    farm.clock.ahead += 6 * 60
    for worker in workers:
        await worker.beat()


async def _comes_back(farm, worker, repo, **lost) -> None:
    await worker.take(await worker.order())
    for what, left in lost.items():
        setattr(worker, what, left)
    await worker.come_back(repo.target)


@pytest.mark.parametrize("what, before, after, named", [
    ("backends", ("chat:1", "speech:1"), ["chat:1"], "speech:1"),
    ("capabilities", ("chat", "app-streaming"), ["chat"], "app-streaming"),
])
async def test_a_worker_that_still_misses_something_is_not_done_by_a_retry(
        farm_factory, repo, what, before, after, named):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one", load=0.1, **{what: before})
        two = await farm.worker("two", load=0.9)
        await farm.press()
        await _comes_back(farm, one, repo, **{what: after})
        await farm.until("one", "checking")
        await _late(farm, one, two)
        assert named in (await farm.until("one", "failed"))["reason"]
        assert (await farm.client.post(RETRY, json={})).status_code == 200
        await farm.quiet()
        await one.beat()
        assert (await farm.row("one"))["state"] != "done", "the version alone was taken for the proof"
        assert await two.beat() is None
        # it gets the order again, still misses it, and fails against the FIRST list
        await one.take(await one.order())
        await one.come_back(repo.target)
        await farm.until("one", "checking")
        await _late(farm, one, two)
        row = await farm.until("one", "failed")
        assert named in row["reason"] and row["went_back"] is False
        # control: with everything back a retry ends well and the next one starts
        assert (await farm.client.post(RETRY, json={})).status_code == 200
        await _comes_back(farm, one, repo, **{what: list(before)})
        await farm.until("one", "done")
        assert await two.order()


async def test_a_worker_somebody_brought_further_by_hand_is_checked_and_not_set_back(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one", backends=("chat:1", "speech:1"))
        await farm.press()
        await _comes_back(farm, one, repo, backends=["chat:1"])
        await farm.until("one", "checking")
        await _late(farm, one)
        await farm.until("one", "failed")
        one.commit = repo.commit("newer, by hand")
        await one.beat()
        await farm.client.post(RETRY, json={})
        row = await farm.until("one", "waits for a person")
        assert "speech:1" in row["reason"] and len(one.orders) == 1
        one.backends = ["chat:1", "speech:1"]
        await one.beat()
        await farm.client.post(RETRY, json={})
        await farm.until("one", "done")
        assert len(one.orders) == 1


def _offers(farm, *names: str, capabilities: tuple = ()) -> None:
    farm.app.state.cluster_manager._workers["local"] = WorkerInfo(  # noqa: SLF001
        name="local", url="http://local.invalid", capabilities=list(capabilities),
        backends=[{"name": n, "status": "ok"} for n in names])


@pytest.mark.parametrize("left, named", [
    ({"names": (), "capabilities": ("chat",)}, "chat:1"),
    ({"names": ("chat:1",), "capabilities": ()}, "capability chat"),
])
async def test_a_controller_that_still_misses_something_is_not_done_by_a_retry(farm_factory, repo, left, named):
    async with farm_factory() as farm:
        _offers(farm, "chat:1", capabilities=("chat",))
        one = await farm.worker("one")
        await farm.press()
        await farm.until("controller", "updating")
        await farm.restart()
        _offers(farm, *left["names"], capabilities=left["capabilities"])
        await farm.until("controller", "checking")
        await _late(farm, one)
        assert named in (await farm.until("controller", "failed"))["reason"]
        assert (await farm.client.post(RETRY, json={})).status_code == 200
        await farm.quiet()
        assert (await farm.row("controller"))["state"] == "checking"
        assert await one.beat() is None and farm.applied == [repo.target], "nothing is installed again for a check"
        _offers(farm, "chat:1", capabilities=("chat",))
        await farm.until("controller", "done")
        assert await one.order()


async def test_no_new_job_from_the_order_until_the_check_is_over(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")

        async def job():
            return await farm.app.state.cluster_manager.claim_lease("one:gpu-cuda-0", "job", 60)

        await farm.press()
        await one.take(await one.order())
        await one.beat("update-available")   # what the update said on its way until now
        assert await job() is None, "a job got in under the update"
        one.commit, one.boot = repo.target, "second-start"
        await one.register()                 # the first thing after its restart
        assert await job() is None, "a job got in between its restart and its check"
        await one.beat()
        await farm.until("one", "checking")
        assert await job() is None
        one.request = {**one.request, "state": "success"}
        await one.beat()
        await farm.until("one", "done")
        assert await job() is not None       # control


async def test_the_hold_is_there_again_after_a_restart_of_the_controller(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")
        await farm.press()
        await one.take(await one.order())
        await farm.restart()
        await one.register()
        assert await farm.app.state.cluster_manager.claim_lease("one:gpu-cuda-0", "job", 60) is None
        await one.come_back(repo.target)
        await farm.until("one", "done")
        assert await farm.app.state.cluster_manager.claim_lease("one:gpu-cuda-0", "job", 60) is not None
