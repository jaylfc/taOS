"""tsk-ne6k45: the `account` and `service` columns on every secret.

Store-level tests, mirroring tests/test_secrets_fernet.py. The upgrade test
builds a database with the OLD schema (no account/service), opens it with the
new store, and asserts the migration adds the columns in place.
"""
from __future__ import annotations

import base64
import sqlite3

import pytest
import pytest_asyncio

from tinyagentos.secrets import SecretsStore, _xor_key


@pytest_asyncio.fixture
async def store(tmp_path):
    s = SecretsStore(tmp_path / "secrets.db")
    await s.init()
    yield s
    await s.close()


class TestAccountServiceColumns:
    @pytest.mark.asyncio
    async def test_create_with_account_and_service_then_list_returns_them(self, store):
        await store.add(
            "KILO_KEY_A",
            "secret-value",
            category="api-keys",
            description="first kilo key",
            account="me@example.com",
            service="kilocode",
        )
        got = await store.get("KILO_KEY_A")
        assert got is not None
        assert got["account"] == "me@example.com"
        assert got["service"] == "kilocode"
        listed = await store.list()
        row = next(s for s in listed if s["name"] == "KILO_KEY_A")
        assert row["account"] == "me@example.com"
        assert row["service"] == "kilocode"
        # The VALUE is never in a listing.
        assert "value" not in row

    @pytest.mark.asyncio
    async def test_defaults_are_empty_strings(self, store):
        await store.add("PLAIN", "v")
        got = await store.get("PLAIN")
        assert got["account"] == ""
        assert got["service"] == ""

    @pytest.mark.asyncio
    async def test_update_changes_account_only(self, store):
        await store.add("KILO_KEY_B", "v", account="old@example.com", service="kilocode")
        ok = await store.update("KILO_KEY_B", account="new@example.com")
        assert ok is True
        got = await store.get("KILO_KEY_B")
        assert got["account"] == "new@example.com"
        # service untouched, value untouched.
        assert got["service"] == "kilocode"
        assert got["value"] == "v"

    @pytest.mark.asyncio
    async def test_update_service_and_account_together(self, store):
        await store.add("GH_TOKEN", "v")
        ok = await store.update("GH_TOKEN", account="work", service="github")
        assert ok is True
        got = await store.get("GH_TOKEN")
        assert got["account"] == "work"
        assert got["service"] == "github"


class TestExistingDbUpgrade:
    @pytest.mark.asyncio
    async def test_old_schema_database_upgrades_in_place(self, tmp_path):
        """A database built with the OLD schema (no account/service) must gain
        both columns on open, read an existing row back with ''/'' defaults,
        and accept new rows that set them (tsk-ne6k45 RED test c)."""
        db_path = tmp_path / "secrets.db"
        # Old schema exactly as it shipped before tsk-ne6k45. The value is
        # stored the way a pre-upgrade install stores it: XOR ciphertext
        # (base64), which get() migrates to Fernet on first read.
        plaintext = b"legacy-value"
        key = _xor_key()
        xor_blob = base64.b64encode(
            bytes(b ^ key[i % len(key)] for i, b in enumerate(plaintext))
        ).decode()
        conn = sqlite3.connect(str(db_path))
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS secrets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                category TEXT NOT NULL DEFAULT 'general',
                value TEXT NOT NULL,
                description TEXT DEFAULT '',
                write_once INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS secret_access (
                secret_id INTEGER NOT NULL,
                agent_name TEXT NOT NULL,
                PRIMARY KEY (secret_id, agent_name),
                FOREIGN KEY (secret_id) REFERENCES secrets(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS secret_categories (
                name TEXT PRIMARY KEY,
                description TEXT DEFAULT ''
            );
            """
        )
        conn.execute(
            "INSERT INTO secrets (name, category, value, description, write_once, created_at, updated_at)"
            " VALUES ('OLD_KEY', 'api-keys', ?, 'predates the account column', 0, 1, 1)",
            (xor_blob,),
        )
        conn.commit()
        conn.close()

        # Open the old database with the NEW store: the guarded migration must
        # add account/service in place.
        s = SecretsStore(db_path)
        await s.init()
        try:
            got = await s.get("OLD_KEY")
            assert got is not None
            assert got["account"] == "", "an existing row reads back with account=''"
            assert got["service"] == "", "an existing row reads back with service=''"
            # A new row can set them on the upgraded database.
            await s.add("NEW_KEY", "v2", account="me@example.com", service="openrouter")
            new = await s.get("NEW_KEY")
            assert new["account"] == "me@example.com"
            assert new["service"] == "openrouter"
        finally:
            await s.close()