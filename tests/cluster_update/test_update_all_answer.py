"""The old update-all route: the same answers, now from the one plan (workers only)."""
from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.asyncio

URL = "/api/cluster/workers/update-all"


async def _job(farm, job_id: str, *states: str) -> dict:
    job = {}
    for _ in range(250):
        got = await farm.client.get(f"{URL}/{job_id}")
        assert got.status_code == 200, got.text
        job = got.json()
        if job["status"] in states:
            return job
        await asyncio.sleep(0.02)
    raise AssertionError(job)


async def test_updates_workers_only_and_keeps_its_answer(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one", load=0.1)
        two = await farm.worker("two", load=0.9)
        await farm.worker("off")
        farm.app.state.cluster_manager.get_worker("off").status = "offline"
        started = await farm.client.post(URL)
        assert started.status_code == 202 and set(started.json()) == {"job_id", "status"}
        assert started.json()["status"] == "running"
        job_id = started.json()["job_id"]
        job = await _job(farm, job_id, "running")
        assert set(job) == {"job_id", "status", "updated", "failed", "skipped", "total_targets",
                            "created_at", "completed_at"}
        await one.update_well()
        await two.update_well()
        job = await _job(farm, job_id, "completed")
        assert job["updated"] == ["one", "two"] and job["failed"] == []
        assert "off" in job["skipped"] and job["total_targets"] == 2
        assert job["completed_at"]
        assert farm.applied == [], "the controller is not part of update-all"


async def test_a_failure_ends_the_job_and_the_next_worker_is_untouched(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one", load=0.1)
        two = await farm.worker("two", load=0.9)
        job_id = (await farm.client.post(URL)).json()["job_id"]
        order = await one.order()
        await one.take(order)
        await one.come_back(repo.old, "rollback", "it did not start")
        job = await _job(farm, job_id, "failed", "completed")
        assert job["status"] == "failed" and job["updated"] == []
        assert job["failed"][0]["name"] == "one" and "did not start" in job["failed"][0]["error"]
        assert await two.beat() is None


async def test_nothing_to_do_keeps_its_own_answer(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        got = await farm.client.post(URL)
        assert got.status_code == 202
        body = got.json()
        assert (body["updated"], body["failed"], body["total_targets"]) == ([], [], 0)
        assert "No online remote workers" in body["message"]
        assert await farm.plan() is None


async def test_unknown_job(farm_factory):
    async with farm_factory() as farm:
        assert (await farm.client.get(f"{URL}/does-not-exist")).status_code == 404


async def test_a_member_may_not_start_it(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        await farm.worker("one")
        async with farm.as_member() as member:
            assert (await member.post(URL)).status_code == 403
        assert await farm.plan() is None
        assert "job_id" in (await farm.client.post(URL)).json()   # control


async def test_a_worker_that_takes_no_work_right_now_is_neither_skipped_nor_a_target(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")
        busy = await farm.worker("busy")
        farm.app.state.cluster_manager.get_worker("busy").status = "draining"
        job_id = (await farm.client.post(URL)).json()["job_id"]
        await one.update_well()
        job = await _job(farm, job_id, "completed", "failed")
        assert job["status"] == "completed" and job["updated"] == ["one"]
        assert "busy" not in job["skipped"] and job["total_targets"] == 1
        assert busy.orders == [], "it was not told to update"


async def test_an_error_inside_a_step_does_not_end_the_job(farm_factory, repo, monkeypatch):
    from tinyagentos.cluster_update import worker as steps
    real, calls = steps.ready, []

    async def breaks_once(*args):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("something unexpected")
        return await real(*args)

    monkeypatch.setattr(steps, "ready", breaks_once)
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")
        job_id = (await farm.client.post(URL)).json()["job_id"]
        await one.update_well()
        job = await _job(farm, job_id, "completed", "failed")
        assert job["status"] == "completed" and job["updated"] == ["one"]
        assert len(calls) > 1, "the error was really met"


async def test_a_worker_that_was_off_is_not_updated_by_a_job_that_has_ended(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")
        off = await farm.worker("off")
        manager = farm.app.state.cluster_manager
        manager.get_worker("off").status = "offline"
        job_id = (await farm.client.post(URL)).json()["job_id"]
        await one.update_well()
        await _job(farm, job_id, "completed")
        manager.get_worker("off").status = "online"   # it is switched on again
        await farm.quiet()
        assert await off.beat() is None and off.orders == []
        job = await _job(farm, job_id, "completed")
        assert job["skipped"] == ["off"] and job["updated"] == ["one"] and job["total_targets"] == 1


async def test_a_plan_that_is_going_is_only_given_back_when_it_does_what_was_asked(farm_factory, repo):
    """The whole cluster is being updated: this route never hands that plan out as its own."""
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one", load=0.1)
        two = await farm.worker("two", load=0.9)
        assert (await farm.press()).status_code == 202
        got = await farm.client.post(URL)
        assert got.status_code == 409 and got.json()["code"] == "other_update_going", got.text
        await one.update_well()
        await two.update_well()
        await farm.until_plan("done")


async def test_a_second_press_gives_back_the_same_job(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")
        job_id = (await farm.client.post(URL)).json()["job_id"]
        assert (await farm.client.post(URL)).json()["job_id"] == job_id
        await farm.worker("new")   # not in that plan: the job would never update it
        got = await farm.client.post(URL)
        assert got.status_code == 409 and got.json()["code"] == "other_update_going"
        await one.update_well()
        await _job(farm, job_id, "completed")


async def test_a_second_press_while_the_only_worker_is_held_gives_back_the_job(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")
        job_id = (await farm.client.post(URL)).json()["job_id"]
        await one.take(await one.order())
        assert farm.app.state.cluster_manager.get_worker("one").status == "draining"
        got = await farm.client.post(URL)
        assert got.status_code == 202 and got.json().get("job_id") == job_id, got.text
        await one.come_back(repo.target)
        await _job(farm, job_id, "completed")


async def test_a_held_worker_of_the_whole_update_is_not_nothing_to_do(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")
        await farm.press()
        await one.take(await one.order())
        got = await farm.client.post(URL)
        assert got.status_code == 409 and got.json()["code"] == "other_update_going", got.text


@pytest.mark.parametrize("held", [False, True])
async def test_a_job_for_an_earlier_version_is_not_given_back(farm_factory, repo, held):
    """The controller came back on a newer version while the job was going."""
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one")
        job_id = (await farm.client.post(URL)).json()["job_id"]
        if held:
            await one.take(await one.order())
        farm.app.state.cluster_updates.running = "f" * 40
        got = await farm.client.post(URL)
        assert got.status_code == 409 and got.json()["code"] == "other_update_going", got.text
        assert (await farm.client.get(f"{URL}/{job_id}")).status_code == 200
