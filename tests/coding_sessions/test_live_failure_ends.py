"""Ends that are met only when something fails or arrives at a bad moment."""
from __future__ import annotations

import asyncio
import json

import pytest

from tinyagentos import container_record, request_sweep
from tinyagentos.coding_live import container_lines, wire
from tinyagentos.container_record import recorder

from .conftest import TLS, full, row
from .test_live_followup import _open_card
from .test_live_request_ends import _status, _sweep
from .test_live_request_recovery import _allowed, _fail_once
from .test_live_requests import _ask, _card, _poll
from .test_worker_containers import _UUID, _fetch, _paired, hub_dir  # noqa: F401


@pytest.mark.asyncio
async def test_a_card_never_noted_is_ended_after_its_account_is_removed(live, clock, monkeypatch):
    store = live.app.state.coding_live_store
    _fail_once(monkeypatch, store, "set_request_decision")
    async with live.anon(TLS) as machine:
        with pytest.raises(RuntimeError):
            await _ask(live, machine)
    [card] = await live.app.state.decision_store.list(status="pending")
    await store.remove_user(live.admin_id)
    _fail_once(monkeypatch, live.app.state.decision_store, "supersede_if_pending")
    await _sweep(live)
    await _sweep(live)
    assert await _status(live, card["id"]) == "superseded"


@pytest.mark.asyncio
async def test_a_card_that_appears_after_the_first_look_is_still_ended(live, clock):
    store = live.app.state.coding_live_store
    request_id, _ = await store.add_request(live.admin_id, "laptop", "0" * 64, clock.t)
    await store.remove_user(live.admin_id)
    await _sweep(live)  # the ask has not made its card yet
    card = await live.app.state.decision_store.create(
        from_agent="@taOSc", question="Show laptop?", type="approve_deny",
        priority="blocking", project_id=None, user_id=live.admin_id,
        metadata={"_server_raised": True, "kind": "coding-collector-request",
                  "collector_request_id": request_id})
    await _sweep(live)
    assert await _status(live, card["id"]) == "superseded"


@pytest.mark.asyncio
async def test_a_collector_made_while_an_account_is_removed_goes_too(live, clock, monkeypatch):
    bob_id, bob = live.person("bob")
    await bob.aclose()
    store = live.app.state.coding_live_store
    await _open_card(live, bob_id, "laptop", clock)
    real, made = request_sweep.end_replaced_card, []

    async def meanwhile(app_state, decision_id):
        if not made:
            made.append(await store.create_collector(bob_id, "workbench"))
            await store.approve(bob_id, made[0]["collector_id"])
            await store.apply(made[0]["collector_id"], wire.parse(
                json.dumps(full(row())).encode()))
        await real(app_state, decision_id)

    monkeypatch.setattr(request_sweep, "end_replaced_card", meanwhile)
    assert (await live.admin.delete("/auth/users/bob")).status_code == 200
    assert made
    assert await store.by_credential(made[0]["credential"]) is None
    async with store._db.execute(
            "SELECT COUNT(*) FROM coding_live_sessions WHERE user_id = ?", (bob_id,)) as cur:
        assert (await cur.fetchone())[0] == 0


@pytest.mark.asyncio
async def test_a_request_that_runs_out_while_collecting_is_said_expired(live, clock, monkeypatch):
    store = live.app.state.coding_live_store
    real = store.collect_request

    async def late(request_id):
        clock.t += 601
        return await real(request_id)

    async with live.anon(TLS) as machine:
        rid, _ = await _allowed(live, machine)
        monkeypatch.setattr(store, "collect_request", late)
        assert (await _poll(machine, rid)).json() == {"status": "expired"}


def _record(live):
    return recorder(live.app.state.app_containers, live.app.state.cluster_pairing, live.app.state)


@pytest.mark.asyncio
async def test_a_remade_container_keeps_the_old_record_when_the_new_cannot_be_written(
        live, monkeypatch):
    key = await _paired(live)
    records = live.app.state.app_containers
    record = _record(live)
    await record("leads", "box", "default", _UUID)
    [old] = await records.list(node="box")
    assert (await _fetch(live, key, old["id"])).status_code == 200
    _fail_once(monkeypatch, records, "create")
    with pytest.raises(RuntimeError):
        await record("leads", "box", "default", _UUID)
    assert [r["id"] for r in await records.list(node="box")] == [old["id"]]
    assert await live.app.state.coding_live_store.container_line(old["id"])


@pytest.mark.asyncio
async def test_a_remade_container_at_the_limit_is_served_at_once(live, monkeypatch):
    monkeypatch.setattr(container_lines, "MAX_CONTAINERS_PER_USER", 1)
    key = await _paired(live)
    records = live.app.state.app_containers
    record = _record(live)
    await record("leads", "box", "default", _UUID)
    [old] = await records.list(node="box")
    assert (await _fetch(live, key, old["id"])).status_code == 200
    real, asked = container_record.end_container, []

    async def asks_first(app_state, container_id):
        [new] = [r for r in await records.list(node="box") if r["id"] != old["id"]]
        asked.append(asyncio.create_task(_fetch(live, key, new["id"])))
        await asyncio.wait(asked, timeout=1)  # it may have to wait for this
        await real(app_state, container_id)

    monkeypatch.setattr(container_record, "end_container", asks_first)
    await record("leads", "box", "default", _UUID)
    answer = await asked[0]
    assert answer.status_code == 200, answer.text
