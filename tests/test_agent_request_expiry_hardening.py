"""Hardening tests for agent-request expiry.

Covers CodeRabbit findings on the expiry sweep: unrepresentable TTL values
must not 500 or silently mis-expire rows, fractional TTLs are preserved, each
store's sweep is failure-isolated, expiry takes the per-request approval lock,
and expiring an auth request retires its linked project_create Decision (and
that Decision can no longer be answered).
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from starlette.requests import Request


def _ago(**delta) -> datetime:
    return datetime.now(timezone.utc) - timedelta(**delta)


async def _set_created(store, request_id: str, when) -> None:
    ts = when if isinstance(when, str) else when.isoformat()
    await store._db.execute(
        "UPDATE auth_requests SET created_ts = ? WHERE id = ?", (ts, request_id)
    )
    await store._db.commit()


async def _auth_store(client, monkeypatch, tmp_path, name="auth-exp.db"):
    from tinyagentos.auth_requests_store import AuthRequestsStore

    store = AuthRequestsStore(tmp_path / name)
    await store.init()
    monkeypatch.setattr(client._transport.app.state, "auth_requests", store)
    return store


async def _auth(store, claim="pending-agent", **kwargs):
    return await store.create(
        identity_claim=claim,
        framework="openclaw",
        requested_scopes=["a2a_send"],
        reason="need access",
        **kwargs,
    )


def _app_request(app) -> Request:
    return Request(
        {"type": "http", "method": "GET", "path": "/", "headers": [], "app": app}
    )


@pytest.mark.parametrize(
    "raw", ["1e308", "4000000000", "1e20", "999999999", "nan", "inf", "-5", "0", "abc", "1e-12"]
)
def test_unrepresentable_ttl_keeps_default(monkeypatch, raw):
    from tinyagentos.agent_request_expiry import DEFAULT_TTL_DAYS, pending_ttl

    monkeypatch.setenv("TAOS_AGENT_REQUEST_TTL_DAYS", raw)
    assert pending_ttl() == timedelta(days=DEFAULT_TTL_DAYS)


def test_fractional_ttl_is_preserved(monkeypatch):
    from tinyagentos.agent_request_expiry import pending_ttl

    monkeypatch.setenv("TAOS_AGENT_REQUEST_TTL_DAYS", "0.5")
    assert pending_ttl() == timedelta(hours=12)


@pytest.mark.asyncio
async def test_cutoff_overflow_returns_no_stale_ids(client, monkeypatch, tmp_path):
    import tinyagentos.agent_request_expiry as expiry

    store = await _auth_store(client, monkeypatch, tmp_path)
    try:
        await _auth(store)
        # A timedelta that is valid but cannot be subtracted from "now".
        monkeypatch.setattr(expiry, "pending_ttl", lambda: timedelta(days=999_999_999))
        assert await expiry.expire_pending(store._db, "auth_requests") == []
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_huge_ttl_env_does_not_500_pending_list(client, monkeypatch, tmp_path):
    store = await _auth_store(client, monkeypatch, tmp_path)
    try:
        await _auth(store)
        monkeypatch.setenv("TAOS_AGENT_REQUEST_TTL_DAYS", "1e308")
        resp = await client.get("/api/agents/auth-requests?status=pending")
        assert resp.status_code == 200, resp.text
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_fractional_ttl_expires_only_older_rows(client, monkeypatch, tmp_path):
    store = await _auth_store(client, monkeypatch, tmp_path)
    try:
        old = await _auth(store, "thirteen-hours")
        recent = await _auth(store, "eleven-hours")
        await _set_created(store, old["id"], _ago(hours=13))
        await _set_created(store, recent["id"], _ago(hours=11))
        monkeypatch.setenv("TAOS_AGENT_REQUEST_TTL_DAYS", "0.5")
        resp = await client.get("/api/agents/auth-requests?status=pending")
        assert resp.status_code == 200, resp.text
        ids = [row["id"] for row in resp.json()["requests"]]
        assert old["id"] not in ids and recent["id"] in ids
        assert (await store.get(old["id"]))["status"] == "expired"
        assert (await store.get(recent["id"]))["status"] == "pending"
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_scope_store_failure_does_not_break_auth_intake_or_poll(
    client, monkeypatch, tmp_path
):
    from tinyagentos.agent_request_lifecycle import sweep_agent_requests

    app = client._transport.app
    store = await _auth_store(client, monkeypatch, tmp_path)
    rec = await _auth(store)

    class _BrokenDB:
        async def execute(self, *a, **kw):
            raise RuntimeError("scope db down")

    class _BrokenStore:
        _db = _BrokenDB()

    monkeypatch.setattr(app.state, "agent_scope_requests", _BrokenStore())
    try:
        # The combined sweep must swallow the unrelated store's error.
        await sweep_agent_requests(_app_request(app))
        listed = await client.get("/api/agents/auth-requests?status=pending")
        assert listed.status_code == 200, listed.text
        polled = await client.get(f"/api/agents/auth-requests/{rec['id']}")
        assert polled.status_code == 200, polled.text
        assert polled.json()["status"] == "pending"
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_broken_auth_store_does_not_stop_scope_sweep(client, monkeypatch, tmp_path):
    from tinyagentos.agent_request_lifecycle import sweep_agent_requests
    from tinyagentos.agent_scope_requests_store import AgentScopeRequestsStore

    app = client._transport.app
    scope = AgentScopeRequestsStore(tmp_path / "scope-exp.db")
    await scope.init()
    monkeypatch.setattr(app.state, "agent_scope_requests", scope)

    class _BrokenDB:
        async def execute(self, *a, **kw):
            raise RuntimeError("auth db down")

    class _BrokenStore:
        _db = _BrokenDB()

    monkeypatch.setattr(app.state, "auth_requests", _BrokenStore())
    try:
        stale = await scope.create(
            canonical_id="can-1",
            requested_scopes=["a2a_send"],
            project_id=None,
            reason="need",
        )
        await scope._db.execute(
            "UPDATE agent_scope_requests SET created_ts = ? WHERE id = ?",
            (_ago(days=15).isoformat(), stale["id"]),
        )
        await scope._db.commit()
        await sweep_agent_requests(_app_request(app))
        assert (await scope.get(stale["id"]))["status"] == "expired"
    finally:
        await scope.close()


@pytest.mark.asyncio
async def test_sweep_waits_for_per_request_approval_lock(client, monkeypatch, tmp_path):
    from tinyagentos.agent_request_lifecycle import sweep_auth_requests
    from tinyagentos.agent_request_locks import approve_lock

    app = client._transport.app
    store = await _auth_store(client, monkeypatch, tmp_path)
    try:
        rec = await _auth(store)
        await _set_created(store, rec["id"], _ago(days=15))
        async with approve_lock(_app_request(app), rec["id"]):
            task = asyncio.create_task(sweep_auth_requests(_app_request(app)))
            await asyncio.sleep(0.05)
            assert not task.done()
            assert (await store.get(rec["id"]))["status"] == "pending"
        await task
        assert (await store.get(rec["id"]))["status"] == "expired"
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_expiry_retires_linked_project_create_decision(client, monkeypatch, tmp_path):
    from tinyagentos.agent_request_lifecycle import sweep_auth_requests
    from tinyagentos.routes import decisions as dmod

    app = client._transport.app
    store = await _auth_store(client, monkeypatch, tmp_path)
    try:
        auth_row = await store.create(
            identity_claim="@agent-a",
            framework="openclaw",
            requested_scopes=[],
            reason="",
            kind="project_create",
            requested_project_name="Expired Project",
            requested_project_slug="expired-project",
        )
        decision = await app.state.decision_store.create(
            from_agent="@agent-a",
            question="Create expired project?",
            type="approve_deny",
            user_id="u",
            metadata={
                dmod.SERVER_RAISED_KEY: True,
                "kind": "project_create",
                "auth_request_id": auth_row["id"],
                "requested_name": "Expired Project",
                "requested_slug": "expired-project",
                "from_agent": "@agent-a",
            },
        )
        await _set_created(store, auth_row["id"], _ago(days=15))
        await sweep_auth_requests(_app_request(app))
        assert (await store.get(auth_row["id"]))["status"] == "expired"
        assert (await app.state.decision_store.get(decision["id"]))["status"] == "superseded"
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_expired_project_create_decision_cannot_be_answered(client, monkeypatch, tmp_path):
    from tinyagentos.routes import decisions as dmod

    app = client._transport.app
    store = await _auth_store(client, monkeypatch, tmp_path)
    try:
        auth_row = await store.create(
            identity_claim="@agent-a",
            framework="openclaw",
            requested_scopes=[],
            reason="",
            kind="project_create",
            requested_project_name="No Longer",
            requested_project_slug="no-longer",
        )
        decision = await app.state.decision_store.create(
            from_agent="@agent-a",
            question="Create project after expiry?",
            type="approve_deny",
            user_id="u",
            metadata={
                dmod.SERVER_RAISED_KEY: True,
                "kind": "project_create",
                "auth_request_id": auth_row["id"],
                "requested_name": "No Longer",
                "requested_slug": "no-longer",
                "from_agent": "@agent-a",
            },
        )
        await _set_created(store, auth_row["id"], _ago(days=15))
        resp = await client.post(
            f"/api/decisions/{decision['id']}/answer", json={"value": "approve"}
        )
        assert resp.status_code == 409, resp.text
        assert resp.json()["linked_request_status"] == "expired"
        current = await app.state.decision_store.get(decision["id"])
        assert current["status"] == "superseded"
    finally:
        await store.close()

@pytest.mark.asyncio
async def test_expire_ids_commits_even_when_no_row_matches(client, monkeypatch, tmp_path):
    from tinyagentos.agent_request_expiry import expire_ids

    store = await _auth_store(client, monkeypatch, tmp_path)
    try:
        await _auth(store)
        flipped = await expire_ids(store._db, "auth_requests", ["missing-id"])
        assert flipped == []
        assert not store._db.in_transaction
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_cancelled_waiter_keeps_request_lock_registered(
    client, monkeypatch, tmp_path
):
    from tinyagentos.agent_request_lifecycle import sweep_auth_requests
    from tinyagentos.agent_request_locks import approve_lock

    app = client._transport.app
    store = await _auth_store(client, monkeypatch, tmp_path)
    try:
        rec = await _auth(store)
        await _set_created(store, rec["id"], _ago(days=15))
        req = _app_request(app)
        held = asyncio.Event()
        release = asyncio.Event()

        async def holder():
            async with approve_lock(req, rec["id"]):
                held.set()
                await release.wait()

        hold_task = asyncio.create_task(holder())
        await asyncio.wait_for(held.wait(), timeout=2)

        async def waiter():
            async with approve_lock(req, rec["id"]):
                return "acquired"

        wait_task = asyncio.create_task(waiter())
        await asyncio.sleep(0.02)
        wait_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await wait_task

        # The cancelled waiter must not have unregistered the lock still held
        # by holder_task: the sweep has to keep waiting until release.
        sweep_task = asyncio.create_task(sweep_auth_requests(req))
        await asyncio.sleep(0.05)
        assert not sweep_task.done()
        assert (await store.get(rec["id"]))["status"] == "pending"
        release.set()
        await hold_task
        await sweep_task
        assert (await store.get(rec["id"]))["status"] == "expired"
    finally:
        await store.close()
