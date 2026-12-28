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
    assert by_name["ann"] == "idle"
    assert by_name["ben"] == "idle"
    # Agent of another person is absent.
    assert "other" not in by_name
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
    assert by_name["ann"] == "working"
    assert by_name["ben"] == "idle"
    assert "other" not in by_name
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
    assert by_name["ann"] == "needs_you"
    assert "Secret approval text" not in json.dumps(body)


async def test_other_persons_agent_and_ids_are_absent(rig):
    # Even if the other person's agent has a working session or open question,
    # it must not appear in owner's answer.
    other_uid = next(u["id"] for u in rig.state.auth.list_users() if u["id"] != rig.hub.owner_user_id)
    await rig.ask_owner("other", "Other person question", user_id=other_uid)
    headers = await _owner_cookie(rig)
    async with h.bare_client(rig.hub) as c:
        r = await c.get("/api/agents/working", headers=headers)
    assert r.status_code == 200, r.text
    raw = json.dumps(r.json())
    assert "other" not in raw
    assert other_uid not in raw
    if "other" in rig.ids:
        assert rig.ids["other"] not in raw


async def test_no_login_returns_401(rig):
    async with h.bare_client(rig.hub) as c:
        r = await c.get("/api/agents/working")
    assert r.status_code == 401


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
        assert any(a["name"] == "working" for a in body["agents"])
        # The agent named "working" still reaches its own sub-route.
        r_own = await c.get("/api/agents/working/deploy-status", headers=headers)
        assert r_own.status_code == 200, r_own.text
        assert r_own.json()["status"] == "done"
