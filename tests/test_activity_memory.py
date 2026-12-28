"""Memory in the activity feed: only what an agent does itself is its doing."""
from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient
from test_routes_memory import _stub_http

from tinyagentos.activity.feed import ANSWER, REQUEST, SAVE
from tinyagentos.routes import memory

AGENT = "test-agent"


async def _use(client, **headers):
    """Search in the agent's memory and write to it."""
    found = await client.post("/api/memory/search", headers=headers,
                              json={"query": "x", "agent": AGENT, "mode": "keyword"})
    saved = await client.post("/api/memory/remember", headers=headers, json={"text": "x", "agent": AGENT})
    assert (found.status_code, saved.status_code) == (200, 200), (found.text, saved.text)
    assert saved.json()["stored"] is True


@pytest.mark.asyncio
async def test_only_the_agent_itself_is_seen_at_the_memory(client_with_qmd, monkeypatch):
    app = client_with_qmd._transport.app
    _stub_http(client_with_qmd, {"/search": {"results": []}, "/ingest": {}})
    feed = app.state.activity_feed

    def seen():
        return [(p.kind, p.agent) for p in feed.pulses()]

    await _use(client_with_qmd)  # a signed-in person looks into it and writes for it
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as other:
        await _use(other, Authorization=f"Bearer {app.state.auth.get_local_token()}")
        assert seen() == []
        itself = [(REQUEST, AGENT), (ANSWER, AGENT), (SAVE, AGENT)]
        await _use(other, Authorization=f"Bearer {app.state.auth.mint_agent_local_token(AGENT)}")
        assert seen() == itself

    async def registry_agent(request, scope):
        return "canonical-1"

    monkeypatch.setattr(memory, "check_agent_scope", registry_agent)
    for agent in app.state.config.agents:
        if agent["name"] == AGENT:
            agent["registry_canonical_id"] = "canonical-1"

    async def named(request, canonical_id):
        return AGENT

    monkeypatch.setattr(memory, "_resolve_agent_name", named)
    await _use(client_with_qmd)
    assert seen() == itself * 2
