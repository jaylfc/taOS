"""Pairing a small device by QR code: the owner's dialog routes, scan step,
approval lock, and who is shown the QR data."""
from __future__ import annotations

import base64
import hashlib
import logging
import re
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

_BASE = "/api/devices/pair-requests"
_ACTIVE = f"{_BASE}/active"
_DEVICE = "https://testserver:6974"
_HEX = "0123456789abcdef"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _raw(n=0) -> bytes:
    return bytes([n + 1]) * 32


def _proof(n=0) -> dict:
    return {"X-Taos-Pair-Secret": _b64(_raw(n))}


def _at(app, base=_DEVICE, address="198.51.100.7", **kw):
    return AsyncClient(
        transport=ASGITransport(app=app, client=(address, 40000)), base_url=base, **kw)


@pytest_asyncio.fixture
async def device(client, app):
    async with _at(app) as c:
        yield c


async def _ask(c, n=0, platform="embedded", name="Slate"):
    r = await c.post(_BASE, json={
        "platform": platform, "display_name": name,
        "poll_secret_sha256": hashlib.sha256(_raw(n)).hexdigest()})
    assert r.status_code == 200, r.text
    return r.json()["pair_request_id"]


async def _active(client):
    r = await client.get(_ACTIVE)
    assert r.status_code == 200, r.text
    return r.json()["request"]


async def _view(client, pid):
    request = await _active(client)
    assert request and request["id"] == pid, request
    return request


async def _decide(client, pid, approve):
    return await client.post(f"{_BASE}/{pid}/decision", json={"approve": approve})


def _record_events(app):
    seen = []
    original = app.state.event_bus.publish_to

    async def record(channel, event):
        seen.append((channel, event.kind, dict(event.payload)))
        await original(channel, event)

    app.state.event_bus.publish_to = record
    return seen


def _pairing_events(seen):
    return [(p["id"], p["state"]) for _, kind, p in seen if kind == "device_pair_request"]


def _secret_of(view) -> str:
    return view["qr_text"].rsplit(":", 1)[1]


async def _scan(device, pid, scan_secret, n=0):
    return await device.post(
        f"{_BASE}/{pid}/scan", json={"scan_secret": scan_secret}, headers=_proof(n))


async def _card(client, pid):
    items = (await client.get("/api/decisions")).json()["items"]
    return next(d for d in items if (d.get("metadata") or {}).get("pair_request_id") == pid)


async def _answer(c, card, value="approve", **kw):
    return await c.post(f"/api/decisions/{card['id']}/answer", json={"value": value}, **kw)


def _owner(app):
    return app.state.auth.find_user("admin")["id"]


async def _devices(app):
    return await app.state.device_store.list_for_user(_owner(app))


async def _still_locked(app, response, card):
    assert response.status_code == 409, response.text
    assert "QR code" in response.json()["error"]
    assert (await app.state.decision_store.get(card["id"]))["status"] == "pending"
    assert await _devices(app) == []


@pytest.mark.asyncio
class TestTheWholeWay:
    async def test_show_scan_approve_collect(self, client, app, device):
        assert await _active(client) is None
        seen = _record_events(app)
        pid = await _ask(device)
        view = await _view(client, pid)
        fp = app.state.device_tls_fingerprint.replace(":", "")
        assert re.fullmatch(rf"taos-pair:1:{fp}:[A-Za-z0-9_-]{{43}}", view["qr_text"])
        assert len(fp) == 64 and set(fp) <= set(_HEX)
        assert set(view) == {
            "id", "display_name", "platform", "address", "verify_code", "state",
            "expires_at", "qr_text", "qr_unavailable_reason"}
        assert view["state"] == "waiting" and view["display_name"] == "Slate"
        assert view["platform"] == "embedded" and view["address"] == "198.51.100.7"
        assert re.fullmatch(r"\d{6}", view["verify_code"])
        assert view["qr_unavailable_reason"] is None

        r = await _scan(device, pid, _secret_of(view))
        assert (r.status_code, r.json()) == (200, {"status": "scanned"}), r.text
        after = await _view(client, pid)
        assert after["state"] == "scanned" and after["qr_text"] is None
        # scanning alone grants nothing
        assert await _devices(app) == []

        r = await _decide(client, pid, True)
        assert r.status_code == 200, r.text
        got = (await device.get(f"{_BASE}/{pid}", headers=_proof())).json()
        assert got["status"] == "accepted" and got["scoped_token"].startswith("taosdev_")
        assert await _active(client) is None
        assert (await _card(client, pid))["status"] == "answered"
        assert _pairing_events(seen) == [(pid, "new"), (pid, "scanned"), (pid, "ended")]
        assert all(set(p) == {"id", "state"} and ch == f"user:{_owner(app)}"
                   for ch, kind, p in seen if kind == "device_pair_request")

    async def test_approve_from_decisions_after_the_scan(self, client, app, device):
        seen = _record_events(app)
        pid = await _ask(device)
        await _scan(device, pid, _secret_of(await _view(client, pid)))
        r = await _answer(client, await _card(client, pid))
        assert r.status_code == 200, r.text
        assert len(await _devices(app)) == 1
        assert _pairing_events(seen)[-1] == (pid, "ended")


@pytest.mark.asyncio
class TestNoApprovalBeforeTheScan:
    async def test_signed_in_screen(self, client, app, device):
        card = await _card(client, await _ask(device))
        await _still_locked(app, await _answer(client, card), card)

    async def test_the_dialog_route(self, client, app, device):
        pid = await _ask(device)
        r = await _decide(client, pid, True)
        await _still_locked(app, r, await _card(client, pid))

    async def test_a_paired_phone(self, client, app, device):
        card = await _card(client, await _ask(device))
        phone = await app.state.device_store.register(user_id=_owner(app), platform="ios")
        async with _at(app, "http://test") as c:
            r = await _answer(c, card, headers={
                "Authorization": f"Bearer {phone['scoped_token']}"})
        assert r.status_code == 409 and "QR code" in r.json()["error"], r.text
        assert (await app.state.decision_store.get(card["id"]))["status"] == "pending"

    async def test_the_local_token(self, client, app, device):
        card = await _card(client, await _ask(device))
        async with _at(app, "http://test", "127.0.0.1") as c:
            r = await _answer(c, card, headers={
                "Authorization": f"Bearer {app.state.auth.get_local_token()}"})
        await _still_locked(app, r, card)

    async def test_a_linked_device(self, client, app, device):
        from starlette.requests import Request

        from tinyagentos.routes.decisions import apply_device_link_decision_answer

        card = await _card(client, await _ask(device))
        status, body, code = await apply_device_link_decision_answer(
            Request({"type": "http", "app": app, "headers": [], "state": {}}),
            peer={"local_user_id": _owner(app), "peer_did": "did:test:phone"},
            decision_id=card["id"], answer="approve")
        assert (status, code) == (409, "scan_required"), body
        assert (await app.state.decision_store.get(card["id"]))["status"] == "pending"
        assert await _devices(app) == []

    async def test_the_asking_agent_mirror(self, client, app, device):
        from tests.test_routes_decisions_agent import _agent_client, _mint_agent

        pid = await _ask(device)
        cid, token = await _mint_agent(app, None, ("decisions_write",))
        card = await app.state.decision_store.create(
            from_agent=cid, question="?", type="approve_deny", user_id=_owner(app),
            metadata={"kind": "device_pairing", "pair_request_id": pid,
                      "_server_raised": True})
        async with _agent_client(app, token) as agent:
            r = await agent.post(
                f"/api/decisions/{card['id']}/answer/agent", json={"value": "approve"})
        await _still_locked(app, r, card)

    async def test_the_store_itself_refuses(self, client, app, device):
        pid = await _ask(device)
        got = await app.state.device_pair_requests.set_decision(
            pid, "accepted", device_id="d", decided_by="x")
        assert got is None
        assert (await app.state.device_pair_requests.get(pid))["status"] == "pending"

    async def test_deny_needs_no_scan(self, client, app, device):
        pid = await _ask(device)
        r = await _answer(client, await _card(client, pid), "deny")
        assert r.status_code == 200, r.text
        assert (await device.get(f"{_BASE}/{pid}", headers=_proof())).json()["status"] == "denied"
        assert await _active(client) is None

    async def test_deny_on_the_dialog_route(self, client, app, device):
        seen = _record_events(app)
        pid = await _ask(device)
        r = await _decide(client, pid, False)
        assert r.status_code == 200, r.text
        assert (await device.get(f"{_BASE}/{pid}", headers=_proof())).json()["status"] == "denied"
        assert _pairing_events(seen)[-1] == (pid, "ended")
        assert (await _decide(client, pid, True)).status_code == 409
        assert (await _decide(client, "nope", False)).status_code == 404

    def test_every_place_that_records_an_answer_is_locked(self):
        source = Path(__file__).resolve().parents[2] / "tinyagentos"
        calls, guards = 0, 0
        for path in source.rglob("*.py"):
            text = path.read_text()
            calls += len(re.findall(r"\b(?:store|decision_store)\.answer\(", text))
            guards += len(re.findall(r"await pairing_approval_refusal\(", text))
        assert calls == guards == 3, (calls, guards)


@pytest.mark.asyncio
class TestScan:
    async def test_wrong_device_secret_is_404_and_not_counted(self, client, device):
        pid = await _ask(device)
        secret = _secret_of(await _view(client, pid))
        for _ in range(8):
            r = await _scan(device, pid, secret, n=9)
            assert (r.status_code, r.json()) == (404, {"detail": "pair request not found"})
        r = await device.post(f"{_BASE}/{pid}/scan", json={"scan_secret": secret})
        assert r.status_code == 404
        r = await _scan(device, "nope", secret)
        assert r.status_code == 404
        assert (await _scan(device, pid, secret)).status_code == 200

    async def test_wrong_scan_secret_is_403_then_429(self, client, device):
        pid = await _ask(device)
        secret = _secret_of(await _view(client, pid))
        for i in range(5):
            r = await _scan(device, pid, "A" * 43)
            assert r.status_code == 403, (i, r.text)
        for value in ("A" * 43, secret):
            r = await _scan(device, pid, value)
            assert r.status_code == 429, r.text
        view = await _view(client, pid)
        assert view["state"] == "waiting" and view["qr_text"] is None
        assert "wrong" in view["qr_unavailable_reason"]

    async def test_text_that_is_no_secret_is_403(self, client, device):
        pid = await _ask(device)
        for value in ("", "é" * 43, "x" * 200):
            r = await _scan(device, pid, value)
            assert r.status_code in (403, 422), (value, r.text)

    async def test_the_secret_works_once(self, client, device):
        pid = await _ask(device)
        secret = _secret_of(await _view(client, pid))
        assert (await _scan(device, pid, secret)).status_code == 200
        assert (await _scan(device, pid, secret)).status_code == 403

    async def test_it_ends_with_the_request(self, client, app, device):
        pid = await _ask(device)
        secret = _secret_of(await _view(client, pid))
        await _answer(client, await _card(client, pid), "deny")
        assert (await _scan(device, pid, secret)).status_code == 403
        other = await _ask(device, 1)
        secret = _secret_of(await _view(client, other))
        await app.state.device_pair_requests._db.execute(
            "UPDATE device_pair_requests SET expires_at_ts = '2000-01-01T00:00:00+00:00'")
        assert (await _scan(device, other, secret, n=1)).status_code == 403
        assert await _active(client) is None

    async def test_secrets_of_one_request_on_another(self, client, app, device):
        a, b = await _ask(device, 1), await _ask(device, 2)
        secret_a = _secret_of(await _view(client, a))
        secret_b = (await (await app.state.device_pair_requests._db.execute(
            "SELECT scan_secret FROM device_pair_requests WHERE id = ?", (b,))).fetchone())[0]
        assert secret_a != secret_b
        assert (await _scan(device, b, secret_a, n=2)).status_code == 403
        assert (await _scan(device, a, secret_a, n=2)).status_code == 404
        assert (await _scan(device, b, secret_b, n=1)).status_code == 404
        assert (await _view(client, a))["state"] == "waiting"
        assert (await _scan(device, a, secret_a, n=1)).status_code == 200


@pytest.mark.asyncio
class TestWhoSeesTheQr:
    async def test_nobody_without_the_owners_session(self, client, app, device):
        pid = await _ask(device)
        auth = app.state.auth
        phone = await app.state.device_store.register(user_id=_owner(app), platform="ios")
        async with _at(app, "http://test", "127.0.0.1") as anon:
            for headers in ({}, {"Authorization": f"Bearer {auth.get_local_token()}"},
                            {"Authorization": f"Bearer {phone['scoped_token']}"}):
                for method, url in (("GET", _ACTIVE), ("POST", f"{_BASE}/{pid}/decision")):
                    r = await anon.request(method, url, headers=headers, json={"approve": False})
                    assert r.status_code in (401, 403), (method, headers, r.text)
                    assert "taos-pair" not in r.text
        assert (await _view(client, pid))["state"] == "waiting"

    async def test_another_signed_in_person(self, client, app, device):
        pid = await _ask(device)
        auth = app.state.auth
        auth.add_user_invite("bob", "admin")
        data = auth._read_users()
        bob = next(u for u in data["users"] if u["username"] == "bob")
        bob["status"] = "active"
        for admin in (False, True):
            bob["is_admin"] = admin
            auth._write_users(data)
            cookies = {"taos_session": auth.create_session(bob["id"])}
            async with _at(app, "http://test", "127.0.0.1", cookies=cookies) as c:
                r = await c.get(_ACTIVE)
                assert r.status_code == 403 and "taos-pair" not in r.text, r.text
                r = await c.post(f"{_BASE}/{pid}/decision", json={"approve": False})
                assert r.status_code == 403, r.text

    @pytest.mark.parametrize("server,caller,headers,shown", [
        ("http://127.0.0.1:6969", "127.0.0.1", {}, True),
        ("http://[::1]:6969", "::1", {}, True),
        ("https://192.0.2.10:6969", "192.0.2.20", {}, True),
        ("http://100.64.0.1:6969", "100.100.1.2", {}, True),
        ("http://192.0.2.10:6969", "192.0.2.20", {}, False),
        ("http://192.0.2.10:6969", "100.100.1.2", {}, False),
        ("http://100.64.0.1:6969", "192.0.2.20", {}, False),
        ("http://192.0.2.10:6969", "192.0.2.20", {"X-Forwarded-Proto": "https"}, False),
        ("http://192.0.2.10:6969", "192.0.2.20", {"X-Forwarded-For": "127.0.0.1"}, False),
        ("http://127.0.0.1:6969", "127.0.0.1", {"X-Forwarded-For": "192.0.2.20"}, False),
    ])
    async def test_only_over_a_safe_connection(
            self, client, app, device, monkeypatch, server, caller, headers, shown):
        monkeypatch.delenv("TAOS_TRUST_FORWARDED_PROTO", raising=False)
        pid = await _ask(device)
        async with _at(app, server, caller) as c:
            c.cookies.set("taos_session", client.cookies["taos_session"])
            r = await c.get(_ACTIVE, headers=headers)
        view = r.json()["request"]
        assert view["id"] == pid
        assert bool(view["qr_text"]) is shown, view
        assert bool(view["qr_unavailable_reason"]) is not shown
        if not shown:
            assert "taos-pair" not in r.text
        assert r.headers["cache-control"] == "no-store"

    async def test_a_declared_tls_proxy(self, client, app, device, monkeypatch):
        monkeypatch.setenv("TAOS_TRUST_FORWARDED_PROTO", "1")
        pid = await _ask(device)
        async with _at(app, "http://192.0.2.10:6969", "192.0.2.20") as c:
            c.cookies.set("taos_session", client.cookies["taos_session"])
            for proto, shown in (("https", True), ("http", False), ("http, https", False)):
                r = await c.get(_ACTIVE, headers={"X-Forwarded-Proto": proto})
                assert bool(r.json()["request"]["qr_text"]) is shown, proto

    async def test_deciding_needs_the_csrf_token(self, client, app, device):
        pid = await _ask(device)
        cookies = {"taos_session": client.cookies["taos_session"]}
        async with _at(app, "http://test", "127.0.0.1", cookies=cookies) as c:
            r = await c.post(f"{_BASE}/{pid}/decision", json={"approve": False},
                             headers={"origin": "http://elsewhere.example"})
        assert r.status_code == 403, r.text
        assert (await _view(client, pid))["state"] == "waiting"

    async def test_the_secrets_stay_out_of_everything_else(self, client, app, device, caplog):
        published = _record_events(app)
        caplog.set_level(logging.DEBUG)
        pid = await _ask(device)
        secret = _secret_of(await _view(client, pid))
        await _scan(device, pid, "A" * 43)
        assert (await _scan(device, pid, secret)).status_code == 200
        assert (await _answer(client, await _card(client, pid))).status_code == 200
        everything = "".join([
            (await client.get("/api/decisions")).text,
            str(await app.state.notifications.list(limit=100)),
            str(published), caplog.text,
        ])
        for value in (secret, _b64(_raw(0))):
            assert value not in everything
        assert _pairing_events(published)
        row = await (await app.state.device_pair_requests._db.execute(
            "SELECT scan_secret FROM device_pair_requests WHERE id = ?", (pid,))).fetchone()
        assert row[0] == ""


async def _age_denial(app, pid, minutes):
    from datetime import datetime, timedelta, timezone

    then = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()
    db = app.state.device_pair_requests._db
    await db.execute("UPDATE device_pair_requests SET decided_ts = ? WHERE id = ?", (then, pid))
    await db.commit()


@pytest.mark.asyncio
class TestOneDialogAtATime:
    async def test_the_next_waits_its_turn(self, client, app, device):
        first = await _ask(device, 1)
        async with _at(app, address="198.51.100.8") as other:
            second = await _ask(other, 2)
        assert (await _active(client))["id"] == first
        assert (await _active(client))["id"] == first
        await _scan(device, first, _secret_of(await _view(client, first)), n=1)
        await _decide(client, first, True)
        assert (await _active(client))["id"] == second

    @pytest.mark.parametrize("how", ["dialog", "decisions"])
    async def test_deny_silences_that_address_for_ten_minutes(self, client, app, device, how):
        first, queued = await _ask(device, 1), await _ask(device, 2)
        if how == "dialog":
            assert (await _decide(client, first, False)).status_code == 200
        else:
            await _answer(client, await _card(client, first), "deny")
        assert await _active(client) is None  # the queued one from there too
        seen = _record_events(app)
        again = await _ask(device, 3)
        assert await _active(client) is None
        assert _pairing_events(seen) == []
        await _card(client, again)  # still a Decision
        async with _at(app, address="198.51.100.9") as other:
            elsewhere = await _ask(other, 4)
        assert (await _active(client))["id"] == elsewhere

    async def test_after_ten_minutes_it_may_ask_again(self, client, app, device):
        first = await _ask(device, 1)
        await _decide(client, first, False)
        await _age_denial(app, first, 9)
        await _ask(device, 2)
        assert await _active(client) is None
        await _age_denial(app, first, 11)
        later = await _ask(device, 3)
        assert (await _active(client))["id"] == later


@pytest.mark.asyncio
class TestCertificateRenewed:
    @pytest.mark.parametrize("when", ["before the QR", "before the scan", "before approval"])
    async def test_the_request_ends(self, client, app, device, when):
        pid = await _ask(device)
        card = await _card(client, pid)
        secret = _secret_of(await _view(client, pid))
        if when == "before approval":
            assert (await _scan(device, pid, secret)).status_code == 200
        app.state.device_tls_fingerprint = ":".join(["ab"] * 32)
        seen = _record_events(app)
        if when == "before the scan":
            assert (await _scan(device, pid, secret)).status_code == 403
        if when == "before approval":
            r = await _answer(client, card)
            assert r.status_code == 200, r.text
            assert await _devices(app) == []
        assert await _active(client) is None
        assert (pid, "ended") in _pairing_events(seen)
        got = (await device.get(f"{_BASE}/{pid}", headers=_proof())).json()
        assert got["status"] == "expired"


@pytest.mark.asyncio
@pytest.mark.parametrize("platform", ["ios", "android", "watchos", "wearos"])
async def test_other_platforms_are_as_before(client, app, device, platform):
    seen = _record_events(app)
    pid = await _ask(device, platform=platform)
    assert await _active(client) is None
    r = await _answer(client, await _card(client, pid))
    assert r.status_code == 200, r.text
    got = (await device.get(f"{_BASE}/{pid}", headers=_proof())).json()
    assert got["status"] == "accepted"
    assert _pairing_events(seen) == []


@pytest.mark.asyncio
async def test_only_the_scan_call_opens_without_a_sign_in(client, app, device):
    for method, path in (
        ("GET", f"{_BASE}/x/scan"), ("PUT", f"{_BASE}/x/scan"),
        ("POST", f"{_BASE}//scan"), ("POST", f"{_BASE}/x/y/scan"),
        ("POST", f"{_BASE}/x/scan/"), ("POST", f"{_BASE}/x/approve"),
        ("GET", _ACTIVE), ("POST", f"{_BASE}/x/decision"),
    ):
        r = await device.request(method, path)
        assert r.status_code == 401, (method, path, r.status_code)


@pytest.mark.asyncio
@pytest.mark.parametrize("has_hash_column", [False, True])
async def test_an_existing_database_upgrades(tmp_path, has_hash_column):
    import sqlite3

    from tinyagentos.device_pair_requests_store import DevicePairRequestsStore

    path = tmp_path / "device_pair_requests.db"
    db = sqlite3.connect(path)
    extra = ", poll_secret_sha256 TEXT NOT NULL DEFAULT ''" if has_hash_column else ""
    db.execute(
        "CREATE TABLE device_pair_requests (id TEXT PRIMARY KEY, platform TEXT NOT NULL, "
        "display_name TEXT NOT NULL DEFAULT '', verify_code TEXT NOT NULL, "
        "requester_ip TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending', "
        "device_id TEXT, token_claimed INTEGER NOT NULL DEFAULT 0, created_ts TEXT NOT NULL, "
        f"expires_at_ts TEXT NOT NULL, decided_ts TEXT, decided_by TEXT{extra})")
    for pid, platform in (("old-phone", "ios"), ("old-slate", "embedded")):
        db.execute(
            "INSERT INTO device_pair_requests (id, platform, verify_code, created_ts, "
            "expires_at_ts) VALUES (?, ?, '1', '2026-01-01', '2999-01-01')", (pid, platform))
    db.commit()
    db.close()
    store = DevicePairRequestsStore(path)
    await store.init()
    await store.close()
    await store.init()  # a second start changes nothing
    try:
        slate = await store.get("old-slate")
        assert slate["scanned_ts"] is None and slate["dialog_user"] == ""
        assert slate["scan_failures"] == 0 and "scan_secret" not in slate
        assert await store.set_decision(
            "old-slate", "accepted", device_id="d", decided_by="u") is None
        assert await store.set_decision(
            "old-phone", "accepted", device_id="d", decided_by="u")
        made = await store.create(platform="embedded", dialog_user="u", scan_secret="s")
        assert await store.record_scan(made["id"], "s") == "scanned"
    finally:
        await store.close()
