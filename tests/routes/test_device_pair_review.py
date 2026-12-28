"""Two answers at once, and an owner with many newer notifications."""
from __future__ import annotations

import asyncio

import pytest
import pytest_asyncio

from helpers.pair_qr import _BASE, _ask, _at, _proof, _view
from tinyagentos.device_pairing_qr import pair_ref


@pytest_asyncio.fixture
async def device(client, app):
    async with _at(app) as c:
        yield c


@pytest.mark.asyncio
async def test_deny_that_wins_over_close_is_told_as_deny(client, app, device, monkeypatch):
    from tinyagentos.routes import device_pair_dialog as dialog

    pid = await _ask(device)
    real = dialog.answer_decision
    both, first_done = asyncio.Event(), asyncio.Event()
    calls = []

    async def in_turn(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:  # Deny: wait until Close is also about to answer
            await asyncio.wait_for(both.wait(), 30)
            try:
                return await real(*args, **kwargs)
            finally:
                first_done.set()
        both.set()
        await asyncio.wait_for(first_done.wait(), 30)
        return await real(*args, **kwargs)

    monkeypatch.setattr(dialog, "answer_decision", in_turn)
    url = f"{_BASE}/{pid}/decision"

    async def close_after_deny_started():
        while not calls:
            await asyncio.sleep(0.01)
        return await client.post(url, json={"approve": False, "closed": True})

    deny, close = await asyncio.gather(
        client.post(url, json={"approve": False}), close_after_deny_started())
    assert (deny.status_code, close.status_code) == (200, 409), (deny.text, close.text)
    got = (await device.get(f"{_BASE}/{pid}", headers=_proof())).json()
    assert (got["status"], got["reason"]) == ("denied", "denied")


@pytest.mark.asyncio
async def test_a_finished_request_is_retired_behind_many_newer_notifications(
    client, app, device
):
    pid = await _ask(device)
    owner = (await app.state.device_pair_requests.get(pid))["dialog_user"]
    await _view(client, pid)
    for i in range(120):
        await app.state.notifications.add(
            title=f"n{i}", message="x", source="other", user_id=owner, timestamp=2_000_000_000 + i)
    r = await client.post(f"{_BASE}/{pid}/decision", json={"approve": False})
    assert r.status_code == 200, r.text
    rows = await app.state.notifications.list(limit=500, user_id=owner)
    assert pair_ref(pid) not in [(n.get("data") or {}).get("pair_ref") for n in rows]
