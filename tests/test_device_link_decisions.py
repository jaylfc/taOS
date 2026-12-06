"""Card B (tsk-7wqxc3) tests: Decisions mirroring and verified signed answer-from-anywhere.

Drives three real in-process FastAPI controllers (A = origin, B = desktop, C = phone)
with real SQLite databases, real Ed25519 keys, and real route middleware.
"""
from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from helpers.device_link_harness import admin_client as _admin_client
from helpers.device_link_harness import close_mesh, link, make_mesh, url_of
from httpx import ASGITransport, AsyncClient

from tinyagentos.device_link import (
    DOMAIN_DECISION_ANSWER,
    DOMAIN_NOTIFICATIONS_STATE,
)
from tinyagentos.routes import auth as auth_routes
from tinyagentos.routes.decisions import SERVER_RAISED_KEY


@pytest_asyncio.fixture
async def three_nodes(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(auth_routes, "_CONSOLE_LOCKED", False)
    monkeypatch.setattr(auth_routes, "_CONSOLE_SESSION", 1000)
    nodes, _mesh, http_client = await make_mesh(tmp_path, names=("node-pi", "node-desktop", "node-phone"))
    a, b, c = nodes
    for n in nodes:
        for attr in ("device_store", "execution_policies", "agent_registry"):
            store = getattr(n.app.state, attr, None)
            if store is not None and getattr(store, "_db", None) is None and hasattr(store, "init"):
                await store.init()
        n.app.state.device_link._debounce_secs = 3600.0
        ident = n.app.state.device_link.identity()
        n.did = ident["device_id"]
        n.base_url = url_of(n)
    await link(a, b, answer=True)
    await link(a, c, answer=True)
    a.tok_from_b = (await b.app.state.device_link._get_peer_raw(a.did))["outbound_token"]
    a.tok_from_c = (await c.app.state.device_link._get_peer_raw(a.did))["outbound_token"]
    monkeypatch.setattr(auth_routes, "_CONSOLE_UNLOCKED_AT", time.time(), raising=False)
    try:
        yield a, b, c
    finally:
        await close_mesh(nodes, http_client)


def _signed_answer(
    sender,
    origin,
    decision_id: str,
    answer: object = "approve",
    *,
    domain: str = DOMAIN_DECISION_ANSWER,
    ts: int | None = None,
    nonce: str | None = None,
    unlocked: bool = True,
    lock_session_id: int = 1,
    unlocked_at_ts: int | None = None,
    origin_did_override: str | None = None,
    answering_did_override: str | None = None,
) -> dict:
    now = int(time.time())
    payload = {
        "origin_did": origin_did_override or origin.did,
        "origin_id": decision_id,
        "answering_did": answering_did_override or sender.did,
        "answer": answer,
        "unlocked": unlocked,
        "lock_session_id": lock_session_id,
        "unlocked_at_ts": now if unlocked_at_ts is None else unlocked_at_ts,
    }
    return sender.app.state.device_link.sign_envelope(
        domain=domain,
        payload=payload,
        recipient_did=origin.did,
        ts=now if ts is None else ts,
        nonce=nonce,
    )


async def _create_pending_decision(node, *, question="Deploy release?", options=None, dtype="single_select", metadata=None, user_id=None) -> dict:
    return await node.app.state.decision_store.create(
        from_agent="release-agent",
        question=question,
        type=dtype,
        options=options if options is not None else [
            {"label": "Approve", "value": "approve"},
            {"label": "Deny", "value": "deny"},
        ],
        priority="blocking",
        user_id=user_id or node.owner_user_id,
        metadata=metadata or {},
    )


@pytest.mark.asyncio
async def test_refusal_unknown_device(three_nodes):
    a, b, _c = three_nodes
    dec = await _create_pending_decision(a)
    env = _signed_answer(b, a, dec["id"], answer="approve")
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url="http://node-pi") as anon:
        resp = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": "Bearer totally-unknown-peer-token"},
            json=env,
        )
    assert resp.status_code == 401
    assert resp.json()["error"] == "invalid_peer_token"
    audit = await a.app.state.device_link.list_audit(limit=10)
    assert any(row["refusal_code"] == "invalid_peer_token" and row["outcome"] == "refused" for row in audit)


@pytest.mark.asyncio
async def test_refusal_other_persons_device(three_nodes):
    a, b, _c = three_nodes
    dec = await _create_pending_decision(a, user_id="other-person-user-id-999")
    env = _signed_answer(b, a, dec["id"], answer="approve")
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url="http://node-pi") as anon:
        resp = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": f"Bearer {a.tok_from_b}"},
            json=env,
        )
    assert resp.status_code == 404
    assert resp.json()["error"] == "decision_not_found"
    still = await a.app.state.decision_store.get(dec["id"])
    assert still["status"] == "pending"


@pytest.mark.asyncio
async def test_refusal_locked_device_stale_and_regressed_lock_session(three_nodes):
    a, b, _c = three_nodes
    dec1 = await _create_pending_decision(a, question="Q1?")
    dec2 = await _create_pending_decision(a, question="Q2?")
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url="http://node-pi") as anon:
        r_locked = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": f"Bearer {a.tok_from_b}"},
            json=_signed_answer(b, a, dec1["id"], unlocked=False, lock_session_id=5),
        )
        assert r_locked.status_code == 403
        assert r_locked.json()["error"] == "device_locked"

        r_stale = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": f"Bearer {a.tok_from_b}"},
            json=_signed_answer(b, a, dec1["id"], unlocked=True, lock_session_id=5, unlocked_at_ts=int(time.time()) - 120),
        )
        assert r_stale.status_code == 403
        assert r_stale.json()["error"] == "stale_lock_state"

        r_ok = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": f"Bearer {a.tok_from_b}"},
            json=_signed_answer(b, a, dec1["id"], unlocked=True, lock_session_id=5),
        )
        assert r_ok.status_code == 200, r_ok.text

        r_regressed = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": f"Bearer {a.tok_from_b}"},
            json=_signed_answer(b, a, dec2["id"], unlocked=True, lock_session_id=4),
        )
        assert r_regressed.status_code == 403
        assert r_regressed.json()["error"] == "stale_lock_session"


@pytest.mark.asyncio
async def test_refusal_stale_timestamp(three_nodes):
    a, b, _c = three_nodes
    dec = await _create_pending_decision(a)
    env = _signed_answer(b, a, dec["id"], ts=int(time.time()) - 180)
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url="http://node-pi") as anon:
        resp = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": f"Bearer {a.tok_from_b}"},
            json=env,
        )
    assert resp.status_code == 403
    assert resp.json()["error"] == "stale_timestamp"


@pytest.mark.asyncio
async def test_refusal_replayed_nonce(three_nodes):
    a, b, _c = three_nodes
    dec1 = await _create_pending_decision(a, question="First?")
    env = _signed_answer(b, a, dec1["id"], nonce="fixed-nonce-1234567890")
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url="http://node-pi") as anon:
        r1 = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": f"Bearer {a.tok_from_b}"},
            json=env,
        )
        assert r1.status_code == 200
        r2 = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": f"Bearer {a.tok_from_b}"},
            json=env,
        )
    assert r2.status_code == 409
    assert r2.json()["error"] == "replayed_nonce"


@pytest.mark.asyncio
async def test_refusal_already_answered(three_nodes):
    a, b, c = three_nodes
    dec = await _create_pending_decision(a)
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url="http://node-pi") as anon:
        r1 = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": f"Bearer {a.tok_from_b}"},
            json=_signed_answer(b, a, dec["id"], answer="approve"),
        )
        assert r1.status_code == 200
        r2 = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": f"Bearer {a.tok_from_c}"},
            json=_signed_answer(c, a, dec["id"], answer="deny"),
        )
    assert r2.status_code == 409
    assert r2.json()["error"] == "already_answered"


@pytest.mark.asyncio
async def test_refusal_gate_kind_phone_bearer_on_old_and_wire_routes(three_nodes):
    a, b, _c = three_nodes
    dec = await _create_pending_decision(
        a,
        question="Allow shell execution?",
        dtype="approve_deny",
        options=[{"label": "Approve", "value": "approve"}, {"label": "Deny", "value": "deny"}],
        metadata={"kind": "execution_gate", "agent_name": "release-agent", "action_class": "shell", SERVER_RAISED_KEY: True},
    )
    phone_dev = await a.app.state.device_store.register(
        user_id=a.owner_user_id,
        platform="android",
        display_name="Phone",
    )
    phone_token = phone_dev["scoped_token"]
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url="http://node-pi") as client:
        r_old = await client.post(
            f"/api/decisions/{dec['id']}/answer",
            headers={"Authorization": f"Bearer {phone_token}"},
            json={"value": "approve"},
        )
        assert r_old.status_code == 409

        r_wire = await client.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": f"Bearer {phone_token}"},
            json=_signed_answer(b, a, dec["id"], answer="approve"),
        )
        assert r_wire.status_code == 401


@pytest.mark.asyncio
async def test_refusal_tampered_signature_never_revokes_peer(three_nodes):
    a, b, _c = three_nodes
    dec = await _create_pending_decision(a)
    env = _signed_answer(b, a, dec["id"], answer="approve")
    env["payload"]["answer"] = "deny"
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url="http://node-pi") as anon:
        r_bad = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": f"Bearer {a.tok_from_b}"},
            json=env,
        )
        assert r_bad.status_code == 401
        assert r_bad.json()["error"] == "invalid_signature"

        peer = await a.app.state.device_link.get_peer(b.did)
        assert peer is not None and peer["status"] == "active"

        r_good = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": f"Bearer {a.tok_from_b}"},
            json=_signed_answer(b, a, dec["id"], answer="approve"),
        )
        assert r_good.status_code == 200


@pytest.mark.asyncio
async def test_refusal_wrong_domain_separator(three_nodes):
    a, b, _c = three_nodes
    dec = await _create_pending_decision(a)
    env = _signed_answer(b, a, dec["id"], domain=DOMAIN_NOTIFICATIONS_STATE)
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url="http://node-pi") as anon:
        resp = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": f"Bearer {a.tok_from_b}"},
            json=env,
        )
    assert resp.status_code == 403
    assert resp.json()["error"] == "wrong_domain"


@pytest.mark.asyncio
async def test_refusal_revoked_device(three_nodes):
    a, b, _c = three_nodes
    dec = await _create_pending_decision(a)
    async with _admin_client(a) as ca:
        rev = await ca.post(f"/api/settings/device-link/peers/{b.did}/revoke")
        assert rev.status_code == 200
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url="http://node-pi") as anon:
        resp = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": f"Bearer {a.tok_from_b}"},
            json=_signed_answer(b, a, dec["id"], answer="approve"),
        )
    assert resp.status_code == 403
    assert resp.json()["error"] == "peer_revoked"


@pytest.mark.asyncio
async def test_refusal_rate_limit_10_per_minute(three_nodes):
    a, b, _c = three_nodes
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url="http://node-pi") as anon:
        statuses = []
        for idx in range(11):
            resp = await anon.post(
                "/api/device-link/v1/decisions/answer",
                headers={"Authorization": f"Bearer {a.tok_from_b}"},
                json=_signed_answer(b, a, f"dec-nonexistent-{idx}", answer="approve"),
            )
            statuses.append(resp.status_code)
    assert statuses[-1] == 429


@pytest.mark.asyncio
async def test_refusal_invalid_option(three_nodes):
    a, b, _c = three_nodes
    dec = await _create_pending_decision(a)
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url="http://node-pi") as anon:
        resp = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": f"Bearer {a.tok_from_b}"},
            json=_signed_answer(b, a, dec["id"], answer="not-a-valid-option"),
        )
    assert resp.status_code == 400
    assert resp.json()["error"] == "invalid_answer"


@pytest.mark.asyncio
async def test_green_decision_mirrors_answers_once_routes_a2a_once_and_clears_all_peers(three_nodes):
    a, b, c = three_nodes
    dec = await _create_pending_decision(
        a,
        question="Allow agent to run deploy script?",
        dtype="approve_deny",
        options=[{"label": "Approve", "value": "approve"}, {"label": "Deny", "value": "deny"}],
        metadata={
            "kind": "execution_gate",
            "agent_name": "release-agent",
            "action_class": "shell_deploy",
            SERVER_RAISED_KEY: True,
        },
    )
    await a.app.state.device_link.flush_now()

    for node in (b, c):
        notifs = await node.app.state.notifications.list(user_id=node.owner_user_id)
        mirrors = [n for n in notifs if (n.get("data") or {}).get("kind") == "decision.mirror"]
        assert len(mirrors) == 1, f"{node.name} missing decision.mirror: {notifs}"
        data = mirrors[0]["data"]
        assert data["origin_did"] == a.did
        assert data["origin_id"] == dec["id"]
        assert data["decision_kind"] == "execution_gate"
        assert data["question"] == "Allow agent to run deploy script?"

    with patch("tinyagentos.routes.decisions._route_answer_to_agent", new_callable=AsyncMock) as mock_route:
        async with _admin_client(b) as cb:
            ans_resp = await cb.post(
                "/api/settings/device-link/decisions/answer",
                json={"origin_did": a.did, "origin_id": dec["id"], "answer": "approve"},
            )
            assert ans_resp.status_code == 200, ans_resp.text
            assert mock_route.await_count == 1

    stored = await a.app.state.decision_store.get(dec["id"])
    assert stored["status"] == "answered"
    assert stored["answer"]["value"] == "approve"
    assert stored["answer"]["source"] == "device-link"
    assert stored["answer"]["answered_via"] == "device-link"
    assert stored["answer"]["answering_did"] == b.did

    await a.app.state.device_link.flush_now()

    for node in (b, c):
        remaining = await node.app.state.notifications.list(user_id=node.owner_user_id)
        active_mirrors = [n for n in remaining if (n.get("data") or {}).get("kind") == "decision.mirror"]
        assert active_mirrors == [], f"{node.name} did not clear mirrored card: {active_mirrors}"

    audit = await a.app.state.device_link.list_audit(limit=20)
    accepted = [r for r in audit if r["origin_id"] == dec["id"] and r["outcome"] == "accepted"]
    assert len(accepted) == 1
    assert accepted[0]["answering_did"] == b.did
    assert accepted[0]["kind"] == "execution_gate"
    assert "approve" not in str(accepted[0])
