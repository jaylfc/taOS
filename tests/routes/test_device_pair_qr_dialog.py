"""The owner's pairing dialog: who is shown the QR data, one dialog at a time, a
renewed certificate, other platforms and the database upgrade."""
from __future__ import annotations

import logging

import pytest
import pytest_asyncio

from helpers.pair_qr import (
    _ACTIVE,
    _BASE,
    _active,
    _answer,
    _ask,
    _at,
    _b64,
    _card,
    _decide,
    _devices,
    _owner,
    _pairing_events,
    _proof,
    _raw,
    _record_events,
    _scan,
    _secret_of,
    _view,
)


@pytest_asyncio.fixture
async def device(client, app):
    async with _at(app) as c:
        yield c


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
        ("http://100.64.0.1:6969", "100.64.0.2", {}, True),
        ("http://192.0.2.10:6969", "192.0.2.20", {}, False),
        ("http://192.0.2.10:6969", "100.64.0.2", {}, False),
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
        await _ask(device)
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
        # never written to disk
        rows = await (await app.state.device_pair_requests._db.execute(
            "SELECT * FROM device_pair_requests")).fetchall()
        assert secret not in str([tuple(row) for row in rows])


async def _age_denial(app, pid, minutes):
    from datetime import datetime, timedelta, timezone

    then = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()
    db = app.state.device_pair_requests._db
    await db.execute("UPDATE device_pair_requests SET decided_ts = ? WHERE id = ?", (then, pid))
    await db.commit()


async def _created(app, pid, minutes):
    """Move when a request was made, leaving it open."""
    from datetime import datetime, timedelta, timezone

    then = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()
    db = app.state.device_pair_requests._db
    await db.execute("UPDATE device_pair_requests SET created_ts = ? WHERE id = ?", (then, pid))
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
        first = await _ask(device, 1)
        if how == "dialog":
            assert (await _decide(client, first, False)).status_code == 200
        else:
            await _answer(client, await _card(client, first), "deny")
        assert await _active(client) is None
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
        during = await _ask(device, 2)
        assert await _active(client) is None
        # the pause ends: the one asked during it, still open, shows without asking again
        await _age_denial(app, first, 11)
        await _created(app, during, minutes=2)
        assert (await _active(client))["id"] == during
        later = await _ask(device, 3)
        assert (await _active(client))["id"] == later

    async def test_one_asked_before_the_deny_stays_silent(self, client, app, device):
        # behind a shared proxy a new request ends nothing, so both stay open
        device.headers["X-Forwarded-For"] = "203.0.113.5"
        older = await _ask(device, 1)
        newer = await _ask(device, 2)
        assert (await _active(client))["id"] == older   # behind the proxy a dialog does open
        await _decide(client, older, False)
        await _age_denial(app, older, 11)
        await _created(app, older, minutes=13)
        await _created(app, newer, minutes=12)
        assert await _active(client) is None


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
        assert slate["scan_failures"] == 0 and slate["pair_method"] == "qr"
        assert await store.set_decision(
            "old-slate", "accepted", device_id="d", decided_by="u") is None
        assert await store.set_decision(
            "old-phone", "accepted", device_id="d", decided_by="u")
        made = await store.create(platform="embedded", dialog_user="u", scan_secret="s")
        assert await store.record_scan(made["id"], "s") == "scanned"
    finally:
        await store.close()
