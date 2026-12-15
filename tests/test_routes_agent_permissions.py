# tests/test_routes_agent_permissions.py
"""Declared per-agent permissions: recorded, not enforced (tsk-yfoaf3, #133).

PUT /api/agents/{name}/declared-permissions validates a raw permissions
mapping against the tinyagentos.agent_permissions schema and records the
grants on the agent record. The card's scope is RECORDING ONLY: nothing here
gates any agent action, and the guard test pins that the module exposes no
enforcement decision function.

RED note: before the route module exists these tests fail with 404 (route
not registered); after, valid grants record and invalid ones 400.
"""
from __future__ import annotations

import pytest

from tinyagentos.config import load_config


@pytest.mark.asyncio
class TestDeclaredPermissionsRoute:
    async def test_valid_permissions_recorded_on_agent(self, client, tmp_data_dir):
        resp = await client.put(
            "/api/agents/test-agent/declared-permissions",
            json={
                "filesystem": "read",
                "network": "allowlist",
                "network_allowlist": ["example.com"],
                "clipboard": "no",
                "camera": "no",
                "audio": "yes",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "updated"
        assert data["name"] == "test-agent"
        # The grants are recorded on the agent record and persisted.
        config = load_config(tmp_data_dir / "config.yaml")
        agent = next(a for a in config.agents if a["name"] == "test-agent")
        assert agent["permissions"]["filesystem"] == "read"
        assert agent["permissions"]["network"] == "allowlist"
        assert agent["permissions"]["network_allowlist"] == ["example.com"]
        assert agent["permissions"]["clipboard"] == "no"
        assert agent["permissions"]["camera"] == "no"
        assert agent["permissions"]["audio"] == "yes"

    async def test_invalid_permission_value_rejected_400(self, client, tmp_data_dir):
        resp = await client.put(
            "/api/agents/test-agent/declared-permissions",
            json={"filesystem": "yeet"},
        )
        assert resp.status_code == 400
        # The record is untouched by a rejected declaration.
        config = load_config(tmp_data_dir / "config.yaml")
        agent = next(a for a in config.agents if a["name"] == "test-agent")
        assert "permissions" not in agent or not agent.get("permissions")

    async def test_unknown_key_rejected_400(self, client):
        resp = await client.put(
            "/api/agents/test-agent/declared-permissions",
            json={"superuser": "yes"},
        )
        assert resp.status_code == 400

    async def test_unknown_agent_404(self, client):
        resp = await client.put(
            "/api/agents/no-such-agent/declared-permissions",
            json={"filesystem": "read"},
        )
        assert resp.status_code == 404

    async def test_list_agents_exposes_recorded_permissions(self, client):
        await client.put(
            "/api/agents/test-agent/declared-permissions",
            json={"filesystem": "none", "network": "deny"},
        )
        resp = await client.get("/api/agents")
        assert resp.status_code == 200
        agents = {a["name"]: a for a in resp.json()}
        perms = agents["test-agent"].get("permissions")
        assert perms is not None
        assert perms["filesystem"] == "none"
        assert perms["network"] == "deny"

    async def test_route_module_exposes_no_enforcement_function(self):
        """Recording-only guard: the route module must not grow a function
        that decides whether an agent may do something (Jay, 2026-12-09)."""
        from tinyagentos.routes import agent_permissions as route_mod

        for name in dir(route_mod):
            assert not name.startswith("enforce"), (
                f"routes/agent_permissions.py grew an enforcement symbol {name!r}"
            )


