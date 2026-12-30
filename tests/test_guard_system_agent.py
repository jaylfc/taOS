# ruff: noqa: F811  (pytest fixtures imported from guard_support)
"""Driving the system agent, and its shell rules, are administrator actions."""
from __future__ import annotations

import types

import pytest

from guard_support import _anon, _clients, init_stores, outsiders, w  # noqa: F401

pytestmark = pytest.mark.asyncio


async def _stub_agent(app, monkeypatch):
    import tinyagentos.routes.taos_agent as t
    seen = []

    class Adapter:
        session_id = None

        def __init__(self, cfg, sink):
            self.sink = sink

        async def ensure_session(self):
            self.session_id = self.session_id or "S1"

        async def prompt(self, text, **kwargs):
            seen.append(text)
            self.sink({"kind": "delta", "content": "ran"})

        async def close(self):
            pass

    async def server(state, model):
        return types.SimpleNamespace(base_url="http://127.0.0.1:9")

    async def no_problem(*args, **kwargs):
        return None

    monkeypatch.setattr(t, "OpenCodeAdapter", Adapter)
    monkeypatch.setattr(t, "ensure_taos_opencode_server", server)
    monkeypatch.setattr(t, "opencode_gateway_problem", no_problem)
    await init_stores(app, "desktop_settings")
    app.state.taos_opencode_password = "p"
    await app.state.desktop_settings.save_preference("user", "taos_agent", {"model": "made-up"})
    return seen


def _turn(text):
    return {"messages": [{"role": "user", "content": text}]}


async def test_only_an_administrator_reaches_the_system_agent(w, monkeypatch):
    app = w["app"]
    seen = await _stub_agent(app, monkeypatch)
    c = _clients(w)
    for who, client in outsiders(w).items():
        r = await client.post("/api/taos-agent/chat", json=_turn(who))
        assert r.status_code == 403, f"{who}: {r.status_code}"
        r = await client.post("/api/taos-agent/attachments/upload", files={"file": ("a.txt", b"a")})
        assert r.status_code == 403, who
        assert (await client.get("/api/taos-agent/shell-profile")).status_code == 403, who
        r = await client.put("/api/taos-agent/shell-profile/npm", json={"effect": "allow"})
        assert r.status_code == 403, who
        assert (await client.delete("/api/taos-agent/shell-profile/ls")).status_code == 403, who
    assert seen == []
    assert (await _anon(app).post("/api/taos-agent/chat", json=_turn("anon"))).status_code == 401

    for who in ("admin", "host"):
        r = await c[who].post("/api/taos-agent/chat", json=_turn(who))
        assert r.status_code == 200 and "ran" in r.text, f"{who}: {r.text}"
        r = await c[who].post("/api/taos-agent/attachments/upload", files={"file": ("a.txt", b"a")})
        assert r.status_code == 200, who
        assert (await c[who].get("/api/taos-agent/shell-profile")).status_code == 200, who
        r = await c[who].put("/api/taos-agent/shell-profile/npm", json={"effect": "allow"})
        assert r.status_code == 200, who
        assert (await c[who].delete("/api/taos-agent/shell-profile/npm")).status_code == 200, who
    assert seen == ["admin", "host"]


async def test_a_member_still_reads_the_agent_configuration(w):
    await init_stores(w["app"], "desktop_settings")
    member = _clients(w)["alice"]
    assert (await member.get("/api/taos-agent/config")).status_code == 200
    assert (await member.get("/api/taos-agent/settings")).status_code == 200
