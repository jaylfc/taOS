"""The collector asks, the signed-in owner allows, the credential leaves once."""
from __future__ import annotations

import hashlib

import pytest

from .conftest import TLS, bearer

_REQUESTS = "/api/coding-sessions/collector/requests"
_SECRET = "s" * 43


async def _ask(live, c, machine="workbench", secret=_SECRET):
    return await c.post(_REQUESTS, json={
        "machine": machine, "poll_secret_sha256": hashlib.sha256(secret.encode()).hexdigest()})


async def _poll(c, request_id, secret=_SECRET):
    return await c.get(f"{_REQUESTS}/{request_id}", headers={"X-Taos-Poll-Secret": secret})


async def _card(live, request_id):
    items = (await live.admin.get("/api/decisions")).json()["items"]
    return next(d for d in items
                if (d["metadata"] or {}).get("collector_request_id") == request_id)


async def _answer(c, card, value):
    return await c.post(f"/api/decisions/{card['id']}/answer", json={"value": value})


@pytest.mark.asyncio
async def test_allow_hands_the_credential_out_once(live):
    async with live.anon(TLS) as machine:
        r = await _ask(live, machine)
        assert r.status_code == 201, r.text
        rid = r.json()["request_id"]
        assert (await _poll(machine, rid)).json() == {"status": "pending"}
        card = await _card(live, rid)
        assert card["question"] == "Show coding sessions from workbench on your devices?"
        assert _SECRET not in str(card) and "taoscol_" not in str(card)
        assert (await _answer(live.admin, card, "approve")).status_code == 200
        got = (await _poll(machine, rid)).json()
        assert got["status"] == "accepted" and got["credential"].startswith("taoscol_")
        assert got["server_cert_fingerprint"] and got["tls_port"]
        assert (await _poll(machine, rid)).json() == {"status": "accepted"}
    r = await live.admin.get("/api/coding-sessions/collector/credentials")
    assert [(c["machine"], c["status"]) for c in r.json()["collectors"]] == [
        ("workbench", "offline")]


@pytest.mark.asyncio
async def test_dont_allow_makes_nothing(live):
    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine)).json()["request_id"]
        assert (await _answer(live.admin, await _card(live, rid), "deny")).status_code == 200
        assert (await _poll(machine, rid)).json() == {"status": "denied"}
    r = await live.admin.get("/api/coding-sessions/collector/credentials")
    assert r.json()["collectors"] == []


@pytest.mark.asyncio
async def test_asking_again_replaces_the_old_credential(live):
    async with live.anon(TLS) as machine:
        for secret in ("a" * 43, "b" * 43):
            rid = (await _ask(live, machine, secret=secret)).json()["request_id"]
            await _answer(live.admin, await _card(live, rid), "approve")
            assert "credential" in (await _poll(machine, rid, secret)).json()
    r = await live.admin.get("/api/coding-sessions/collector/credentials")
    assert len(r.json()["collectors"]) == 1


@pytest.mark.asyncio
async def test_only_the_secret_collects_and_only_the_owner_answers(live):
    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine)).json()["request_id"]
        card = await _card(live, rid)
        phone = await live.app.state.device_store.register(
            user_id=live.admin_id, platform="ios")
        token = live.app.state.auth.get_local_token()
        for headers in (bearer(phone["scoped_token"]), bearer(token)):
            r = await machine.post(f"/api/decisions/{card['id']}/answer",
                                   json={"value": "approve"}, headers=headers)
            assert r.status_code >= 400, r.text
        _, other = live.person("bob")
        async with other:
            assert (await _answer(other, card, "approve")).status_code >= 400
        assert (await _poll(machine, rid, "x" * 43)).status_code == 404
        assert (await machine.get(f"{_REQUESTS}/{rid}")).status_code == 404
        assert (await _poll(machine, rid)).json() == {"status": "pending"}


@pytest.mark.asyncio
async def test_it_expires_and_is_limited(live, clock):
    async with live.anon(TLS) as machine:
        rid = (await _ask(live, machine)).json()["request_id"]
        card = await _card(live, rid)
        clock.t += 601
        assert (await _poll(machine, rid)).json() == {"status": "expired"}
        await _answer(live.admin, card, "approve")
        assert (await _poll(machine, rid)).json() == {"status": "expired"}
        codes = [(await _ask(live, machine)).status_code for _ in range(3)]
        assert codes == [201, 201, 429]
        assert (await _ask(live, machine, machine="bad\nname")).status_code == 422


@pytest.mark.asyncio
async def test_no_listener_no_request(live):
    live.app.state.device_tls_running = lambda: False
    async with live.anon(TLS) as machine:
        assert (await _ask(live, machine)).status_code == 503
