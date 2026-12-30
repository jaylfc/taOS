# ruff: noqa: F811  (pytest fixtures imported from guard_support)
"""Connecting and disconnecting a chat bot: the agent's owner or an administrator.

The release line already scopes these routes to the agent's owner
(tests/test_channel_connection_access.py), so ``agent owner`` (bob) is allowed
here and every other caller is refused.
"""
from __future__ import annotations

import pytest

from guard_support import _anon, _clients, outsiders, w  # noqa: F401

pytestmark = pytest.mark.asyncio


def _stub_matrix(monkeypatch):
    import tinyagentos.channel_hub.matrix_connector as m
    started = []

    async def start(self):
        started.append(self.homeserver)

    async def stop(self):
        return None

    monkeypatch.setattr(m.MatrixConnector, "start", start)
    monkeypatch.setattr(m.MatrixConnector, "stop", stop)
    return started


def _body(agent="bob-agent"):
    return {"platform": "matrix", "bot_token_secret": "made-up-secret",
            "agent_name": agent, "homeserver": "https://home.example"}


async def test_only_the_owner_or_an_administrator_connects_or_disconnects(w, monkeypatch):
    app = w["app"]
    started = _stub_matrix(monkeypatch)
    await app.state.secrets.add("made-up-secret", "VALUE")
    c = _clients(w)
    refused = {k: v for k, v in outsiders(w).items() if k != "agent owner"}

    for who, client in refused.items():
        r = await client.post("/api/channel-hub/connect", json=_body())
        assert r.status_code == 403, f"{who}: {r.status_code} {r.text}"
        r = await client.post("/api/channel-hub/connect",
                              json={"platform": "webchat", "agent_name": "bob-agent"})
        assert r.status_code == 403, who
    assert started == []
    assert not app.state.channel_hub_connectors
    assert (await _anon(app).post("/api/channel-hub/connect", json=_body())).status_code == 401

    for who in ("admin", "host"):
        r = await c[who].post("/api/channel-hub/connect", json=_body())
        assert r.status_code == 200, f"{who}: {r.text}"
        for name, client in refused.items():
            r = await client.post("/api/channel-hub/disconnect",
                                  json={"platform": "matrix", "agent_name": "bob-agent"})
            assert r.status_code == 403, name
        assert "matrix:bob-agent" in app.state.channel_hub_connectors
        r = await c[who].post("/api/channel-hub/disconnect",
                              json={"platform": "matrix", "agent_name": "bob-agent"})
        assert r.status_code == 200, f"{who}: {r.text}"
        assert "matrix:bob-agent" not in app.state.channel_hub_connectors
    assert started == ["https://home.example", "https://home.example"]
