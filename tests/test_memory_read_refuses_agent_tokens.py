"""An agent must not grant itself (or its owner's token) read access to its own memory."""
from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from tests.test_agent_registry import feeds_client  # noqa: F401


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["PUT", "DELETE"])
async def test_an_agent_token_gets_403_on_memory_read(feeds_client, method):
    app = feeds_client._app
    registry = app.state.agent_registry
    rec = await registry.register(
        framework="none", display_name="Selfgrant", user_id=feeds_client._test_admin_uid
    )
    cid = rec["canonical_id"]
    app.state.config.agents.append(
        {"name": "selfgrant", "host": "", "qmd_index": "selfgrant", "registry_canonical_id": cid}
    )
    grants = app.state.agent_grants
    if grants._db is None:
        await grants.init()
    # The agent's own local token acts as the agent for its owner.
    token = app.state.auth.mint_agent_local_token("selfgrant", cid)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as bare:
        r = await bare.request(method, "/api/agents/selfgrant/memory-read",
                               headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403, r.text
    assert await grants.list_shelf_grants(feeds_client._test_admin_uid) == []
