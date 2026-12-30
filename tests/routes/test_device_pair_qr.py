"""Pairing a small device by QR code: the whole way, the approval lock and the
scan step."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import pytest_asyncio

from helpers.pair_qr import (
    _BASE,
    _HEX,
    _active,
    _answer,
    _ask,
    _at,
    _card,
    _decide,
    _devices,
    _owner,
    _pairing_events,
    _proof,
    _record_events,
    _scan,
    _secret_of,
    _refused_token,
    _still_locked,
    _view,
)


@pytest_asyncio.fixture
async def device(client, app):
    async with _at(app) as c:
        yield c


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
            "expires_at", "qr_text", "qr_unavailable_reason", "pair_method", "pin",
            "secure_port", "ask_rights", "ref"}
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
        assert all(set(p) == {"id", "ref", "state"} and ch == f"user:{_owner(app)}"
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
        await _refused_token(app, r, card)

    async def test_the_local_token(self, client, app, device):
        card = await _card(client, await _ask(device))
        async with _at(app, "http://test", "127.0.0.1") as c:
            r = await _answer(c, card, headers={
                "Authorization": f"Bearer {app.state.auth.get_local_token()}"})
        await _refused_token(app, r, card)

    async def test_a_linked_device(self, client, app, device):
        from starlette.requests import Request

        from tinyagentos.routes.decisions import apply_device_link_decision_answer

        card = await _card(client, await _ask(device))
        status, body, code = await apply_device_link_decision_answer(
            Request({"type": "http", "app": app, "headers": [], "state": {}}),
            peer={"local_user_id": _owner(app), "peer_did": "did:test:phone"},
            decision_id=card["id"], answer="approve")
        assert (status, code) == (403, "session_only_kind"), body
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
        assert (r.status_code, r.json()["error"]) == (
            409, "gate decisions cannot be answered by the asking agent")
        assert (await app.state.decision_store.get(card["id"]))["status"] == "pending"
        assert await _devices(app) == []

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
        assert view["state"] == "locked" and view["qr_text"] is None

    async def test_text_that_is_no_secret_is_403(self, client, device):
        pid = await _ask(device)
        for value in ("", "é" * 43, "x" * 200):
            r = await _scan(device, pid, value)
            assert r.status_code in (403, 422), (value, r.text)

    async def test_the_secret_is_accepted_once(self, client, device):
        pid = await _ask(device)
        secret = _secret_of(await _view(client, pid))
        assert (await _scan(device, pid, secret)).status_code == 200
        # the same device asking again is told the same; nothing else is accepted
        assert (await _scan(device, pid, secret)).status_code == 200
        assert (await _scan(device, pid, "A" * 43)).status_code == 403

    async def test_it_ends_with_the_request(self, client, app, device):
        pid = await _ask(device)
        secret = _secret_of(await _view(client, pid))
        await _answer(client, await _card(client, pid), "deny")
        assert (await _scan(device, pid, secret)).status_code == 403
        async with _at(app, address="198.51.100.8") as elsewhere:  # not silenced
            other = await _ask(elsewhere, 1)
        secret = _secret_of(await _view(client, other))
        await app.state.device_pair_requests._db.execute(
            "UPDATE device_pair_requests SET expires_at_ts = '2000-01-01T00:00:00+00:00'")
        assert (await _scan(device, other, secret, n=1)).status_code == 403
        assert await _active(client) is None

    async def test_secrets_of_one_request_on_another(self, client, app, device):
        a = await _ask(device, 1)
        async with _at(app, address="198.51.100.8") as elsewhere:
            b = await _ask(elsewhere, 2)
        secret_a = _secret_of(await _view(client, a))
        secret_b = app.state.device_pair_requests.code_of(b)
        assert secret_a != secret_b
        assert (await _scan(device, b, secret_a, n=2)).status_code == 403
        assert (await _scan(device, a, secret_a, n=2)).status_code == 404
        assert (await _scan(device, b, secret_b, n=1)).status_code == 404
        assert (await _view(client, a))["state"] == "waiting"
        assert (await _scan(device, a, secret_a, n=1)).status_code == 200
