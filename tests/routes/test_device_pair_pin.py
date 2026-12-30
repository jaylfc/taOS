"""Pairing a small device that has no camera: a PIN shown to the owner and typed
on the device."""
from __future__ import annotations

import hashlib
import logging
import re

import pytest
import pytest_asyncio

from helpers.pair_qr import (
    _ACTIVE,
    _BASE,
    _active,
    _answer,
    _ask,
    _at,
    _card,
    _decide,
    _devices,
    _pairing_events,
    _proof,
    _raw,
    _record_events,
    _view,
)


@pytest_asyncio.fixture
async def device(client, app):
    async with _at(app) as c:
        yield c


async def _ask_pin(device, n=0):
    return await _ask(device, n, pair_method="pin")


async def _type(device, pid, body, n=0):
    return await device.post(f"{_BASE}/{pid}/scan", json=body, headers=_proof(n))


def _other(pin: str) -> str:
    return f"{(int(pin) + 1) % 1_000_000:06d}"


@pytest.mark.asyncio
class TestPin:
    async def test_the_whole_way(self, client, app, device):
        pid = await _ask_pin(device)
        view = await _view(client, pid)
        assert re.fullmatch(r"\d{6}", view["pin"]) and view["pair_method"] == "pin"
        assert view["pin"] != view["verify_code"]
        assert view["qr_text"] is None and view["qr_unavailable_reason"] is None
        r = await _type(device, pid, {"pin": view["pin"]})
        assert (r.status_code, r.json()) == (200, {"status": "scanned"}), r.text
        after = await _view(client, pid)
        assert after["state"] == "scanned" and after["pin"] is None
        assert await _devices(app) == []
        assert (await _decide(client, pid, True)).status_code == 200
        got = (await device.get(f"{_BASE}/{pid}", headers=_proof())).json()
        assert got["status"] == "accepted"

    async def test_a_qr_request_has_no_pin(self, client, device):
        pid = await _ask(device)
        view = await _view(client, pid)
        assert view["pin"] is None and view["pair_method"] == "qr" and view["qr_text"]

    async def test_the_pin_leading_zeros(self, client, device, monkeypatch):
        import tinyagentos.device_pairing_qr as qr

        monkeypatch.setattr(qr.secrets, "randbelow", lambda n: 42)
        pid = await _ask_pin(device)
        assert (await _view(client, pid))["pin"] == "000042"

    async def test_any_other_method_is_refused(self, client, device):
        for value in ("", "nfc", "PIN"):
            r = await device.post(_BASE, json={
                "platform": "embedded", "pair_method": value,
                "poll_secret_sha256": hashlib.sha256(_raw(0)).hexdigest()})
            assert r.status_code == 400, (value, r.text)
        assert await _active(client) is None

    async def test_the_wrong_kind_is_refused(self, client, app, device):
        pid = await _ask_pin(device)
        pin = (await _view(client, pid))["pin"]
        for body in ({"scan_secret": pin}, {"scan_secret": "A" * 43}, {},
                     {"pin": pin, "scan_secret": "A" * 43}):
            r = await _type(device, pid, body)
            assert r.status_code == 400, (body, r.text)
        assert (await _type(device, pid, {"pin": pin})).status_code == 200
        async with _at(app, address="198.51.100.8") as elsewhere:
            other = await _ask(elsewhere, 1)
            await _decide(client, pid, False)
            secret = (await _view(client, other))["qr_text"].rsplit(":", 1)[1]
            for body in ({"pin": "123456"}, {"pin": secret[:16]}, {}):
                r = await _type(elsewhere, other, body, n=1)
                assert r.status_code == 400, (body, r.text)
            assert (await _type(elsewhere, other, {"scan_secret": secret}, n=1)).status_code == 200

    async def test_five_wrong_lock_it(self, client, device):
        pid = await _ask_pin(device)
        pin = (await _view(client, pid))["pin"]
        for value in ("é" * 6, "", _other(pin), _other(pin), _other(pin)):
            assert (await _type(device, pid, {"pin": value})).status_code == 403
        assert (await _type(device, pid, {"pin": pin})).status_code == 429
        view = await _view(client, pid)
        assert view["pin"] is None and view["state"] == "locked"

    async def test_wrong_device_secret_is_not_counted(self, client, device):
        pid = await _ask_pin(device)
        pin = (await _view(client, pid))["pin"]
        for _ in range(8):
            assert (await _type(device, pid, {"pin": pin}, n=9)).status_code == 404
        assert (await _type(device, pid, {"pin": pin})).status_code == 200

    async def test_it_ends_with_the_request(self, client, app, device):
        pid = await _ask_pin(device)
        pin = (await _view(client, pid))["pin"]
        assert (await _type(device, pid, {"pin": pin})).status_code == 200
        await _decide(client, pid, False)
        async with _at(app, address="198.51.100.8") as elsewhere:
            other = await _ask_pin(elsewhere, 1)
            pin = (await _view(client, other))["pin"]
            await _decide(client, other, False)
            assert app.state.device_pair_requests.code_of(other) == ""
            assert (await _type(elsewhere, other, {"pin": pin}, n=1)).status_code == 403

    async def test_approve_before_the_pin_is_refused(self, client, app, device):
        pid = await _ask_pin(device)
        card = await _card(client, pid)
        phone = await app.state.device_store.register(
            user_id=app.state.auth.find_user("admin")["id"], platform="ios")
        for r in (await _decide(client, pid, True), await _answer(client, card)):
            assert r.status_code == 409 and "PIN" in r.json()["error"], r.text
        async with _at(app, "http://test") as c:
            r = await _answer(c, card, headers={
                "Authorization": f"Bearer {phone['scoped_token']}"})
        assert r.status_code == 403, r.text  # only a signed-in screen answers it
        assert (await app.state.decision_store.get(card["id"]))["status"] == "pending"
        assert await app.state.device_pair_requests.set_decision(
            pid, "accepted", device_id="d", decided_by="x") is None

    @pytest.mark.parametrize("server,caller,shown", [
        ("http://127.0.0.1:6969", "127.0.0.1", True),
        ("http://100.64.0.1:6969", "100.64.0.2", True),
        ("http://192.0.2.10:6969", "192.0.2.20", False),
    ])
    async def test_only_over_a_safe_connection(self, client, app, device, server, caller, shown):
        await _ask_pin(device)
        async with _at(app, server, caller) as c:
            c.cookies.set("taos_session", client.cookies["taos_session"])
            view = (await c.get(_ACTIVE)).json()["request"]
        assert bool(view["pin"]) is shown, view
        if not shown:
            assert "PIN" in view["qr_unavailable_reason"]

    async def test_the_pin_is_nowhere_else(self, client, app, device, caplog, monkeypatch):
        from tinyagentos.routes import device_pair_requests as routes

        pin = "907113"
        monkeypatch.setattr(routes, "new_pin", lambda avoid: pin)
        events = _record_events(app)
        caplog.set_level(logging.DEBUG)
        made = await device.post(_BASE, json={
            "platform": "embedded", "pair_method": "pin",
            "poll_secret_sha256": hashlib.sha256(_raw(0)).hexdigest()})
        pid = made.json()["pair_request_id"]
        poll = await device.get(f"{_BASE}/{pid}", headers=_proof())
        assert (await _view(client, pid))["pin"] == pin
        await _type(device, pid, {"pin": "000000"})
        assert (await _type(device, pid, {"pin": pin})).status_code == 200
        assert (await _decide(client, pid, True)).status_code == 200
        everything = "".join([
            made.text, poll.text, (await client.get("/api/decisions")).text,
            str(await app.state.notifications.list(limit=100)), str(events), caplog.text])
        assert pin not in everything
        assert _pairing_events(events)


@pytest.mark.asyncio
@pytest.mark.parametrize("platform,method", [("embedded", "qr"), ("embedded", "pin"), ("ios", "qr")])
async def test_only_a_request_without_a_code_step_is_named_with_its_number(
    client, app, device, platform, method
):
    made = await device.post(_BASE, json={
        "platform": platform, "pair_method": method,
        "poll_secret_sha256": hashlib.sha256(_raw(0)).hexdigest()})
    number, pid = made.json()["verify_code"], made.json()["pair_request_id"]
    card = await _card(client, pid)
    (row,) = [r for r in await app.state.notifications.list(limit=20) if r["title"] == "Pair request"]
    for text in (card["question"], row["message"]):
        assert (number in text) is (platform == "ios"), text


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["pin", "qr"])
async def test_the_create_answer_names_the_method(device, method):
    made = await device.post(_BASE, json={
        "platform": "embedded", "pair_method": method,
        "poll_secret_sha256": hashlib.sha256(_raw(0)).hexdigest()})
    assert made.json()["pair_method"] == method, made.text


@pytest.mark.asyncio
async def test_the_create_answer_defaults_to_qr(device):
    made = await device.post(_BASE, json={
        "platform": "embedded", "poll_secret_sha256": hashlib.sha256(_raw(0)).hexdigest()})
    assert made.json()["pair_method"] == "qr", made.text


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["pin", "qr"])
class TestALostAnswerIsAskedAgain:
    async def _scanned(self, client, device, method):
        pid = await _ask(device, pair_method=method)
        view = await _view(client, pid)
        if method == "pin":
            body, wrong = {"pin": view["pin"]}, {"pin": _other(view["pin"])}
        else:
            body = {"scan_secret": view["qr_text"].rsplit(":", 1)[1]}
            wrong = {"scan_secret": "A" * 43}
        assert (await _type(device, pid, body)).status_code == 200
        return pid, body, wrong

    async def test_same_code_same_device(self, client, app, device, method):
        pid, body, wrong = await self._scanned(client, device, method)
        store = app.state.device_pair_requests
        before = await store.get(pid)
        events = _record_events(app)
        for _ in range(7):
            r = await _type(device, pid, body)
            assert (r.status_code, r.json()) == (200, {"status": "scanned"}), r.text
        assert await store.get(pid) == before and _pairing_events(events) == []
        assert (await _type(device, pid, body, n=9)).status_code == 404
        assert (await _type(device, pid, wrong)).status_code == 403
        assert (await store.get(pid))["scan_failures"] == 1
        assert (await _decide(client, pid, True)).status_code == 200
        r = await _type(device, pid, body)  # approved, the answer to the scan was lost
        assert (r.status_code, r.json()) == (200, {"status": "scanned"}), r.text

    async def test_not_once_the_request_ended(self, client, app, device, method):
        pid, body, _ = await self._scanned(client, device, method)
        await _decide(client, pid, False)
        assert (await _type(device, pid, body)).status_code == 403

    async def test_not_after_it_timed_out(self, client, app, device, method):
        pid, body, _ = await self._scanned(client, device, method)
        db = app.state.device_pair_requests._db
        await db.execute(
            "UPDATE device_pair_requests SET expires_at_ts = '2000-01-01T00:00:00+00:00'")
        await db.commit()
        assert (await _type(device, pid, body)).status_code == 403


    async def test_until_the_request_expires_and_no_longer(self, client, app, device, method):
        pid, body, _ = await self._scanned(client, device, method)
        assert (await _decide(client, pid, True)).status_code == 200
        await _ask(device, 5)  # another request changes nothing
        assert (await _type(device, pid, body)).status_code == 200
        db = app.state.device_pair_requests._db
        await db.execute(
            "UPDATE device_pair_requests SET expires_at_ts = '2000-01-01T00:00:00+00:00'"
            " WHERE id = ?", (pid,))
        await db.commit()
        assert (await _type(device, pid, body)).status_code == 403

    async def test_two_at_once_and_approved_in_between(
        self, client, app, device, method, monkeypatch
    ):
        pid, body, _ = await self._scanned(client, device, method)
        assert (await _decide(client, pid, True)).status_code == 200
        store = app.state.device_pair_requests
        real = store._scan_state
        first = [True]

        async def stale(pair_request_id):
            row = dict(await real(pair_request_id))
            if first:  # read before the other call recorded the scan
                first.clear()
                row.update(status="pending", scanned_ts=None)
            return row

        monkeypatch.setattr(store, "_scan_state", stale)
        assert (await _type(device, pid, body)).status_code == 200
