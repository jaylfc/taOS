"""Tests for the Decisions action log, delayed high-risk commit, and Undo/Revoke
inverse engine (Controller P2a).

These drive the real route handlers (POST /api/decisions/{id}/answer,
POST /api/decisions/{id}/undo, POST /api/decisions/{id}/revoke,
GET /api/decisions/{id}/action-log) through the test client, not helpers in
isolation.
"""

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from tinyagentos.routes.decisions import (
    SERVER_RAISED_KEY,
    _require_owner_session,
)


def _admin_uid(app) -> str:
    return app.state.auth.find_user("admin")["id"]


async def _make_gate_decision(app, uid: str, kind: str = "execution_gate") -> dict:
    meta = {SERVER_RAISED_KEY: True, "kind": kind}
    if kind == "execution_gate":
        meta.update(
            agent_name="agent-a", action_class="code-exec", tool="code_exec"
        )
    elif kind == "app_grant":
        meta.update(app_id="stream-chat", capabilities=["app.net", "app.memory"])
    return await app.state.decision_store.create(
        from_agent="agent-a",
        question="approve this?",
        type="approve_deny",
        user_id=uid,
        metadata=meta,
    )


async def _log_entries(app, decision_id: str) -> list[dict]:
    log = app.state.action_log
    return await log.get_decision_log(decision_id)


@pytest.mark.asyncio
async def test_action_log_recorded_on_approval(client):
    app = client._transport.app
    uid = _admin_uid(app)
    d = await app.state.decision_store.create(
        from_agent="agent-a",
        question="run code_exec?",
        type="approve_deny",
        priority="blocking",
        user_id=uid,
        metadata={
            SERVER_RAISED_KEY: True,
            "kind": "execution_gate",
            "agent_name": "agent-a",
            "action_class": "code-exec",
            "tool": "code_exec",
        },
    )
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "approve"})
    assert resp.status_code == 200, resp.text

    entries = await _log_entries(app, d["id"])
    assert len(entries) == 1
    entry = entries[0]
    assert entry["decision_id"] == d["id"]
    assert entry["actor"] == uid
    assert entry["device"] == "session"
    assert entry["risk_tier"] == "high"
    assert entry["inverse_op"] == "revoke_execution_grant"
    # No raw token secrets are stored.
    assert "secret" not in str(entry["grants"]).lower()
    assert entry["token"] is None if "token" in entry else True
    # Commit window is open (high risk).
    assert entry["undo_window_until"] is not None
    assert entry["committed"] is False
    assert entry["reverted"] is False
    assert entry["already_exercised"] is False


@pytest.mark.asyncio
async def test_high_risk_grant_delayed_commit(client, monkeypatch):
    import tinyagentos.routes.decisions as dmod

    monkeypatch.setattr(dmod, "HIGH_RISK_COMMIT_DELAY", 0.01)
    app = client._transport.app
    uid = _admin_uid(app)
    d = await _make_gate_decision(app, uid)

    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "approve"})
    assert resp.status_code == 200, resp.text

    # Grant must NOT be live during the undo window.
    assert await app.state.execution_policies.has_live_grant("agent-a", "code-exec") is False

    entries = await _log_entries(app, d["id"])
    assert entries[0]["committed"] is False
    assert entries[0]["risk_tier"] == "high"

    # After the window elapses the commit fires and the grant goes live.
    await asyncio.sleep(0.1)
    assert await app.state.execution_policies.has_live_grant("agent-a", "code-exec") is True
    entries = await _log_entries(app, d["id"])
    assert entries[0]["committed"] is True


@pytest.mark.asyncio
async def test_undo_within_window_cancels_commit(client, monkeypatch):
    import tinyagentos.routes.decisions as dmod

    monkeypatch.setattr(dmod, "HIGH_RISK_COMMIT_DELAY", 5.0)
    app = client._transport.app
    uid = _admin_uid(app)
    d = await _make_gate_decision(app, uid)

    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "approve"})
    assert resp.status_code == 200, resp.text
    assert await app.state.execution_policies.has_live_grant("agent-a", "code-exec") is False

    # Undo before the window elapses cancels the commit: grant never applied.
    resp = await client.post(f"/api/decisions/{d['id']}/undo", json={"reason": "changed mind"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "reverted"
    assert body["already_exercised"] is False

    current = await app.state.decision_store.get(d["id"])
    assert current["status"] == "reverted"
    assert await app.state.execution_policies.has_live_grant("agent-a", "code-exec") is False

    entries = await _log_entries(app, d["id"])
    assert entries[0]["reverted"] is True
    assert entries[0]["already_exercised"] is False


@pytest.mark.asyncio
async def test_low_risk_commits_immediately_and_undo_runs_inverse(client):
    app = client._transport.app
    uid = _admin_uid(app)
    d = await app.state.decision_store.create(
        from_agent="agent-a",
        question="plain approve?",
        type="approve_deny",
        user_id=uid,
    )
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "approve"})
    assert resp.status_code == 200, resp.text

    entries = await _log_entries(app, d["id"])
    assert len(entries) == 1
    assert entries[0]["risk_tier"] == "low"
    assert entries[0]["committed"] is True

    # Undo runs the inverse (a no-op for a plain decision) and reverts.
    resp = await client.post(f"/api/decisions/{d['id']}/undo", json={"reason": "reconsidered"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "reverted"
    assert resp.json()["already_exercised"] is False
    assert (await app.state.decision_store.get(d["id"]))["status"] == "reverted"


@pytest.mark.asyncio
async def test_revoke_after_commit_runs_inverse(client, monkeypatch):
    import tinyagentos.routes.decisions as dmod

    monkeypatch.setattr(dmod, "HIGH_RISK_COMMIT_DELAY", 0.01)
    app = client._transport.app
    uid = _admin_uid(app)
    d = await _make_gate_decision(app, uid)

    await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "approve"})
    # The grant is held open for the undo window; not live yet.
    assert await app.state.execution_policies.has_live_grant("agent-a", "code-exec") is False
    await asyncio.sleep(0.1)
    assert await app.state.execution_policies.has_live_grant("agent-a", "code-exec") is True

    # Revoke runs the inverse: the grant is removed.
    resp = await client.post(f"/api/decisions/{d['id']}/revoke", json={"reason": "revoked"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "reverted"
    assert resp.json()["already_exercised"] is False
    assert await app.state.execution_policies.has_live_grant("agent-a", "code-exec") is False
    assert (await app.state.decision_store.get(d["id"]))["status"] == "reverted"


@pytest.mark.asyncio
async def test_already_exercised_reported(client, monkeypatch):
    import tinyagentos.routes.decisions as dmod

    monkeypatch.setattr(dmod, "HIGH_RISK_COMMIT_DELAY", 0.01)
    app = client._transport.app
    uid = _admin_uid(app)
    d = await _make_gate_decision(app, uid)

    await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "approve"})
    # The grant is held open for the undo window; wait for it to commit.
    await asyncio.sleep(0.1)
    assert await app.state.execution_policies.has_live_grant("agent-a", "code-exec") is True

    entries = await _log_entries(app, d["id"])
    assert entries[0]["committed"] is True
    log = app.state.action_log
    await log.mark_exercised(entries[0]["id"])

    resp = await client.post(f"/api/decisions/{d['id']}/revoke", json={"reason": "revoked"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["already_exercised"] is True


@pytest.mark.asyncio
async def test_irreversible_decision_409(client):
    app = client._transport.app
    uid = _admin_uid(app)
    d = await app.state.decision_store.create(
        from_agent="agent-a",
        question="cannot be undone?",
        type="approve_deny",
        user_id=uid,
        metadata={
            SERVER_RAISED_KEY: True,
            "kind": "execution_gate",
            "agent_name": "agent-a",
            "action_class": "code-exec",
            "tool": "code_exec",
            "reversible": False,
            "irreversible_reason": "security boundary already crossed",
        },
    )
    await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "approve"})

    resp = await client.post(f"/api/decisions/{d['id']}/undo", json={"reason": "nope"})
    assert resp.status_code == 409, resp.text
    assert resp.json()["already_exercised"] is False

    resp = await client.post(f"/api/decisions/{d['id']}/revoke", json={"reason": "nope"})
    assert resp.status_code == 409, resp.text
    assert (await app.state.decision_store.get(d["id"]))["status"] == "answered"


def _fake_request(via: str | None, user_id: str | None) -> SimpleNamespace:
    return SimpleNamespace(state=SimpleNamespace(via=via, user_id=user_id))


@pytest.mark.asyncio
async def test_owner_session_gate_rejects_agent_and_device_bearers():
    """_require_owner_session is the undo/revoke gate: agent bearers
    (registry JWT) and device bearers get 403, only a signed-in session passes."""
    with pytest.raises(HTTPException) as exc:
        _require_owner_session(_fake_request("registry_jwt", None))
    assert exc.value.status_code == 403

    with pytest.raises(HTTPException) as exc:
        _require_owner_session(_fake_request("device_bearer", None))
    assert exc.value.status_code == 403

    # A signed-in owner session passes the gate.
    _require_owner_session(_fake_request("session", "admin-uid"))


@pytest.mark.asyncio
async def test_get_action_log_returns_entries(client):
    app = client._transport.app
    uid = _admin_uid(app)
    d = await _make_gate_decision(app, uid)
    await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "approve"})

    resp = await client.get(f"/api/decisions/{d['id']}/action-log")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["decision_id"] == d["id"]
    assert len(body["entries"]) == 1
    assert body["entries"][0]["risk_tier"] == "high"
    assert body["entries"][0]["inverse_op"] == "revoke_execution_grant"


@pytest.mark.asyncio
async def test_action_log_never_stores_raw_secrets(client):
    app = client._transport.app
    uid = _admin_uid(app)
    d = await _make_gate_decision(app, uid)
    await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "approve"})

    entries = await _log_entries(app, d["id"])
    text = str(entries[0])
    for secretish in ("token", "secret", "password", "key"):
        assert secretish not in text.lower(), text
