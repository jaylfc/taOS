"""A request and everything that shows it end together."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from .conftest import TLS
from .test_live_requests import _answer, _ask, _card, _poll

_LIST = "/api/coding-sessions/collector/credentials"


async def _sweep(live):
    from tinyagentos.request_sweep import sweep_requests

    await sweep_requests(SimpleNamespace(state=live.app.state))


async def _bell(live):
    rows = await live.app.state.notifications.list(limit=100, user_id=live.admin_id)
    return [r for r in rows if r["title"] in ("Coding sessions", "Pair request")
            and not r.get("archived")]


async def _status(live, card):
    return (await live.app.state.decision_store.get(card["id"]))["status"]


@pytest.mark.asyncio
async def test_nothing_of_the_answer_goes_to_the_agent_bus(live, monkeypatch):
    from tinyagentos.routes import decisions

    sent = []

    async def record(*args, **kwargs):
        sent.append(args)

    monkeypatch.setattr(decisions, "_route_answer_to_agent", record)
    async with live.anon(TLS) as machine:
        for value in ("approve", "deny"):
            rid = (await _ask(live, machine, machine=value)).json()["request_id"]
            assert (await _answer(live.admin, await _card(live, rid), value)).status_code == 200
    assert sent == []


@pytest.mark.asyncio
async def test_the_card_names_the_address_and_what_it_replaces(live):
    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine)).json()["request_id"]
        card = await _card(live, rid)
        assert "127.0.0.1" in card["context"] and "replaces" not in card["question"]
        await _answer(live.admin, card, "approve")
        assert "credential" in (await _poll(machine, rid)).json()
        rid = (await _ask(live, machine)).json()["request_id"]
        card = await _card(live, rid)
        added = (await live.admin.get(_LIST)).json()["collectors"][0]["created_at"][:10]
        assert card["question"].endswith(f"This replaces workbench, added on {added}.")


@pytest.mark.asyncio
async def test_answered_takes_the_notification_with_it(live):
    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine)).json()["request_id"]
        assert len(await _bell(live)) == 1
        await _answer(live.admin, await _card(live, rid), "deny")
    assert await _bell(live) == []


@pytest.mark.asyncio
async def test_expired_ends_card_and_notification(live, clock):
    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine)).json()["request_id"]
        card = await _card(live, rid)
        await _sweep(live)
        assert await _status(live, card) == "pending" and len(await _bell(live)) == 1
        clock.t += 601
        await _sweep(live)
        assert await _status(live, card) == "superseded"
        assert await _bell(live) == []


@pytest.mark.asyncio
async def test_allow_on_an_expired_card_says_so(live, clock):
    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine)).json()["request_id"]
        card = await _card(live, rid)
        clock.t += 601
        r = await _answer(live.admin, card, "approve")
        assert r.status_code == 409 and "expired" in r.json()["error"], r.text
        assert await _status(live, card) == "superseded"


@pytest.mark.asyncio
async def test_asking_again_replaces_the_older_card(live):
    async with live.anon(TLS) as machine:
        first = (await _ask(live, machine, secret="a" * 43)).json()["request_id"]
        old = await _card(live, first)
        second = (await _ask(live, machine, secret="b" * 43)).json()["request_id"]
        assert await _status(live, old) == "superseded"
        assert await _status(live, await _card(live, second)) == "pending"
        assert len(await _bell(live)) == 1
        assert (await _poll(machine, first, "a" * 43)).json() == {"status": "replaced"}


@pytest.mark.asyncio
@pytest.mark.parametrize("by", ["its own line", "the machine's line"])
async def test_remove_cancels_what_is_allowed_but_not_collected(live, by):
    old = await live.collector(live.admin) if by == "the machine's line" else None
    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine)).json()["request_id"]
        await _answer(live.admin, await _card(live, rid), "approve")
        listed = (await live.admin.get(_LIST)).json()["collectors"]
        assert [c["status"] for c in listed] == (
            ["offline", "allowed"] if old else ["allowed"])
        target = old["collector_id"] if old else rid
        assert (await live.admin.delete(f"{_LIST}/{target}")).status_code == 200
        assert (await _poll(machine, rid)).json() == {"status": "denied"}
    assert (await live.admin.get(_LIST)).json()["collectors"] == []


@pytest.mark.asyncio
async def test_a_credential_is_handed_out_over_tls_only(live):
    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine)).json()["request_id"]
        await _answer(live.admin, await _card(live, rid), "approve")
    async with live.anon() as plain:
        assert (await _poll(plain, rid)).status_code == 403
    async with live.anon(TLS) as machine:
        assert "credential" in (await _poll(machine, rid)).json()


@pytest.mark.asyncio
@pytest.mark.parametrize("name", [" workbench", "workbench ", "work  bench"])
async def test_names_that_only_look_alike_are_refused(live, name):
    async with live.anon(TLS) as machine:
        assert (await _ask(live, machine, machine=name)).status_code == 422


@pytest.mark.asyncio
async def test_a_pairing_request_that_runs_out_unseen_clears_its_notification(live):
    async with live.anon(TLS) as device:
        r = await device.post("/api/devices/pair-requests", json={
            "platform": "embedded", "display_name": "Slate", "poll_secret_sha256": "a" * 64})
        assert r.status_code == 200, r.text
    await _sweep(live)
    assert len(await _bell(live)) == 1
    db = live.app.state.device_pair_requests._db
    then = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    await db.execute("UPDATE device_pair_requests SET expires_at_ts = ?", (then,))
    await db.commit()
    await _sweep(live)
    assert await _bell(live) == []
    items = (await live.admin.get("/api/decisions")).json()["items"]
    assert [d["status"] for d in items] == ["superseded"]


@pytest.mark.asyncio
@pytest.mark.parametrize("collected", [False, True])
async def test_a_second_allow_is_not_called_expired(live, collected):
    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine)).json()["request_id"]
        card = await _card(live, rid)
        assert (await _answer(live.admin, card, "approve")).status_code == 200
        if collected:
            assert "credential" in (await _poll(machine, rid)).json()
        r = await _answer(live.admin, card, "approve")
        assert r.status_code == 409 and "already answered" in r.json()["error"], r.text


@pytest.mark.asyncio
async def test_a_card_that_could_not_be_ended_is_tried_again(live, clock, monkeypatch):
    async with live.anon(TLS) as machine:
        first = (await _ask(live, machine, machine="one")).json()["request_id"]
        second = (await _ask(live, machine, machine="two")).json()["request_id"]
        cards = [await _card(live, first), await _card(live, second)]
    store = live.app.state.decision_store
    real = store.supersede_if_pending

    async def locked_for_one(decision_id):
        if decision_id == cards[0]["id"]:
            raise RuntimeError("database is locked")
        return await real(decision_id)

    clock.t += 601
    monkeypatch.setattr(store, "supersede_if_pending", locked_for_one)
    await _sweep(live)
    assert [await _status(live, c) for c in cards] == ["pending", "superseded"]
    monkeypatch.setattr(store, "supersede_if_pending", real)
    await _sweep(live)
    assert await _status(live, cards[0]) == "superseded" and await _bell(live) == []


@pytest.mark.asyncio
async def test_a_card_whose_request_never_noted_it_still_ends(live, clock):
    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine)).json()["request_id"]
        card = await _card(live, rid)
    await live.app.state.coding_live_store.set_request_decision(rid, "")
    clock.t += 601
    await _sweep(live)
    assert await _status(live, card) == "superseded"


@pytest.mark.asyncio
async def test_a_restarted_pairing_leaves_no_old_card(live):
    async with live.anon(TLS) as device:
        r = await device.post("/api/devices/pair-requests", json={
            "platform": "embedded", "display_name": "Slate", "poll_secret_sha256": "a" * 64})
        assert r.status_code == 200, r.text
    then = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    db = live.app.state.device_pair_requests._db
    await db.execute(
        "UPDATE device_pair_requests SET status = 'expired', expires_at_ts = ?", (then,))
    await db.commit()
    await _sweep(live)
    items = (await live.admin.get("/api/decisions")).json()["items"]
    assert [d["status"] for d in items] == ["superseded"]
