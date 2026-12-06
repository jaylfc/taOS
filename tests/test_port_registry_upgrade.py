"""Existing-DB upgrade test for the port registry."""
from __future__ import annotations

import aiosqlite
import pytest

from tinyagentos.db_migrations import PORT_REGISTRY_SCHEMA, run_migrations_async


@pytest.mark.asyncio
async def test_existing_port_registry_db_upgraded(tmp_path):
    db_path = tmp_path / "port_registry.db"
    # Simulate an older install: port_registry table exists, no migration record.
    async with aiosqlite.connect(str(db_path)) as conn:
        await conn.execute(
            """CREATE TABLE port_registry (
                id TEXT PRIMARY KEY,
                app_service_id TEXT NOT NULL,
                port INTEGER NOT NULL,
                owner TEXT NOT NULL,
                purpose TEXT NOT NULL DEFAULT '',
                created REAL NOT NULL
            )"""
        )
        await conn.execute(
            "INSERT INTO port_registry (id, app_service_id, port, owner, purpose, created) "
            "VALUES ('svc', 'svc', 32768, 'owner', 'purpose', 1.0)"
        )
        await conn.commit()

    # Run the migration path used by the app.
    async with aiosqlite.connect(str(db_path)) as conn:
        await run_migrations_async(conn, [(2, PORT_REGISTRY_SCHEMA)], namespace="port_registry")
        await conn.commit()
        cur = await conn.execute(
            "SELECT version FROM schema_migrations WHERE store_name = 'port_registry'"
        )
        versions = [r[0] for r in await cur.fetchall()]
        assert versions == [2]
        cur = await conn.execute("SELECT port FROM port_registry WHERE app_service_id = 'svc'")
        row = await cur.fetchone()
        assert row[0] == 32768
