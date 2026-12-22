"""Secret-read audit log (#121, first slice).

Every read that returns a secret's plaintext leaves a row in the
``secret_read_audit`` table (secret_id, agent_name, read_at, source) --
access events only, never values.  The owner can list the log per secret
via ``GET /api/secrets/{id}/audit``.
"""

from __future__ import annotations

import pytest
import pytest_asyncio

from tinyagentos.secrets import SecretsStore


@pytest_asyncio.fixture
async def store(tmp_path):
    s = SecretsStore(tmp_path / "secrets.db")
    await s.init()
    yield s
    await s.close()


@pytest.mark.asyncio
class TestSecretReadAudit:
    async def test_secret_read_is_audited(self, client):
        """Mint a secret, read it as an agent: one audit row with the right
        secret_id and agent_name; a second read appends a second row."""
        resp = await client.post("/api/secrets", json={
            "name": "AUDIT_KEY",
            "value": "audit-me",
            "agents": ["audit-agent"],
        })
        assert resp.status_code == 200
        secret_id = resp.json()["id"]

        resp = await client.get("/api/secrets/agent/audit-agent")
        assert resp.status_code == 200
        assert any(s["name"] == "AUDIT_KEY" for s in resp.json())

        resp = await client.get(f"/api/secrets/{secret_id}/audit")
        assert resp.status_code == 200
        rows = resp.json()
        assert len(rows) == 1
        assert rows[0]["secret_id"] == secret_id
        assert rows[0]["agent_name"] == "audit-agent"
        assert rows[0]["read_at"] > 0

        resp = await client.get("/api/secrets/agent/audit-agent")
        assert resp.status_code == 200

        resp = await client.get(f"/api/secrets/{secret_id}/audit")
        assert resp.status_code == 200
        rows = resp.json()
        assert len(rows) == 2
        assert all(r["secret_id"] == secret_id for r in rows)
        assert all(r["agent_name"] == "audit-agent" for r in rows)

    async def test_audit_rows_never_contain_values(self, store):
        secret_id = await store.add("NO_VALUE", "top-secret-value", agents=["agent-a"])
        await store.get_agent_secrets("agent-a")
        rows = await store.get_read_audit(secret_id)
        assert len(rows) == 1
        assert "top-secret-value" not in str(rows)

    async def test_agent_read_records_source(self, store):
        secret_id = await store.add("SRC_KEY", "v", agents=["agent-a"])
        await store.get_agent_secrets("agent-a")
        rows = await store.get_read_audit(secret_id)
        assert rows[0]["source"] == "agent"

    async def test_deploy_read_records_deploy_source(self, store):
        secret_id = await store.add("DEPLOY_KEY", "v", agents=["agent-a"])
        await store.get_agent_secrets("agent-a", source="deploy")
        rows = await store.get_read_audit(secret_id)
        assert rows[0]["source"] == "deploy"

    async def test_admin_get_records_admin_source(self, store):
        secret_id = await store.add("ADMIN_KEY", "v")
        await store.get("ADMIN_KEY", source="admin")
        rows = await store.get_read_audit(secret_id)
        assert len(rows) == 1
        assert rows[0]["source"] == "admin"

    async def test_admin_route_get_attributes_the_reading_user(self, client):
        """Jay's review on #4881, item 3: an admin read through the route
        must record WHO read the secret (the signed-in user's id, or the
        local-token marker), not a NULL agent_name."""
        resp = await client.post("/api/secrets", json={
            "name": "WHO_KEY",
            "value": "who-me",
            "agents": [],
        })
        assert resp.status_code == 200
        secret_id = resp.json()["id"]

        resp = await client.get("/api/secrets/WHO_KEY")
        assert resp.status_code == 200

        resp = await client.get(f"/api/secrets/{secret_id}/audit")
        assert resp.status_code == 200
        rows = resp.json()
        assert len(rows) == 1
        assert rows[0]["source"] == "admin"
        assert rows[0]["agent_name"], "admin read recorded with no user attribution"

    async def test_internal_get_without_source_uses_default_source(self, store):
        """Audit-by-default (#4881 blocking 1): a get() whose caller
        passes no source is still recorded, under the
        internal:unspecified fallback -- never silently skipped."""
        secret_id = await store.add("QUIET_KEY", "v")
        await store.get("QUIET_KEY")
        rows = await store.get_read_audit(secret_id)
        assert len(rows) == 1
        assert rows[0]["source"] == "internal:unspecified"

    async def test_ungranted_agent_read_writes_no_row(self, store):
        secret_id = await store.add("OTHER_KEY", "v", agents=["agent-a"])
        assert await store.get_agent_secrets("agent-b") == []
        assert await store.get_read_audit(secret_id) == []

    async def test_audit_for_unknown_secret_is_none(self, store):
        assert await store.get_read_audit(999999) is None

    async def test_audit_endpoint_unknown_secret_404(self, client):
        resp = await client.get("/api/secrets/999999/audit")
        assert resp.status_code == 404

    async def test_failed_decrypt_is_not_audited(self, store):
        """A read whose decryption fails delivered no plaintext, so it
        must not leave an audit row."""
        secret_id = await store.add("BROKEN_KEY", "v")
        await store._db.execute(
            "UPDATE secrets SET value = ? WHERE id = ?",
            ("fernet:not-a-valid-token", secret_id),
        )
        await store._db.commit()
        with pytest.raises(Exception):
            await store.get("BROKEN_KEY", source="admin")
        assert await store.get_read_audit(secret_id) == []

    async def test_record_read_for_deleted_secret_is_skipped(self, store):
        """A secret deleted between selection and the audit insert must
        not FK-fail the whole read: the audit row is skipped instead."""
        await store._record_read(999999, "agent-a", "agent")
        async with store._db.execute(
            "SELECT COUNT(*) FROM secret_read_audit"
        ) as cursor:
            (count,) = await cursor.fetchone()
        assert count == 0
