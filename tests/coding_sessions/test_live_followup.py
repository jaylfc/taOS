"""Review findings on the live list: each was red before its fix."""
from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from tinyagentos.coding_live.store import CodingLiveStore
from tinyagentos.coding_live.stream import with_session_events

from .conftest import bearer, full, row
from .test_live_collector import CREDS, _rows


def _at(t: float) -> str:
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.mark.asyncio
async def test_a_skewed_time_stays_cut_after_the_controller_caught_up(live, clock):
    made = await live.collector(live.admin)
    start = clock.t
    message = full(row(state_since=_at(start + 20)))
    for later in (0, 10, 30):
        clock.t = start + later
        assert (await live.sync(made["credential"], message)).status_code == 200
        assert (await _rows(live))[0]["state_since"] == _at(start), later
    # a new transition brings its own time
    clock.t = start + 60
    await live.sync(made["credential"], full(row(state_since=_at(start + 50))))
    assert (await _rows(live))[0]["state_since"] == _at(start + 50)


@pytest.mark.asyncio
async def test_a_database_without_the_reported_time_gains_it(tmp_path):
    path = tmp_path / "coding_sessions.db"
    store = CodingLiveStore(path)
    await store.init()
    await store.close()
    db = sqlite3.connect(path)
    db.execute("ALTER TABLE coding_live_sessions DROP COLUMN reported_since")
    db.commit()
    db.close()
    await store.init()
    cur = await store._db.execute("PRAGMA table_info(coding_live_sessions)")
    assert "reported_since" in {r[1] for r in await cur.fetchall()}
    await store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", [b"nonsense", b'{"full": true, "sessions": [1]}'])
async def test_a_refusal_yields_to_a_list_accepted_meanwhile(live, clock, monkeypatch, bad):
    from tinyagentos.coding_live import wire
    from tinyagentos.routes import coding_collectors

    made = await live.collector(live.admin)
    assert (await live.sync(made["credential"], full(row()))).status_code == 200
    real = coding_collectors._capped_body

    async def overtaken(request):
        await real(request)
        clock.t += 1
        await live.app.state.coding_live_store.apply(made["collector_id"], wire.parse(
            b'{"full": true, "sessions": []}'))
        return bad

    clock.t += 1
    monkeypatch.setattr(coding_collectors, "_capped_body", overtaken)
    assert (await live.sync(made["credential"], full(row()))).status_code == 422
    listed = (await live.admin.get(CREDS)).json()["collectors"]
    assert listed[0]["status"] == "online"


@pytest.mark.asyncio
async def test_no_frame_leaves_after_the_device_is_gone(live):
    store = live.app.state.device_store
    device = await live.device(live.admin_id, right=False)
    request = SimpleNamespace(app=live.app, headers=bearer(device["scoped_token"]))
    request.headers = {"authorization": request.headers["Authorization"]}

    async def inner():
        yield b"one"
        yield b"two"

    stream = with_session_events(request, live.admin_id, inner(), poll=60, step=0.05)
    assert await anext(stream) == b"one"  # agents:read alone is enough
    await store.revoke(device["device_id"])
    with pytest.raises(StopAsyncIteration):
        await anext(stream)
