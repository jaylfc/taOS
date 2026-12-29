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
