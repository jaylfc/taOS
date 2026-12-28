"""An older database's rows, one consistent machine list, and the probed host."""
from __future__ import annotations

import asyncio
import ssl
from datetime import UTC, datetime

import pytest

from .conftest import TLS, full, row
from .test_live_request_ends import _LIST, _bell, _status, _sweep
from .test_live_request_recovery import _allowed
from .test_live_requests import _answer, _ask, _card, _poll


def _message(since):
    return {"full": True, "sessions": [row(state_since=since)]}


@pytest.mark.asyncio
async def test_a_row_stored_before_the_upgrade_keeps_its_time(live, clock):
    made = await live.collector(live.admin)
    ahead = datetime.fromtimestamp(clock.t + 20, UTC).isoformat()
    store = live.app.state.coding_live_store
    assert (await live.sync(made["credential"], _message(ahead))).status_code == 200
    await store._db.execute("UPDATE coding_live_sessions SET reported_since = NULL")
    await store._db.commit()
    before = (await store.list_sessions(live.admin_id))[0]["state_since"]
    clock.t += 10
    assert (await live.sync(made["credential"], _message(ahead))).status_code == 200
    assert (await store.list_sessions(live.admin_id))[0]["state_since"] == before


@pytest.mark.asyncio
async def test_a_machine_collected_during_a_listing_shows_once(live, monkeypatch):
    async with live.anon(TLS) as machine:
        rid, _ = await _allowed(live, machine)
        armed = []

        class Lock(asyncio.Lock):
            async def __aexit__(self, *exc):
                await super().__aexit__(*exc)
                if armed:
                    armed.pop()
                    assert "credential" in (await _poll(machine, rid)).json()

        monkeypatch.setattr(live.app.state.coding_live_store, "_tx_lock", Lock())
        armed.append(True)
        listed = (await live.admin.get(_LIST)).json()["collectors"]
    assert not armed and [c["machine"] for c in listed] == ["workbench"], listed


@pytest.mark.asyncio
async def test_the_probe_goes_to_the_host_the_requests_go_to(monkeypatch):
    from tinyagentos.session_collector.pinning import shows_pin

    asked = []

    async def connect(host, port, **kwargs):
        asked.append((host, port))
        raise OSError("not reached")

    monkeypatch.setattr(asyncio, "open_connection", connect)
    assert not await shows_pin("https://fa\u00df.example", ssl.create_default_context())
    assert asked == [("xn--fa-hia.example", 443)]


@pytest.mark.asyncio
async def test_remove_goes_through_when_a_card_cannot_be_read(live, monkeypatch):
    old = await live.collector(live.admin)
    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine)).json()["request_id"]

        async def unreadable(decision_id):
            raise RuntimeError("database is locked")

        monkeypatch.setattr(live.app.state.decision_store, "get", unreadable)
        r = await live.admin.delete(f"{_LIST}/{old['collector_id']}")
        assert r.status_code == 200, r.text
        assert (await live.sync(old["credential"], full(row()))).status_code == 401
        assert (await _poll(machine, rid)).json() == {"status": "replaced"}


@pytest.mark.asyncio
@pytest.mark.parametrize("then", ["the sweep", "a late Allow"])
async def test_a_card_unread_during_remove_does_not_stay_open(live, monkeypatch, then):
    old = await live.collector(live.admin)
    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine)).json()["request_id"]
        card = await _card(live, rid)

        async def unreadable(decision_id):
            raise RuntimeError("database is locked")

        with monkeypatch.context() as down:
            down.setattr(live.app.state.decision_store, "get", unreadable)
            r = await live.admin.delete(f"{_LIST}/{old['collector_id']}")
            assert r.status_code == 200, r.text
    if then == "a late Allow":
        r = await _answer(live.admin, card, "approve")
        assert r.status_code == 409 and "removed" in r.json()["error"], r.text
    else:
        await _sweep(live)
    assert await _status(live, card) == "superseded" and await _bell(live) == []
