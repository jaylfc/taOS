"""Collecting, answering and cleaning up a request when a step fails or
another action lands in between."""
from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from .conftest import TLS
from .test_live_request_ends import _LIST, _bell, _status, _sweep
from .test_live_requests import _answer, _ask, _card, _poll


async def _allowed(live, machine):
    rid = (await _ask(live, machine)).json()["request_id"]
    card = await _card(live, rid)
    assert (await _answer(live.admin, card, "approve")).status_code == 200
    return rid, card


def _fail_once(monkeypatch, obj, name, when=lambda *a: True):
    real, left = getattr(obj, name), [1]

    def failing(*args, **kwargs):
        if left and when(*args):
            left.pop()
            raise RuntimeError("database is locked")
        return real(*args, **kwargs)

    monkeypatch.setattr(obj, name, failing)
    return left


@pytest.mark.asyncio
async def test_remove_while_a_replacement_is_collected_leaves_no_credential(live, monkeypatch):
    old = await live.collector(live.admin)
    async with live.anon(TLS) as machine:
        rid, _ = await _allowed(live, machine)
        store = live.app.state.coding_live_store
        real, removed = store._write, []

        async def remove_after_the_first_write(work, *, what):
            out = await real(work, what=what)
            if what in ("claim collector request", "collect collector request") and not removed:
                removed.append(None)
                removed[0] = await live.admin.delete(f"{_LIST}/{old['collector_id']}")
            return out

        monkeypatch.setattr(store, "_write", remove_after_the_first_write)
        got = (await _poll(machine, rid)).json()
    assert removed, "the removal never ran"
    assert not (removed[0].status_code == 200 and "credential" in got), got


@pytest.mark.asyncio
@pytest.mark.parametrize("column", ["revoked_at = ", "approved_at"])
async def test_a_failed_step_leaves_the_request_collectable(live, monkeypatch, column):
    old = await live.collector(live.admin)
    async with live.anon(TLS) as machine:
        rid, _ = await _allowed(live, machine)
        store = live.app.state.coding_live_store
        left = _fail_once(monkeypatch, store._db, "execute",
                          lambda sql, *a: column in sql and not sql.lstrip().startswith("SELECT"))
        with pytest.raises(RuntimeError):
            await _poll(machine, rid)
        assert not left
        assert [c["collector_id"] for c in await store.list_collectors(live.admin_id)] == [
            old["collector_id"]]
        got = (await _poll(machine, rid)).json()
        assert got["credential"].startswith("taoscol_"), got
    held = await store.list_collectors(live.admin_id)
    assert len(held) == 1 and held[0]["status"] != "waiting_approval"


@pytest.mark.asyncio
async def test_an_answer_that_could_not_be_applied_is_applied_later(live, monkeypatch):
    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine)).json()["request_id"]
        store = live.app.state.coding_live_store
        left = _fail_once(monkeypatch, store, "answer_request")
        card = await _card(live, rid)
        assert (await _answer(live.admin, card, "approve")).status_code == 200
        assert not left and (await _poll(machine, rid)).json() == {"status": "pending"}
        await _sweep(live)
        assert "credential" in (await _poll(machine, rid)).json()


@pytest.mark.asyncio
async def test_an_answer_never_applied_is_noted_on_the_card(live, clock, monkeypatch):
    async def never(*args, **kwargs):
        raise RuntimeError("database is locked")

    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine)).json()["request_id"]
        monkeypatch.setattr(live.app.state.coding_live_store, "answer_request", never)
        card = await _card(live, rid)
        await _answer(live.admin, card, "approve")
        clock.t += 601
        await _sweep(live)
        await _sweep(live)
    notes = (await live.app.state.decision_store.get(card["id"]))["notes"]
    assert len(notes) == 1 and "could not be applied" in notes[0]["text"], notes


@pytest.mark.asyncio
async def test_a_replaced_card_that_could_not_be_ended_is_tried_again(live, monkeypatch):
    async with live.anon(TLS) as machine:
        first = (await _ask(live, machine, secret="a" * 43)).json()["request_id"]
        old = await _card(live, first)
        left = _fail_once(monkeypatch, live.app.state.decision_store, "supersede_if_pending")
        assert (await _ask(live, machine, secret="b" * 43)).status_code == 201
        assert not left and await _status(live, old) == "pending"
    await _sweep(live)
    assert await _status(live, old) == "superseded" and len(await _bell(live)) == 1


@pytest.mark.asyncio
async def test_cleanup_resumes_after_the_card_was_already_ended(live, clock, monkeypatch):
    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine)).json()["request_id"]
        card = await _card(live, rid)
    store = live.app.state.decision_store
    real, broken = store.get, [True]

    async def get(decision_id):
        if broken and decision_id == card["id"]:
            raise RuntimeError("database is locked")
        return await real(decision_id)

    monkeypatch.setattr(store, "get", get)
    clock.t += 601
    await _sweep(live)
    assert len(await _bell(live)) == 1
    broken.clear()
    await _sweep(live)
    assert await _bell(live) == []


@pytest.mark.asyncio
async def test_an_answered_card_is_not_called_expired_later(live, clock):
    async with live.anon(TLS) as machine:
        _, card = await _allowed(live, machine)
        clock.t += 601
        r = await _answer(live.admin, card, "approve")
        assert r.status_code == 409 and "already answered" in r.json()["error"], r.text


@pytest.mark.asyncio
@pytest.mark.parametrize("by", ["sweep", "dialog"])
async def test_a_pairing_notification_that_could_not_be_retired_is_tried_again(
        live, monkeypatch, by):
    async def look():
        if by == "sweep":
            await _sweep(live)
        else:
            assert (await live.admin.get("/api/devices/pair-requests/active")).status_code == 200

    async with live.anon(TLS) as device:
        r = await device.post("/api/devices/pair-requests", json={
            "platform": "embedded", "display_name": "Slate", "poll_secret_sha256": "a" * 64})
        assert r.status_code == 200, r.text
    await look()
    assert len(await _bell(live)) == 1
    db = live.app.state.device_pair_requests._db
    then = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    await db.execute("UPDATE device_pair_requests SET expires_at_ts = ?", (then,))
    await db.commit()
    notifications = live.app.state.notifications
    real, broken = notifications.archive, [True]

    async def archive(*args):
        if broken:
            raise RuntimeError("database is locked")
        return await real(*args)

    monkeypatch.setattr(notifications, "archive", archive)
    await look()
    broken.clear()
    await asyncio.sleep(0)
    await look()
    assert await _bell(live) == []


async def _run_out_pairing(live):
    async with live.anon(TLS) as device:
        r = await device.post("/api/devices/pair-requests", json={
            "platform": "embedded", "display_name": "Slate", "poll_secret_sha256": "a" * 64})
        assert r.status_code == 200, r.text
    then = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    db = live.app.state.device_pair_requests._db
    await db.execute("UPDATE device_pair_requests SET expires_at_ts = ?", (then,))
    await db.commit()


@pytest.mark.asyncio
async def test_a_restart_does_not_announce_old_pairing_cards_again(live, monkeypatch):
    from tinyagentos.routes import decisions

    said = []

    async def fanout(*args, **kwargs):
        said.append(args)
        return True

    monkeypatch.setattr(decisions, "_fanout_decision_state", fanout)
    await _run_out_pairing(live)
    await _sweep(live)
    assert len(said) == 1
    del live.app.state.pair_cards_ended  # what a restart forgets
    await _sweep(live)
    assert len(said) == 1


@pytest.mark.asyncio
async def test_a_pairing_card_half_cleared_is_finished_later(live, monkeypatch):
    from tinyagentos.routes import decisions

    said = []

    async def fanout(*args, **kwargs):
        said.append(args)
        if len(said) == 1:
            raise RuntimeError("database is locked")
        return True

    monkeypatch.setattr(decisions, "_fanout_decision_state", fanout)
    await _run_out_pairing(live)
    await _sweep(live)
    await _sweep(live)
    await _sweep(live)
    assert len(said) == 2
