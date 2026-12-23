"""Owner-only answers, orderings that cannot run backwards, and asks that
overlap or fail half way."""
from __future__ import annotations

import pytest

from .conftest import TLS, full, row
from .test_live_request_ends import _bell, _status, _sweep
from .test_live_requests import _answer, _ask, _card, _poll

_LIST = "/api/coding-sessions/collector/credentials"


@pytest.mark.asyncio
async def test_another_admin_cannot_answer_for_the_owner(live):
    old = await live.collector(live.admin)
    _, bob = live.person("bob")
    auth = live.app.state.auth
    data = auth._read_users()
    for u in data["users"]:
        if u["username"] == "bob":
            u["is_admin"] = True
    auth._write_users(data)
    async with live.anon(TLS) as machine, bob:
        rid = (await _ask(live, machine)).json()["request_id"]
        card = await _card(live, rid)
        r = await _answer(bob, card, "approve")
        assert r.status_code == 404, r.text
        assert (await _poll(machine, rid)).json() == {"status": "pending"}
    items = (await live.admin.get(_LIST)).json()["collectors"]
    assert [c["collector_id"] for c in items] == [old["collector_id"]]


@pytest.mark.asyncio
async def test_a_clock_set_back_does_not_refuse_a_newer_list(live, clock, monkeypatch):
    from tinyagentos.coding_live import wire
    from tinyagentos.routes import coding_collectors

    made = await live.collector(live.admin)
    assert (await live.sync(made["credential"], full(row()))).status_code == 200
    store = live.app.state.coding_live_store
    real = coding_collectors._capped_body

    async def overtaken(request):
        clock.t -= 1
        await store.apply(made["collector_id"], wire.parse(
            __import__("json").dumps(full(row())).encode()))
        monkeypatch.setattr(coding_collectors, "_capped_body", real)
        return b"not json"

    monkeypatch.setattr(coding_collectors, "_capped_body", overtaken)
    assert (await live.sync(made["credential"], full(row()))).status_code == 422
    assert (await live.admin.get(_LIST)).json()["collectors"][0]["status"] == "online"


@pytest.mark.asyncio
async def test_a_credential_that_could_not_be_made_can_be_collected_later(live, monkeypatch):
    from tinyagentos.coding_live import store as live_store

    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine)).json()["request_id"]
        await _answer(live.admin, await _card(live, rid), "approve")
        with monkeypatch.context() as full_house:
            full_house.setattr(live_store, "MAX_COLLECTORS_PER_USER", 0)
            assert (await _poll(machine, rid)).status_code == 409
        assert "credential" in (await _poll(machine, rid)).json()


@pytest.mark.asyncio
@pytest.mark.parametrize("when", ["before the card is linked", "before the notification"])
async def test_a_request_replaced_while_asking_leaves_nothing_open(live, monkeypatch, when):
    from tinyagentos.coding_live.store import _clock as store_clock

    store = live.app.state.coding_live_store
    target, name = ((live.app.state.decision_store, "create") if when.endswith("linked")
                    else (live.app.state.notifications, "add"))
    real = getattr(target, name)

    async def overtaken(*args, **kwargs):
        made = await real(*args, **kwargs) if name == "create" else None
        _, replaced = await store.add_request(
            live.admin_id, "workbench", "0" * 64, store_clock(), "127.0.0.1")
        for old in replaced:
            await live.app.state.decision_store.supersede_if_pending(old)
        return made if name == "create" else await real(*args, **kwargs)

    monkeypatch.setattr(target, name, overtaken)
    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine)).json()["request_id"]
        assert await _status(live, await _card(live, rid)) == "superseded"
    assert await _bell(live) == []


async def _pair(live):
    async with live.anon(TLS) as device:
        r = await device.post("/api/devices/pair-requests", json={
            "platform": "embedded", "display_name": "Slate", "poll_secret_sha256": "a" * 64})
        assert r.status_code == 200, r.text


async def _ran_out(live, days):
    from datetime import UTC, datetime, timedelta

    db = live.app.state.device_pair_requests._db
    then = (datetime.now(UTC) - timedelta(days=days, minutes=1)).isoformat()
    await db.execute("UPDATE device_pair_requests SET expires_at_ts = ?", (then,))
    await db.commit()


@pytest.mark.asyncio
async def test_a_pairing_card_older_than_a_day_still_ends(live):
    await _pair(live)
    await _ran_out(live, 3)
    await _sweep(live)
    items = (await live.admin.get("/api/decisions")).json()["items"]
    assert [d["status"] for d in items] == ["superseded"]


@pytest.mark.asyncio
async def test_a_pairing_that_ran_out_between_sweeps_loses_its_notification(live):
    live.app.state.pair_sweep_open = False
    await _pair(live)
    # the dialog is drawn, so the owner is remembered
    assert (await live.admin.get("/api/devices/pair-requests/active")).status_code == 200
    assert await _bell(live) != []
    await _ran_out(live, 0)
    await _sweep(live)
    assert await _bell(live) == []
