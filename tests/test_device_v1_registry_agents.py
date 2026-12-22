"""The paired device lists the owner's outside agents, not only deployed ones.

"Last seen" is the newest message an agent posted on the A2A bus; the bus is
faked here.
"""
from __future__ import annotations

import asyncio
import json
import re

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

import tinyagentos.routes.auth as auth_mod
from tinyagentos.routes import device_state as ds_mod

NOW = 1_900_000_000.0
MIN, DAY = 60, 86400


@pytest_asyncio.fixture
async def vapp(app, client, monkeypatch):
    from tinyagentos import device_agents

    app.state.config.agents = []
    if app.state.agent_registry._db is None:
        await app.state.agent_registry.init()
    bus: list[dict] = []

    async def _fetch(since):
        return [m for m in bus if m["ts"] > since]

    monkeypatch.setattr(device_agents, "_fetch_bus", _fetch)
    monkeypatch.setattr(device_agents, "_clock", lambda: NOW)
    monkeypatch.setattr(device_agents, "_BUS_TTL_S", 0.0)
    app.state.bus = bus
    return app


async def _agent(app, handle, *, user_id="u1", origin="external-selfjoin",
                 framework="claude-code", seen=MIN, name=None, approved=True):
    rec = await app.state.agent_registry.register(
        framework=framework, display_name=name or handle.lstrip("@"),
        user_id=user_id, origin=origin, handle=handle,
        allow_reserved=True, allow_taos_team_prefix=True,
    )
    if approved and rec["status"] != "active":
        await app.state.agent_registry.set_status(rec["canonical_id"], "active")
    if seen is not None:
        app.state.bus.append({"from": rec["canonical_id"], "ts": NOW - seen})
    return rec


async def _token(app, user_id="u1"):
    st = app.state.device_store
    d = await st.register(user_id=user_id, platform="ios")
    await st.set_scopes(d["device_id"], ["agents:read"])
    return d["scoped_token"]


async def _state(app, user_id="u1"):
    tok = await _token(app, user_id)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver:6969") as c:
        r = await c.get("/api/device/v1/state", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200, r.text
    return r.json()["agents"]


async def _names(app, user_id="u1"):
    return [a["name"] for a in await _state(app, user_id)]


@pytest.mark.asyncio
async def test_outside_agents_are_listed_with_a_status_from_last_seen(vapp):
    await _agent(vapp, "@seat", seen=MIN)
    await _agent(vapp, "watcher", origin="taos-internal", seen=2 * 3600)
    await _agent(vapp, "native", origin="taos-native", seen=3 * DAY)
    got = {a["name"]: a["status"] for a in await _state(vapp)}
    assert got == {"seat": "running", "watcher": "idle", "native": "offline"}


@pytest.mark.asyncio
async def test_what_never_shows(vapp):
    await _agent(vapp, "theirs", user_id="u2")
    await _agent(vapp, "waiting", approved=False)
    await _agent(vapp, "nobodys", user_id="")
    gone = await _agent(vapp, "revoked")
    await vapp.state.agent_registry.revoke(gone["canonical_id"])
    await _agent(vapp, "july", seen=8 * DAY)
    await _agent(vapp, "silent", seen=None)
    await _agent(vapp, "cron", framework="script")
    await _agent(vapp, "svc", origin="taos-controller")
    await _agent(vapp, "deployed-row", origin="taos-deployed")
    await _agent(vapp, "mine")
    assert await _names(vapp) == ["mine"]


@pytest.mark.asyncio
async def test_bus_posts_under_the_handle_count(vapp):
    await _agent(vapp, "seat", seen=None)
    vapp.state.bus.append({"from": "@Seat", "ts": NOW - MIN})
    assert await _names(vapp) == ["seat"]


@pytest.mark.asyncio
async def test_no_duplicates(vapp):
    deployed = await _agent(vapp, "renamed-since", origin="taos-internal")
    vapp.state.config.agents = [
        {"name": "Helper", "framework": "openclaw", "user_id": "u1"},
        {"name": "other", "framework": "openclaw", "user_id": "u1",
         "registry_canonical_id": deployed["canonical_id"]},
    ]
    await _agent(vapp, "helper")
    await _agent(vapp, "old-handle", name="Seat", seen=MIN)
    await _agent(vapp, "seat", seen=2 * DAY)
    agents = await _state(vapp)
    assert sorted(a["name"] for a in agents) == ["Helper", "other", "seat"]
    # The newest row is the one shown; it counts as seen when either posted.
    assert next(a for a in agents if a["name"] == "seat")["status"] == "running"


@pytest.mark.asyncio
async def test_order_waiting_then_online_then_name_and_the_cap(vapp, monkeypatch):
    from tinyagentos import device_agents

    await _agent(vapp, "zed", seen=MIN)
    await _agent(vapp, "amy", seen=2 * DAY)
    ask = await _agent(vapp, "yan", seen=2 * DAY)
    await _agent(vapp, "bob", seen=2 * DAY)
    await vapp.state.decision_store.create(
        from_agent=ask["canonical_id"], question="Go on?", type="approve_deny",
        user_id="u1", options=[{"label": "Yes", "value": "yes"}],
    )
    assert await _names(vapp) == ["yan", "zed", "amy", "bob"]
    vapp.state.config.agents = [{"name": "zz-deployed", "user_id": "u1"}]
    monkeypatch.setattr(device_agents, "MAX_AGENTS", 3)
    # A deployed agent is never the one the cap drops.
    assert await _names(vapp) == ["yan", "zed", "zz-deployed"]


@pytest.mark.asyncio
async def test_a_decision_attaches_by_handle(vapp):
    await _agent(vapp, "@seat")
    await vapp.state.decision_store.create(
        from_agent="@seat", question="Merge?", type="approve_deny", user_id="u1",
        options=[{"label": "Yes", "value": "yes"}],
    )
    (agent,) = await _state(vapp)
    assert agent["attention"] and agent["decision"]["question"] == "Merge?"


@pytest.mark.asyncio
async def test_lock_screen_answer_is_unchanged(vapp, monkeypatch):
    monkeypatch.setattr(auth_mod, "_request_is_console", lambda _r: True)
    async with AsyncClient(transport=ASGITransport(app=vapp), base_url="http://testserver:6969") as c:
        before = (await c.get("/auth/lock-widgets")).json()
        await _agent(vapp, "seat")
        after = (await c.get("/auth/lock-widgets")).json()
    assert await _names(vapp) == ["seat"]
    assert after == before


@pytest.mark.asyncio
async def test_bus_outage_keeps_what_was_last_seen(vapp, monkeypatch):
    from tinyagentos import device_agents

    await _agent(vapp, "seat")
    assert await _names(vapp) == ["seat"]

    async def _down(since):
        return None

    monkeypatch.setattr(device_agents, "_fetch_bus", _down)
    assert await _names(vapp) == ["seat"]


@pytest.mark.asyncio
async def test_avatar_answers_for_the_owners_outside_agent(vapp, tmp_path, monkeypatch):
    from PIL import Image

    import tinyagentos.agent_avatars as avatars

    monkeypatch.setattr(avatars, "LOCK_AVATAR_DIR", str(tmp_path))
    for name in ("seat", "theirs"):
        Image.new("RGB", (64, 64), "red").save(tmp_path / f"{name}.jpg")
    await _agent(vapp, "@seat")
    await _agent(vapp, "theirs", user_id="u2")
    tok = await _token(vapp)
    async with AsyncClient(transport=ASGITransport(app=vapp), base_url="http://testserver:6969") as c:
        head = {"Authorization": f"Bearer {tok}"}
        mine = await c.get("/api/device/v1/agents/seat/avatar?size=45", headers=head)
        theirs = await c.get("/api/device/v1/agents/theirs/avatar?size=45", headers=head)
    assert mine.status_code == 200, mine.text
    assert theirs.status_code == 404


class _Request:
    def __init__(self, app, token):
        self.app = app
        self.headers = {"authorization": f"Bearer {token}"}

    async def is_disconnected(self):
        return False


@pytest.mark.asyncio
async def test_an_event_when_an_agent_comes_online(vapp, monkeypatch):
    monkeypatch.setattr(ds_mod, "_POLL_INTERVAL_S", 0.05)
    monkeypatch.setattr(ds_mod, "_SLEEP_STEP_S", 0.02)
    await _agent(vapp, "seat", user_id="ev-owner", seen=2 * DAY)
    tok = await _token(vapp, "ev-owner")
    device = await vapp.state.device_store.get_by_token(tok)
    stream = ds_mod._events_stream(_Request(vapp, tok), device)
    try:
        first = (await asyncio.wait_for(stream.__anext__(), 10)).decode()
        assert '"offline"' in first
        vapp.state.bus.append({"from": "seat", "ts": NOW - 1})
        second = (await asyncio.wait_for(stream.__anext__(), 10)).decode()
    finally:
        await stream.aclose()
    assert "event: agent.upsert" in second
    assert json.loads(second.split("data: ", 1)[1])["status"] == "running"


@pytest.mark.asyncio
async def test_the_bus_names_a_sender_by_the_full_registry_id(vapp):
    """What a real bus sends: "<slug>-<date>-<time>", the registry id."""
    rec = await _agent(vapp, "@seat-lead", name="Seat Lead", seen=None)
    full = rec["canonical_id"]
    assert re.fullmatch(r"seat-lead-\d{8}-\d{6}", full), full
    vapp.state.bus.append({"from": full, "ts": NOW - MIN})
    assert [(a["name"], a["status"]) for a in await _state(vapp)] == [
        ("seat-lead", "running")
    ]


@pytest.mark.asyncio
async def test_the_cursor_stays_until_a_window_is_complete(vapp, monkeypatch):
    """The bus returns the newest rows only: a full answer may have left older
    ones out, so the next read asks for the same window again."""
    from tinyagentos import device_agents

    asked = []

    async def fetch(since):
        asked.append(since)
        return [{"from": "a", "ts": since + 10}, {"from": "b", "ts": since + 20}]

    monkeypatch.setattr(device_agents, "_fetch_bus", fetch)
    monkeypatch.setattr(device_agents, "_clock", lambda: 1_800_000_000.0)
    monkeypatch.setattr(device_agents, "_BUS_TTL_S", 0.0)
    monkeypatch.setattr(device_agents, "_BUS_LIMIT", 2)
    vapp.state.device_agent_seen = None
    await _agent(vapp, "seat")
    await _state(vapp)
    await _state(vapp)
    assert asked[1] == asked[0]
    monkeypatch.setattr(device_agents, "_BUS_LIMIT", 3)
    await _state(vapp)
    await _state(vapp)
    assert asked[-1] == asked[0] + 20


@pytest.mark.asyncio
async def test_a_row_that_links_two_names_joins_them(vapp):
    from tinyagentos.device_agents import owned_registry_agents

    # registered oldest first; the oldest row shares a name with both others
    await _agent(vapp, "other", name="Shared")
    await _agent(vapp, "beta", name="Other")
    await _agent(vapp, "alpha", name="Shared")
    agents = await owned_registry_agents(vapp.state, "u1")
    assert [a["name"] for a in agents] == ["alpha"]
    assert {"alpha", "beta", "other", "shared"} <= agents[0]["names"]
