"""Cleanup that fails inside a helper, one Allow per machine name, the note for
an Allow that was never applied, and Remove with an answer still on its way."""
from __future__ import annotations

import pytest

from .conftest import TLS
from .test_live_request_ends import _LIST, _bell, _sweep
from .test_live_request_recovery import _allowed, _fail_once, _run_out_pairing
from .test_live_requests import _answer, _ask, _card, _poll


class _Link:
    """A linked controller whose first state update cannot be queued."""

    device_id = "did:test"

    def __init__(self, failures=1):
        self.calls, self.failures = 0, failures

    async def enqueue_state_sync(self, **kwargs):
        self.calls += 1
        if self.calls <= self.failures:
            raise RuntimeError("database is locked")
        return 1


@pytest.mark.asyncio
async def test_a_collector_notification_that_could_not_be_archived_is_tried_again(
        live, clock, monkeypatch):
    async with live.anon(TLS) as machine:
        await _ask(live, machine)
    left = _fail_once(monkeypatch, live.app.state.notifications, "archive_by_data_ref")
    clock.t += 601
    await _sweep(live)
    assert not left and len(await _bell(live)) == 1
    await _sweep(live)
    assert await _bell(live) == []


@pytest.mark.asyncio
async def test_a_replaced_card_not_cleared_everywhere_is_tried_again(live, monkeypatch):
    async with live.anon(TLS) as machine:
        await _ask(live, machine, secret="a" * 43)
        link = _Link()
        monkeypatch.setattr(live.app.state, "device_link", link, raising=False)
        await _ask(live, machine, secret="b" * 43)
    assert link.calls == 1
    await _sweep(live)
    await _sweep(live)
    assert link.calls == 2


@pytest.mark.asyncio
async def test_a_pairing_card_not_cleared_everywhere_is_tried_again(live, monkeypatch):
    link = _Link()
    await _run_out_pairing(live)
    monkeypatch.setattr(live.app.state, "device_link", link, raising=False)
    for _ in range(3):
        await _sweep(live)
    assert link.calls == 2


@pytest.mark.asyncio
async def test_an_old_pairing_notification_behind_many_newer_ones_is_retired(live):
    await _run_out_pairing(live)
    for n in range(101):
        await live.app.state.notifications.add(
            title="other", message=str(n), level="info", source="system",
            user_id=live.admin_id)
    db = live.app.state.notifications._db
    await db.execute("UPDATE notifications SET timestamp = timestamp - 1000 "
                     "WHERE source = 'pair_requests'")
    await db.commit()
    await _sweep(live)
    async with db.execute(
            "SELECT COUNT(*) FROM notifications "
            "WHERE source = 'pair_requests' AND archived = 0") as cur:
        assert (await cur.fetchone())[0] == 0


@pytest.mark.asyncio
async def test_a_newer_allow_takes_the_place_of_one_not_yet_collected(live, monkeypatch):
    store = live.app.state.coding_live_store
    async with live.anon(TLS) as machine:
        first, _ = await _allowed(live, machine)
        second = (await _ask(live, machine, secret="b" * 43)).json()["request_id"]
        _fail_once(monkeypatch, store._db, "execute",
                   lambda sql, *a: "SET status = 'replaced'" in sql)
        await _answer(live.admin, await _card(live, second), "approve")

        async def allowed():
            held = (await live.admin.get(_LIST)).json()["collectors"]
            return [c["collector_id"] for c in held if c["status"] == "allowed"]

        assert len(await allowed()) == 1
        await _sweep(live)
        assert await allowed() == [second]
        assert (await _poll(machine, first)).json() == {"status": "replaced"}


async def _notes(live, card):
    return (await live.app.state.decision_store.get(card["id"]))["notes"]


@pytest.mark.asyncio
@pytest.mark.parametrize("broken", ["the note", "marking it expired"])
async def test_the_note_is_written_once_whatever_fails(live, clock, monkeypatch, broken):
    async def never(*args, **kwargs):
        raise RuntimeError("database is locked")

    store = live.app.state.coding_live_store
    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine)).json()["request_id"]
        monkeypatch.setattr(store, "answer_request", never)
        card = await _card(live, rid)
        await _answer(live.admin, card, "approve")
    target, name = ((live.app.state.decision_store, "add_note") if broken == "the note"
                    else (store, "expire_request"))
    real, down = getattr(target, name), [True]

    async def sometimes(*args, **kwargs):
        if down:
            raise RuntimeError("database is locked")
        return await real(*args, **kwargs)

    monkeypatch.setattr(target, name, sometimes)
    clock.t += 601
    await _sweep(live)
    await _sweep(live)
    down.clear()
    await _sweep(live)
    await _sweep(live)
    assert len(await _notes(live, card)) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("line", ["the machine's line", "an allowed line"])
async def test_remove_also_ends_an_answered_request_still_pending(live, monkeypatch, line):
    store = live.app.state.coding_live_store
    async with live.anon(TLS) as machine:
        if line == "the machine's line":
            target = (await live.collector(live.admin))["collector_id"]
        else:
            target, _ = await _allowed(live, machine)
        rid = (await _ask(live, machine, secret="b" * 43)).json()["request_id"]
        with monkeypatch.context() as down:
            _fail_once(down, store, "answer_request")
            await _answer(live.admin, await _card(live, rid), "approve")
        assert (await live.admin.delete(f"{_LIST}/{target}")).status_code == 200
        await _sweep(live)
        assert (await _poll(machine, rid, "b" * 43)).json() == {"status": "replaced"}
    assert (await live.admin.get(_LIST)).json()["collectors"] == []
