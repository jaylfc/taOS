"""Asking twice at once, and an ask that is refused."""
from __future__ import annotations

import asyncio

import pytest

from .conftest import TLS
from .test_live_request_ends import _status
from .test_live_requests import _ask, _card, _poll


@pytest.mark.asyncio
async def test_two_asks_at_once_leave_one_card(live, monkeypatch):
    store = live.app.state.coding_live_store
    real = store._write

    async def slow(work, *, what):
        out = await real(work, what=what)
        if what in ("replace collector requests", "collector request"):
            await asyncio.sleep(0.2)  # the other ask gets as far as this one
        return out

    monkeypatch.setattr(store, "_write", slow)
    async with live.anon(TLS) as machine:
        first, second = await asyncio.gather(
            _ask(live, machine, secret="a" * 43), _ask(live, machine, secret="b" * 43))
    cards = [await _card(live, r.json()["request_id"]) for r in (first, second)]
    assert sorted([await _status(live, c) for c in cards]) == ["pending", "superseded"]


@pytest.mark.asyncio
async def test_a_refused_ask_leaves_the_older_request(live, monkeypatch):
    from tinyagentos.coding_live import requests

    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine, secret="a" * 43)).json()["request_id"]
        card = await _card(live, rid)
        monkeypatch.setattr(requests, "MAX_OPEN", 0)
        assert (await _ask(live, machine, secret="b" * 43)).status_code == 429
        assert (await _poll(machine, rid, "a" * 43)).json() == {"status": "pending"}
    assert await _status(live, card) == "pending"
