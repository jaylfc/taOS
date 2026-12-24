"""Renaming an agent keeps its old handle reaching it (tsk-rbvbsw)."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio

from tinyagentos.agent_chat_router import AgentChatRouter
from tinyagentos.agent_registry_store import AgentRegistryStore

OLD_SCHEMA_FILE = Path(__file__).parent / "fixtures" / "agent_registry_pre_former_handles.sql"
DAY = 86400


@pytest_asyncio.fixture
async def store(tmp_path):
    s = AgentRegistryStore(tmp_path / "reg.db")
    await s.init()
    yield s
    await s.close()


async def _agent(store, handle, **kw):
    return await store.register(framework="hermes", display_name=handle, handle=handle, **kw)


async def _resolves(store, handle):
    rec = await store.get_by_handle(handle, former=True)
    return rec and rec["canonical_id"]


@pytest.mark.asyncio
class TestStore:
    async def test_old_handle_reaches_the_same_agent_in_any_case(self, store):
        a = await _agent(store, "Strata-dev")
        updated = await store.update(a["canonical_id"], handle="LLM-Dev")
        assert updated["canonical_id"] == a["canonical_id"]
        for spelling in ("Strata-dev", "strata-dev", "STRATA-DEV", "@Strata-Dev", "llm-dev"):
            assert await _resolves(store, spelling) == a["canonical_id"], spelling

    async def test_exact_lookup_ignores_former_handles(self, store):
        """Owner checks and token minting use this lookup: no rights by old name."""
        a = await _agent(store, "strata-dev")
        await store.update(a["canonical_id"], handle="llm-dev")
        assert await store.get_by_handle("strata-dev") is None
        assert await store.get_by_handle_normalised("strata-dev") is None

    @pytest.mark.parametrize("taken", ["strata-dev", "STRATA-DEV", "@Strata-Dev", "strata_dev"])
    async def test_nobody_else_can_register_it(self, store, taken):
        a = await _agent(store, "strata-dev")
        await store.update(a["canonical_id"], handle="llm-dev")
        with pytest.raises(ValueError, match="was the handle of agent strata-dev"):
            await _agent(store, taken)

    async def test_nobody_else_can_rename_or_adopt_into_it(self, store):
        a = await _agent(store, "strata-dev")
        await store.update(a["canonical_id"], handle="llm-dev")
        b = await _agent(store, "other")
        with pytest.raises(ValueError, match=a["canonical_id"]):
            await store.update(b["canonical_id"], handle="Strata-Dev")
        assert (await store.get(b["canonical_id"]))["handle"] == "other"
        with pytest.raises(ValueError, match="was the handle of"):
            await store.adopt(
                canonical_id="copy-20260101-000000", framework="hermes",
                created_ts="2026-01-01T00:00:00+00:00", handle="strata-dev",
            )

    async def test_a_pending_row_cannot_activate_onto_it(self, store):
        a = await _agent(store, "strata-dev")
        waiting = await _agent(store, "strata-dev-x", origin="external-selfjoin")
        await store.update(waiting["canonical_id"], handle="strata-dev-2")
        await store.update(a["canonical_id"], handle="strata-dev-2")
        await store.update(a["canonical_id"], handle="llm-dev")
        with pytest.raises(ValueError, match="was the handle of"):
            await store.set_status(waiting["canonical_id"], "active")

    async def test_two_renames_and_renaming_back(self, store):
        a = await _agent(store, "one")
        cid = a["canonical_id"]
        await store.update(cid, handle="two")
        await store.update(cid, handle="three")
        assert [await _resolves(store, h) for h in ("one", "two", "three")] == [cid] * 3
        await store.update(cid, handle="one")
        assert [await _resolves(store, h) for h in ("one", "two", "three")] == [cid] * 3
        assert sorted(f["handle"] for f in await store.former_handles(cid)) == ["three", "two"]
        assert await store.get_by_handle("one") is not None

    async def test_a_live_handle_always_wins(self, store):
        a = await _agent(store, "one")
        await store.update(a["canonical_id"], handle="two")
        await store.release_former_handle(a["canonical_id"], "ONE")
        b = await _agent(store, "one")
        assert await _resolves(store, "one") == b["canonical_id"]

    async def test_revoked_agents_former_handle_reaches_nobody(self, store):
        a = await _agent(store, "one")
        await store.update(a["canonical_id"], handle="two")
        await store.revoke(a["canonical_id"])
        assert await _resolves(store, "one") is None
        assert await _agent(store, "one")

    async def test_held_for_ninety_days(self, store):
        now = [1_000_000.0]
        store.clock = lambda: now[0]
        a = await _agent(store, "one")
        await store.update(a["canonical_id"], handle="two")
        now[0] += 89 * DAY
        assert await _resolves(store, "one") == a["canonical_id"]
        with pytest.raises(ValueError):
            await _agent(store, "one")
        now[0] += 2 * DAY
        assert await _resolves(store, "one") is None
        assert await store.former_handles(a["canonical_id"]) == []
        assert await _agent(store, "one")

    async def test_a_refused_rename_records_nothing(self, store):
        a = await _agent(store, "one")
        await _agent(store, "two")
        with pytest.raises(ValueError):
            await store.update(a["canonical_id"], handle="two")
        assert await store.former_handles(a["canonical_id"]) == []


@pytest.mark.asyncio
class TestUpgrade:
    async def test_existing_database(self, tmp_path):
        db = tmp_path / "reg.db"
        conn = sqlite3.connect(db)
        conn.executescript(OLD_SCHEMA_FILE.read_text())
        conn.commit()
        conn.close()
        s = AgentRegistryStore(db)
        await s.init()
        try:
            rows = await s.list_all()
            assert [r["handle"] for r in rows] == ["new-scout", "helper"]
            # renamed before the change: still found by its current handle
            assert await _resolves(s, "new-scout") == "old-scout-20260101-000000"
            assert await s.former_handles("old-scout-20260101-000000") == []
            await s.update("helper-20260101-000001", handle="aide")
            assert await _resolves(s, "helper") == "helper-20260101-000001"
        finally:
            await s.close()


# ---------------------------------------------------------------------------
# The real callers: HTTP routes and the chat router
# ---------------------------------------------------------------------------

class _Bridge:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.replies: list[tuple[str, dict]] = []

    async def enqueue_user_message(self, slug, msg):
        self.calls.append((slug, msg))

    async def record_reply(self, slug, body):
        self.replies.append((slug, body))


@pytest_asyncio.fixture
async def world(app, client):
    """Admin session, one project with two registry agents and its a2a channel."""
    from tinyagentos.projects.a2a import ensure_a2a_channel

    state = app.state
    for s in (state.agent_registry, state.agent_grants):
        if s._db is None:
            await s.init()
    uid = state.auth.find_user("admin")["id"]  # the client fixture signed in
    state.bridge_sessions = _Bridge()

    reg = state.agent_registry
    agent = await reg.register(
        framework="hermes", display_name="strata-dev", handle="strata-dev", user_id=uid)
    peer = await reg.register(
        framework="hermes", display_name="peer", handle="peer", user_id=uid)
    project = await state.project_store.create_project(
        name="P", slug="p", description="", created_by=uid)
    for rec in (agent, peer):
        await state.project_store.add_member(project["id"], rec["canonical_id"], member_kind="native")
        await state.agent_grants.add_grant(rec["canonical_id"], "chat_session")
    channel = await ensure_a2a_channel(
        state.chat_channels, state.project_store, project["id"],
        config=state.config, agent_registry=reg)

    yield {"http": client, "state": state, "uid": uid, "agent": agent, "peer": peer,
           "project": project, "channel": channel["id"]}
    await state.agent_registry.close()
    await state.agent_grants.close()


async def _rename(world, handle="LLM-Dev"):
    cid = world["agent"]["canonical_id"]
    return await world["http"].patch(f"/api/agents/registry/{cid}", json={"handle": handle})


async def _delivered(world, content, **extra):
    state = world["state"]
    bridge = state.bridge_sessions
    bridge.calls.clear()
    channel = await state.chat_channels.get_channel(world["channel"])
    channel["settings"] = {**channel["settings"], **extra.pop("settings", {})}
    message = {"id": "m1", "channel_id": channel["id"], "author_id": "user",
               "author_type": "user", "content": content, "created_at": 1.0, **extra}
    await AgentChatRouter(state)._route_inner(message, channel)
    return [slug for slug, _ in bridge.calls]


@pytest.mark.asyncio
class TestDelivery:
    async def test_old_and_new_mention_reach_the_agent_once(self, world):
        assert await _delivered(world, "@strata-dev hi") == ["strata-dev"]
        assert (await _rename(world)).status_code == 200
        channel = await world["state"].chat_channels.get_channel(world["channel"])
        assert sorted(channel["members"]) == ["LLM-Dev", "peer"]
        for text in ("@strata-dev hi", "@Strata-Dev hi", "@llm-dev hi",
                     "@strata-dev @LLM-Dev both"):
            assert await _delivered(world, text) == ["strata-dev"], text

    async def test_two_renames(self, world):
        await _rename(world, "middle")
        await _rename(world, "last")
        for text in ("@strata-dev hi", "@middle hi", "@last hi"):
            assert await _delivered(world, text) == ["strata-dev"], text

    async def test_a_mute_survives_the_rename(self, world):
        await _rename(world)
        assert await _delivered(world, "@llm-dev hi") == ["strata-dev"]
        got = await _delivered(world, "@llm-dev hi", settings={"muted": ["strata-dev"]})
        assert got == []

    async def test_the_agent_does_not_receive_its_own_message(self, world):
        await _rename(world)
        assert await _delivered(world, "@llm-dev note") == ["strata-dev"]
        got = await _delivered(world, "@llm-dev note", author_id="strata-dev",
                               author_type="agent")
        assert got == []

    async def test_slash_command_addressed_by_old_handle_is_accepted(self, world):
        await _rename(world)
        r = await world["http"].post("/api/chat/messages", json={
            "channel_id": world["channel"], "author_id": "user", "author_type": "user",
            "content": "/help @strata-dev"})
        assert r.status_code < 400, r.text

    async def test_the_renamed_guest_can_still_reply(self, world, monkeypatch):
        await _rename(world)
        from tinyagentos.routes import agent_chat_session

        async def _scope(request, scope):
            return world["agent"]["canonical_id"]

        monkeypatch.setattr(agent_chat_session, "check_agent_scope", _scope)
        r = await world["http"].post(
            "/api/agents/self/chat/reply",
            json={"channel_id": world["channel"], "content": "ok"})
        assert r.status_code == 202, r.text

    async def test_a_configured_agent_is_reached_by_its_new_handle(self, world):
        state = world["state"]
        cid = world["agent"]["canonical_id"]
        state.config.agents.append(
            {"id": "abc", "name": "scout", "status": "running", "framework": "hermes",
             "registry_canonical_id": cid})
        await _rename(world)
        # the project sync put the new handle in; this channel lists the config name
        await state.chat_channels.remove_member(world["channel"], "LLM-Dev")
        await state.chat_channels.add_member(world["channel"], "scout")
        for text in ("@llm-dev hi", "@strata-dev hi"):
            assert await _delivered(world, text) == ["scout"], text

    async def test_ids_grants_and_memberships_unchanged(self, world):
        state, cid = world["state"], world["agent"]["canonical_id"]
        grants = await state.agent_grants.list_grants(cid)
        members = await state.project_store.list_members(world["project"]["id"])
        r = await _rename(world)
        assert r.json()["canonical_id"] == cid
        assert await state.agent_grants.list_grants(cid) == grants
        assert await state.project_store.list_members(world["project"]["id"]) == members


@pytest.mark.asyncio
class TestRoutes:
    async def test_shown_as_formerly(self, world):
        http, cid = world["http"], world["agent"]["canonical_id"]
        patched = await _rename(world)
        assert [f["handle"] for f in patched.json()["former_handles"]] == ["strata-dev"]
        one = (await http.get(f"/api/agents/registry/{cid}")).json()
        assert [f["handle"] for f in one["former_handles"]] == ["strata-dev"]
        rows = (await http.get("/api/agents/registry")).json()
        rows = rows if isinstance(rows, list) else rows["agents"]
        by_id = {r["canonical_id"]: r for r in rows}
        assert [f["handle"] for f in by_id[cid]["former_handles"]] == ["strata-dev"]
        directory = (await http.get("/api/agents/directory")).json()["agents"]
        assert {r["canonical_id"]: r for r in directory}[cid]["formerly"] == ["strata-dev"]
        listed = (await http.get("/api/agents?include_guests=1")).json()
        guest = next(a for a in listed if a.get("canonical_id") == cid)
        assert guest["formerly"] == ["strata-dev"]

    async def test_second_agent_is_refused_over_http(self, world):
        await _rename(world)
        peer = world["peer"]["canonical_id"]
        r = await world["http"].patch(
            f"/api/agents/registry/{peer}", json={"handle": "Strata-Dev"})
        assert r.status_code == 409
        assert world["agent"]["canonical_id"] in r.json()["error"]

    async def test_release(self, world):
        http, cid = world["http"], world["agent"]["canonical_id"]
        await _rename(world)
        r = await http.delete(f"/api/agents/registry/{cid}/former-handles/Strata-Dev")
        assert r.status_code == 200, r.text
        assert r.json()["former_handles"] == []
        peer = world["peer"]["canonical_id"]
        r = await http.patch(f"/api/agents/registry/{peer}", json={"handle": "strata-dev"})
        assert r.status_code == 200
        r = await http.delete(f"/api/agents/registry/{cid}/former-handles/strata-dev")
        assert r.status_code == 404

    async def test_release_is_the_owners_or_an_admins(self, world):
        state, cid = world["state"], world["agent"]["canonical_id"]
        await _rename(world)
        code = state.auth.add_user_invite("member", "admin")
        state.auth.complete_invite(username="member", invite_code=code,
                                   full_name="M", email="", password="testpass")
        token = state.auth.create_session(
            user_id=state.auth.find_user("member")["id"], long_lived=True)
        world["http"].cookies.set("taos_session", token)
        r = await world["http"].delete(
            f"/api/agents/registry/{cid}/former-handles/strata-dev")
        assert r.status_code == 404
        assert await state.agent_registry.former_handles(cid)


@pytest.mark.asyncio
class TestOtherClaimants:
    @pytest.mark.parametrize("status", ["active", "suspended"])
    async def test_invite_candidate_skips_a_held_handle(self, store, status):
        from tinyagentos.routes.project_invites import _dedupe_handle

        a = await _agent(store, "agent-x")
        await store.update(a["canonical_id"], handle="agent-y")
        if status == "suspended":
            await store.set_status(a["canonical_id"], status)
        request = SimpleNamespace(app=SimpleNamespace(
            state=SimpleNamespace(agent_registry=store)))
        assert await _dedupe_handle(request, "agent-x") == "agent-x-2"

    async def test_import_reports_the_clash_before_writing(self, store, tmp_path):
        from tinyagentos.agent_registry_transfer import (
            ImportConflict, export_registry, import_registry,
        )

        a = await _agent(store, "one")
        await store.update(a["canonical_id"], handle="two")
        other = AgentRegistryStore(tmp_path / "other.db")
        await other.init()
        try:
            await _agent(other, "one")
            doc = await export_registry(other, "old-box")
            with pytest.raises(ImportConflict):
                await import_registry(store, doc)
            assert len(await store.list_all()) == 1
        finally:
            await other.close()


class TestTaosctl:
    def test_release_handle_verb(self):
        import argparse

        from tinyagentos.cli.taosctl.commands import agent_registry

        parser = argparse.ArgumentParser()
        agent_registry.register(parser.add_subparsers())
        args = parser.parse_args(
            [agent_registry.NOUN, "release-handle", "cid-1", "old name"])

        class Client:
            def delete(self, path):
                return path

        assert args.func(args, Client()) == (
            "/api/agents/registry/cid-1/former-handles/old%20name")
