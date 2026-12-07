"""Device-link decision answers: refusals for caller, lock state, toggles, shapes.

Drives the real forward route on the answering controller and the real wire
route on the origin controller through the shared harness.
"""
from __future__ import annotations

import time

import httpx
import pytest
import pytest_asyncio
from helpers.device_link_harness import (
    admin_client,
    agent_token,
    bearer_client,
    close_mesh,
    host_of,
    link,
    make_mesh,
)
from httpx import ASGITransport

from tinyagentos.device_link import DOMAIN_DECISION_ANSWER
from tinyagentos.routes import auth as auth_routes

SETTINGS = "/api/settings/device-link"
WIRE_ANSWER = "/api/device-link/v1/decisions/answer"


async def _init_extra(node) -> None:
    for attr in ("device_store", "execution_policies", "agent_registry"):
        store = getattr(node.app.state, attr, None)
        if store is not None and getattr(store, "_db", None) is None and hasattr(store, "init"):
            await store.init()
    node.app.state.device_link._debounce_secs = 3600.0


@pytest_asyncio.fixture
async def mesh(tmp_path):
    nodes, m, http_client = await make_mesh(tmp_path, names=("node-pi", "node-desktop", "node-phone"))
    for n in nodes:
        await _init_extra(n)
    try:
        yield (*nodes, m)
    finally:
        await close_mesh(nodes, http_client)


@pytest_asyncio.fixture
async def paired(mesh):
    a, b, c, m = mesh
    await link(a, b, answer=True)
    await link(a, c, answer=True)
    return a, b, c, m


def _sign(dl, *, domain, payload, recipient_did, **kw):
    return dl.sign_envelope(domain=domain, payload=payload, recipient_did=recipient_did, **kw)


def _unlock(monkeypatch, *, session: int = 1000, age: float = 0.0, locked: bool = False) -> None:
    monkeypatch.setattr(auth_routes, "_CONSOLE_LOCKED", locked)
    monkeypatch.setattr(auth_routes, "_CONSOLE_SESSION", session)
    monkeypatch.setattr(auth_routes, "_CONSOLE_UNLOCKED_AT", time.time() - age, raising=False)


async def _decision(node, *, user_id=None, metadata=None, question="Deploy release?"):
    return await node.app.state.decision_store.create(
        from_agent="release-agent",
        question=question,
        type="approve_deny",
        options=[{"label": "Approve", "value": "approve"}, {"label": "Deny", "value": "deny"}],
        priority="blocking",
        user_id=node.owner_user_id if user_id is None else user_id,
        metadata=metadata or {},
    )


def _answer_env(sender, origin, decision_id, answer="approve", *, unlocked_at_ts=None, lock_session_id=1, **extra):
    now = int(time.time())
    payload = {
        "origin_did": origin.app.state.device_link.device_id,
        "origin_id": decision_id,
        "answering_did": sender.app.state.device_link.device_id,
        "answer": answer,
        "unlocked": True,
        "lock_session_id": lock_session_id,
        "unlocked_at_ts": now if unlocked_at_ts is None else unlocked_at_ts,
        **extra,
    }
    return _sign(
        sender.app.state.device_link, domain=DOMAIN_DECISION_ANSWER, payload=payload,
        recipient_did=origin.app.state.device_link.device_id,
    )


async def _post_answer(sender, origin, env, *, raise_app_exceptions=False):
    row = await sender.app.state.device_link._get_peer_raw(origin.app.state.device_link.device_id)
    tr = ASGITransport(app=origin.asgi, raise_app_exceptions=raise_app_exceptions)
    async with httpx.AsyncClient(
        transport=tr, base_url="http://node-pi", headers={"Authorization": f"Bearer {row['outbound_token']}"}
    ) as c:
        return await c.post(WIRE_ANSWER, json=env)


def _forward_body(origin, decision_id, **extra):
    return {
        "origin_did": origin.app.state.device_link.device_id,
        "origin_id": decision_id,
        "answer": "approve",
        "unlocked": True,
        "lock_session_id": 1,
        "unlocked_at_ts": int(time.time()),
        **extra,
    }


async def _status(node, decision_id) -> str:
    return (await node.app.state.decision_store.get(decision_id))["status"]


# --------------------------------------------------------------------------
# Caller rules
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_agent_token_is_refused_on_decision_link_routes(paired, monkeypatch):
    a, b, _c, _m = paired
    _unlock(monkeypatch)
    dec = await _decision(a)
    tok = await agent_token(b)
    a_did = a.app.state.device_link.device_id
    async with bearer_client(b, tok) as c:
        calls = [
            ("POST", f"{SETTINGS}/decisions/answer", _forward_body(a, dec["id"])),
            ("POST", f"{SETTINGS}/peers/{a_did}/revoke", None),
            ("GET", f"{SETTINGS}/audit", None),
        ]
        for method, path, body in calls:
            r = await c.request(method, path, json=body)
            assert r.status_code == 403, (path, r.status_code, r.text)
    assert await _status(a, dec["id"]) == "pending"


@pytest.mark.asyncio
async def test_host_local_token_is_refused_on_the_forward_route(paired, monkeypatch):
    a, b, _c, _m = paired
    _unlock(monkeypatch)
    dec = await _decision(a)
    async with bearer_client(b, b.app.state.auth.get_local_token()) as c:
        r = await c.post(f"{SETTINGS}/decisions/answer", json=_forward_body(a, dec["id"]))
    assert r.status_code == 403, r.text
    assert await _status(a, dec["id"]) == "pending"


# --------------------------------------------------------------------------
# Lock state belongs to the answering controller, never to the request body
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_forward_is_refused_while_the_controller_is_locked(paired, monkeypatch):
    a, b, _c, _m = paired
    _unlock(monkeypatch, locked=True)
    dec = await _decision(a)
    async with admin_client(b) as c:
        r = await c.post(f"{SETTINGS}/decisions/answer", json=_forward_body(a, dec["id"]))
    assert r.status_code == 403 and r.json()["error"] == "device_locked", r.text
    assert await _status(a, dec["id"]) == "pending"


@pytest.mark.asyncio
async def test_forward_is_refused_when_the_unlock_is_stale(paired, monkeypatch):
    a, b, _c, _m = paired
    _unlock(monkeypatch, age=300)
    dec = await _decision(a)
    async with admin_client(b) as c:
        r = await c.post(f"{SETTINGS}/decisions/answer", json=_forward_body(a, dec["id"]))
    assert r.status_code == 403 and r.json()["error"] == "stale_lock_state", r.text
    assert await _status(a, dec["id"]) == "pending"


@pytest.mark.asyncio
async def test_forward_signs_the_controllers_lock_state_not_the_body(paired, monkeypatch):
    a, b, _c, _m = paired
    _unlock(monkeypatch, session=1000)
    dec = await _decision(a)
    b_did = b.app.state.device_link.device_id
    async with admin_client(b) as c:
        r = await c.post(
            f"{SETTINGS}/decisions/answer",
            json=_forward_body(a, dec["id"], lock_session_id=2**40, unlocked_at_ts=int(time.time()) + 30),
        )
    assert r.status_code == 200, r.text
    peer = await a.app.state.device_link.get_peer(b_did)
    assert peer["last_lock_session_id"] == 1000


@pytest.mark.asyncio
async def test_a_fresh_sign_in_counts_as_the_unlock_for_answering(paired, monkeypatch):
    a, b, _c, _m = paired
    monkeypatch.setattr(auth_routes, "_CONSOLE_LOCKED", False)
    monkeypatch.setattr(auth_routes, "_CONSOLE_SESSION", 1000)
    monkeypatch.setattr(auth_routes, "_CONSOLE_UNLOCKED_AT", 0.0, raising=False)
    dec = await _decision(a)
    async with admin_client(b) as c:
        before = await c.post(f"{SETTINGS}/decisions/answer", json=_forward_body(a, dec["id"]))
        assert before.status_code == 403, before.text
    async with httpx.AsyncClient(transport=ASGITransport(app=b.asgi), base_url="http://node-desktop") as anon:
        login = await anon.post("/auth/login", json={"username": "admin", "password": "testpass"})
        assert login.status_code == 200, login.text
    async with admin_client(b) as c:
        r = await c.post(f"{SETTINGS}/decisions/answer", json=_forward_body(a, dec["id"]))
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_origin_refuses_an_unlock_time_in_the_future(paired):
    a, b, _c, _m = paired
    dec = await _decision(a)
    env = _answer_env(b, a, dec["id"], unlocked_at_ts=int(time.time()) + 30)
    r = await _post_answer(b, a, env)
    assert r.status_code == 403 and r.json()["error"] == "stale_lock_state", r.text
    assert await _status(a, dec["id"]) == "pending"


# --------------------------------------------------------------------------
# Answer opt-in, kind rules, answer shapes
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_answer_is_refused_when_the_link_has_answers_off(mesh):
    a, b, _c, _m = mesh
    await link(a, b, answer=False)
    dec = await _decision(a)
    r = await _post_answer(b, a, _answer_env(b, a, dec["id"]))
    assert r.status_code == 403 and r.json()["error"] == "not_opted_in", r.text
    assert await _status(a, dec["id"]) == "pending"


@pytest.mark.asyncio
async def test_session_only_kind_cannot_be_answered_over_the_wire(paired):
    a, b, _c, _m = paired
    dec = await _decision(a, metadata={"kind": "memory_store_convert"})
    r = await _post_answer(b, a, _answer_env(b, a, dec["id"]))
    assert r.status_code == 403, r.text
    assert await _status(a, dec["id"]) == "pending"


@pytest.mark.asyncio
async def test_malformed_answer_shapes_are_refused_and_audited(paired):
    a, b, _c, _m = paired
    dec = await _decision(a)
    dl = a.app.state.device_link
    shapes = [
        {"answer": []},
        {"answer": {"x": 1}},
        {"answer": 5},
        {"answer": "approve", "other_value": 5},
        {"answer": "approve", "note": ["x"]},
    ]
    for shape in shapes:
        extra = dict(shape)
        answer = extra.pop("answer")
        before = len(await dl.list_audit(limit=500))
        env = _answer_env(b, a, dec["id"], answer, **extra)
        r = await _post_answer(b, a, env)
        assert r.status_code == 400, (shape, r.status_code, r.text)
        assert len(await dl.list_audit(limit=500)) == before + 1, shape
    assert await _status(a, dec["id"]) == "pending"


# --------------------------------------------------------------------------
# Responses and audit
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_forward_never_reflects_peer_or_network_error_text(paired, monkeypatch):
    a, b, _c, m = paired
    _unlock(monkeypatch)
    dec = await _decision(a)
    m.offline.add(host_of(a))
    async with admin_client(b) as c:
        r = await c.post(f"{SETTINGS}/decisions/answer", json=_forward_body(a, dec["id"]))
    assert r.status_code == 502, r.text
    assert "simulated offline" not in r.text and host_of(a) not in r.text
    assert r.json()["error"] == "origin_unreachable"


@pytest.mark.asyncio
async def test_unauthenticated_flood_writes_a_bounded_number_of_audit_rows(paired):
    a, _b, _c, _m = paired
    dl = a.app.state.device_link
    before = len(await dl.list_audit(limit=500))
    codes = []
    async with httpx.AsyncClient(
        transport=ASGITransport(app=a.asgi), base_url="http://node-pi",
        headers={"Authorization": "Bearer not-a-real-token"},
    ) as c:
        for i in range(80):
            r = await c.post(WIRE_ANSWER, json={"sender_did": f"dl-forged-{i}", "payload": {}})
            codes.append(r.status_code)
    rows = (await dl.list_audit(limit=500))[: 500]
    new = len(rows) - before
    assert 429 in codes
    assert new <= 30, new
    assert all(r["answering_did"] == "unauthenticated" for r in rows[:new] if r["refusal_code"] == "invalid_peer_token")


@pytest.mark.asyncio
async def test_other_persons_decision_looks_like_a_missing_one(paired):
    a, b, _c, _m = paired
    mine = await _decision(a, user_id="someone-else-entirely")
    r1 = await _post_answer(b, a, _answer_env(b, a, mine["id"]))
    r2 = await _post_answer(b, a, _answer_env(b, a, "dec-does-not-exist"))
    assert (r1.status_code, r1.json()["error"]) == (r2.status_code, r2.json()["error"])


@pytest.mark.asyncio
async def test_unowned_decision_is_not_mirrored_to_any_peer(paired):
    a, _b, _c, _m = paired
    await _decision(a, user_id="")
    queued = await a.app.state.device_link._db.execute("SELECT COUNT(*) FROM device_link_outbox")
    assert (await queued.fetchone())[0] == 0


@pytest.mark.asyncio
async def test_peer_cannot_dismiss_a_notification_it_was_never_sent(paired):
    a, b, _c, _m = paired
    never_sent = await a.app.state.notifications.add(
        title="Local only", message="not mirrored", level="info",
        source="taos:system", user_id=a.owner_user_id,
    )
    a_did = a.app.state.device_link.device_id
    env = _sign(
        b.app.state.device_link, domain="taos-device-link-notifications-state-v1", recipient_did=a_did,
        payload={"origin_did": a_did, "origin_id": str(never_sent), "state": "dismissed"},
    )
    row = await b.app.state.device_link._get_peer_raw(a_did)
    async with httpx.AsyncClient(
        transport=ASGITransport(app=a.asgi), base_url="http://node-pi",
        headers={"Authorization": f"Bearer {row['outbound_token']}"},
    ) as c:
        r = await c.post("/api/device-link/v1/notifications/state", json=env)
    assert r.status_code == 404, r.text
    rows = await a.app.state.notifications.list(user_id=a.owner_user_id)
    assert [x["id"] for x in rows] == [never_sent]
