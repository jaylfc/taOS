"""A device that starts again, how far a silence reaches, and what the Decision
says when no code was checked."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

from helpers.pair_qr import (
    _BASE,
    _active,
    _ask,
    _at,
    _card,
    _decide,
    _pairing_events,
    _proof,
    _record_events,
    _secret_of,
    _view,
)


@pytest_asyncio.fixture
async def device(client, app):
    async with _at(app) as c:
        yield c


async def _status(app, pid):
    return (await app.state.device_pair_requests.get(pid))["status"]


async def _age(app, pid, seconds):
    then = (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()
    db = app.state.device_pair_requests._db
    await db.execute("UPDATE device_pair_requests SET decided_ts = ? WHERE id = ?", (then, pid))
    await db.commit()


@pytest.mark.asyncio
class TestStartingAgain:
    async def test_the_new_request_replaces_the_old_one(self, client, app, device):
        first = await _ask(device, 1)
        seen = _record_events(app)
        second = await _ask(device, 2)
        assert (await _active(client))["id"] == second
        assert await _status(app, first) == "expired"
        assert (first, "ended") in _pairing_events(seen)

    async def test_after_five_wrong_a_new_code_shows_at_once(self, client, app, device):
        first = await _ask(device, 1, pair_method="pin")
        for _ in range(5):
            await device.post(f"{_BASE}/{first}/scan", json={"pin": "x"}, headers=_proof(1))
        second = await _ask(device, 2, pair_method="pin")
        assert (await _view(client, second))["pin"]

    async def test_only_the_same_exact_address_and_only_small_devices(
        self, client, app, device
    ):
        first = await _ask(device, 1)
        async with _at(app, address="198.51.100.8") as other:
            await _ask(other, 2)
        await _ask(device, 3, platform="ios")
        await device.post(_BASE, json={"platform": "embedded"})  # refused
        assert await _status(app, first) == "pending"

    async def test_behind_a_shared_proxy_nothing_is_ended(self, client, app, device):
        first = await _ask(device, 1)
        device.headers["X-Forwarded-For"] = "203.0.113.5"
        await _ask(device, 2)
        assert await _status(app, first) == "pending"

    async def test_a_refused_request_ends_nothing(self, client, app, device):
        for n in (1, 2, 3):
            last = await _ask(device, n)
        with pytest.raises(AssertionError):
            await _ask(device, 4)  # over three in ten minutes
        assert await _status(app, last) == "pending"

    async def test_the_replaced_one_does_not_count_against_five(self, client, app, device):
        await _ask(device, 1)
        for i in range(4):
            async with _at(app, address=f"198.51.100.{20 + i}") as other:
                await _ask(other, 10 + i)
        await _ask(device, 2)


@pytest.mark.asyncio
class TestHowFarASilenceReaches:
    async def test_a_deny_never_covers_another_address(self, client, app):
        async with _at(app, address="2001:db8:1:1::1") as one:
            first = await _ask(one, 1)
            await _decide(client, first, False)
        async with _at(app, address="2001:db8:1:1::2") as neighbour:
            second = await _ask(neighbour, 2)
        assert (await _active(client))["id"] == second

    async def test_a_plain_close_is_silent_for_one_minute(self, client, app, device):
        first = await _ask(device, 1)
        r = await client.post(
            f"{_BASE}/{first}/decision", json={"approve": False, "closed": True})
        assert r.status_code == 200, r.text
        second = await _ask(device, 2)
        assert await _active(client) is None
        await _age(app, first, 61)
        assert (await _view(client, second))["state"] == "waiting"

    async def test_a_deny_still_lasts_after_a_minute(self, client, app, device):
        first = await _ask(device, 1)
        await _decide(client, first, False)
        await _ask(device, 2)
        await _age(app, first, 61)
        assert await _active(client) is None


@pytest.mark.parametrize("address,exact", [
    ("fe80::1:2", True), ("fd12:3456::9", True), ("::1", True),
    ("2001:db8:aaaa:bbbb::7", True),  # a /64 this controller is in
    ("2001:db8:cccc:dddd::7", False), ("192.0.2.4", True),
])
def test_which_callers_are_counted_one_by_one(monkeypatch, address, exact):
    import ipaddress

    from tinyagentos import device_pairing_qr as qr

    monkeypatch.setattr(
        qr, "_own_networks", lambda: [ipaddress.ip_network("2001:db8:aaaa:bbbb::/64")])
    assert (qr.limit_key(address) == address) is exact


@pytest.mark.asyncio
@pytest.mark.parametrize("platform", ["ios", "android", "embedded"])
async def test_the_card_says_when_no_code_was_checked(client, device, platform):
    pid = await _ask(device, platform=platform)
    context = (await _card(client, pid))["context"]
    assert ("No code was checked" in context) is (platform != "embedded"), context


@pytest.mark.asyncio
async def test_half_a_character_is_a_wrong_code_not_a_crash(client, device):
    pid = await _ask(device)
    secret = _secret_of(await _view(client, pid))
    r = await device.post(
        f"{_BASE}/{pid}/scan", content=b'{"scan_secret": "\\ud800"}',
        headers={**_proof(), "content-type": "application/json"})
    assert r.status_code in (400, 403, 422), r.text
    assert secret
