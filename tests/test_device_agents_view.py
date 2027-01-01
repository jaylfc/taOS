"""Tests for One Agent List 3/8: paired devices get owner view fields and order.

RED-FIRST: written before tinyagentos/device_agents_view.py exists.
"""
from __future__ import annotations

import json
import time
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from tinyagentos import device_agents as da_mod
from tinyagentos.agent_avatars import avatar_hash
from tinyagentos.routes.device_state import _agent_change_key

PLAIN = "http://testserver:6969"


def _bearer(tok: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}"}


@pytest_asyncio.fixture
async def vapp(app, client, monkeypatch):
    if app.state.agent_registry._db is None:
        await app.state.agent_registry.init()
    if app.state.agent_view._db is None:
        await app.state.agent_view.init()
    monkeypatch.setattr(da_mod, "_BUS_TTL_S", 0.0)
    return app


def _client(app) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url=PLAIN)


async def _device(app, user_id: str, platform: str = "ios") -> str:
    st = app.state.device_store
    d = await st.register(user_id=user_id, platform=platform)
    await st.set_scopes(d["device_id"], ["agents:read"])
    return d["scoped_token"]


async def _reg(app, user_id: str, handle: str, *, display_name: str = "", origin: str = "taos-internal", framework: str = "openclaw") -> dict:
    rec = await app.state.agent_registry.register(
        handle=handle,
        display_name=display_name or handle,
        user_id=user_id,
        origin=origin,
        framework=framework,
    )
    if rec["status"] != "active":
        await app.state.agent_registry.set_status(rec["canonical_id"], "active")
    return rec


@pytest.mark.asyncio
async def test_shown_name_colour_labels_group_position_sent_name_unchanged(vapp):
    app = vapp
    """Owner view enriches each agent with shown_name, colour, labels, group, position; name stays."""
    reg = await _reg(app, "u1", "alpha", display_name="Alpha")
    app.state.config.agents = [
        {"name": "alpha", "framework": "openclaw", "user_id": "u1", "registry_canonical_id": reg["canonical_id"]},
    ]
    view = app.state.agent_view
    gid = await view.create_group_with_members("u1", "Ops", "blue", [reg["canonical_id"]])
    lid1, _ = await view.create_label_and_bump("u1", "prod", "red")
    lid2, _ = await view.create_label_and_bump("u1", "core", "teal")
    await view.patch_agent(
        "u1",
        reg["canonical_id"],
        {"shown_name": "Alpha Chief", "colour": "green", "group_id": gid, "position": 3},
        [lid1, lid2],
    )

    tok = await _device(app, "u1")
    async with _client(app) as c:
        r = await c.get("/api/device/v1/state", headers=_bearer(tok))
    assert r.status_code == 200, r.text
    agents = r.json()["agents"]
    assert len(agents) == 1
    a = agents[0]
    assert a["name"] == "alpha"
    assert a["shown_name"] == "Alpha Chief"
    assert a["colour"] == "green"
    assert a["labels"] == [{"text": "prod", "colour": "red"}, {"text": "core", "colour": "teal"}]
    assert a["group"] == {"id": gid, "name": "Ops", "colour": "blue", "position": 0}
    assert a["position"] == 3


@pytest.mark.asyncio
async def test_decision_and_avatar_still_match_after_rename(vapp, monkeypatch, tmp_path):
    """Renaming via agent_view keeps name unchanged so avatar hash, avatar route, and decisions match."""
    from PIL import Image

    from tinyagentos import agent_avatars

    app = vapp
    monkeypatch.setattr(agent_avatars, "LOCK_AVATAR_DIR", str(tmp_path))
    Image.new("RGB", (64, 64), color=(10, 120, 200)).save(tmp_path / "alpha.jpg", format="JPEG")

    reg = await _reg(app, "u1", "alpha", display_name="Alpha")
    app.state.config.agents = [
        {"name": "alpha", "framework": "openclaw", "user_id": "u1", "registry_canonical_id": reg["canonical_id"]},
    ]
    await app.state.agent_view.patch_agent("u1", reg["canonical_id"], {"shown_name": "Renamed Alpha"}, None)

    tok = await _device(app, "u1")
    async with _client(app) as c:
        r = await c.get("/api/device/v1/state", headers=_bearer(tok))
        av = await c.get("/api/device/v1/agents/alpha/avatar?size=45", headers=_bearer(tok))

    assert r.status_code == 200, r.text
    a = r.json()["agents"][0]
    assert a["name"] == "alpha"
    assert a["shown_name"] == "Renamed Alpha"
    assert a["avatar"]["hash"] == avatar_hash("alpha")
    assert av.status_code == 200, av.text


@pytest.mark.asyncio
async def test_hidden_agent_not_sent(vapp):
    app = vapp
    """Hidden agents are omitted from /api/device/v1/state."""
    r1 = await _reg(app, "u1", "visible-a")
    r2 = await _reg(app, "u1", "hidden-b")
    app.state.config.agents = [
        {"name": "visible-a", "framework": "openclaw", "user_id": "u1", "registry_canonical_id": r1["canonical_id"]},
        {"name": "hidden-b", "framework": "openclaw", "user_id": "u1", "registry_canonical_id": r2["canonical_id"]},
    ]
    await app.state.agent_view.patch_agent("u1", r2["canonical_id"], {"hidden": True}, None)

    tok = await _device(app, "u1")
    async with _client(app) as c:
        r = await c.get("/api/device/v1/state", headers=_bearer(tok))
    assert r.status_code == 200, r.text
    assert [a["name"] for a in r.json()["agents"]] == ["visible-a"]


@pytest.mark.asyncio
async def test_order_with_view_and_attention_does_not_jump(vapp, monkeypatch):
    app = vapp
    """With group/position order set, owner order wins and attention=True does NOT jump."""
    r_a = await _reg(app, "u1", "agent-a")
    r_b = await _reg(app, "u1", "agent-b")
    r_c = await _reg(app, "u1", "agent-c")
    app.state.config.agents = [
        {"name": "agent-a", "framework": "openclaw", "user_id": "u1", "registry_canonical_id": r_a["canonical_id"]},
        {"name": "agent-b", "framework": "openclaw", "user_id": "u1", "registry_canonical_id": r_b["canonical_id"]},
        {"name": "agent-c", "framework": "openclaw", "user_id": "u1", "registry_canonical_id": r_c["canonical_id"]},
    ]

    orig_assemble = da_mod.assemble_lock_agents

    async def _assemble_with_attention(req, owner_id=None, extra=None):
        rows = await orig_assemble(req, owner_id=owner_id, extra=extra)
        for row in rows:
            if row["name"] == "agent-c":
                row["attention"] = True
        return rows

    monkeypatch.setattr(da_mod, "assemble_lock_agents", _assemble_with_attention)

    view = app.state.agent_view
    gid = await view.create_group_with_members("u1", "First", "blue", [r_b["canonical_id"], r_a["canonical_id"]])
    await view.patch_agent("u1", r_b["canonical_id"], {"group_id": gid, "position": 0}, None)
    await view.patch_agent("u1", r_a["canonical_id"], {"group_id": gid, "position": 1}, None)
    await view.patch_agent("u1", r_c["canonical_id"], {"position": 0}, None)

    tok = await _device(app, "u1")
    async with _client(app) as c:
        r = await c.get("/api/device/v1/state", headers=_bearer(tok))
    assert r.status_code == 200, r.text
    agents = r.json()["agents"]
    assert [a["name"] for a in agents] == ["agent-b", "agent-a", "agent-c"]
    assert agents[2]["attention"] is True


@pytest.mark.asyncio
async def test_order_without_order_set_keeps_default_order(vapp, monkeypatch):
    app = vapp
    """If the owner only renamed/coloured (no group/position), default attention/running/name order stays."""
    r_a = await _reg(app, "u1", "agent-a")
    r_b = await _reg(app, "u1", "agent-b")
    app.state.config.agents = [
        {"name": "agent-a", "framework": "openclaw", "user_id": "u1", "registry_canonical_id": r_a["canonical_id"]},
        {"name": "agent-b", "framework": "openclaw", "user_id": "u1", "registry_canonical_id": r_b["canonical_id"]},
    ]

    orig_assemble = da_mod.assemble_lock_agents

    async def _assemble_with_attention(req, owner_id=None, extra=None):
        rows = await orig_assemble(req, owner_id=owner_id, extra=extra)
        for row in rows:
            if row["name"] == "agent-b":
                row["attention"] = True
        return rows

    monkeypatch.setattr(da_mod, "assemble_lock_agents", _assemble_with_attention)
    await app.state.agent_view.patch_agent("u1", r_a["canonical_id"], {"shown_name": "Aaa"}, None)

    tok = await _device(app, "u1")
    async with _client(app) as c:
        r = await c.get("/api/device/v1/state", headers=_bearer(tok))
    assert r.status_code == 200, r.text
    assert [a["name"] for a in r.json()["agents"]] == ["agent-b", "agent-a"]


@pytest.mark.asyncio
async def test_arranged_outside_agent_older_than_7_days_sent_as_offline(vapp, monkeypatch):
    app = vapp
    """An outside agent named/grouped/ordered by the owner survives the 7-day filter as offline."""
    app.state.config.agents = []
    old_reg = await _reg(app, "u1", "old-named", origin="external-selfjoin", framework="claude-code")
    drop_reg = await _reg(app, "u1", "old-unarranged", origin="external-selfjoin", framework="claude-code")

    monkeypatch.setattr(da_mod, "_fetch_bus", AsyncMock(return_value=[]))
    monkeypatch.setattr(da_mod, "agents_with_sessions", AsyncMock(return_value=set()))
    await app.state.agent_view.patch_agent("u1", old_reg["canonical_id"], {"shown_name": "Old Named"}, None)
    assert drop_reg["canonical_id"]

    tok = await _device(app, "u1")
    async with _client(app) as c:
        r = await c.get("/api/device/v1/state", headers=_bearer(tok))
    assert r.status_code == 200, r.text
    agents = r.json()["agents"]
    assert [a["name"] for a in agents] == ["old-named"]
    assert agents[0]["shown_name"] == "Old Named"
    assert agents[0]["status"] == "offline"


@pytest.mark.asyncio
async def test_max_agents_keeps_arranged_before_unarranged(vapp, monkeypatch):
    app = vapp
    """When total exceeds MAX_AGENTS, arranged agents are never dropped before unarranged ones."""
    app.state.config.agents = []
    now = time.time()
    monkeypatch.setattr(da_mod, "_clock", lambda: now)
    monkeypatch.setattr(da_mod, "agents_with_sessions", AsyncMock(return_value=set()))

    messages = []
    arranged_ids = []
    for i in range(66):
        handle = f"ext-{i:02d}"
        reg = await _reg(app, "u1", handle, origin="external-selfjoin", framework="claude-code")
        messages.append({"from": handle, "ts": now - 10})
        if i >= 60:
            arranged_ids.append((handle, reg["canonical_id"]))

    monkeypatch.setattr(da_mod, "_fetch_bus", AsyncMock(return_value=messages))
    for idx, (_handle, cid) in enumerate(arranged_ids):
        await app.state.agent_view.patch_agent("u1", cid, {"position": idx}, None)

    tok = await _device(app, "u1")
    async with _client(app) as c:
        r = await c.get("/api/device/v1/state", headers=_bearer(tok))
    assert r.status_code == 200, r.text
    agents = r.json()["agents"]
    assert len(agents) == da_mod.MAX_AGENTS
    names = {a["name"] for a in agents}
    for handle, _cid in arranged_ids:
        assert handle in names


@pytest.mark.asyncio
async def test_other_users_view_never_used(vapp):
    app = vapp
    """User B's rename/hide/group never affects user A's paired device."""
    reg = await _reg(app, "owner-a", "shared-a")
    app.state.config.agents = [
        {"name": "shared-a", "framework": "openclaw", "user_id": "owner-a", "registry_canonical_id": reg["canonical_id"]},
    ]
    await app.state.agent_view.patch_agent("owner-b", reg["canonical_id"], {"shown_name": "B Rename", "hidden": True}, None)

    tok_a = await _device(app, "owner-a")
    async with _client(app) as c:
        r = await c.get("/api/device/v1/state", headers=_bearer(tok_a))
    assert r.status_code == 200, r.text
    agents = r.json()["agents"]
    assert len(agents) == 1
    assert agents[0]["name"] == "shared-a"
    assert "shown_name" not in agents[0]


@pytest.mark.asyncio
async def test_no_view_output_is_byte_identical_to_today(vapp, monkeypatch):
    app = vapp
    """Without any view rows/groups/labels, /api/device/v1/state emits the exact legacy keys."""
    monkeypatch.setattr("tinyagentos.routes.device_state._clock", lambda: 1700000000.0)
    app.state.config.agents = [
        {"name": "plain-agent", "framework": "openclaw", "user_id": "u1"},
    ]

    tok = await _device(app, "u1")
    async with _client(app) as c:
        r = await c.get("/api/device/v1/state", headers=_bearer(tok))
    assert r.status_code == 200, r.text
    body = r.json()
    expected_agent = {
        "name": "plain-agent",
        "status": "",
        "framework": "openclaw",
        "avatar": {"hue": body["agents"][0]["avatar"]["hue"], "hash": avatar_hash("plain-agent")},
        "ids": [],
        "last_seen": None,
        "attention": False,
        "last_recap": "",
        "decision": None,
    }
    assert list(body["agents"][0].keys()) == list(expected_agent.keys())
    assert json.dumps(body["agents"][0], sort_keys=False) == json.dumps(expected_agent, sort_keys=False)


def test_agent_change_key_detects_view_field_changes():
    """_agent_change_key changes when shown_name, colour, labels, group, or position changes."""
    base = {
        "name": "alpha",
        "status": "running",
        "framework": "openclaw",
        "avatar": {"hue": 10, "hash": "abc"},
        "attention": False,
        "ids": ["id1"],
        "last_seen": "2027-01-01T00:00:00Z",
        "shown_name": "Alpha",
        "colour": "blue",
        "labels": [{"text": "prod", "colour": "red"}],
        "group": {"id": 1, "name": "Ops", "colour": "green", "position": 0},
        "position": 0,
    }
    base_key = _agent_change_key(base)
    assert _agent_change_key({**base, "shown_name": "Alpha Two"}) != base_key
    assert _agent_change_key({**base, "colour": "purple"}) != base_key
    assert _agent_change_key({**base, "labels": [{"text": "dev", "colour": "red"}]}) != base_key
    assert _agent_change_key({**base, "group": {"id": 1, "name": "Ops", "colour": "green", "position": 1}}) != base_key
    assert _agent_change_key({**base, "position": 2}) != base_key


@pytest.mark.asyncio
async def test_default_device_agents_ignores_owner_view(vapp, monkeypatch):
    """Default device_agents(req, owner) keeps with_view=False so callers like moods/activity stay untouched."""
    from starlette.requests import Request

    app = vapp
    deployed = await _reg(app, "u1", "dep-hidden")
    old_ext = await _reg(app, "u1", "old-ext", origin="external-selfjoin", framework="claude-code")
    app.state.config.agents = [
        {"name": "dep-hidden", "framework": "openclaw", "user_id": "u1", "registry_canonical_id": deployed["canonical_id"]},
    ]
    monkeypatch.setattr(da_mod, "_fetch_bus", AsyncMock(return_value=[]))
    monkeypatch.setattr(da_mod, "agents_with_sessions", AsyncMock(return_value=set()))
    await app.state.agent_view.patch_agent("u1", deployed["canonical_id"], {"hidden": True}, None)
    await app.state.agent_view.patch_agent("u1", old_ext["canonical_id"], {"shown_name": "Old Renamed"}, None)

    req = Request({"type": "http", "method": "GET", "path": "/", "headers": [], "app": app})
    plain = await da_mod.device_agents(req, "u1")
    with_view = await da_mod.device_agents(req, "u1", with_view=True)

    assert [a["name"] for a in plain] == ["dep-hidden"]
    assert "shown_name" not in plain[0]
    assert [a["name"] for a in with_view] == ["old-ext"]
    assert with_view[0]["shown_name"] == "Old Renamed"


@pytest.mark.asyncio
async def test_exact_directory_key_no_config_name_fallback(vapp):
    """When config agents share id vs name without registry ids, config:<name> fallback must not collide."""
    app = vapp
    app.state.config.agents = [
        {"id": "shared-id", "name": "alpha", "framework": "openclaw", "user_id": "u1"},
        {"id": "other-id", "name": "shared-id", "framework": "openclaw", "user_id": "u1"},
    ]
    await app.state.agent_view.patch_agent("u1", "config:shared-id", {"hidden": True}, None)

    tok = await _device(app, "u1")
    async with _client(app) as c:
        r = await c.get("/api/device/v1/state", headers=_bearer(tok))
    assert r.status_code == 200, r.text
    agents = r.json()["agents"]
    assert [a["name"] for a in agents] == ["shared-id"]
    assert agents[0]["shown_name"] == "shared-id"


@pytest.mark.asyncio
async def test_view_is_not_read_in_the_middle_of_a_change(vapp):
    """A change that is rolled back must never reach a device."""
    import asyncio

    from tinyagentos.device_agents_view import load_owner_view

    view = vapp.state.agent_view
    await view.patch_agent("u1", "agent-1", {"shown_name": "One"}, None)
    written, go_on = asyncio.Event(), asyncio.Event()

    async def _hide_then_fail():
        await view._upsert_agent_locked("u1", "agent-1", {"hidden": 1})
        written.set()
        await go_on.wait()
        raise ValueError("refused")

    change = asyncio.create_task(view._immediate_write(_hide_then_fail, what="test"))
    await asyncio.wait_for(written.wait(), 5)
    reading = asyncio.create_task(load_owner_view(vapp.state, "u1"))
    await asyncio.sleep(0.2)  # without the lock the read is over by now
    go_on.set()
    with pytest.raises(ValueError, match="refused"):
        await change
    seen = await asyncio.wait_for(reading, 5)
    assert seen["rows_by_id"]["agent-1"]["hidden"] is False


def test_limit_drops_the_last_arranged_agent_not_the_first_outside_one():
    from tinyagentos.device_agents_view import apply_owner_view

    agents = [{"name": f"d{i}", "ids": [f"d{i}"]} for i in range(1, 4)]
    agents.append({"name": "out", "ids": ["out"], "outside": True})
    rows = {"out": {"position": 0}, **{f"d{i}": {"position": i} for i in range(1, 4)}}
    data = {"rows_by_id": rows, "groups_by_id": {}, "group_order": {}, "labels_by_id": {}, "agent_labels": {}}
    assert [a["name"] for a in apply_owner_view(agents, data, 3)] == ["out", "d1", "d2"]
