"""Card B (tsk-7wqxc3) tests: Decisions mirroring and verified signed answer-from-anywhere.

Drives three real in-process FastAPI controllers (A = origin, B = desktop, C = phone)
with real SQLite databases, real Ed25519 keys, and real route middleware.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import pytest_asyncio
from helpers.two_nodes import close_node, make_node, node_env
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks

from tinyagentos.device_link import (
    DOMAIN_DECISION_ANSWER,
    DOMAIN_NOTIFICATIONS_STATE,
)
from tinyagentos.routes.decisions import SERVER_RAISED_KEY


class _MeshTransport(httpx.AsyncBaseTransport):
    def __init__(self, nodes: dict[str, Any]) -> None:
        self._transports = {host: ASGITransport(app=node.asgi) for host, node in nodes.items()}
        self.offline: set[str] = set()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host or ""
        if host in self.offline:
            raise httpx.ConnectError(f"simulated offline peer: {host}")
        transport = self._transports.get(host)
        if transport is None:
            raise httpx.ConnectError(f"unknown peer host: {host}")
        return await transport.handle_async_request(request)


async def _init_node_full(name: str, data_dir: Path):
    node = await make_node(name, data_dir)
    for attr in (
        "notifications",
        "device_link",
        "decision_store",
        "device_store",
        "execution_policies",
        "auth_requests",
        "agent_scope_requests",
        "agent_registry",
    ):
        store = getattr(node.app.state, attr, None)
        if store is not None and getattr(store, "_db", None) is None and hasattr(store, "init"):
            await store.init()
    node.app.state.device_link._debounce_secs = 3600.0
    auth = node.app.state.auth
    with node_env(node.data_dir):
        auth.setup_user("admin", "Owner", "", "testpass")
        rec = auth.find_user("admin")
        assert rec is not None
        node.owner_user_id = rec["id"]
        node.session_cookie = auth.create_session(user_id=rec["id"], long_lived=True)
    ident = node.app.state.device_link.identity()
    node.did = ident["device_id"]
    node.pubkey_pem = ident["pubkey_pem"]
    node.base_url = f"http://{name}"
    return node


def _admin_client(node) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=node.asgi),
        base_url=node.base_url,
        cookies={"taos_session": node.session_cookie},
        event_hooks=csrf_event_hooks(),
    )


async def _close_node_full(node) -> None:
    for attr in (
        "device_link",
        "notifications",
        "decision_store",
        "device_store",
        "execution_policies",
        "auth_requests",
        "agent_scope_requests",
        "agent_registry",
    ):
        store = getattr(node.app.state, attr, None)
        if store is not None and getattr(store, "_db", None) is not None and hasattr(store, "close"):
            await store.close()
    await close_node(node)


async def _link_pair(a, b, *, token_ab: str, token_ba: str, send_a=True, recv_a=True, send_b=True, recv_b=True) -> None:
    async with _admin_client(a) as ca, _admin_client(b) as cb:
        r1 = await ca.post(
            "/api/settings/device-link/peers",
            json={
                "peer_did": b.did,
                "name": b.name,
                "base_url": b.base_url,
                "pubkey_pem": b.pubkey_pem,
                "inbound_token": token_ba,
                "outbound_token": token_ab,
            },
        )
        assert r1.status_code == 201, r1.text
        r2 = await cb.post(
            "/api/settings/device-link/peers",
            json={
                "peer_did": a.did,
                "name": a.name,
                "base_url": a.base_url,
                "pubkey_pem": a.pubkey_pem,
                "inbound_token": token_ab,
                "outbound_token": token_ba,
            },
        )
        assert r2.status_code == 201, r2.text
        assert (await ca.patch(f"/api/settings/device-link/peers/{b.did}", json={"send_enabled": send_a, "receive_enabled": recv_a})).status_code == 200
        assert (await cb.patch(f"/api/settings/device-link/peers/{a.did}", json={"send_enabled": send_b, "receive_enabled": recv_b})).status_code == 200


@pytest_asyncio.fixture
async def three_nodes(tmp_path: Path):
    a = await _init_node_full("node-pi", tmp_path / "pi")
    b = await _init_node_full("node-desktop", tmp_path / "desktop")
    c = await _init_node_full("node-phone", tmp_path / "phone")
    nodes = {"node-pi": a, "node-desktop": b, "node-phone": c}
    mesh = _MeshTransport(nodes)
    mesh_client = httpx.AsyncClient(transport=mesh)
    for n in (a, b, c):
        n.app.state.device_link.set_http_client(mesh_client)
    await _link_pair(a, b, token_ab="tok-pi-to-desk-0001", token_ba="tok-desk-to-pi-0001")
    await _link_pair(a, c, token_ab="tok-pi-to-phone-0001", token_ba="tok-phone-to-pi-0001")
    try:
        yield a, b, c
    finally:
        await mesh_client.aclose()
        for n in (a, b, c):
            await _close_node_full(n)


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
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url=a.base_url) as anon:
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
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url=a.base_url) as anon:
        resp = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": "Bearer tok-desk-to-pi-0001"},
            json=env,
        )
    assert resp.status_code == 403
    assert resp.json()["error"] == "other_persons_device"
    still = await a.app.state.decision_store.get(dec["id"])
    assert still["status"] == "pending"


@pytest.mark.asyncio
async def test_refusal_locked_device_stale_and_regressed_lock_session(three_nodes):
    a, b, _c = three_nodes
    dec1 = await _create_pending_decision(a, question="Q1?")
    dec2 = await _create_pending_decision(a, question="Q2?")
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url=a.base_url) as anon:
        r_locked = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": "Bearer tok-desk-to-pi-0001"},
            json=_signed_answer(b, a, dec1["id"], unlocked=False, lock_session_id=5),
        )
        assert r_locked.status_code == 403
        assert r_locked.json()["error"] == "device_locked"

        r_stale = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": "Bearer tok-desk-to-pi-0001"},
            json=_signed_answer(b, a, dec1["id"], unlocked=True, lock_session_id=5, unlocked_at_ts=int(time.time()) - 120),
        )
        assert r_stale.status_code == 403
        assert r_stale.json()["error"] == "stale_lock_state"

        r_ok = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": "Bearer tok-desk-to-pi-0001"},
            json=_signed_answer(b, a, dec1["id"], unlocked=True, lock_session_id=5),
        )
        assert r_ok.status_code == 200, r_ok.text

        r_regressed = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": "Bearer tok-desk-to-pi-0001"},
            json=_signed_answer(b, a, dec2["id"], unlocked=True, lock_session_id=4),
        )
        assert r_regressed.status_code == 403
        assert r_regressed.json()["error"] == "stale_lock_session"


@pytest.mark.asyncio
async def test_refusal_stale_timestamp(three_nodes):
    a, b, _c = three_nodes
    dec = await _create_pending_decision(a)
    env = _signed_answer(b, a, dec["id"], ts=int(time.time()) - 180)
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url=a.base_url) as anon:
        resp = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": "Bearer tok-desk-to-pi-0001"},
            json=env,
        )
    assert resp.status_code == 403
    assert resp.json()["error"] == "stale_timestamp"


@pytest.mark.asyncio
async def test_refusal_replayed_nonce(three_nodes):
    a, b, _c = three_nodes
    dec1 = await _create_pending_decision(a, question="First?")
    env = _signed_answer(b, a, dec1["id"], nonce="fixed-nonce-1234567890")
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url=a.base_url) as anon:
        r1 = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": "Bearer tok-desk-to-pi-0001"},
            json=env,
        )
        assert r1.status_code == 200
        r2 = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": "Bearer tok-desk-to-pi-0001"},
            json=env,
        )
    assert r2.status_code == 409
    assert r2.json()["error"] == "replayed_nonce"


@pytest.mark.asyncio
async def test_refusal_already_answered(three_nodes):
    a, b, c = three_nodes
    dec = await _create_pending_decision(a)
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url=a.base_url) as anon:
        r1 = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": "Bearer tok-desk-to-pi-0001"},
            json=_signed_answer(b, a, dec["id"], answer="approve"),
        )
        assert r1.status_code == 200
        r2 = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": "Bearer tok-phone-to-pi-0001"},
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
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url=a.base_url) as client:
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
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url=a.base_url) as anon:
        r_bad = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": "Bearer tok-desk-to-pi-0001"},
            json=env,
        )
        assert r_bad.status_code == 401
        assert r_bad.json()["error"] == "invalid_signature"

        peer = await a.app.state.device_link.get_peer(b.did)
        assert peer is not None and peer["status"] == "active"

        r_good = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": "Bearer tok-desk-to-pi-0001"},
            json=_signed_answer(b, a, dec["id"], answer="approve"),
        )
        assert r_good.status_code == 200


@pytest.mark.asyncio
async def test_refusal_wrong_domain_separator(three_nodes):
    a, b, _c = three_nodes
    dec = await _create_pending_decision(a)
    env = _signed_answer(b, a, dec["id"], domain=DOMAIN_NOTIFICATIONS_STATE)
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url=a.base_url) as anon:
        resp = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": "Bearer tok-desk-to-pi-0001"},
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
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url=a.base_url) as anon:
        resp = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": "Bearer tok-desk-to-pi-0001"},
            json=_signed_answer(b, a, dec["id"], answer="approve"),
        )
    assert resp.status_code == 403
    assert resp.json()["error"] == "peer_revoked"


@pytest.mark.asyncio
async def test_refusal_rate_limit_10_per_minute(three_nodes):
    a, b, _c = three_nodes
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url=a.base_url) as anon:
        statuses = []
        for idx in range(11):
            resp = await anon.post(
                "/api/device-link/v1/decisions/answer",
                headers={"Authorization": "Bearer tok-desk-to-pi-0001"},
                json=_signed_answer(b, a, f"dec-nonexistent-{idx}", answer="approve"),
            )
            statuses.append(resp.status_code)
    assert statuses[-1] == 429


@pytest.mark.asyncio
async def test_refusal_invalid_option(three_nodes):
    a, b, _c = three_nodes
    dec = await _create_pending_decision(a)
    async with AsyncClient(transport=ASGITransport(app=a.asgi), base_url=a.base_url) as anon:
        resp = await anon.post(
            "/api/device-link/v1/decisions/answer",
            headers={"Authorization": "Bearer tok-desk-to-pi-0001"},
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
                json={
                    "origin_did": a.did,
                    "origin_id": dec["id"],
                    "answer": "approve",
                    "unlocked": True,
                    "lock_session_id": 7,
                    "unlocked_at_ts": int(time.time()),
                },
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
