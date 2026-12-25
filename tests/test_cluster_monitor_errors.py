"""The cluster monitor loop keeps its pace when a pass fails (tsk-s5agxg).

A pass that raised before its first await used to start again at once and
took the whole event loop. The fault here is raised a limited number of
times, so the old code fails these tests instead of hanging them.
"""
from __future__ import annotations

import asyncio
import logging

import pytest

from tinyagentos.cluster import manager as manager_module
from tinyagentos.cluster.manager import ClusterManager
from tinyagentos.cluster.worker_protocol import WorkerInfo

pytestmark = [pytest.mark.asyncio, pytest.mark.timeout(20)]

LOGGER = "tinyagentos.cluster.monitor_error"
LIMIT = 50


class Workers(dict):
    """A worker list whose reading fails while ``faults`` holds errors."""

    def __init__(self, faults):
        super().__init__()
        self.faults = list(faults)
        self.passes = 0

    def values(self):
        self.passes += 1
        if self.faults:
            raise self.faults.pop(0)
        return super().values()


class Pace:
    """Stands in for the loop's sleep: each wait lasts until ``step()``."""

    def __init__(self):
        self.asked = []
        self._gate = asyncio.Semaphore(0)

    async def sleep(self, seconds):
        self.asked.append(seconds)
        await self._gate.acquire()

    async def step(self):
        self._gate.release()
        await settle()


async def settle():
    for _ in range(20):
        await asyncio.sleep(0)


@pytest.fixture
def pace(monkeypatch):
    pace = Pace()

    class Asyncio:
        sleep = staticmethod(pace.sleep)

        def __getattr__(self, name):
            return getattr(asyncio, name)

    monkeypatch.setattr(manager_module, "asyncio", Asyncio())
    return pace


async def run_loop(workers):
    mgr = ClusterManager()
    mgr._workers = workers
    task = asyncio.create_task(mgr._monitor_loop())
    await settle()
    return task


async def end(task):
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


def silent_worker():
    worker = WorkerInfo(name="silent", url="http://localhost:9000", platform="linux")
    worker.status = "online"
    worker.last_heartbeat = 0
    return worker


async def test_a_failed_pass_waits_before_the_next_one(pace):
    workers = Workers(RuntimeError("list broken") for _ in range(LIMIT))
    task = await run_loop(workers)

    assert workers.passes == 1
    assert pace.asked == [5]

    await pace.step()
    assert workers.passes == 2
    assert pace.asked == [5, 5]
    await end(task)


async def test_a_pass_that_works_waits_once(pace):
    workers = Workers([])
    task = await run_loop(workers)

    assert workers.passes == 1
    assert pace.asked == [5]
    await end(task)


async def test_the_loop_does_its_work_again_when_the_fault_is_gone(pace):
    workers = Workers([RuntimeError("list broken")])
    worker = silent_worker()
    workers["silent"] = worker
    task = await run_loop(workers)
    assert worker.status == "online"

    await pace.step()
    assert worker.status == "offline"
    await end(task)


async def test_cancelling_during_the_wait_after_an_error_ends_the_loop(pace):
    workers = Workers(RuntimeError("list broken") for _ in range(LIMIT))
    task = await run_loop(workers)
    assert pace.asked == [5]

    await end(task)
    assert workers.passes == 1


async def test_cancelling_inside_a_pass_ends_the_loop(pace):
    workers = Workers([])
    mgr = ClusterManager()
    mgr._workers = workers
    async with mgr._lease_lock:
        task = asyncio.create_task(mgr._monitor_loop())
        await settle()
        assert pace.asked == []
        await end(task)


async def test_the_same_error_again_is_one_line_until_a_pass_works(pace, caplog):
    caplog.set_level(logging.ERROR, logger=LOGGER)
    workers = Workers(
        [
            RuntimeError("broken at 1"),
            RuntimeError("broken at 2"),
            ValueError("other"),
            RuntimeError("broken at 4"),
        ]
    )
    task = await run_loop(workers)
    for _ in range(3):
        await pace.step()

    records = [r for r in caplog.records if r.name == LOGGER]
    assert [bool(r.exc_info) for r in records] == [True, False, True, False]
    assert records[1].getMessage() == (
        "Monitor loop iteration error again: RuntimeError: broken at 2"
    )

    await pace.step()  # a pass that works
    workers.faults = [ValueError("other")]
    await pace.step()

    records = [r for r in caplog.records if r.name == LOGGER]
    assert [bool(r.exc_info) for r in records] == [True, False, True, False, True]
    await end(task)
