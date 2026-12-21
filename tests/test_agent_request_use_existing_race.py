"""use-existing must not leave project access when it loses the decision.

Drives POST /api/agents/auth-requests/{id}/use-existing. A deny is applied
after the route has read the row as pending and before it commits its own
decision, the same window a concurrent deny or expiry can win.
"""
from __future__ import annotations

import pytest


async def _seed_held_request(client, monkeypatch, tmp_path):
    from tinyagentos.agent_grants_store import AgentGrantsStore
    from tinyagentos.agent_registry_store import (
        AgentRegistryStore,
        load_or_create_signing_keypair,
    )
    from tinyagentos.auth_requests_store import AuthRequestsStore

    registry = AgentRegistryStore(tmp_path / "reg-race.db")
    await registry.init()
    auth_store = AuthRequestsStore(tmp_path / "auth-race.db")
    await auth_store.init()
    grants = AgentGrantsStore(tmp_path / "grants-race.db")
    await grants.init()
    priv, pub = load_or_create_signing_keypair(tmp_path / "keys-race")
    monkeypatch.setattr(client._transport.app.state, "agent_registry", registry)
    monkeypatch.setattr(client._transport.app.state, "auth_requests", auth_store)
    monkeypatch.setattr(client._transport.app.state, "agent_grants", grants)
    monkeypatch.setattr(
        client._transport.app.state, "agent_registry_keypair", (priv, pub)
    )
    internal = await registry.register(
        framework="taos-internal",
        display_name="taOS-dev",
        user_id="admin",
        origin="taos-internal",
        handle="@taOS-dev",
        capabilities=["a2a_send", "a2a_receive"],
        allow_reserved=True,
    )
    project = await client._transport.app.state.project_store.create_project(
        name="Race Proj", slug="race-proj", created_by="u"
    )
    record = await auth_store.create(
        identity_claim="@taOS-dev",
        framework="openclaw",
        requested_scopes=["project_tasks"],
        reason="please let me in",
        project_id=project["id"],
    )
    return {
        "registry": registry,
        "auth": auth_store,
        "grants": grants,
        "internal": internal,
        "project": project,
        "record": record,
    }


@pytest.mark.asyncio
async def test_use_existing_writes_no_grant_when_a_concurrent_deny_wins(
    client, monkeypatch, tmp_path
):
    monkeypatch.delenv("TAOS_AGENT_REQUEST_TTL_DAYS", raising=False)
    seeded = await _seed_held_request(client, monkeypatch, tmp_path)
    try:
        record = seeded["record"]
        internal_cid = seeded["internal"]["canonical_id"]
        project_id = seeded["project"]["id"]
        project_store = client._transport.app.state.project_store
        real_get_project = project_store.get_project

        async def deny_after_pending_read(pid):
            # The route has already observed status == pending. This is the
            # other path (deny) winning before use-existing's own set_decision.
            await seeded["auth"].set_decision(
                record["id"], "refused", decided_by="other-admin"
            )
            return await real_get_project(pid)

        monkeypatch.setattr(project_store, "get_project", deny_after_pending_read)

        resp = await client.post(
            f"/api/agents/auth-requests/{record['id']}/use-existing",
            json={"project_id": project_id, "granted_scopes": ["project_tasks"], "canonical_id": internal_cid},
        )
        assert resp.status_code == 409, resp.text

        stored = await seeded["auth"].get(record["id"])
        assert stored["status"] == "refused"
        assert stored["token"] is None

        members = await project_store.list_members(project_id)
        assert all(member["member_id"] != internal_cid for member in members)
        grants = await seeded["grants"].list_grants(internal_cid)
        assert not any(
            grant["scope"] == "project_tasks" and grant.get("project_id") == project_id
            for grant in grants
        )
    finally:
        for key in ("registry", "auth", "grants"):
            await seeded[key].close()
