import pytest


@pytest.mark.asyncio
class TestSecretsPage:
    async def test_list_secrets_empty(self, client):
        resp = await client.get("/api/secrets")
        assert resp.status_code == 200
        assert resp.json() == []

    async def test_add_secret(self, client):
        resp = await client.post("/api/secrets", json={
            "name": "TEST_KEY",
            "value": "super-secret",
            "category": "api-keys",
            "description": "A test key",
            "agents": ["test-agent"],
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "created"
        assert "id" in data

    async def test_get_secret_detail(self, client):
        await client.post("/api/secrets", json={
            "name": "DETAIL_KEY", "value": "the-value",
        })
        resp = await client.get("/api/secrets/DETAIL_KEY")
        assert resp.status_code == 200
        data = resp.json()
        assert data["value"] == "the-value"
        assert data["name"] == "DETAIL_KEY"

    async def test_list_secrets_masks_values(self, client):
        await client.post("/api/secrets", json={
            "name": "MASKED_KEY", "value": "should-be-hidden",
        })
        resp = await client.get("/api/secrets")
        assert resp.status_code == 200
        secrets = resp.json()
        assert len(secrets) >= 1
        for s in secrets:
            assert s.get("value") == "***"

    async def test_update_secret(self, client):
        await client.post("/api/secrets", json={
            "name": "UPD_KEY", "value": "old",
        })
        resp = await client.put("/api/secrets/UPD_KEY", json={
            "value": "new-value",
            "description": "updated desc",
        })
        assert resp.status_code == 200
        assert resp.json()["status"] == "updated"
        detail = await client.get("/api/secrets/UPD_KEY")
        assert detail.json()["value"] == "new-value"

    async def test_delete_secret(self, client):
        await client.post("/api/secrets", json={
            "name": "DEL_KEY", "value": "bye",
        })
        resp = await client.delete("/api/secrets/DEL_KEY")
        assert resp.status_code == 200
        assert resp.json()["status"] == "deleted"
        resp2 = await client.get("/api/secrets/DEL_KEY")
        assert resp2.status_code == 404

    async def test_get_nonexistent_secret(self, client):
        resp = await client.get("/api/secrets/NOPE")
        assert resp.status_code == 404

    async def test_delete_nonexistent_secret(self, client):
        resp = await client.delete("/api/secrets/NOPE")
        assert resp.status_code == 404

    async def test_add_duplicate_secret(self, client):
        await client.post("/api/secrets", json={
            "name": "DUP_KEY", "value": "first",
        })
        resp = await client.post("/api/secrets", json={
            "name": "DUP_KEY", "value": "second",
        })
        assert resp.status_code == 409

    async def test_list_categories(self, client):
        resp = await client.get("/api/secrets/categories")
        assert resp.status_code == 200
        names = {c["name"] for c in resp.json()}
        assert "api-keys" in names
        assert "general" in names

    async def test_agent_secrets(self, client):
        await client.post("/api/secrets", json={
            "name": "AGENT_SEC", "value": "val", "agents": ["test-agent"],
        })
        resp = await client.get("/api/secrets/agent/test-agent")
        assert resp.status_code == 200
        secrets = resp.json()
        assert len(secrets) == 1
        assert secrets[0]["name"] == "AGENT_SEC"
        assert secrets[0]["value"] == "val"

    async def test_update_nonexistent_secret(self, client):
        resp = await client.put("/api/secrets/NOPE", json={"value": "x"})
        assert resp.status_code == 404


@pytest.mark.asyncio
class TestSecretAccountServiceFields:
    """tsk-ne6k45: account + service on create/list/update (route level).

    Create and update answer with the status dict as before; list and get are
    the readers that must carry account and service.
    """

    async def test_create_with_account_and_service(self, client):
        resp = await client.post("/api/secrets", json={
            "name": "KILO_KEY_A", "value": "kilo-secret",
            "category": "api-keys", "account": "me@example.com",
            "service": "kilocode",
        })
        assert resp.status_code == 200
        # The record itself carries the fields.
        rec = await client.get("/api/secrets/KILO_KEY_A")
        assert rec.status_code == 200
        assert rec.json()["account"] == "me@example.com"
        assert rec.json()["service"] == "kilocode"

    async def test_create_without_account_defaults_empty(self, client):
        resp = await client.post("/api/secrets", json={
            "name": "PLAIN_KEY", "value": "v",
        })
        assert resp.status_code == 200
        rec = await client.get("/api/secrets/PLAIN_KEY")
        assert rec.json()["account"] == ""
        assert rec.json()["service"] == ""

    async def test_list_includes_account_and_service(self, client):
        await client.post("/api/secrets", json={
            "name": "LISTED_KEY", "value": "v",
            "account": "work", "service": "openrouter",
        })
        resp = await client.get("/api/secrets")
        assert resp.status_code == 200
        row = next(s for s in resp.json() if s["name"] == "LISTED_KEY")
        assert row["account"] == "work"
        assert row["service"] == "openrouter"
        # The list view masks the value (never the plaintext).
        assert row["value"] == "***"

    async def test_update_account_and_service(self, client):
        await client.post("/api/secrets", json={
            "name": "UPD_KEY", "value": "v", "account": "old", "service": "github",
        })
        resp = await client.put("/api/secrets/UPD_KEY", json={
            "account": "new", "service": "kilocode",
        })
        assert resp.status_code == 200
        rec = await client.get("/api/secrets/UPD_KEY")
        assert rec.json()["account"] == "new"
        assert rec.json()["service"] == "kilocode"

    async def test_update_value_only_keeps_account(self, client):
        await client.post("/api/secrets", json={
            "name": "KEEP_KEY", "value": "v1", "account": "me", "service": "kilocode",
        })
        resp = await client.put("/api/secrets/KEEP_KEY", json={"value": "v2"})
        assert resp.status_code == 200
        rec = await client.get("/api/secrets/KEEP_KEY")
        assert rec.json()["account"] == "me"
        assert rec.json()["service"] == "kilocode"
