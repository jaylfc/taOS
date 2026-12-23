"""Hardening tests for POST /api/agents/auth-requests/{id}/use-existing.

Covers CodeRabbit review findings: supported same-origin reuse must stay on the
normal approval card, the operator-submitted canonical id must match the
current holder, an expired project-bound grant needs an explicit renew, a
failed assignment leaves the request pending and retryable with its partial
writes rolled back, and the expiry sweep cannot interleave with the approval.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from starlette.requests import Request
from taos_test_csrf import csrf_event_hooks


@pytest_asyncio.fixture
async def agent_client(app, tmp_data_dir):
    """Admin client with the agent stores initialised (mirrors consent_client)."""
    registry_store = app.state.agent_registry
    if registry_store._db is None:
        await registry_store.init()
    auth_requests = app.state.auth_requests
    if auth_requests._db is None:
        await auth_requests.init()
    agent_grants = app.state.agent_grants
    if agent_grants._db is None:
        await agent_grants.init()
    project_store = app.state.project_store
    if project_store._db is None:
        await project_store.init()
    relationship_mgr = app.state.relationships
    if relationship_mgr._db is None:
        await relationship_mgr.init()
    metrics_store = app.state.metrics
    if metrics_store._db is None:
        await metrics_store.init()
    notifs = app.state.notifications
    if notifs._db is None:
        await notifs.init()
    chat_channels = app.state.chat_channels
    if chat_channels._db is None:
        await chat_channels.init()
    scope_requests = app.state.agent_scope_requests
    if scope_requests._db is None:
        await scope_requests.init()

    app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
    record = app.state.auth.find_user("admin")
    uid = record["id"] if record else ""
    token = app.state.auth.create_session(user_id=uid, long_lived=True)
    app.state._startup_complete = True

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"taos_session": token},
        event_hooks=csrf_event_hooks(),
    ) as c:
        c._test_admin_uid = uid
        yield c

    for store in (
        auth_requests, agent_grants, registry_store, relationship_mgr,
        metrics_store, notifs, project_store, chat_channels, scope_requests,
    ):
        if store._db is not None:
            await store.close()


async def _seed_holder(client, *, origin="taos-internal", handle="@taOS-dev"):
    """Register an active agent, create a project and a pending project_tasks request."""
    app = client._transport.app
    registry = app.state.agent_registry
    if origin == "taos-internal":
        agent = await registry.register(
            framework="taos-internal",
            display_name="taOS-dev",
            user_id="admin",
            origin="taos-internal",
            handle=handle,
            capabilities=["a2a_send", "a2a_receive"],
            allow_reserved=True,
        )
    else:
        agent = await registry.register(
            framework="hermes",
            display_name="Held Agent",
            handle=handle,
            origin=origin,
        )
        await registry.set_status(agent["canonical_id"], "active", actor="test")
    pstore = app.state.project_store
    project = await pstore.create_project(
        name="Hardening Project", slug="hardening-project", created_by="admin"
    )
    record = await app.state.auth_requests.create(
        identity_claim=handle,
        framework="openclaw",
        requested_scopes=["project_tasks"],
        reason="please let me in",
        project_id=project["id"],
    )
    return {
        "agent": agent,
        "cid": agent["canonical_id"],
        "project_id": project["id"],
        "record": record,
    }


async def _age_record(app, request_id: str) -> None:
    stale = (datetime.now(timezone.utc) - timedelta(days=15)).isoformat()
    await app.state.auth_requests._db.execute(
        "UPDATE auth_requests SET created_ts = ? WHERE id = ?", (stale, request_id)
    )
    await app.state.auth_requests._db.commit()


def _app_request(app) -> Request:
    return Request(
        {"type": "http", "method": "GET", "path": "/", "headers": [], "app": app}
    )


@pytest.mark.asyncio
async def test_supported_same_origin_reuse_keeps_normal_approval_card(
    agent_client, monkeypatch, tmp_path
):
    monkeypatch.delenv("TAOS_AGENT_REQUEST_TTL_DAYS", raising=False)
    app = agent_client._transport.app
    seeded = await _seed_holder(
        agent_client, origin="external-selfjoin", handle="reuse-proven"
    )
    cid = seeded["cid"]
    project_id = seeded["project_id"]
    # The requester proved it owns the active identity and asked for a
    # project-scoped grant: approve's reuse arm can serve this request.
    proven = await app.state.auth_requests.create(
        identity_claim="reuse-proven",
        framework="hermes",
        requested_scopes=["project_tasks"],
        project_id=project_id,
        proven_canonical_id=cid,
        proven_token_iat=0,
    )
    # Without proof, the same active handle is a genuine collision.
    unproven = await app.state.auth_requests.create(
        identity_claim="reuse-proven",
        framework="hermes",
        requested_scopes=["project_tasks"],
        project_id=project_id,
    )
    resp = await agent_client.get("/api/agents/auth-requests?status=pending")
    assert resp.status_code == 200, resp.text
    rows = {row["id"]: row for row in resp.json()["requests"]}
    assert rows[proven["id"]]["existing_agent"] is None
    assert rows[unproven["id"]]["existing_agent"] is not None

    approved = await agent_client.post(
        f"/api/agents/auth-requests/{proven['id']}/approve",
        json={"granted_scopes": ["project_tasks"], "project_id": project_id},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["canonical_id"] == cid
    grants = await app.state.agent_grants.list_grants(cid)
    assert any(
        g["scope"] == "project_tasks" and g.get("project_id") == project_id
        for g in grants
    )
    assert await app.state.project_store.get_member(project_id, cid) is not None


@pytest.mark.asyncio
async def test_use_existing_requires_the_shown_canonical_id(agent_client):
    app = agent_client._transport.app
    seeded = await _seed_holder(agent_client)
    cid, project_id, record = seeded["cid"], seeded["project_id"], seeded["record"]
    url = f"/api/agents/auth-requests/{record['id']}/use-existing"

    wrong = await agent_client.post(
        url,
        json={
            "project_id": project_id,
            "granted_scopes": ["project_tasks"],
            "canonical_id": "someone-else",
        },
    )
    assert wrong.status_code == 409, wrong.text
    assert (await app.state.auth_requests.get(record["id"]))["status"] == "pending"
    assert await app.state.project_store.get_member(project_id, cid) is None
    assert not [
        g for g in await app.state.agent_grants.list_grants(cid)
        if g.get("project_id") == project_id
    ]

    ok = await agent_client.post(
        url,
        json={
            "project_id": project_id,
            "granted_scopes": ["project_tasks"],
            "canonical_id": cid,
        },
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["canonical_id"] == cid


@pytest.mark.asyncio
async def test_use_existing_expired_grant_requires_renew(agent_client):
    app = agent_client._transport.app
    seeded = await _seed_holder(agent_client)
    cid, project_id, record = seeded["cid"], seeded["project_id"], seeded["record"]
    expired = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    await app.state.agent_grants.add_grant(
        cid, "project_tasks", tier="once", project_id=project_id, expires_at=expired
    )
    url = f"/api/agents/auth-requests/{record['id']}/use-existing"
    base = {
        "project_id": project_id,
        "granted_scopes": ["project_tasks"],
        "canonical_id": cid,
    }

    refused = await agent_client.post(url, json=base)
    assert refused.status_code == 409, refused.text
    assert "renew" in refused.text.lower()
    assert (await app.state.auth_requests.get(record["id"]))["status"] == "pending"
    grants = await app.state.agent_grants.list_grants(cid)
    still_expired = [
        g for g in grants
        if g["scope"] == "project_tasks" and g.get("project_id") == project_id
    ]
    assert len(still_expired) == 1 and still_expired[0].get("expires_at") == expired

    renewed = await agent_client.post(url, json={**base, "renew": True})
    assert renewed.status_code == 200, renewed.text
    assert (await app.state.auth_requests.get(record["id"]))["status"] == "refused"
    grants = await app.state.agent_grants.list_grants(cid)
    live = [
        g for g in grants
        if g["scope"] == "project_tasks" and g.get("project_id") == project_id
    ]
    assert len(live) == 1 and live[0].get("expires_at") is None


@pytest.mark.asyncio
async def test_use_existing_add_failure_leaves_request_pending_and_rolls_back(
    agent_client, monkeypatch
):
    import tinyagentos.routes.agent_auth_requests as routes_mod
    from fastapi import HTTPException

    app = agent_client._transport.app
    seeded = await _seed_holder(agent_client)
    cid, project_id, record = seeded["cid"], seeded["project_id"], seeded["record"]
    real_add = routes_mod.add_agent_to_project
    calls = {"n": 0}

    async def flaky_add(*args, **kwargs):
        calls["n"] += 1
        result = await real_add(*args, **kwargs)
        if calls["n"] == 1:
            raise HTTPException(status_code=500, detail="simulated write failure")
        return result

    monkeypatch.setattr(routes_mod, "add_agent_to_project", flaky_add)
    url = f"/api/agents/auth-requests/{record['id']}/use-existing"
    body = {"project_id": project_id, "granted_scopes": ["project_tasks"], "canonical_id": cid}

    failed = await agent_client.post(url, json=body)
    assert failed.status_code == 500, failed.text
    # Still pending and fully rolled back, so the operator can retry.
    assert (await app.state.auth_requests.get(record["id"]))["status"] == "pending"
    assert await app.state.project_store.get_member(project_id, cid) is None
    assert not [
        g for g in await app.state.agent_grants.list_grants(cid)
        if g.get("project_id") == project_id
    ]

    retry = await agent_client.post(url, json=body)
    assert retry.status_code == 200, retry.text
    assert (await app.state.auth_requests.get(record["id"]))["status"] == "refused"
    assert await app.state.project_store.get_member(project_id, cid) is not None
    assert any(
        g["scope"] == "project_tasks" and g.get("project_id") == project_id
        for g in await app.state.agent_grants.list_grants(cid)
    )


@pytest.mark.asyncio
async def test_expiry_sweep_waits_for_in_flight_use_existing(agent_client, monkeypatch):
    from tinyagentos.agent_request_lifecycle import sweep_auth_requests

    app = agent_client._transport.app
    seeded = await _seed_holder(agent_client)
    cid, project_id, record = seeded["cid"], seeded["project_id"], seeded["record"]
    pstore = app.state.project_store
    real_get_project = pstore.get_project
    sweep_task: asyncio.Task | None = None

    async def sweep_during_lookup(pid):
        nonlocal sweep_task
        await _age_record(app, record["id"])
        sweep_task = asyncio.create_task(sweep_auth_requests(_app_request(app)))
        await asyncio.sleep(0.05)
        # The sweep must be blocked on the per-request approval lock.
        assert not sweep_task.done()
        return await real_get_project(pid)

    monkeypatch.setattr(pstore, "get_project", sweep_during_lookup)
    resp = await agent_client.post(
        f"/api/agents/auth-requests/{record['id']}/use-existing",
        json={"project_id": project_id, "granted_scopes": ["project_tasks"], "canonical_id": cid},
    )
    assert resp.status_code == 200, resp.text
    assert sweep_task is not None
    await sweep_task
    final = await app.state.auth_requests.get(record["id"])
    assert final["status"] == "refused"
    assert await pstore.get_member(project_id, cid) is not None

@pytest.mark.asyncio
async def test_scope_approval_rejects_expired_project_grant_before_other_scopes(
    agent_client,
):
    app = agent_client._transport.app
    seeded = await _seed_holder(agent_client)
    cid, project_id = seeded["cid"], seeded["project_id"]
    expired = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    await app.state.agent_grants.add_grant(
        cid, "project_tasks", tier="once", project_id=project_id, expires_at=expired
    )
    scope_store = app.state.agent_scope_requests
    req = await scope_store.create(
        canonical_id=cid,
        requested_scopes=["a2a_send", "project_tasks"],
        project_id=project_id,
        reason="more access",
    )
    resp = await agent_client.post(
        f"/api/agents/registry/{cid}/scope-requests/{req['id']}/approve",
        json={"granted_scopes": ["a2a_send", "project_tasks"], "project_id": project_id},
    )
    assert resp.status_code == 409, resp.text
    assert "renew" in resp.text.lower()
    assert (await scope_store.get(req["id"]))["status"] == "pending"
    grants = await app.state.agent_grants.list_grants(cid)
    assert not any(g["scope"] == "a2a_send" for g in grants)
    pt = [
        g for g in grants
        if g["scope"] == "project_tasks" and g.get("project_id") == project_id
    ]
    assert len(pt) == 1 and pt[0].get("expires_at") == expired


@pytest.mark.asyncio
async def test_scope_approval_rolls_back_other_scopes_after_later_failure(
    agent_client, monkeypatch
):
    import tinyagentos.routes.agent_auth_requests as routes_mod
    from fastapi import HTTPException

    app = agent_client._transport.app
    seeded = await _seed_holder(agent_client)
    cid, project_id = seeded["cid"], seeded["project_id"]
    real_add = routes_mod.add_agent_to_project
    calls = {"n": 0}

    async def flaky_add(*args, **kwargs):
        calls["n"] += 1
        await real_add(*args, **kwargs)
        raise HTTPException(status_code=500, detail="later failure")

    monkeypatch.setattr(routes_mod, "add_agent_to_project", flaky_add)
    scope_store = app.state.agent_scope_requests
    req = await scope_store.create(
        canonical_id=cid,
        requested_scopes=["a2a_send", "project_tasks"],
        project_id=project_id,
        reason="more access",
    )
    resp = await agent_client.post(
        f"/api/agents/registry/{cid}/scope-requests/{req['id']}/approve",
        json={"granted_scopes": ["a2a_send", "project_tasks"], "project_id": project_id},
    )
    assert resp.status_code == 500, resp.text
    assert (await scope_store.get(req["id"]))["status"] == "pending"
    grants = await app.state.agent_grants.list_grants(cid)
    assert not any(g["scope"] == "a2a_send" for g in grants)
    assert not any(
        g["scope"] == "project_tasks" and g.get("project_id") == project_id
        for g in grants
    )
    assert await app.state.project_store.get_member(project_id, cid) is None


@pytest.mark.asyncio
async def test_use_existing_membership_failure_leaves_pending(agent_client, monkeypatch):
    app = agent_client._transport.app
    seeded = await _seed_holder(agent_client)
    cid, project_id, record = seeded["cid"], seeded["project_id"], seeded["record"]
    pstore = app.state.project_store

    async def broken_add_member(*args, **kwargs):
        raise RuntimeError("member write failed")

    monkeypatch.setattr(pstore, "add_member", broken_add_member)
    resp = await agent_client.post(
        f"/api/agents/auth-requests/{record['id']}/use-existing",
        json={"project_id": project_id, "granted_scopes": ["project_tasks"], "canonical_id": cid},
    )
    assert resp.status_code == 409, resp.text
    assert (await app.state.auth_requests.get(record["id"]))["status"] == "pending"
    assert await pstore.get_member(project_id, cid) is None
    assert not any(
        g["scope"] == "project_tasks" and g.get("project_id") == project_id
        for g in await app.state.agent_grants.list_grants(cid)
    )


@pytest.mark.asyncio
async def test_concurrent_use_existing_rollback_does_not_clobber_other_assignment(
    agent_client, monkeypatch
):
    import tinyagentos.routes.agent_auth_requests as routes_mod
    from fastapi import HTTPException

    app = agent_client._transport.app
    seeded = await _seed_holder(agent_client)
    cid, project_id, rec_a = seeded["cid"], seeded["project_id"], seeded["record"]
    rec_b = await app.state.auth_requests.create(
        identity_claim="@taOS-dev",
        framework="openclaw",
        requested_scopes=["project_tasks"],
        reason="second request",
        project_id=project_id,
    )
    real_add = routes_mod.add_agent_to_project
    calls = {"n": 0}
    first_written = asyncio.Event()
    release_first = asyncio.Event()

    async def flaky_add(*args, **kwargs):
        calls["n"] += 1
        n = calls["n"]
        await real_add(*args, **kwargs)
        if n == 1:
            first_written.set()
            await release_first.wait()
            raise HTTPException(status_code=500, detail="simulated failure after write")
        return None

    monkeypatch.setattr(routes_mod, "add_agent_to_project", flaky_add)
    body = {"project_id": project_id, "granted_scopes": ["project_tasks"], "canonical_id": cid}
    task_a = asyncio.create_task(
        agent_client.post(f"/api/agents/auth-requests/{rec_a['id']}/use-existing", json=body)
    )
    await asyncio.wait_for(first_written.wait(), timeout=5)
    task_b = asyncio.create_task(
        agent_client.post(f"/api/agents/auth-requests/{rec_b['id']}/use-existing", json=body)
    )
    await asyncio.sleep(0.05)
    release_first.set()
    resp_a, resp_b = await asyncio.gather(task_a, task_b)
    assert resp_a.status_code == 500, resp_a.text
    assert resp_b.status_code == 200, resp_b.text
    assert (await app.state.auth_requests.get(rec_a["id"]))["status"] == "pending"
    assert (await app.state.auth_requests.get(rec_b["id"]))["status"] == "refused"
    assert await app.state.project_store.get_member(project_id, cid) is not None
    assert any(
        g["scope"] == "project_tasks" and g.get("project_id") == project_id
        for g in await app.state.agent_grants.list_grants(cid)
    )
