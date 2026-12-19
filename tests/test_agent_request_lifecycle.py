"""Pending agent auth and scope requests expire, and a name already held by
an active agent is explained with an assign-or-deny action.
These tests drive the HTTP routes. A stale row is backdated in the store
the route actually reads.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest


def _ago(**delta) -> datetime:
    return datetime.now(timezone.utc) - timedelta(**delta)


async def _set_created(store, table: str, request_id: str, when) -> None:
    ts = when if isinstance(when, str) else when.isoformat()
    await store._db.execute(
        f"UPDATE {table} SET created_ts = ? WHERE id = ?",
        (ts, request_id),
    )
    await store._db.commit()


class TestPendingAgentRequestsExpire:
    """Auth requests and scope requests older than the TTL leave the pending list."""

    async def _stores(
        self,
        client,
        monkeypatch,
        tmp_path,
        *,
        registry=False,
        scope=False,
        grants=False,
        keypair=False,
    ):
        from tinyagentos.auth_requests_store import AuthRequestsStore

        auth_store = AuthRequestsStore(tmp_path / "auth-life.db")
        await auth_store.init()
        monkeypatch.setattr(client._transport.app.state, "auth_requests", auth_store)
        opened = {"auth": auth_store}

        if registry or scope or keypair:
            from tinyagentos.agent_registry_store import AgentRegistryStore

            reg = AgentRegistryStore(tmp_path / "reg-life.db")
            await reg.init()
            monkeypatch.setattr(client._transport.app.state, "agent_registry", reg)
            opened["registry"] = reg
        if scope:
            from tinyagentos.agent_scope_requests_store import AgentScopeRequestsStore

            scope_store = AgentScopeRequestsStore(tmp_path / "scope-life.db")
            await scope_store.init()
            monkeypatch.setattr(
                client._transport.app.state, "agent_scope_requests", scope_store
            )
            opened["scope"] = scope_store
        if grants or keypair:
            from tinyagentos.agent_grants_store import AgentGrantsStore

            grants_store = AgentGrantsStore(tmp_path / "grants-life.db")
            await grants_store.init()
            monkeypatch.setattr(client._transport.app.state, "agent_grants", grants_store)
            opened["grants"] = grants_store
        if keypair:
            from tinyagentos.agent_registry_store import load_or_create_signing_keypair

            priv, pub = load_or_create_signing_keypair(tmp_path / "keys-life")
            monkeypatch.setattr(
                client._transport.app.state, "agent_registry_keypair", (priv, pub)
            )
        return opened

    async def _close(self, opened) -> None:
        for key in ("auth", "registry", "scope", "grants"):
            store = opened.get(key)
            if store is not None:
                await store.close()

    async def _auth(self, store, claim: str, *, project_id: str | None = None):
        return await store.create(
            identity_claim=claim,
            framework="openclaw",
            requested_scopes=["a2a_send"],
            reason="need access",
            project_id=project_id,
        )

    @pytest.mark.asyncio
    async def test_stale_auth_request_leaves_the_pending_list(
        self, client, monkeypatch, tmp_path
    ):
        monkeypatch.delenv("TAOS_AGENT_REQUEST_TTL_DAYS", raising=False)
        opened = await self._stores(client, monkeypatch, tmp_path)
        try:
            stale = await self._auth(opened["auth"], "stale-agent")
            fresh = await self._auth(opened["auth"], "fresh-agent")
            unreadable = await self._auth(opened["auth"], "unreadable-agent")
            await _set_created(opened["auth"], "auth_requests", stale["id"], _ago(days=15))
            await _set_created(opened["auth"], "auth_requests", fresh["id"], _ago(days=13))
            await _set_created(
                opened["auth"], "auth_requests", unreadable["id"], "not-a-timestamp"
            )

            notifs = client._transport.app.state.notifications
            nid = await notifs.add(
                title="Access request",
                message="stale",
                source="auth_requests",
                data={"request_id": stale["id"]},
                user_id="admin",
                webhook=False,
            )

            resp = await client.get("/api/agents/auth-requests?status=pending")
            assert resp.status_code == 200, resp.text
            ids = [row["id"] for row in resp.json()["requests"]]
            assert stale["id"] not in ids
            assert fresh["id"] in ids
            assert unreadable["id"] in ids

            stored = await opened["auth"].get(stale["id"])
            assert stored["status"] == "expired"
            assert stored["decided_by"] == "expiry"
            assert stored["token"] is None

            if nid is not None:
                row = await (
                    await notifs._db.execute(
                        "SELECT archived FROM notifications WHERE id = ?", (nid,)
                    )
                ).fetchone()
                assert row[0] == 1
        finally:
            await self._close(opened)

    @pytest.mark.asyncio
    async def test_shorter_ttl_expires_only_rows_older_than_it(
        self, client, monkeypatch, tmp_path
    ):
        monkeypatch.setenv("TAOS_AGENT_REQUEST_TTL_DAYS", "1")
        opened = await self._stores(client, monkeypatch, tmp_path)
        try:
            old = await self._auth(opened["auth"], "two-days")
            recent = await self._auth(opened["auth"], "twelve-hours")
            await _set_created(opened["auth"], "auth_requests", old["id"], _ago(days=2))
            await _set_created(opened["auth"], "auth_requests", recent["id"], _ago(hours=12))

            resp = await client.get("/api/agents/auth-requests")
            assert resp.status_code == 200, resp.text
            ids = [row["id"] for row in resp.json()["requests"]]
            assert old["id"] not in ids
            assert recent["id"] in ids
        finally:
            await self._close(opened)

    @pytest.mark.asyncio
    async def test_bad_ttl_falls_back_to_fourteen_days(
        self, client, monkeypatch, tmp_path
    ):
        monkeypatch.setenv("TAOS_AGENT_REQUEST_TTL_DAYS", "nope")
        opened = await self._stores(client, monkeypatch, tmp_path)
        try:
            stale = await self._auth(opened["auth"], "bad-ttl-stale")
            fresh = await self._auth(opened["auth"], "bad-ttl-fresh")
            await _set_created(opened["auth"], "auth_requests", stale["id"], _ago(days=15))
            await _set_created(opened["auth"], "auth_requests", fresh["id"], _ago(days=13))

            resp = await client.get("/api/agents/auth-requests")
            ids = [row["id"] for row in resp.json()["requests"]]
            assert stale["id"] not in ids
            assert fresh["id"] in ids
        finally:
            await self._close(opened)

    @pytest.mark.asyncio
    async def test_approving_an_expired_auth_request_is_refused(
        self, client, monkeypatch, tmp_path
    ):
        monkeypatch.delenv("TAOS_AGENT_REQUEST_TTL_DAYS", raising=False)
        opened = await self._stores(client, monkeypatch, tmp_path, keypair=True)
        try:
            stale = await self._auth(opened["auth"], "approve-me-stale")
            await _set_created(opened["auth"], "auth_requests", stale["id"], _ago(days=15))

            resp = await client.post(
                f"/api/agents/auth-requests/{stale['id']}/approve",
                json={"granted_scopes": ["a2a_send"]},
            )
            assert resp.status_code == 409, resp.text
            assert "expired" in resp.text

            stored = await opened["auth"].get(stale["id"])
            assert stored["status"] == "expired"
            assert stored["canonical_id"] is None
            assert stored["token"] is None

            poll = await client.get(f"/api/agents/auth-requests/{stale['id']}")
            assert poll.status_code == 200, poll.text
            assert poll.json()["status"] == "expired"
            assert "token" not in poll.json()
        finally:
            await self._close(opened)

    @pytest.mark.asyncio
    async def test_stale_scope_request_leaves_the_pending_list(
        self, client, monkeypatch, tmp_path
    ):
        monkeypatch.delenv("TAOS_AGENT_REQUEST_TTL_DAYS", raising=False)
        opened = await self._stores(client, monkeypatch, tmp_path, registry=True, scope=True)
        try:
            agent = await opened["registry"].register(
                framework="openclaw",
                display_name="scope-holder",
                user_id="admin",
                origin="taos-internal",
                handle="@scope-holder",
                capabilities=["a2a_send"],
            )
            cid = agent["canonical_id"]
            stale = await opened["scope"].create(
                canonical_id=cid, requested_scopes=["memory_read"], reason="more"
            )
            fresh = await opened["scope"].create(
                canonical_id=cid, requested_scopes=["a2a_send"], reason="also"
            )
            await _set_created(
                opened["scope"], "agent_scope_requests", stale["id"], _ago(days=15)
            )
            await _set_created(
                opened["scope"], "agent_scope_requests", fresh["id"], _ago(days=13)
            )

            notifs = client._transport.app.state.notifications
            nid = await notifs.add(
                title="Scope request",
                message="stale",
                source="agent_scope_requests",
                data={"request_id": stale["id"]},
                user_id="admin",
                webhook=False,
            )

            resp = await client.get("/api/agents/scope-requests?status=pending")
            assert resp.status_code == 200, resp.text
            ids = [row["id"] for row in resp.json()["requests"]]
            assert stale["id"] not in ids
            assert fresh["id"] in ids

            stored = await opened["scope"].get(stale["id"])
            assert stored["status"] == "expired"
            assert stored["decided_by"] == "expiry"

            if nid is not None:
                row = await (
                    await notifs._db.execute(
                        "SELECT archived FROM notifications WHERE id = ?", (nid,)
                    )
                ).fetchone()
                assert row[0] == 1
        finally:
            await self._close(opened)

    @pytest.mark.asyncio
    async def test_approving_an_expired_scope_request_is_refused(
        self, client, monkeypatch, tmp_path
    ):
        monkeypatch.delenv("TAOS_AGENT_REQUEST_TTL_DAYS", raising=False)
        opened = await self._stores(
            client, monkeypatch, tmp_path, registry=True, scope=True, grants=True
        )
        try:
            agent = await opened["registry"].register(
                framework="openclaw",
                display_name="scope-approve",
                user_id="admin",
                origin="taos-internal",
                handle="@scope-approve",
                capabilities=["a2a_send"],
            )
            cid = agent["canonical_id"]
            stale = await opened["scope"].create(
                canonical_id=cid, requested_scopes=["memory_read"], reason="more"
            )
            await _set_created(
                opened["scope"], "agent_scope_requests", stale["id"], _ago(days=20)
            )

            resp = await client.post(
                f"/api/agents/registry/{cid}/scope-requests/{stale['id']}/approve",
                json={"granted_scopes": ["memory_read"]},
            )
            assert resp.status_code == 409, resp.text
            assert "expired" in resp.text
            stored = await opened["scope"].get(stale["id"])
            assert stored["status"] == "expired"
            grants = await opened["grants"].list_grants(cid)
            assert grants == []
        finally:
            await self._close(opened)

    @pytest.mark.asyncio
    async def test_expired_rows_do_not_hold_the_pending_cap(
        self, client, monkeypatch, tmp_path
    ):
        from tinyagentos.routes.agent_auth_requests import _PENDING_CAP

        monkeypatch.delenv("TAOS_AGENT_REQUEST_TTL_DAYS", raising=False)
        opened = await self._stores(client, monkeypatch, tmp_path)
        try:
            for n in range(_PENDING_CAP):
                row = await self._auth(opened["auth"], "capped-agent")
                await _set_created(
                    opened["auth"], "auth_requests", row["id"], _ago(days=15)
                )

            resp = await client.post(
                "/api/agents/auth-requests",
                json={
                    "identity_claim": "capped-agent",
                    "framework": "openclaw",
                    "requested_scopes": ["a2a_send"],
                    "reason": "a new one",
                },
            )
            assert resp.status_code == 200, resp.text

            listed = await client.get("/api/agents/auth-requests")
            ids = [row["id"] for row in listed.json()["requests"]]
            assert ids == [resp.json()["request_id"]]
        finally:
            await self._close(opened)


class TestHeldHandleExplainsItself:
    """A pending request whose name is already an active agent explains the
    collision and offers add-to-project or deny. Approve still refuses a
    foreign origin and does not mint a token."""

    async def _seed(self, client, monkeypatch, tmp_path):
        from tinyagentos.agent_grants_store import AgentGrantsStore
        from tinyagentos.agent_registry_store import (
            AgentRegistryStore,
            load_or_create_signing_keypair,
        )
        from tinyagentos.auth_requests_store import AuthRequestsStore

        registry = AgentRegistryStore(tmp_path / "reg-held.db")
        await registry.init()
        auth_store = AuthRequestsStore(tmp_path / "auth-held.db")
        await auth_store.init()
        grants = AgentGrantsStore(tmp_path / "grants-held.db")
        await grants.init()
        priv, pub = load_or_create_signing_keypair(tmp_path / "keys-held")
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
            name="Held Proj", slug="held-proj", created_by="u"
        )
        record = await auth_store.create(
            identity_claim="@taOS-dev",
            framework="openclaw",
            requested_scopes=["project_tasks"],
            reason="please let me in",
            project_id=project["id"],
        )
        free = await auth_store.create(
            identity_claim="brand-new-external",
            framework="openclaw",
            requested_scopes=["a2a_send"],
            reason="new name",
        )
        return {
            "registry": registry,
            "auth": auth_store,
            "grants": grants,
            "internal": internal,
            "project": project,
            "record": record,
            "free": free,
        }

    async def _close(self, seeded) -> None:
        for key in ("registry", "auth", "grants"):
            await seeded[key].close()

    @pytest.mark.asyncio
    async def test_pending_list_explains_a_name_already_held(
        self, client, monkeypatch, tmp_path
    ):
        monkeypatch.delenv("TAOS_AGENT_REQUEST_TTL_DAYS", raising=False)
        seeded = await self._seed(client, monkeypatch, tmp_path)
        try:
            resp = await client.get("/api/agents/auth-requests?status=pending")
            assert resp.status_code == 200, resp.text
            rows = {row["id"]: row for row in resp.json()["requests"]}
            held = rows[seeded["record"]["id"]]
            existing = held.get("existing_agent")
            assert isinstance(existing, dict)
            assert existing["canonical_id"] == seeded["internal"]["canonical_id"]
            assert existing["origin"] == "taos-internal"
            explanation = existing["explanation"]
            assert "taOS-dev" in explanation
            assert "already" in explanation.lower()
            assert "deny" in explanation.lower()
            assert "add_to_project" in existing["actions"]
            assert "deny" in existing["actions"]

            free = rows[seeded["free"]["id"]]
            assert free.get("existing_agent") is None
        finally:
            await self._close(seeded)

    @pytest.mark.asyncio
    async def test_use_existing_adds_the_agent_and_approve_still_refuses(
        self, client, monkeypatch, tmp_path
    ):
        monkeypatch.delenv("TAOS_AGENT_REQUEST_TTL_DAYS", raising=False)
        seeded = await self._seed(client, monkeypatch, tmp_path)
        try:
            record = seeded["record"]
            internal_cid = seeded["internal"]["canonical_id"]
            project_id = seeded["project"]["id"]

            approve = await client.post(
                f"/api/agents/auth-requests/{record['id']}/approve",
                json={"granted_scopes": ["project_tasks"], "project_id": project_id},
            )
            assert approve.status_code == 409, approve.text
            assert "different origin" in approve.text
            assert "assign-agent" not in approve.text
            untouched = await seeded["auth"].get(record["id"])
            assert untouched["status"] == "pending"
            assert untouched["token"] is None
            assert untouched["canonical_id"] is None

            assigned = await client.post(
                f"/api/agents/auth-requests/{record['id']}/use-existing",
                json={"project_id": project_id, "granted_scopes": ["project_tasks"], "canonical_id": internal_cid},
            )
            assert assigned.status_code == 200, assigned.text
            body = assigned.json()
            assert body["status"] == "assigned"
            assert body["canonical_id"] == internal_cid
            assert body["request_status"] == "refused"
            assert "token" not in body

            decided = await seeded["auth"].get(record["id"])
            assert decided["status"] == "refused"
            assert decided["token"] is None
            assert decided["canonical_id"] is None

            members = await client._transport.app.state.project_store.list_members(
                project_id
            )
            assert any(m["member_id"] == internal_cid for m in members)
            grants = await seeded["grants"].list_grants(internal_cid)
            assert any(
                g["scope"] == "project_tasks" and g.get("project_id") == project_id
                for g in grants
            )

            poll = await client.get(f"/api/agents/auth-requests/{record['id']}")
            assert poll.json()["status"] == "refused"
            assert "token" not in poll.json()
            assert "canonical_id" not in poll.json()

            listed = await client.get("/api/agents/auth-requests?status=pending")
            ids = [row["id"] for row in listed.json()["requests"]]
            assert record["id"] not in ids

            again = await client.post(
                f"/api/agents/auth-requests/{record['id']}/approve",
                json={"granted_scopes": ["project_tasks"], "project_id": project_id},
            )
            assert again.status_code == 409, again.text
            still = await seeded["auth"].get(record["id"])
            assert still["token"] is None
            assert still["status"] == "refused"
        finally:
            await self._close(seeded)
