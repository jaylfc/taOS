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

    async def test_admin_route_get_attributes_the_reading_user(self, app, client):
        """An admin read through the route must record WHO read the
        secret (the signed-in user's id, or the local-token marker),
        not a NULL agent_name."""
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
        admin_id = app.state.auth.find_user("admin")["id"]
        assert rows[0]["agent_name"] == admin_id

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


    async def test_locked_database_system_read_still_returns_value(self, store):
        """With the database write-locked by a second connection, a
        system read (gateway) must still return the secret, quickly --
        a failed
        audit write must not fail or stall the read.  No row is written
        while the lock is held, so a later read retries the audit."""
        import sqlite3
        import time

        secret_id = await store.add("LOCKED_GATEWAY_KEY", "gateway-value")
        locker = sqlite3.connect(str(store.db_path))
        locker.execute("BEGIN IMMEDIATE")
        try:
            start = time.monotonic()
            got = await store.get("LOCKED_GATEWAY_KEY", source="gateway")
            elapsed = time.monotonic() - start
        finally:
            locker.execute("ROLLBACK")
            locker.close()
        assert got is not None and got["value"] == "gateway-value"
        assert elapsed < 4.0, f"system read stalled {elapsed:.1f}s on a locked db"
        assert await store.get_read_audit(secret_id) == []

    async def test_locked_database_admin_read_is_strict(self, store):
        """The other half of the split: for `admin` (and `self`) reads,
        no audit row means no value -- the read fails rather than
        returning plaintext unrecorded."""
        import sqlite3

        await store.add("LOCKED_ADMIN_KEY", "admin-value")
        locker = sqlite3.connect(str(store.db_path))
        locker.execute("BEGIN IMMEDIATE")
        try:
            with pytest.raises(Exception):
                await store.get("LOCKED_ADMIN_KEY", source="admin")
        finally:
            locker.execute("ROLLBACK")
            locker.close()

    async def test_locked_database_self_read_is_strict(self, store):
        import sqlite3

        await store.add("LOCKED_SELF_KEY", "self-value", agents=["agent-a"])
        locker = sqlite3.connect(str(store.db_path))
        locker.execute("BEGIN IMMEDIATE")
        try:
            with pytest.raises(Exception):
                await store.get_agent_secrets("agent-a", source="self")
        finally:
            locker.execute("ROLLBACK")
            locker.close()

    async def test_admin_route_local_token_records_marker_despite_user_id(self, store):
        """After onboarding the middleware stamps a host-local-token
        request with BOTH the primary user's id and
        via="local_token" (auth_middleware._stamp_local_token_identity),
        so the route must select the "local-token" marker from `via`,
        not from the absence of a user id."""
        from types import SimpleNamespace

        from tinyagentos.routes.secrets import get_secret

        secret_id = await store.add("TOKEN_MARKER_KEY", "v")
        request = SimpleNamespace(
            state=SimpleNamespace(user_id="primary-user-id", via="local_token"),
            app=SimpleNamespace(state=SimpleNamespace(secrets=store)),
        )
        resp = await get_secret(request, "TOKEN_MARKER_KEY")
        assert resp["value"] == "v"
        rows = await store.get_read_audit(secret_id)
        assert len(rows) == 1
        assert rows[0]["agent_name"] == "local-token"


@pytest.mark.asyncio
class TestFailedAuditWriteTransaction:
    """A failed audit INSERT opens a transaction on the store's
    connection before it asks for the write lock; when the lock is busy
    the statement fails, and the transaction must not stay open --
    otherwise the connection keeps reading a stale snapshot and refuses
    writes until something ends it.  On failure the audit write rolls
    back, but only its own transaction: a transaction a caller already
    had open on the shared connection must survive."""

    async def test_locked_database_system_read_rolls_back(self, store):
        """The three-step wedge, system source: while a second
        connection holds the write lock, a gateway read still returns
        the value (its audit write gives up after the short timeout).
        Once the lock is released and another connection updates the
        secret, the store must see the new data, accept writes, and
        serve strict reads -- on the wedged connection the second read
        below still showed the old description and `add` failed at
        once with "database is locked"."""
        import sqlite3

        secret_id = await store.add(
            "TX_GATEWAY_KEY", "gateway-value", description="before"
        )
        locker = sqlite3.connect(str(store.db_path))
        locker.execute("BEGIN IMMEDIATE")
        try:
            got = await store.get("TX_GATEWAY_KEY", source="gateway")
        finally:
            locker.execute("ROLLBACK")
            locker.close()
        assert got is not None and got["value"] == "gateway-value"
        assert not store._db.in_transaction

        await store.list()  # any SELECT pins the read snapshot
        other = sqlite3.connect(str(store.db_path))
        other.execute(
            "UPDATE secrets SET description = 'after' WHERE id = ?",
            (secret_id,),
        )
        other.commit()
        other.close()

        got = await store.get("TX_GATEWAY_KEY", source="gateway")
        assert got["description"] == "after"
        await store.add("TX_GATEWAY_NEW", "new-value")
        admin = await store.get("TX_GATEWAY_KEY", source="admin")
        assert admin["description"] == "after"

    async def test_locked_database_admin_read_rolls_back(self, store):
        """The same three steps for a strict source: the admin read
        raises while the database is write-locked (no row, no value),
        and the rollback must happen before the raise, so the store is
        not left wedged once the lock is released."""
        import sqlite3

        secret_id = await store.add(
            "TX_ADMIN_KEY", "admin-value", description="before"
        )
        locker = sqlite3.connect(str(store.db_path))
        locker.execute("BEGIN IMMEDIATE")
        try:
            with pytest.raises(Exception):
                await store.get("TX_ADMIN_KEY", source="admin")
        finally:
            locker.execute("ROLLBACK")
            locker.close()
        assert not store._db.in_transaction

        await store.list()  # any SELECT pins the read snapshot
        other = sqlite3.connect(str(store.db_path))
        other.execute(
            "UPDATE secrets SET description = 'after' WHERE id = ?",
            (secret_id,),
        )
        other.commit()
        other.close()

        got = await store.get("TX_ADMIN_KEY", source="admin")
        assert got["description"] == "after"
        await store.add("TX_ADMIN_NEW", "new-value")

    async def test_failed_audit_write_keeps_callers_transaction(self, store):
        """Negative case: if a caller already had a transaction open
        on the shared connection, a failed audit write must NOT roll
        it back -- only the transaction the audit write itself opened
        is rolled back.  (This passes on the old code too; it guards
        against an unconditional-rollback fix.)"""
        secret_id = await store.add("TX_CALLER_KEY", "v1")
        await store._db.execute(
            "CREATE TRIGGER fail_audit_insert BEFORE INSERT "
            "ON secret_read_audit "
            "BEGIN SELECT RAISE(ABORT, 'audit unavailable'); END"
        )
        await store._db.commit()
        try:
            # The caller's own uncommitted write opens a transaction.
            await store._db.execute(
                "UPDATE secrets SET description = 'caller-edit' WHERE id = ?",
                (secret_id,),
            )
            assert store._db.in_transaction
            with pytest.raises(Exception):
                await store.get("TX_CALLER_KEY", source="admin")
            # The caller's transaction and its edit survive.
            assert store._db.in_transaction
            async with store._db.execute(
                "SELECT description FROM secrets WHERE id = ?", (secret_id,)
            ) as cursor:
                (desc,) = await cursor.fetchone()
            assert desc == "caller-edit"
            await store._db.commit()
        finally:
            await store._db.execute("DROP TRIGGER IF EXISTS fail_audit_insert")
            await store._db.commit()
        got = await store.get("TX_CALLER_KEY", source="admin")
        assert got["description"] == "caller-edit"

    async def test_failed_system_audit_write_keeps_callers_transaction(
        self, store
    ):
        """Same guard on the lenient path: the gateway read returns
        the value despite the failed audit write, and the caller's
        open transaction is untouched."""
        secret_id = await store.add("TX_CALLER_GW_KEY", "v1")
        await store._db.execute(
            "CREATE TRIGGER fail_audit_insert BEFORE INSERT "
            "ON secret_read_audit "
            "BEGIN SELECT RAISE(ABORT, 'audit unavailable'); END"
        )
        await store._db.commit()
        try:
            await store._db.execute(
                "UPDATE secrets SET description = 'caller-edit' WHERE id = ?",
                (secret_id,),
            )
            assert store._db.in_transaction
            got = await store.get("TX_CALLER_GW_KEY", source="gateway")
            assert got is not None and got["value"] == "v1"
            assert store._db.in_transaction
            await store._db.rollback()
        finally:
            await store._db.execute("DROP TRIGGER IF EXISTS fail_audit_insert")
            await store._db.commit()
