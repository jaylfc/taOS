"""No session data after the right is gone, a full list when it returns, read
times that match the rows read, and right switches that do not undo each other."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from tinyagentos.coding_live.stream import _SessionFeed, with_session_events

from .conftest import bearer, delta, full, row

_RIGHTS = {"agents:read", "decisions:answer", "sessions:read"}


class Feed:
    """The session frames of one device connection, pulled one at a time."""

    def __init__(self, live, device):
        self.live, self.device = live, device

        async def inner():  # an event stream with nothing of its own to say
            await asyncio.Event().wait()
            yield b""

        headers = {"authorization": bearer(device["scoped_token"])["Authorization"]}
        request = SimpleNamespace(headers=headers, app=live.app)
        self.stream = with_session_events(request, live.admin_id, inner(), poll=0.02, step=0.01)
        self.next = None

    async def pull(self, wait: float = 20.0):
        """(event, data), or None when nothing comes within *wait* seconds."""
        if self.next is None:
            self.next = asyncio.ensure_future(anext(self.stream))
        done, _ = await asyncio.wait({self.next}, timeout=wait)
        if not done:
            return None
        task, self.next = self.next, None
        event, data = task.result().decode().strip().split("\n")
        return event.removeprefix("event: "), json.loads(data.removeprefix("data: "))

    async def allow(self, on: bool):
        rights = _RIGHTS if on else _RIGHTS - {"sessions:read"}
        await self.live.app.state.device_store.set_scopes(self.device["device_id"], rights)

    async def close(self):
        if self.next is not None:
            self.next.cancel()
            await asyncio.gather(self.next, return_exceptions=True)
        await self.stream.aclose()


async def _two_sessions(live):
    made = await live.collector(live.admin)
    assert (await live.sync(made["credential"], full(row("1"), row("2")))).status_code == 200
    feed = Feed(live, await live.device(live.admin_id))
    event, data = await feed.pull()
    assert event == "coding_sessions.snapshot" and len(data["sessions"]) == 2
    return made, feed


@pytest.mark.asyncio
async def test_nothing_more_is_sent_once_the_right_is_gone(live, clock):
    made, feed = await _two_sessions(live)
    changed = delta(row("1", state="waiting"), row("2", state="waiting"))
    assert (await live.sync(made["credential"], changed)).status_code == 200
    assert (await feed.pull())[0] == "coding_session.upsert"
    await feed.allow(False)  # one more frame was already prepared
    assert await feed.pull(wait=2.0) is None
    await feed.allow(True)
    event, data = await feed.pull()
    assert event == "coding_sessions.snapshot" and len(data["sessions"]) == 2
    await feed.close()


@pytest.mark.asyncio
async def test_a_right_that_returns_brings_a_full_list(live, clock, monkeypatch):
    made, feed = await _two_sessions(live)
    store = live.app.state.coding_live_store
    real, taken = store.sessions_and_links, []

    async def switched_off_during_the_read(owner):
        rows, links = await real(owner)
        if not taken and len(rows) == 1:
            taken.append(1)
            await feed.allow(False)
        return rows, links

    check = _SessionFeed._allowed

    async def back_on_after_one_refusal(self):
        allowed = await check(self)
        if not allowed:
            await feed.allow(True)  # granted again before the next poll
        return allowed

    monkeypatch.setattr(store, "sessions_and_links", switched_off_during_the_read)
    monkeypatch.setattr(_SessionFeed, "_allowed", back_on_after_one_refusal)
    gone = delta(gone=[{"instance": "main", "run": "run-a", "id": "2"}])
    assert (await live.sync(made["credential"], gone)).status_code == 200
    got = await feed.pull()
    assert taken
    assert got and got[0] == "coding_sessions.snapshot" and len(got[1]["sessions"]) == 1, got
    await feed.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("what", ["sessions", "collectors"])
async def test_a_sync_that_lands_while_a_read_waits_counts_as_online(live, clock, what):
    made = await live.collector(live.admin)
    assert (await live.sync(made["credential"], full(row()))).status_code == 200
    store = live.app.state.coding_live_store
    read = store.list_sessions if what == "sessions" else store.list_collectors
    async with store._tx_lock:
        waiting = asyncio.ensure_future(read(live.admin_id))
        await asyncio.sleep(0.05)
        clock.t += 5
        await store._db.execute("UPDATE coding_live_collectors SET last_sync_at = ?", (clock.t,))
    got = (await waiting)[0]
    assert got["online"] if what == "sessions" else got["status"] == "online", got


@pytest.mark.asyncio
async def test_two_right_switches_at_once_undo_neither(live, monkeypatch):
    device = await live.device(live.admin_id, platform="ios")  # sessions on, tasks off
    store = live.app.state.device_store
    real, arrived, together = store.get, [], asyncio.Event()

    async def both_read_first(device_id):
        found = await real(device_id)
        if len(arrived) < 2:
            arrived.append(1)
            if len(arrived) == 2:
                together.set()
            await asyncio.wait_for(together.wait(), 5)
        return found

    monkeypatch.setattr(store, "get", both_read_first)
    base = f"/api/devices/{device['device_id']}"
    answers = await asyncio.gather(
        live.admin.put(f"{base}/sessions-read", json={"enabled": False}),
        live.admin.put(f"{base}/tasks-read", json={"enabled": True}))
    assert [r.status_code for r in answers] == [200, 200]
    held = set((await real(device["device_id"]))["scopes"].split())
    assert "sessions:read" not in held and "tasks:read" in held


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["sessions-read", "tasks-read"])
async def test_a_device_deleted_during_a_switch_is_not_found(live, monkeypatch, path):
    device = await live.device(live.admin_id, platform="ios")
    store = live.app.state.device_store
    real = store.get

    async def read_then_deleted(device_id):
        found = await real(device_id)
        await store._db.execute("DELETE FROM devices WHERE device_id = ?", (device_id,))
        await store._db.commit()
        return found

    monkeypatch.setattr(store, "get", read_then_deleted)
    r = await live.admin.put(f"/api/devices/{device['device_id']}/{path}", json={"enabled": True})
    assert r.status_code == 404, r.text
