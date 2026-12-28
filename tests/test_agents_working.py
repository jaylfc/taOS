"""Tests for GET /api/agents/working (tsk-uzix4x).

Uses the real hub, AuthMiddleware, agent registry, decision store, and live
coding session store via saver_rig.
"""
from __future__ import annotations

import json
import time

import pytest

from helpers import saver as h
from helpers.saver_rig import rig_sessions, saver_rig  # noqa: F401
from tinyagentos import device_agents

pytestmark = pytest.mark.asyncio


async def _owner_cookie(rig) -> dict[str, str]:
    token = rig.state.auth.create_session(rig.hub.owner_user_id)
    return {"Cookie": f"taos_session={token}"}


async def test_running_container_without_session_is_idle_not_working(rig):
    headers = await _owner_cookie(rig)
    async with h.bare_client(rig.hub) as c:
        r = await c.get("/api/agents/working", headers=headers)
    assert r.status_code == 200, r.text
    assert r.headers.get("cache-control") == "no-store"
    body = r.json()
    assert body["working"] == 0
    by_name = {a["name"]: a["mood"] for a in body["agents"]}
    assert by_name == {"ann": "idle", "ben": "idle", "hidden-heron": "idle"}
    for item in body["agents"]:
        assert set(item.keys()) == {"name", "mood"}


async def test_live_session_working_counts_as_working(rig):
    await rig_sessions(rig, [("ann", "working", "edit", time.time() - 10)])
    headers = await _owner_cookie(rig)
    async with h.bare_client(rig.hub) as c:
        r = await c.get("/api/agents/working", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["working"] == 1
    by_name = {a["name"]: a["mood"] for a in body["agents"]}
    assert by_name == {"ann": "working", "ben": "idle", "hidden-heron": "idle"}
    # No session or task text leaks.
    raw = json.dumps(body)
    assert "bench-ann" not in raw
    assert "edit" not in raw


async def test_open_question_sets_needs_you(rig):
    await rig.ask_owner("ann", "Secret approval text?")
    await rig_sessions(rig, [("ann", "working", "command", time.time() - 5)])
    headers = await _owner_cookie(rig)
    async with h.bare_client(rig.hub) as c:
        r = await c.get("/api/agents/working", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["working"] == 0
    by_name = {a["name"]: a["mood"] for a in body["agents"]}
    assert by_name == {"ann": "needs_you", "ben": "idle", "hidden-heron": "idle"}
    assert "Secret approval text" not in json.dumps(body)


async def test_other_persons_agent_and_ids_are_absent(rig):
    # Give Bob's real agent (bobs-badger) both a pending question AND a live coding session of rig.bob.
    await rig.ask_owner("bobs-badger", "Bob secret question?", user_id=rig.bob)
    await rig_sessions(rig, [("bobs-badger", "working", "edit", time.time() - 5)], user_id=rig.bob)

    # Owner sees only their exact three agents; bobs-badger, its canonical id, and rig.bob are absent.
    owner_headers = await _owner_cookie(rig)
    async with h.bare_client(rig.hub) as c:
        r_owner = await c.get("/api/agents/working", headers=owner_headers)
    assert r_owner.status_code == 200, r_owner.text
    owner_body = r_owner.json()
    owner_by_name = {a["name"]: a["mood"] for a in owner_body["agents"]}
    assert owner_by_name == {"ann": "idle", "ben": "idle", "hidden-heron": "idle"}
    raw_owner = json.dumps(owner_body)
    assert "bobs-badger" not in raw_owner
    assert rig.ids["bobs-badger"] not in raw_owner
    assert rig.bob not in raw_owner

    # Bob's own login sees exactly {"bobs-badger": "needs_you"} (question beats working session).
    bob_headers = {"Cookie": f"taos_session={rig.bob_session}"}
    async with h.bare_client(rig.hub) as c:
        r_bob = await c.get("/api/agents/working", headers=bob_headers)
    assert r_bob.status_code == 200, r_bob.text
    bob_body = r_bob.json()
    assert bob_body["working"] == 0
    assert {a["name"]: a["mood"] for a in bob_body["agents"]} == {"bobs-badger": "needs_you"}


async def test_external_agent_question_under_display_name_is_needs_you(rig, monkeypatch):
    # Active external-selfjoin registry row with handle "walrus" and display name "Walrus Helper",
    # seen recently on the bus, asking a question under its display name "Walrus Helper".
    now = time.time()
    rec = await rig.state.agent_registry.register(
        framework="claude-code",
        handle="walrus",
        display_name="Walrus Helper",
        user_id=rig.hub.owner_user_id,
        origin="external-selfjoin",
    )
    await rig.state.agent_registry._db.execute(
        "UPDATE agent_registry SET status = 'active' WHERE canonical_id = ?",
        (rec["canonical_id"],),
    )
    await rig.state.agent_registry._db.commit()

    async def seen_walrus(since, headers=None):
        return [{"from": "walrus", "ts": now}]

    rig.state.device_agent_seen = None
    monkeypatch.setattr(device_agents, "_fetch_bus", seen_walrus)
    await rig.ask_owner("Walrus Helper", "Approve external action?")

    headers = await _owner_cookie(rig)
    async with h.bare_client(rig.hub) as c:
        r = await c.get("/api/agents/working", headers=headers)
    assert r.status_code == 200, r.text
    by_name = {a["name"]: a["mood"] for a in r.json()["agents"]}
    assert by_name["walrus"] == "needs_you"


async def test_no_login_returns_401(rig):
    async with h.bare_client(rig.hub) as c:
        r = await c.get("/api/agents/working")
    assert r.status_code == 401


async def test_agent_token_returns_403(rig):
    tok = rig.state.auth.mint_agent_local_token("ann", rig.ids["ann"])
    async with h.bare_client(rig.hub) as c:
        r = await c.get("/api/agents/working", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 403, r.text


async def test_working_as_agent_name_still_reaches_its_own_routes(rig):
    await rig.agent("working", rig.hub.owner_user_id)
    rig.state.deploy_tasks["working"] = {"status": "done", "agent": "working"}
    headers = await _owner_cookie(rig)
    async with h.bare_client(rig.hub) as c:
        # Literal /api/agents/working is NOT caught by /api/agents/{name}.
        r_summary = await c.get("/api/agents/working", headers=headers)
        assert r_summary.status_code == 200, r_summary.text
        body = r_summary.json()
        assert "agents" in body and "working" in body
        assert {a["name"] for a in body["agents"]} == {"ann", "ben", "hidden-heron", "working"}
        # The agent named "working" still reaches its own sub-route.
        r_own = await c.get("/api/agents/working/deploy-status", headers=headers)
        assert r_own.status_code == 200, r_own.text
        assert r_own.json()["status"] == "done"


async def test_stray_unowned_agent_absent_for_member_present_for_admin(rig):
    # Configured agent with no user_id / no registry_canonical_id.
    rig.state.config.agents.append({"name": "stray", "host": "", "qmd_index": "stray"})
    rig.status["stray"] = "Running"

    bob_headers = {"Cookie": f"taos_session={rig.bob_session}"}
    owner_headers = await _owner_cookie(rig)
    async with h.bare_client(rig.hub) as c:
        r_bob = await c.get("/api/agents/working", headers=bob_headers)
        r_owner = await c.get("/api/agents/working", headers=owner_headers)
    assert r_bob.status_code == 200, r_bob.text
    assert r_owner.status_code == 200, r_owner.text

    bob_names = {a["name"] for a in r_bob.json()["agents"]}
    owner_names = {a["name"] for a in r_owner.json()["agents"]}
    assert bob_names == {"bobs-badger"}
    assert "stray" not in bob_names
    assert owner_names == {"ann", "ben", "hidden-heron", "stray"}
    assert "bobs-badger" not in owner_names


async def test_member_agent_with_revoked_identity_is_absent(rig):
    await rig.state.agent_registry.revoke(rig.ids["bobs-badger"])

    bob_headers = {"Cookie": f"taos_session={rig.bob_session}"}
    async with h.bare_client(rig.hub) as c:
        r_bob = await c.get("/api/agents/working", headers=bob_headers)
    assert r_bob.status_code == 200, r_bob.text
    assert r_bob.json()["agents"] == []
    assert r_bob.json()["working"] == 0


async def test_long_names_sharing_48_char_prefix_stay_distinct(rig):
    long_x = "a" * 48 + "x"
    long_y = "a" * 48 + "y"
    await rig.agent(long_x, rig.hub.owner_user_id)
    await rig.agent(long_y, rig.hub.owner_user_id)
    await rig_sessions(
        rig,
        [
            (long_x, "working", "edit", time.time() - 5),
            (long_y, "working", "command", time.time() - 5),
        ],
    )

    headers = await _owner_cookie(rig)
    async with h.bare_client(rig.hub) as c:
        r = await c.get("/api/agents/working", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    by_name = {a["name"]: a["mood"] for a in body["agents"]}
    assert by_name[long_x] == "working"
    assert by_name[long_y] == "working"
    assert body["working"] == 2

