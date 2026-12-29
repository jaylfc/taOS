# ruff: noqa: F811  (pytest fixtures imported from guard_support)
"""The MCP server list shows environment names, not values."""
from __future__ import annotations

import pytest

from guard_support import _clients, init_stores, w  # noqa: F401

pytestmark = pytest.mark.asyncio


class _Supervisor:
    def get_status(self, server_id):
        return {}


async def test_listing_redacts_environment_values(w):
    app, c = w["app"], _clients(w)
    await init_stores(app, "mcp_store")
    app.state.mcp_supervisor = _Supervisor()
    await app.state.mcp_store.register_server(
        "made-up", "1", "stdio", {"env": {"API_KEY": "ENV-VALUE"}, "command": "x"})
    for who in ("alice", "alice_tok", "admin"):
        r = await c[who].get("/api/mcp/servers")
        assert r.status_code == 200, who
        assert "ENV-VALUE" not in r.text, who
        assert r.json()["servers"][0]["config"]["env"] == {"API_KEY": "[redacted]"}
    for who in ("alice", "alice_tok"):
        r = await c[who].get("/api/mcp/servers/made-up/config")
        assert r.status_code == 200 and "ENV-VALUE" not in r.text, who
    assert "ENV-VALUE" in (await c["admin"].get("/api/mcp/servers/made-up/config")).text
    stored = await app.state.mcp_store.get_config("made-up")
    assert stored["env"] == {"API_KEY": "ENV-VALUE"}
