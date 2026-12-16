"""Engine restart: the hold it takes over and the card locks it takes, through the restart route.

- A resident engine (strata-ctl) left held by a finished job of this queue is taken over
  with that job's holder: strata-ctl refuses any other holder with a 409.
- A card lock taken while the restart reads its ledger holder makes the restart a refusal
  (never a wait on that card), and a cancelled restart leaves no card lock held.
"""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from helpers.gpu_card_fixtures import probe_for
from helpers.gpu_queue_fakes import World
from test_gpu_subjects import ADMIN, _client, _ctl_calls, _restart_rig
from tinyagentos.gpu_broker.engine_restart import RestartRefused, restart_engine


@pytest.fixture(autouse=True)
def _queue_on(monkeypatch):
    monkeypatch.setenv("TAOS_GPU_QUEUE", "on")


class _StrictStrata(World):
    """strata-ctl that, like the real one, answers 409 to an unload or load by a holder other than its own."""

    def strata_handler(self, req):
        holder = json.loads(req.content).get("holder") if req.content else None
        if req.url.path in ("/engine/unload", "/engine/load") and self.holder and holder != self.holder:
            self.note("strata", "refused", holder)
            return httpx.Response(409, json={"error": f"held by {self.holder}"})
        return super().strata_handler(req)


async def _finished_job(broker, engine: str) -> str:
    job_id = await broker.store.create_job(prompt="p", size="1x1", chat_ref=None, agent=None, user_id="u",
                                           engine=engine)
    await broker.store.update_job(job_id, status="done")
    return job_id


@pytest.mark.asyncio
async def test_a_resident_engine_left_held_by_a_finished_job_is_restarted_with_that_holder(tmp_path, monkeypatch):
    app, broker, w = await _restart_rig(tmp_path, monkeypatch, world=_StrictStrata(managed=True))
    job_id = await _finished_job(broker, "chat")
    w.strata, w.holder = "unloaded", job_id  # the job unloaded strata for its swap and never gave it back
    async with _client(app) as c:
        r = await c.post("/api/gpu/subjects/engine/chat/restart", headers=ADMIN)
    assert r.status_code == 200, r.text
    assert r.json()["restarted"] is True and r.json()["ready"] is True
    assert [c for c in w.calls if c[0] == "strata" and c[1] in ("unload", "load", "refused")] == [
        ("strata", "unload", job_id), ("strata", "load", job_id)]
    assert not any(lock.locked() for lock in broker._locks.values())


@pytest.mark.asyncio
async def test_a_resident_engine_held_with_no_holder_named_is_never_overridden(tmp_path, monkeypatch):
    class _Anon(World):
        def strata_handler(self, req):
            if req.url.path == "/engine/status":
                return httpx.Response(200, json={"state": "unloaded", "held": True, "holder": None})
            return super().strata_handler(req)

    app, broker, w = await _restart_rig(tmp_path, monkeypatch, world=_Anon(managed=True))
    async with _client(app) as c:
        r = await c.post("/api/gpu/subjects/engine/chat/restart", headers=ADMIN)
    assert r.status_code == 409, r.text
    assert "did not start" in r.json()["detail"]
    assert _ctl_calls(w) == []


def _take_a_card_during_the_holder_read(broker, dev_uuid: str) -> asyncio.Lock:
    """The ledger names a finished job, so the restart reads it from the store; while it does, a job
    of the queue takes *dev_uuid*'s lock (the window between the busy check and the acquires)."""
    lock = broker.lock_for(dev_uuid)
    real_get_job = broker.store.get_job

    async def get_job(job_id):
        await lock.acquire()
        return await real_get_job(job_id)
    broker.store.get_job = get_job
    return lock


@pytest.mark.asyncio
async def test_a_card_taken_while_the_restart_reads_its_holder_is_a_refusal_not_a_wait(tmp_path, monkeypatch):
    app, broker, w = await _restart_rig(tmp_path, monkeypatch, cards="two_mixed")
    first, second = probe_for("two_mixed")()
    broker.ledger.engine("managed", "ready", await _finished_job(broker, "managed"))
    taken = _take_a_card_during_the_holder_read(broker, second.uuid)
    w.comfy_running = True
    try:
        async with _client(app) as c:
            r = await asyncio.wait_for(c.post("/api/gpu/subjects/engine/managed/restart", headers=ADMIN), 5)
        assert r.status_code == 409, r.text
        assert second.name in r.json()["detail"]
        assert not broker.lock_for(first.uuid).locked()  # the restart took no card
        assert _ctl_calls(w) == []
    finally:
        taken.release()


@pytest.mark.asyncio
async def test_a_cancelled_restart_leaves_no_card_lock_held(tmp_path, monkeypatch):
    app, broker, w = await _restart_rig(tmp_path, monkeypatch, cards="two_mixed")
    first, second = probe_for("two_mixed")()
    broker.ledger.engine("managed", "ready", await _finished_job(broker, "managed"))
    taken = _take_a_card_during_the_holder_read(broker, second.uuid)
    w.comfy_running = True
    task = asyncio.create_task(restart_engine(broker, "managed"))
    for _ in range(50):  # let it run to wherever it stops: a refusal, or a wait on the taken card
        await asyncio.sleep(0.01)
    task.cancel()
    try:
        await task
    except (asyncio.CancelledError, RestartRefused):
        pass
    taken.release()
    assert not any(lock.locked() for lock in broker._locks.values())


@pytest.mark.asyncio
async def test_a_restart_cancelled_while_it_holds_the_card_gives_the_card_back(tmp_path, monkeypatch):
    app, broker, w = await _restart_rig(tmp_path, monkeypatch)
    card = probe_for("one_nvidia")()[0]
    inside = asyncio.Event()

    async def stuck_status():  # the ctl's first answer after the card is taken never comes
        inside.set()
        await asyncio.Event().wait()
    monkeypatch.setattr(broker.adapters["chat"], "status", stuck_status)
    task = asyncio.create_task(restart_engine(broker, "chat"))
    await asyncio.wait_for(inside.wait(), 5)
    assert broker.lock_for(card.uuid).locked()  # the restart holds the card now
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not broker.lock_for(card.uuid).locked()
    assert _ctl_calls(w) == []
