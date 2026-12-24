"""What the owner's pairing dialog is told: the rights it may offer, where the
secure page is, which toast belongs to it, and what an approval grants."""
from __future__ import annotations

import pytest
import pytest_asyncio

from tinyagentos.device_pairing_qr import pair_ref

from helpers.pair_qr import (
    _ACTIVE,
    _BASE,
    _ask,
    _at,
    _devices,
    _proof,
    _scan,
    _secret_of,
    _view,
)


@pytest_asyncio.fixture
async def device(client, app):
    async with _at(app) as c:
        yield c


async def _from_the_lan(client, app, server="http://192.0.2.10:6969", headers=None):
    async with _at(app, server, "192.0.2.20") as c:
        c.cookies.set("taos_session", client.cookies["taos_session"])
        return (await c.get(_ACTIVE, headers=headers or {})).json()["request"]


@pytest.mark.asyncio
async def test_the_secure_page_is_named_only_where_the_code_is_withheld(client, app, device):
    await _ask(device)
    view = await _from_the_lan(client, app)
    assert view["secure_port"] == 6974 and view["qr_text"] is None
    assert view["qr_unavailable_reason"] == (
        "Open taOS on the computer it runs on, or in the taOS desktop, to see the QR code.")
    assert (await _view(client, view["id"]))["secure_port"] is None
    relayed = await _from_the_lan(client, app, headers={"X-Forwarded-For": "192.0.2.9"})
    assert relayed["secure_port"] is None
    app.state.main_port = 6974  # the listener could not start beside it
    assert (await _from_the_lan(client, app))["secure_port"] is None


@pytest.mark.asyncio
async def test_the_toast_says_which_request_it_is_for_without_its_id(client, app, device):
    pid = await _ask(device)
    ref = (await _view(client, pid))["ref"]
    rows = await app.state.notifications.list(limit=20)
    assert [r for r in rows if r["title"] == "Pair request"][0]["data"]["pair_ref"] == ref
    assert pid not in str(rows)


@pytest.mark.asyncio
@pytest.mark.parametrize("asked,extra", [
    (["sessions:read"], {"sessions:read"}),
    (["sessions:read", "sessions:content"], {"sessions:read", "sessions:content"}),
    (["activity:read"], {"activity:read"}),
    (["sessions:read", "tasks:read", "agents:write"], {"sessions:read", "tasks:read"}),
    (None, set()),
])
async def test_an_approval_grants_the_defaults_and_what_was_switched_on(
    client, app, device, asked, extra
):
    from tinyagentos.device_scopes import default_scopes, effective_scopes

    pid = await _ask(device)
    view = await _view(client, pid)
    assert view["ask_rights"] == [
        "activity:read", "sessions:content", "sessions:read", "tasks:read"]
    await _scan(device, pid, _secret_of(view))
    body = {"approve": True} if asked is None else {"approve": True, "device_rights": asked}
    r = await client.post(f"{_BASE}/{pid}/decision", json=body)
    assert r.status_code == 200, r.text
    (made,) = await _devices(app)
    assert effective_scopes(made) == default_scopes("embedded") | extra


@pytest.mark.asyncio
async def test_a_deny_grants_nothing(client, app, device):
    pid = await _ask(device)
    r = await client.post(
        f"{_BASE}/{pid}/decision", json={"approve": False, "device_rights": ["tasks:read"]})
    assert r.status_code == 200, r.text
    assert await _devices(app) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["qr", "pin"])
async def test_a_locked_request_shows_as_locked_without_its_code(client, app, device, method):
    pid = await _ask(device, pair_method=method)
    body = {"pin": "x"} if method == "pin" else {"scan_secret": "x"}
    for _ in range(5):
        await device.post(f"{_BASE}/{pid}/scan", json=body, headers=_proof())
    view = await _view(client, pid)
    assert (view["state"], view["qr_text"], view["pin"]) == ("locked", None, None)


@pytest.mark.asyncio
async def test_a_locked_request_does_not_hold_up_another(client, app, device):
    first = await _ask(device)
    for _ in range(5):
        await device.post(f"{_BASE}/{first}/scan", json={"scan_secret": "x"}, headers=_proof())
    async with _at(app, address="198.51.100.8") as other:
        second = await _ask(other, 1)
    assert (await _view(client, second))["state"] == "waiting"


@pytest.mark.asyncio
@pytest.mark.parametrize("closed,reason", [(True, "closed"), (False, "denied")])
async def test_the_device_learns_how_it_was_refused(client, app, device, closed, reason):
    pid = await _ask(device)
    before = (await device.get(f"{_BASE}/{pid}", headers=_proof())).json()
    assert "reason" not in before
    await client.post(f"{_BASE}/{pid}/decision", json={"approve": False, "closed": closed})
    got = (await device.get(f"{_BASE}/{pid}", headers=_proof())).json()
    assert (got["status"], got["reason"]) == ("denied", reason)


async def _pair_toasts(app, user_id):
    rows = await app.state.notifications.list(limit=20, user_id=user_id)
    return [r["data"]["pair_ref"] for r in rows if r["source"] == "pair_requests"]


@pytest.mark.asyncio
async def test_two_requests_in_a_row_leave_no_toast_of_the_first(client, app, device):
    first = await _ask(device)
    owner = (await app.state.device_pair_requests.get(first))["dialog_user"]
    assert await _pair_toasts(app, owner) == [pair_ref(first)]
    second = await _ask(device, 1)
    assert await _pair_toasts(app, owner) == [pair_ref(second)]


@pytest.mark.asyncio
@pytest.mark.parametrize("end", ["deny", "close", "approve", "lock", "expiry"])
async def test_a_request_that_is_over_takes_its_toast_with_it(client, app, device, end):
    pid = await _ask(device)
    owner = (await app.state.device_pair_requests.get(pid))["dialog_user"]
    view = await _view(client, pid)
    if end == "lock":
        for _ in range(5):
            await _scan(device, pid, "no")
    elif end == "expiry":
        db = app.state.device_pair_requests._db
        await db.execute(
            "UPDATE device_pair_requests SET expires_at_ts = '2000-01-01T00:00:00+00:00'")
        await db.commit()
        await client.get(_ACTIVE)
    else:
        if end == "approve":
            await _scan(device, pid, _secret_of(view))
        r = await client.post(f"{_BASE}/{pid}/decision",
                              json={"approve": end == "approve", "closed": end == "close"})
        assert r.status_code == 200, r.text
    assert await _pair_toasts(app, owner) == []
