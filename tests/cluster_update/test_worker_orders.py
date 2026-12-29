"""Whose order the worker takes, and that a full disk never stands in the way
of undoing an update."""
from __future__ import annotations

import asyncio
import json
import threading
import time
from pathlib import Path

import pytest

import tinyagentos.worker.self_update as su
from tinyagentos.atomic_io import atomic_write_text
from tinyagentos.worker import update_requests

from .orders_for_tests import ID, KEY, order

pytestmark = pytest.mark.asyncio
TRIGGER = "update-trigger.json"


async def _hand_over(agent, what) -> bool:
    """One heartbeat whose answer carries *what*; was it taken?"""
    trigger = agent._state_dir / TRIGGER
    trigger.unlink(missing_ok=True)
    agent.answer = {"generation": 1, "update_request": what}
    assert await agent.heartbeat() == 200
    return trigger.exists()


def _unsigned() -> dict:
    return {k: v for k, v in order().items() if k not in ("timestamp", "signature")}


@pytest.mark.parametrize("what", [
    pytest.param(_unsigned, id="unsigned"),
    pytest.param(lambda: order(key=b"x" * 32), id="another key"),
    pytest.param(lambda: order(name="two"), id="meant for another worker"),
    pytest.param(lambda: order(commit="b" * 40, signature=order()["signature"]), id="another commit"),
    pytest.param(lambda: {**order(), "branch": "side"}, id="another branch"),
    pytest.param(lambda: {**order(), "id": "p1:0:2"}, id="another id"),
    pytest.param(lambda: {**order(), "timestamp": str(int(time.time()) - 4000)}, id="another time"),
    pytest.param(lambda: {**order(), "signature": 5}, id="not a text"),
])
async def test_only_an_order_signed_for_this_worker_is_taken(agent, what):
    assert not await _hand_over(agent, what())
    assert await _hand_over(agent, order())   # control


async def test_an_old_signed_order_is_not_taken(agent, monkeypatch):
    real = time.time
    monkeypatch.setattr("tinyagentos.worker.pairing.time.time", lambda: real() - 4000)
    old = order()
    monkeypatch.undo()
    agent._signing_key = b"k" * 32
    assert update_requests.check(old, "one", b"k" * 32)
    assert not update_requests.check(order(), "one", b"k" * 32)   # control


async def test_an_order_that_has_ended_is_not_taken_again(agent):
    first = order()
    assert await _hand_over(agent, first)
    await update_requests.settle(agent._state_dir, "failed", "x")
    second = order(ident="p1:0:2")
    assert await _hand_over(agent, second)
    await update_requests.settle(agent._state_dir, "success")
    assert not await _hand_over(agent, first), "an order from before was played again"
    assert not await _hand_over(agent, second)
    assert await _hand_over(agent, order(ident="p1:0:3"))   # control


# -- the disk is full ----------------------------------------------------------

def _full_disk(monkeypatch):
    def refuse(*_a, **_k):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(update_requests, "atomic_write_text", refuse)


@pytest.fixture
def steps(monkeypatch):
    """The update's steps played; what was called, in order."""
    called, works = [], {"update_dependencies": True, "restart_service": True, "run_health_check": True}

    def play(name, answer):
        async def step(*_a, **_k):
            called.append(name)
            return {**answer, "ok": works.get(name, answer.get("ok"))}
        monkeypatch.setattr(su, name, step)

    play("create_checkpoint", {"ok": True, "checkpoint_tag": "tag", "git_sha": "a" * 40})
    for name in ("pull_update", "update_dependencies", "run_migrations", "restart_service",
                 "rollback_to_checkpoint", "run_health_check"):
        play(name, {"ok": True, "output": "x"})

    async def no_answer(**_k):
        return 0

    async def git(_args, **_k):
        return 0, "b" * 40

    monkeypatch.setattr(su, "signal_update_outcome", no_answer)
    monkeypatch.setattr(su, "_run_git", git)
    monkeypatch.setattr(su, "POST_RESTART_GRACE_PERIOD", 0)
    return called, works


@pytest.mark.parametrize("broken", ["update_dependencies", "restart_service"])
async def test_an_update_is_undone_although_its_end_cannot_be_written(agent, steps, monkeypatch, broken):
    called, works = steps
    works[broken] = False
    assert await _hand_over(agent, order())
    _full_disk(monkeypatch)
    assert await agent._check_update_trigger() is True
    assert "rollback_to_checkpoint" in called
    assert agent._lifecycle_status is None, "it stays drained"
    assert not (agent._state_dir / "update-trigger.claimed.json").exists()
    # it is still said, from memory, as long as this process runs
    await agent.heartbeat()
    assert agent.sent[-1]["update_state"]["request"]["state"] == "failed"


@pytest.mark.parametrize("stale", [False, True])
async def test_a_bad_start_is_undone_although_its_end_cannot_be_written(agent, steps, monkeypatch, stale):
    called, works = steps
    works["run_health_check"] = False
    assert await _hand_over(agent, order("b" * 40))
    su._write_update_marker(agent._state_dir, "tag", "a" * 40, "b" * 40)
    if stale:
        monkeypatch.setattr(su, "_marker_age_seconds", lambda _m: 1e9)
    _full_disk(monkeypatch)
    await su.post_update_startup("http://controller.invalid:1", agent, agent._state_dir)
    assert "rollback_to_checkpoint" in called


async def test_an_error_in_the_update_ends_the_drain(agent, monkeypatch):
    async def breaks(**kw):
        await kw["agent"].initiate_self_drain()
        raise RuntimeError("boom")

    monkeypatch.setattr(su, "run_full_update", breaks)
    assert await _hand_over(agent, order())
    _full_disk(monkeypatch)
    assert await agent._check_update_trigger() is True
    assert agent._lifecycle_status is None


async def test_giving_up_ends_the_drain_although_it_cannot_be_written(agent, monkeypatch):
    assert await _hand_over(agent, order())
    (agent._state_dir / TRIGGER).replace(agent._state_dir / "update-trigger.claimed.json")
    claimed = agent._state_dir / "update-trigger.claimed.json"
    claimed.write_text(json.dumps({**json.loads(claimed.read_text()), "attempts": 99}))
    agent._lifecycle_status = "draining"
    _full_disk(monkeypatch)
    assert await agent._check_update_trigger() is False
    assert agent._lifecycle_status is None and not claimed.exists()


# -- the worker stops at a bad moment --------------------------------------------

def _saved(state_dir: Path, state: str = "accepted") -> None:
    state_dir.joinpath("update-request.json").write_text(json.dumps(
        {"id": ID, "commit": "a" * 40, "branch": "feat/x", "state": state, "reason": ""}))


async def test_an_order_kept_without_its_trigger_is_carried_out_after_the_start(agent, monkeypatch):
    ran = []

    async def update(**kw):
        ran.append((kw["target_ref"], kw["commit"]))
        return {"ok": True}

    monkeypatch.setattr(su, "run_full_update", update)
    _saved(agent._state_dir)
    assert await agent._check_update_trigger() is True
    assert ran == [("origin/feat/x", "a" * 40)]


@pytest.mark.parametrize("there", ["settled", "marker", "claimed"])
async def test_an_order_that_was_begun_is_not_started_from_the_saved_one(agent, tmp_path, there):
    _saved(tmp_path, "success" if there == "settled" else "accepted")
    if there == "marker":
        su._write_update_marker(tmp_path, "tag", "a" * 40, "b" * 40)
    if there == "claimed":
        (tmp_path / "update-trigger.claimed.json").write_text("{}")
    await update_requests.recover(tmp_path)
    assert not (tmp_path / TRIGGER).exists()


@pytest.mark.parametrize("again", ["recover", "the same order"])
async def test_an_update_whose_end_was_lost_is_not_run_again(tmp_path, monkeypatch, again):
    """Disk full, undone, restarted: the file still says "accepted"."""
    assert await update_requests.take(tmp_path, order(), "one", KEY)
    (tmp_path / TRIGGER).unlink()   # carried out
    _full_disk(monkeypatch)
    await update_requests.settle(tmp_path, "rollback", "x")
    monkeypatch.undo()
    update_requests._unsaved.clear()   # the restart
    if again == "recover":
        await update_requests.recover(tmp_path)
    else:
        assert not await update_requests.take(tmp_path, order(), "one", KEY)
        await update_requests.recover(tmp_path)
    assert not (tmp_path / TRIGGER).exists(), "the update that was undone starts again"
    assert update_requests.report(tmp_path)["request"]["state"] == "failed"


@pytest.mark.parametrize("ended", [True, False])
async def test_a_stop_while_it_is_undone_does_not_run_it_again(agent, monkeypatch, ended):
    """The end could not be written and the worker stops during the way back. An
    update that was only cut off, with no end at all, is still resumed."""
    ran = []

    async def update(**_kw):
        ran.append(1)
        if len(ran) == 1:
            if ended:
                _full_disk(monkeypatch)
                await update_requests.settle(agent._state_dir, "failed", "deps")
            raise asyncio.CancelledError   # the service is stopped here
        return {"ok": True}

    monkeypatch.setattr(su, "run_full_update", update)
    assert await _hand_over(agent, order())
    with pytest.raises(asyncio.CancelledError):
        await agent._check_update_trigger()
    monkeypatch.setattr(update_requests, "atomic_write_text", atomic_write_text)   # there is room again
    update_requests._unsaved.clear()   # the restart
    await agent._check_update_trigger()
    assert len(ran) == (1 if ended else 2)
    if ended:
        assert update_requests.report(agent._state_dir)["request"]["state"] == "failed"
        assert not list(agent._state_dir.glob("update-trigger*")), "nothing stands in the way of the next order"


@pytest.mark.parametrize("first", ["the look for orders", "the check after the start"])
async def test_an_ended_update_is_never_reported_as_a_success(agent, steps, monkeypatch, first):
    """It failed, that could not be kept, and the worker stopped before the way
    back: the marker is still there and the new version even runs well."""
    assert await _hand_over(agent, order("b" * 40))
    (agent._state_dir / TRIGGER).replace(agent._state_dir / "update-trigger.claimed.json")
    su._write_update_marker(agent._state_dir, "tag", "a" * 40, "b" * 40)
    _full_disk(monkeypatch)
    await update_requests.settle(agent._state_dir, "failed", "restart")
    monkeypatch.setattr(update_requests, "atomic_write_text", atomic_write_text)
    update_requests._unsaved.clear()   # the restart

    async def look():
        await agent._check_update_trigger()

    async def check():
        await su.post_update_startup("http://controller.invalid:1", agent, agent._state_dir)

    for step in (look, check) if first == "the look for orders" else (check, look):
        await step()
    assert update_requests.report(agent._state_dir)["request"]["state"] == "failed"
    assert not (agent._state_dir / update_requests.ENDED_FILE).exists()


async def test_an_end_that_could_not_be_kept_is_kept_when_there_is_room_again(agent, monkeypatch):
    assert await _hand_over(agent, order())
    (agent._state_dir / TRIGGER).replace(agent._state_dir / "update-trigger.claimed.json")
    _full_disk(monkeypatch)
    await update_requests.settle(agent._state_dir, "rollback", "why")
    await update_requests.recover(agent._state_dir)   # still no room: said from memory
    assert update_requests.report(agent._state_dir)["request"]["state"] == "rollback"
    monkeypatch.setattr(update_requests, "atomic_write_text", atomic_write_text)
    await update_requests.recover(agent._state_dir)
    update_requests._unsaved.clear()
    kept = update_requests.report(agent._state_dir)["request"]
    assert (kept["state"], kept["reason"]) == ("rollback", "why")
    assert not list(agent._state_dir.glob("update-trigger*"))


# -- writing to disk -------------------------------------------------------------

async def test_writes_leave_the_loop_alone_and_keep_their_order(agent, monkeypatch):
    real, began, go, threads = update_requests.atomic_write_text, threading.Event(), threading.Event(), []

    def slow(path, text, *a, **k):
        threads.append(threading.current_thread())
        began.set()
        assert go.wait(5)
        return real(path, text, *a, **k)

    monkeypatch.setattr(update_requests, "atomic_write_text", slow)
    agent.answer = {"generation": 1, "update_request": order()}
    taking = asyncio.ensure_future(agent.heartbeat())
    for _ in range(500):
        if began.is_set():
            break
        await asyncio.sleep(0.01)   # the loop turns although the write hangs
    assert began.is_set()
    ending = asyncio.ensure_future(update_requests.settle(agent._state_dir, "failed", "later"))
    await asyncio.sleep(0.05)
    assert not ending.done(), "the end was written before the order it belongs to"
    go.set()
    await asyncio.gather(taking, ending)
    assert threading.main_thread() not in threads
    assert update_requests.report(agent._state_dir)["request"]["state"] == "failed"


# -- drained for the whole update ---------------------------------------------------

@pytest.mark.parametrize("commit, said", [("a" * 40, ["draining"]), (None, ["update-available", "draining"])])
async def test_under_an_order_it_never_says_that_it_takes_work(agent, steps, commit, said):
    """Without an order (the worker's own update) nothing changes."""
    agent.sent.clear()
    await su.run_full_update("origin/master", "http://controller.invalid:1", agent, agent._state_dir,
                             graceful=False, commit=commit)
    assert [s["status"] for s in agent.sent] == said


@pytest.mark.parametrize("ended", [False, True])
async def test_an_order_is_not_runnable_before_its_start_is_kept(agent, monkeypatch, ended):
    """The last write of the start fails: nothing may run that a restart would run again."""
    ran, real, writes = [], update_requests.atomic_write_text, []

    async def update(**kw):
        ran.append(kw["commit"])
        return {"ok": True}

    def full_at_the_start(path, text, *a, **k):
        writes.append(path)
        if '"started": true' in text:
            raise OSError(28, "No space left on device")
        real(path, text, *a, **k)

    monkeypatch.setattr(su, "run_full_update", update)
    monkeypatch.setattr(update_requests, "atomic_write_text", full_at_the_start)
    agent.answer = {"generation": 1, "update_request": order()}
    assert await agent.heartbeat() == 200
    assert len(writes) >= 3, "the start was really tried"
    assert await agent._check_update_trigger() is False and ran == []
    monkeypatch.setattr(update_requests, "atomic_write_text", real)   # there is room again
    if ended:   # the same order comes again with the next heartbeat instead of from the disk
        await agent.heartbeat()
    assert await agent._check_update_trigger() is True
    (agent._state_dir / "update-trigger.claimed.json").unlink(missing_ok=True)   # carried out, its end was lost
    assert await agent._check_update_trigger() is False
    assert ran == ["a" * 40], "exactly once"


async def test_a_stop_right_after_the_start_was_kept_loses_nothing(agent, monkeypatch):
    ran, real = [], update_requests.durable_replace

    async def update(**kw):
        ran.append(kw["commit"])
        return {"ok": True}

    def stops(*_a):
        raise OSError(5, "stopped here")

    monkeypatch.setattr(su, "run_full_update", update)
    monkeypatch.setattr(update_requests, "durable_replace", stops)
    assert not await update_requests.take(agent._state_dir, order(), "one", KEY)
    monkeypatch.setattr(update_requests, "durable_replace", real)
    assert await agent._check_update_trigger() is True
    assert ran == ["a" * 40]
